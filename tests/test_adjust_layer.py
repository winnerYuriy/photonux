"""Тести коригувальних шарів (етап 8а): модель, зведення, команди."""

import numpy as np
import pytest

from photonux.core import adjust as aj
from photonux.core import adjust_layer as al
from photonux.core import gradient as gr
from photonux.core import hue_sat as hs
from photonux.core import layer_commands as lc
from photonux.core.blend import blend_rgb
from photonux.core.document import Document
from photonux.core.gradient_map import GradientMap
from photonux.core.history import History
from photonux.core.render import TILE, TileRenderer
from photonux.core.selection import Selection


def photo(w=40, h=30):
    rng = np.random.default_rng(1)
    rgba = rng.integers(0, 256, (h, w, 4), dtype=np.uint8)
    rgba[..., 3] = 255
    doc = Document.from_pixels("a.jpg", rgba)
    return doc, History(doc, "Відкрити")


def curves_up():
    c = aj.Curves()
    c.points["rgb"] = [(0, 0), (128, 180), (255, 255)]
    return c


def add_adjustment(doc, hist, kind, settings=None, **kwargs):
    hist.push(al.NewAdjustmentLayerCommand(kind, settings=settings, **kwargs))
    return doc.layers[doc.active]


def test_new_layer_defaults():
    doc, hist = photo()
    layer = add_adjustment(doc, hist, al.CURVES)
    assert layer.is_adjustment and layer.adjustment.kind == al.CURVES
    assert layer.name == "Криві 1"
    assert layer.mask is not None and (layer.mask == 255).all() and layer.mask_default == 255
    assert layer.edit_mask
    assert not layer.pixels.flags.writeable and layer.pixels.strides[:2] == (0, 0)
    assert doc.active == 1 and hist.names()[-1] == "Новий шар «Криві»"
    assert add_adjustment(doc, hist, al.CURVES).name == "Криві 2"
    hist.undo()
    hist.undo()
    assert len(doc.layers) == 1 and doc.active == 0


@pytest.mark.parametrize("kind", list(al.KINDS))
def test_composite_matches_image_adjustment(kind):
    doc, hist = photo()
    settings = {al.CURVES: curves_up(), al.LEVELS: aj.Levels(),
                al.BRIGHTNESS_CONTRAST: aj.BrightnessContrast(30, 20),
                al.HUE_SATURATION: hs.HueSaturation(hs.HueAdjust(40, 20, 0)),
                al.INVERT: None,
                al.GRADIENT_MAP: GradientMap(gr.two_color("т", (20, 0, 80), (255, 200, 0)))}[kind]
    if kind == al.LEVELS:
        settings.channels["rgb"].gamma = 1.6
    before = doc.composite().copy()
    layer = add_adjustment(doc, hist, kind, settings)
    expected = layer.adjustment.apply(before)
    got = doc.composite()
    assert np.abs(got.astype(int) - expected.astype(int)).max() <= 1
    renderer = TileRenderer(doc)
    np.testing.assert_array_equal(renderer.tile(0, 0, 0), got[:TILE, :TILE])
    assert (doc.layers[0].pixels == before).all()                  # пікселі фото ті самі


def test_mask_opacity_visibility():
    doc, hist = photo()
    before = doc.composite().copy()
    layer = add_adjustment(doc, hist, al.INVERT)
    layer.mask[:, :20] = 0
    layer.touch_mask()
    got = doc.composite()
    np.testing.assert_array_equal(got[:, :20], before[:, :20])
    np.testing.assert_array_equal(got[:, 20:, :3], 255 - before[:, 20:, :3])
    layer.opacity = 0.5
    half = doc.composite().astype(int)
    mid = (before[:, 20:, :3].astype(int) + (255 - before[:, 20:, :3])) / 2
    assert np.abs(half[:, 20:, :3] - mid).max() <= 1
    layer.visible = False
    np.testing.assert_array_equal(doc.composite(), before)


def test_blend_mode_on_adjustment():
    doc, hist = photo()
    before = doc.composite().copy()
    add_adjustment(doc, hist, al.INVERT, blend_mode="multiply")
    b = before[..., :3].astype(np.float32) / 255
    expected = np.rint(blend_rgb("multiply", b, 1 - b) * 255)
    assert np.abs(doc.composite()[..., :3] - expected).max() <= 1


def test_stacked_and_transparent():
    doc, hist = photo()
    doc.layers[0].pixels[:5, :5, 3] = 0
    doc.layers[0].touch()
    before = doc.composite().copy()
    add_adjustment(doc, hist, al.INVERT)
    add_adjustment(doc, hist, al.INVERT)
    got = doc.composite()
    np.testing.assert_array_equal(got[..., 3], before[..., 3])         # прозорість та сама
    seen = before[..., 3] > 0
    np.testing.assert_array_equal(got[seen], before[seen])


def test_selection_becomes_mask():
    doc, hist = photo()
    doc.selection = Selection.rect(5, 5, 10, 10, doc.width, doc.height)
    layer = add_adjustment(doc, hist, al.LEVELS)
    assert doc.selection is None
    assert layer.mask[7, 7] == 255 and layer.mask[0, 0] == 0 and layer.mask_default == 0
    hist.undo()
    assert doc.selection is not None


def test_modify_undo_redo():
    doc, hist = photo()
    layer = add_adjustment(doc, hist, al.CURVES)
    before = doc.composite().copy()
    old = layer.adjustment.settings
    hist.push(al.ModifyAdjustmentCommand(1, al.CURVES, old, curves_up()))
    changed = doc.composite().copy()
    assert not (changed == before).all()
    assert hist.names()[-1] == "Змінити шар «Криві»"
    hist.undo()
    np.testing.assert_array_equal(doc.composite(), before)
    hist.redo()
    np.testing.assert_array_equal(doc.composite(), changed)


def test_duplicate_is_independent():
    doc, hist = photo()
    add_adjustment(doc, hist, al.CURVES, curves_up())
    hist.push(lc.DuplicateLayerCommand())
    a, b = doc.layers[1], doc.layers[2]
    assert b.is_adjustment and b.adjustment is not a.adjustment
    assert b.pixels.strides[:2] == (0, 0)                              # без зайвої пам'яті
    b.adjustment.settings.points["rgb"] = [(0, 0), (255, 255)]
    assert a.adjustment.settings.points["rgb"] != b.adjustment.settings.points["rgb"]


@pytest.mark.parametrize("kind", list(al.KINDS))
def test_dict_round_trip(kind):
    adj = al.Adjustment.new(kind)
    if kind == al.CURVES:
        adj.settings.points["r"] = [(0, 10), (100, 140), (255, 250)]
        adj.settings.pencil["b"] = np.linspace(0, 255, 256)
    elif kind == al.HUE_SATURATION:
        adj.settings.master.hue = 25
        adj.settings.colorize = True
    elif kind == al.BRIGHTNESS_CONTRAST:
        adj.settings.brightness, adj.settings.legacy = -40, True
    elif kind == al.LEVELS:
        adj.settings.channels["g"].gamma = 0.7
    back = al.Adjustment.from_dict(adj.to_dict())
    assert back.kind == kind
    if kind != al.HUE_SATURATION:
        np.testing.assert_array_equal(back.luts(), adj.luts())
    else:
        img = np.random.default_rng(0).integers(0, 256, (8, 8, 4), dtype=np.uint8)
        np.testing.assert_array_equal(back.apply(img), adj.apply(img))


def test_pnx_round_trip(tmp_path):
    from photonux.io import open_file, save_file
    doc, hist = photo()
    layer = add_adjustment(doc, hist, al.CURVES, curves_up(), opacity=0.7)
    layer.mask[:3] = 0
    expected = doc.composite().copy()
    path = tmp_path / "a.pnx"
    save_file(doc, path)
    got = open_file(path)
    back = got.layers[1]
    assert back.is_adjustment and back.adjustment.kind == al.CURVES and back.edit_mask
    assert back.pixels.strides[:2] == (0, 0)
    np.testing.assert_array_equal(got.composite(), expected)


def test_merge_down_applies_to_lower_only():
    doc, hist = photo()
    top = np.zeros((30, 40, 4), np.uint8)
    top[..., :3], top[..., 3] = 100, 255
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[...] = top
    doc.layers[1].touch()
    add_adjustment(doc, hist, al.INVERT)
    hist.push(lc.MergeDownCommand())
    assert len(doc.layers) == 2 and not doc.layers[1].is_adjustment
    assert (doc.layers[1].pixels[..., :3] == 155).all()
    hist.undo()
    assert doc.layers[2].is_adjustment
    doc.active = 2
    hist.push(lc.NewLayerCommand())                     # шар над коригувальним
    assert doc.active == 3 and doc.layers[2].is_adjustment
    assert not lc.MergeDownCommand.allowed(doc)        # на коригувальний — не можна


def test_flatten_bakes_adjustment():
    doc, hist = photo()
    add_adjustment(doc, hist, al.INVERT)
    expected = doc.composite().copy()
    hist.push(lc.FlattenCommand())
    assert len(doc.layers) == 1 and not doc.layers[0].is_adjustment
    np.testing.assert_array_equal(doc.layers[0].pixels, expected)


def test_whole_document_commands_keep_empty_pixels():
    from photonux.core import resize as rs
    from photonux.core.commands import FlipCommand, RotateCommand
    doc, hist = photo(40, 30)
    layer = add_adjustment(doc, hist, al.INVERT)
    for command in (RotateCommand(90), FlipCommand(True), rs.ImageSizeCommand(20, 10, 72.0),
                    rs.CanvasSizeCommand(30, 30)):
        hist.push(command)
        assert layer.pixels.shape[:2] == (doc.height, doc.width)
        assert layer.pixels.strides[:2] == (0, 0)
        assert layer.mask.shape == (doc.height, doc.width)
        doc.composite()
    hist.undo()
    assert layer.pixels.strides[:2] == (0, 0)


def test_paint_and_move_only_mask():
    from photonux.core.brush import Stroke
    from photonux.core.mask_tools import _mask_layer_view, move_blocked
    doc, hist = photo()
    layer = add_adjustment(doc, hist, al.INVERT)
    assert Stroke.blocked_reason(doc, 1) is None
    assert _mask_layer_view(doc, 1, None) == (False, True)
    layer.mask = None
    assert Stroke.blocked_reason(doc, 1) == "not_editable"
    assert move_blocked(doc, 1, None) == "not_editable"
