"""Візерунки (етап 12б): модель, набір, .pat, PSD і .asl, ефекти, заливки, інструменти."""

import numpy as np
import pytest
from psd_tools import PSDImage
from psd_tools.constants import Tag

from photonux.core import fill as fi
from photonux.core import fill_layer as fl
from photonux.core import pattern as pt
from photonux.core.availability import define_pattern_allowed
from photonux.core.brush import BrushSettings
from photonux.core.compositor import composite
from photonux.core.document import Document
from photonux.core.heal import pattern_patch_command
from photonux.core.history import History
from photonux.core.layer import Layer
from photonux.core.layer_style import LayerStyle
from photonux.core.pattern_presets import PatternLibrary
from photonux.core.pattern_stamp import PatternStroke
from photonux.core.selection import Selection
from photonux.core.style_library import StylePreset
from photonux.io import asl, pat
from photonux.io import psd as psdio


def quad(name="Квадранти", side=4, alpha=255):
    """Візерунок side × side: чотири кольорові квадранти (легко перевірити зсув)."""
    px = np.zeros((side, side, 4), np.uint8)
    h = side // 2
    px[:h, :h] = (255, 0, 0, alpha)
    px[:h, h:] = (0, 255, 0, alpha)
    px[h:, :h] = (0, 0, 255, alpha)
    px[h:, h:] = (255, 255, 0, alpha)
    return pt.Pattern(name, px)


# --- модель ---------------------------------------------------------------------------

def test_render_tiles_from_origin():
    p = quad()
    out = pt.render(p, 8, 8)
    assert (out[:4, :4] == p.pixels).all() and (out[4:, 4:] == p.pixels).all()
    shifted = pt.render(p, 8, 8, origin=(1, 0))
    assert (shifted[0, 1] == p.pixels[0, 0]).all()
    assert (shifted[0, 0] == p.pixels[0, 3]).all()        # плитка повторюється


def test_half_pixel_origin_rounds_up_at_100_percent():
    p = quad()
    assert (pt.render(p, 8, 8, origin=(0.5, 0)) == pt.render(p, 8, 8, origin=(1, 0))).all()
    assert (pt.render(p, 8, 8, origin=(0.4, 0)) == pt.render(p, 8, 8)).all()


def test_scale_200_doubles_and_50_averages():
    p = quad()
    big = pt.render(p, 16, 16, 2.0)
    # Як у Photoshop: вибірка з кута пікселя, тож на межі квадрантів — півтон
    assert (big[0, 0, :3] == (255, 0, 0)).all() and (big[0, 2, :3] == (255, 0, 0)).all()
    assert (big[0, 3, :3] == (128, 128, 0)).all() and (big[0, 5, :3] == (0, 255, 0)).all()
    small = pt.render(p, 4, 4, 0.5)
    assert (small[0, 0, :3] == (255, 0, 0)).all()          # 2 × 2 одного кольору
    stripes = np.zeros((2, 2, 4), np.uint8)
    stripes[:, 0] = (0, 0, 0, 255)
    stripes[:, 1] = (255, 255, 255, 255)
    gray = pt.render(pt.Pattern("Смуги", stripes), 4, 4, 0.5)
    assert np.all(np.abs(gray[..., 0].astype(int) - 128) <= 1)


def test_default_patterns_are_seamless_and_stable():
    first = pt.default_patterns()
    again = pt.default_patterns()
    assert len(first) >= 8 and [p.id for p in first] == [p.id for p in again]
    assert all(a == b for a, b in zip(first, again, strict=True))
    for p in first:
        assert p.pixels.dtype == np.uint8 and p.pixels.shape[2] == 4
        assert not p.pixels.flags.writeable


def test_pattern_dict_round_trip():
    p = quad(alpha=128)
    again = pt.Pattern.from_dict(p.to_dict())
    assert again == p and not again.opaque


def test_library_saves_and_loads(tmp_path):
    library = PatternLibrary()
    count = len(library.patterns)
    library.add(quad("Мій"))
    library.rename(count, "Перейменований")
    library.save_to(tmp_path)
    again = PatternLibrary.load_from(tmp_path)
    assert len(again.patterns) == count + 1
    assert again.patterns[-1].name == "Перейменований"
    assert (again.patterns[-1].pixels == quad().pixels).all()
    again.remove(count)
    again.save_to(tmp_path)
    assert len(list(tmp_path.glob("*.png"))) == count
    again.reset()
    assert [p.id for p in again.patterns] == [p.id for p in pt.default_patterns()]


# --- файли ----------------------------------------------------------------------------

def test_pat_file_round_trip(tmp_path):
    patterns = [quad("Перший"), quad("Напівпрозорий", 6, 100)]
    path = tmp_path / "set.pat"
    pat.save(path, patterns)
    assert path.read_bytes()[:4] == b"8BPT"
    loaded = pat.load(path)
    assert [p.name for p in loaded] == ["Перший", "Напівпрозорий"]
    assert [p.id for p in loaded] == [p.id for p in patterns]
    assert all((a.pixels == b.pixels).all() for a, b in zip(loaded, patterns, strict=True))


def test_pat_rejects_other_files(tmp_path):
    path = tmp_path / "x.pat"
    path.write_bytes(b"not a pattern file")
    with pytest.raises(pat.PatError):
        pat.load(path)


def overlay_style(pattern, **extra):
    style = LayerStyle()
    effect = style.effects["pattern_overlay"]
    effect.enabled = effect.present = True
    effect.params.update(pattern=pattern, **extra)
    style.touch()
    return style


def square_doc(style=None):
    doc = Document.new("т", 40, 30)
    pixels = np.zeros((30, 40, 4), np.uint8)
    pixels[8:24, 8:32] = (10, 10, 10, 255)
    layer = Layer("Квадрат", pixels)
    layer.style = style
    doc.layers.append(layer)
    doc.select_layers([1])
    return doc


def test_psd_keeps_pattern_overlay_and_patterns_block(tmp_path):
    p = quad()
    doc = square_doc(overlay_style(p, scale=200, link=False, offset=(3, 1)))
    path = tmp_path / "p.psd"
    psdio.save(doc, path)
    psd = PSDImage.open(path)
    blocks = psd._record.layer_and_mask_information.tagged_blocks
    assert blocks.get_data(Tag.PATTERNS1)
    again = psdio.load(path)
    params = again.layers[1].style.effects["pattern_overlay"].params
    assert params["pattern"] == p
    assert (params["scale"], params["link"], tuple(params["offset"])) == (200, False, (3, 1))
    assert "psd_raw" not in params


def test_psd_missing_pattern_is_kept_raw(tmp_path):
    p = quad()
    doc = square_doc(overlay_style(p))
    path = tmp_path / "p.psd"
    psdio.save(doc, path)
    # Без блоку візерунків (інша програма) — ефект лишається як є і не малюється
    original = pat.read_block
    try:
        pat.read_block = lambda data: []
        again = psdio.load(path)
    finally:
        pat.read_block = original
    params = again.layers[1].style.effects["pattern_overlay"].params
    assert "psd_raw" in params and params["pattern"] is None


def test_psd_stroke_pattern_and_bevel_texture(tmp_path):
    p, q = quad("Обведення"), quad("Текстура", 6)
    style = LayerStyle()
    for key in ("stroke", "bevel"):
        style.effects[key].enabled = style.effects[key].present = True
    style.effects["stroke"].params.update(fill_type="pattern", pattern=p, pattern_scale=50)
    style.effects["bevel"].params.update(texture_enabled=True, texture_pattern=q,
                                         texture_depth=-250, texture_invert=True)
    style.touch()
    path = tmp_path / "p.psd"
    psdio.save(square_doc(style), path)
    got = psdio.load(path).layers[1].style.effects
    assert got["stroke"].params["pattern"] == p and got["stroke"].params["pattern_scale"] == 50
    bevel = got["bevel"].params
    assert bevel["texture_pattern"] == q and bevel["texture_depth"] == -250
    assert bevel["texture_invert"] and bevel["texture_enabled"]


def test_psd_pattern_fill_layer_round_trip(tmp_path):
    p = quad()
    doc = Document.new("т", 20, 10)
    history = History(doc, "Новий")
    content = fl.FillContent(fl.PATTERN, pattern=p, pattern_scale=1.0, link=False,
                             phase=(2.0, 1.0))
    history.push(fl.NewFillLayerCommand(content))
    path = tmp_path / "f.psd"
    psdio.save(doc, path)
    again = psdio.load(path)
    layer = again.layers[1]
    assert layer.is_fill and layer.fill.kind == fl.PATTERN
    assert layer.fill.pattern == p and layer.fill.phase == (2.0, 1.0) and not layer.fill.link
    assert (layer.pixels == doc.layers[1].pixels).all()


def test_asl_carries_patterns(tmp_path):
    p = quad()
    path = tmp_path / "s.asl"
    asl.save(path, [StylePreset("З візерунком", overlay_style(p))])
    loaded = asl.load(path)
    assert loaded[0].style.effects["pattern_overlay"].params["pattern"] == p
    assert asl.patterns_of(path) == [p]


# --- ефекти ---------------------------------------------------------------------------

def test_pattern_overlay_draws_pattern_inside_layer():
    p = quad()
    out = composite(square_doc(overlay_style(p, link=False)))
    assert (out[8, 8, :3] == (255, 0, 0)).all()          # (8, 8) — кратне 4
    assert (out[8, 10, :3] == (0, 255, 0)).all()
    assert (out[2, 2, :3] == 255).all()                  # поза шаром — тло
    linked = composite(square_doc(overlay_style(p, link=True, offset=(1, 0))))
    assert (linked[8, 9, :3] == (255, 0, 0)).all()


def test_bevel_texture_changes_shading():
    style = LayerStyle()
    style.effects["bevel"].enabled = style.effects["bevel"].present = True
    style.touch()
    plain = composite(square_doc(style))
    textured_style = LayerStyle()
    bevel = textured_style.effects["bevel"]
    bevel.enabled = bevel.present = True
    bevel.params.update(texture_enabled=True, texture_pattern=quad(side=8))
    textured_style.touch()
    textured = composite(square_doc(textured_style))
    assert not (plain[12:20, 12:28] == textured[12:20, 12:28]).all()


# --- заливки --------------------------------------------------------------------------

def test_fill_selection_with_pattern():
    doc = Document.new("т", 12, 8)
    sel = Selection.rect(0, 0, 8, 8, 12, 8)
    command = fi.fill_selection(doc, 0, sel, (0, 0, 0), "Заливка", pattern=quad())
    command.do(doc)
    px = doc.layers[0].pixels
    assert (px[0, 0, :3] == (255, 0, 0)).all() and (px[2, 2, :3] == (255, 255, 0)).all()
    assert (px[0, 10, :3] == 255).all()


def test_paint_bucket_with_pattern():
    doc = Document.new("т", 8, 8)
    settings = fi.FillSettings(source="pattern", pattern=quad())
    command = fi.fill(doc, 0, 1, 1, (0, 0, 0), settings, pattern=quad())
    command.do(doc)
    assert (doc.layers[0].pixels[2, 2, :3] == (255, 255, 0)).all()


def test_fill_command_pattern_on_mask_is_gray():
    doc = Document.new("т", 8, 8)
    doc.layers.append(Layer("Шар", np.zeros((8, 8, 4), np.uint8)))
    doc.select_layers([1])
    doc.layers[1].mask = np.full((8, 8), 255, np.uint8)
    doc.layers[1].edit_mask = True
    command = fi.fill_command(doc, fi.PATTERN, pattern=quad())
    command.do(doc)
    gray = round(255 * 0.299)
    assert abs(int(doc.layers[1].mask[0, 0]) - gray) <= 1


def test_define_pattern_needs_plain_rectangle():
    doc = Document.new("т", 40, 30)
    assert define_pattern_allowed(doc)
    doc.selection = Selection.rect(2, 2, 10, 10, 40, 30)
    assert define_pattern_allowed(doc)
    doc.selection = Selection.ellipse(2, 2, 10, 10, 40, 30)
    assert not define_pattern_allowed(doc)
    doc.selection = Selection.rect(2, 2, 10, 10, 40, 30, feather=3)
    assert not define_pattern_allowed(doc)


def test_pattern_fill_layer_renders_with_phase():
    doc = Document.new("т", 8, 8)
    history = History(doc, "Новий")
    history.push(fl.NewFillLayerCommand(fl.FillContent(fl.PATTERN, pattern=quad(),
                                                       phase=(1.0, 0.0))))
    px = doc.layers[1].pixels
    assert (px[0, 1, :3] == (255, 0, 0)).all() and (px[0, 0, :3] == (0, 255, 0)).all()


# --- інструменти ----------------------------------------------------------------------

def stamp(doc, aligned=True, impressionist=False, start=(1.0, 1.0)):
    settings = BrushSettings(size=6, hardness=1.0)
    stroke = PatternStroke(doc, 0, settings, quad(), start, aligned, impressionist)
    stroke.dab_to(*start)
    stroke.dab_to(start[0] + 4, start[1])
    return stroke


def test_pattern_stamp_aligned_follows_document_grid():
    doc = Document.new("т", 16, 8)
    stamp(doc, start=(4.5, 4.5)).finish("Візерунковий штамп").do(doc)
    px = doc.layers[0].pixels
    assert (px[4, 4, :3] == (255, 0, 0)).all()          # (4, 4) — початок плитки


def test_pattern_stamp_not_aligned_starts_at_first_dab():
    aligned = Document.new("т", 16, 8)
    stamp(aligned, start=(4.5, 4.5)).finish("Візерунковий штамп").do(aligned)
    doc = Document.new("т", 16, 8)
    stamp(doc, aligned=False, start=(4.5, 4.5)).finish("Візерунковий штамп").do(doc)
    assert (doc.layers[0].pixels != aligned.layers[0].pixels).any()


def test_pattern_stamp_impressionist_paints():
    doc = Document.new("т", 16, 8)
    stamp(doc, impressionist=True, start=(4.5, 4.5)).finish("Візерунковий штамп").do(doc)
    assert (doc.layers[0].pixels[4, 4, :3] != 255).any()


def test_patch_with_pattern_changes_selection_only():
    doc = Document.new("т", 30, 30)
    mask = np.zeros((30, 30), np.float32)
    mask[10:20, 10:20] = 1
    before = doc.layers[0].pixels.copy()
    command = pattern_patch_command(doc, 0, mask, quad(), origin=(0, 0))
    command.do(doc)
    after = doc.layers[0].pixels
    assert (after[0:5, 0:5] == before[0:5, 0:5]).all()
    assert (after[12:18, 12:18] != before[12:18, 12:18]).any()
