"""Тести масок шарів (без інтерфейсу): створення, зведення, малювання, команди."""

import numpy as np
import pytest

from photonux.core import layer_commands as lc
from photonux.core import mask as mk
from photonux.core.brush import BrushSettings
from photonux.core.compositor import composite
from photonux.core.document import Background, Document
from photonux.core.fill import FillSettings, fill
from photonux.core.history import History
from photonux.core.render import TileRenderer
from photonux.core.selection import Selection


def red_layer_doc(w=20, h=10):
    """Білий «Фон» і над ним червоний «Шар 1» (вибраний)."""
    doc = Document.new("A", w, h, Background.WHITE)
    hist = History(doc, "Новий")
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[:] = (255, 0, 0, 255)
    doc.layers[1].touch()
    return doc, hist


def with_mask(mode=mk.REVEAL_ALL, selection=None):
    doc, hist = red_layer_doc()
    doc.selection = selection
    hist.push(mk.AddMaskCommand(mode))
    return doc, hist


# --- створення -------------------------------------------------------------

def test_reveal_all_mask_is_white_and_selected():
    doc, hist = with_mask()
    layer = doc.layers[1]
    assert layer.mask.shape == (10, 20) and (layer.mask == 255).all()
    assert layer.edit_mask and mk.editing_mask(doc)
    assert (composite(doc)[0, 0] == (255, 0, 0, 255)).all()


def test_hide_all_hides_layer():
    doc, hist = with_mask(mk.HIDE_ALL)
    assert (doc.layers[1].mask == 0).all()
    assert (composite(doc)[0, 0] == (255, 255, 255, 255)).all()
    assert doc.layers[1].mask_default == 0


def test_reveal_selection_uses_selection_and_deselects():
    sel = Selection.rect(0, 0, 5, 10, 20, 10)
    doc, hist = with_mask(mk.REVEAL_SELECTION, sel)
    img = composite(doc)
    assert (img[0, 2] == (255, 0, 0, 255)).all()
    assert (img[0, 10] == (255, 255, 255, 255)).all()
    assert doc.selection is None
    hist.undo()
    assert doc.layers[1].mask is None and doc.selection is sel


def test_hide_selection_is_inverse():
    sel = Selection.rect(0, 0, 5, 10, 20, 10)
    doc, hist = with_mask(mk.HIDE_SELECTION, sel)
    img = composite(doc)
    assert (img[0, 2] == (255, 255, 255, 255)).all()
    assert (img[0, 10] == (255, 0, 0, 255)).all()


def test_background_cannot_have_mask():
    doc, hist = red_layer_doc()
    assert not mk.can_add_mask(doc, 0)
    assert mk.can_add_mask(doc, 1)
    hist.push(mk.AddMaskCommand(mk.REVEAL_ALL))
    assert not mk.can_add_mask(doc, 1)  # друга маска не додається


def test_undo_add_mask():
    doc, hist = with_mask()
    hist.undo()
    assert doc.layers[1].mask is None and not doc.layers[1].edit_mask


# --- зведення -----------------------------------------------------------------

def test_gray_mask_half_shows_layer():
    doc, hist = with_mask()
    doc.layers[1].mask[:] = 128
    doc.layers[1].touch_mask()
    r, g, b, a = composite(doc)[0, 0]
    assert abs(int(g) - 127) <= 1 and r == 255


def test_disabled_mask_does_not_hide():
    doc, hist = with_mask(mk.HIDE_ALL)
    hist.push(mk.MaskPropsCommand(1, mask_enabled=False))
    assert (composite(doc)[0, 0] == (255, 0, 0, 255)).all()
    assert hist.names()[-1] == "Вимкнути маску шару"
    hist.undo()
    assert (composite(doc)[0, 0] == (255, 255, 255, 255)).all()


def test_density_makes_black_gray():
    doc, hist = with_mask(mk.HIDE_ALL)
    hist.push(mk.MaskPropsCommand(1, mask_density=0.5))
    eff = mk.effective_mask(doc.layers[1])
    assert abs(int(eff[0, 0]) - 128) <= 1
    assert (doc.layers[1].mask == 0).all()  # самі пікселі маски не змінилися


def test_feather_softens_edge_only_in_effect():
    sel = Selection.rect(0, 0, 10, 10, 20, 10)
    doc, hist = with_mask(mk.REVEAL_SELECTION, sel)
    hist.push(mk.MaskPropsCommand(1, mask_feather=2.0))
    eff = mk.effective_mask(doc.layers[1])
    assert 0 < eff[5, 10] < 255
    assert eff[5, 0] == 255 and eff[5, 19] == 0
    assert set(np.unique(doc.layers[1].mask)) == {0, 255}


def test_tiles_follow_mask():
    doc, hist = with_mask(mk.HIDE_ALL)
    renderer = TileRenderer(doc)
    assert (renderer.tile(0, 0, 0)[0, 0] == (255, 255, 255, 255)).all()
    doc.layers[1].mask[:, :5] = 255
    doc.layers[1].touch_mask((0, 0, 5, 10))
    tile = renderer.tile(0, 0, 0)
    assert (tile[0, 0] == (255, 0, 0, 255)).all()
    assert (tile[0, 10] == (255, 255, 255, 255)).all()
    small = renderer.tile(1, 0, 0)  # зменшена копія маски теж оновилася
    assert (small[0, 0] == (255, 0, 0, 255)).all()


def test_mask_view_and_overlay():
    doc, hist = with_mask(mk.HIDE_ALL)
    doc.layers[1].mask[:, :5] = 255
    doc.layers[1].touch_mask()
    renderer = TileRenderer(doc)
    renderer.mask_view = "mask"
    tile = renderer.tile(0, 0, 0)
    assert (tile[0, 0] == (255, 255, 255, 255)).all() and (tile[0, 10] == (0, 0, 0, 255)).all()
    renderer.mask_view = "overlay"
    tile = renderer.tile(0, 0, 0)
    assert (tile[0, 0] == (255, 0, 0, 255)).all()        # видимий червоний шар, без плівки
    assert (tile[0, 10] == (255, 128, 128, 255)).all()   # біле під плівкою 50 %


# --- малювання по масці ----------------------------------------------------

def test_stroke_on_mask_paints_gray():
    doc, hist = with_mask()
    stroke = mk.MaskStroke(doc, 1, (0, 0, 0), BrushSettings(size=4, hardness=1.0))
    stroke.dab_to(10, 5)
    assert doc.layers[1].mask[5, 10] == 0         # видно вже під час мазка
    hist.push(stroke.finish("Brush Tool"))
    assert (doc.layers[1].pixels[5, 10] == (255, 0, 0, 255)).all()  # шар не змінено
    assert (composite(doc)[5, 10] == (255, 255, 255, 255)).all()
    hist.undo()
    assert doc.layers[1].mask[5, 10] == 255


def test_colored_paint_becomes_gray_on_mask():
    doc, hist = with_mask()
    stroke = mk.MaskStroke(doc, 1, (255, 0, 0), BrushSettings(size=4, hardness=1.0))
    stroke.dab_to(10, 5)
    hist.push(stroke.finish("Brush Tool"))
    assert doc.layers[1].mask[5, 10] == mk.gray_value((255, 0, 0)) == 76


def test_eraser_on_mask_paints_background_color():
    doc, hist = with_mask()
    stroke = mk.MaskStroke(doc, 1, (255, 255, 255), BrushSettings(size=4, hardness=1.0),
                           erase=True, background_color=(0, 0, 0))
    stroke.dab_to(10, 5)
    hist.push(stroke.finish("Eraser Tool"))
    assert doc.layers[1].mask[5, 10] == 0


def test_fill_on_mask_through_proxy():
    doc, hist = with_mask()
    proxy = mk.proxy_document(doc)
    patch = fill(proxy, 0, 3, 3, (0, 0, 0), FillSettings())
    hist.push(mk.to_mask_patch(patch, 1))
    assert (doc.layers[1].mask == 0).all()
    hist.undo()
    assert (doc.layers[1].mask == 255).all()


# --- команди -------------------------------------------------------------------

def test_apply_mask_makes_hidden_transparent():
    doc, hist = with_mask(mk.REVEAL_SELECTION, Selection.rect(0, 0, 5, 10, 20, 10))
    hist.push(mk.ApplyMaskCommand())
    layer = doc.layers[1]
    assert layer.mask is None
    assert layer.pixels[0, 2, 3] == 255 and layer.pixels[0, 10, 3] == 0
    hist.undo()
    assert layer.mask is not None or doc.layers[1].mask is not None
    assert doc.layers[1].pixels[0, 10, 3] == 255


def test_delete_mask_keeps_pixels():
    doc, hist = with_mask(mk.HIDE_ALL)
    hist.push(mk.DeleteMaskCommand())
    assert doc.layers[1].mask is None
    assert (composite(doc)[0, 0] == (255, 0, 0, 255)).all()
    hist.undo()
    assert (composite(doc)[0, 0] == (255, 255, 255, 255)).all()


def test_invert_mask():
    doc, hist = with_mask(mk.HIDE_ALL)
    hist.push(mk.InvertMaskCommand())
    assert (doc.layers[1].mask == 255).all() and doc.layers[1].mask_default == 255
    hist.undo()
    assert (doc.layers[1].mask == 0).all()


def test_mask_as_selection():
    doc, hist = with_mask(mk.REVEAL_SELECTION, Selection.rect(2, 1, 5, 4, 20, 10))
    sel = mk.selection_from_mask(doc.layers[1].mask, 20, 10)
    assert sel.bounds() == (2, 1, 5, 4)


def test_history_names_translated():
    doc, hist = with_mask()
    hist.push(mk.MaskPropsCommand(1, mask_linked=False))
    names = hist.names()
    assert names[-2:] == ["Додати маску шару", "Розв'язати маску шару"]


def test_duplicate_layer_copies_mask():
    doc, hist = with_mask(mk.HIDE_ALL)
    hist.push(lc.DuplicateLayerCommand())
    a, b = doc.layers[1], doc.layers[2]
    assert b.mask is not None and b.mask is not a.mask and (b.mask == 0).all()


def test_merge_down_applies_masks():
    doc, hist = with_mask(mk.HIDE_ALL)
    hist.push(lc.MergeDownCommand())
    assert len(doc.layers) == 1
    assert (doc.layers[0].pixels[0, 0] == (255, 255, 255, 255)).all()


def test_flatten_applies_masks():
    doc, hist = with_mask(mk.HIDE_ALL)
    hist.push(lc.FlattenCommand())
    assert (doc.layers[0].pixels[0, 0] == (255, 255, 255, 255)).all()
    assert doc.layers[0].mask is None


@pytest.mark.parametrize("degrees", [90, -90, 180])
def test_rotate_canvas_rotates_mask(degrees):
    from photonux.core.commands import RotateCommand
    doc, hist = with_mask(mk.REVEAL_SELECTION, Selection.rect(0, 0, 5, 10, 20, 10))
    hist.push(RotateCommand(degrees))
    layer = doc.layers[1]
    assert layer.mask.shape == layer.pixels.shape[:2]
    assert (composite(doc)[..., 1] == 0).sum() == 50  # червоне лишилося тим самим розміром


def test_flip_canvas_flips_mask():
    from photonux.core.commands import FlipCommand
    doc, hist = with_mask(mk.REVEAL_SELECTION, Selection.rect(0, 0, 5, 10, 20, 10))
    hist.push(FlipCommand(True))
    assert doc.layers[1].mask[0, 19] == 255 and doc.layers[1].mask[0, 0] == 0


def test_crop_crops_and_extends_mask():
    from photonux.core.crop import CropCommand
    doc, hist = with_mask(mk.HIDE_ALL)
    hist.push(CropCommand((-2, 0, 24, 10), (255, 255, 255)))
    layer = doc.layers[1]
    assert layer.mask.shape == (10, 24)
    assert (layer.mask == 0).all()  # нове місце — значення маски за межами полотна
    hist.undo()
    assert doc.layers[1].mask.shape == (10, 20)


# --- переміщення й трансформування -----------------------------------------

from photonux.core import mask_tools as mt  # noqa: E402
from photonux.core.transform import Transformer  # noqa: E402


def half_mask_doc(linked=True, edit_mask=False):
    """Червоний шар із маскою, що показує лише ліві 5 стовпців."""
    doc, hist = with_mask(mk.REVEAL_SELECTION, Selection.rect(0, 0, 5, 10, 20, 10))
    doc.layers[1].mask_linked = linked
    doc.layers[1].edit_mask = edit_mask
    return doc, hist


def test_linked_mask_moves_with_layer():
    doc, hist = half_mask_doc()
    mover = mt.new_mover(doc, 1, None)
    mover.move_to(3, 0)
    hist.push(mover.finish())
    layer = doc.layers[1]
    assert layer.mask[0, 6] == 255 and layer.mask[0, 1] == 0  # маска зсунулась
    assert layer.pixels[0, 0, 3] == 0 and layer.pixels[0, 6, 3] == 255
    hist.undo()
    assert layer.mask[0, 1] == 255 and doc.layers[1].pixels[0, 0, 3] == 255


def test_unlinked_mask_moves_alone_when_selected():
    doc, hist = half_mask_doc(linked=False, edit_mask=True)
    mover = mt.new_mover(doc, 1, None)
    mover.move_to(3, 0)
    hist.push(mover.finish())
    layer = doc.layers[1]
    assert layer.mask[0, 6] == 255 and layer.mask[0, 1] == 0
    assert (layer.pixels[..., 3] == 255).all()  # шар не зрушив


def test_unlinked_layer_moves_without_mask():
    doc, hist = half_mask_doc(linked=False)
    mover = mt.new_mover(doc, 1, None)
    mover.move_to(3, 0)
    hist.push(mover.finish())
    assert doc.layers[1].mask[0, 1] == 255 and doc.layers[1].mask[0, 6] == 0


def test_move_selected_part_of_mask_leaves_background_color():
    doc, hist = half_mask_doc(edit_mask=True)
    doc.selection = Selection.rect(0, 0, 2, 2, 20, 10)
    mover = mt.new_mover(doc, 1, doc.selection, background_color=(0, 0, 0))
    mover.move_to(10, 0)
    assert doc.layers[1].mask[0, 10] == 255  # видно під час переміщення
    hist.push(mover.finish())
    mask = doc.layers[1].mask
    assert mask[0, 0] == 0 and mask[0, 10] == 255 and mask[0, 11] == 255
    assert doc.selection.bounds() == (10, 0, 2, 2)
    assert (doc.layers[1].pixels[..., 3] == 255).all()


def test_linked_transform_moves_mask_too():
    doc, hist = half_mask_doc()
    doc.layers[1].pixels[:, 10:, 3] = 0  # шар — лише ліва половина
    transformer = mt.new_transformer(doc, 1, None)
    transformer.box.cx += 4
    hist.push(transformer.finish())
    mask = doc.layers[1].mask
    assert mask[5, 2] == 0 and mask[5, 6] == 255
    hist.undo()
    assert doc.layers[1].mask[5, 2] == 255


def test_transform_selected_mask_part():
    doc, hist = half_mask_doc(edit_mask=True)
    doc.selection = Selection.rect(0, 0, 4, 4, 20, 10)
    transformer = mt.new_transformer(doc, 1, doc.selection, background_color=(0, 0, 0))
    assert isinstance(transformer, mt.MaskTransformer)
    transformer.box.cx += 10
    hist.push(transformer.finish())
    mask = doc.layers[1].mask
    assert mask[1, 1] == 0 and mask[1, 12] == 255
    assert (doc.layers[1].pixels[..., 3] == 255).all()


def test_layer_transform_without_mask_is_plain():
    doc, hist = red_layer_doc()
    assert isinstance(mt.new_transformer(doc, 1, None), Transformer)


def test_mask_overlay_levels_update_after_stroke():
    doc, hist = with_mask()
    renderer = TileRenderer(doc)
    renderer.mask_view = "overlay"
    renderer.tile(1, 0, 0)
    stroke = mk.MaskStroke(doc, 1, (0, 0, 0), BrushSettings(size=4, hardness=1.0))
    stroke.dab_to(10, 5)
    renderer.tile(1, 0, 0)
    from photonux.core.render import _raw_mask_level
    small = _raw_mask_level(doc.layers[1], 1)
    assert small[2, 5] < 128 and small[0, 0] == 255  # зменшена копія оновилась на місці


# --- «Швидка маска» ------------------------------------------------------------

from photonux.core import quick_mask as qm  # noqa: E402


def test_quick_mask_roundtrip_selection():
    doc, hist = red_layer_doc()
    doc.selection = Selection.rect(2, 2, 5, 5, 20, 10)
    hist.push(qm.EnterQuickMaskCommand())
    assert doc.selection is None and doc.quick_mask is not None
    assert doc.quick_mask.mask[3, 3] == 255 and doc.quick_mask.mask[0, 0] == 0
    hist.push(qm.ExitQuickMaskCommand())
    assert doc.quick_mask is None and doc.selection.bounds() == (2, 2, 5, 5)
    assert hist.names()[-2:] == ["Швидка маска", "Очистити швидку маску"]
    hist.undo()
    assert doc.quick_mask is not None and doc.selection is None


def test_quick_mask_paint_adds_to_selection():
    doc, hist = red_layer_doc()
    hist.push(qm.EnterQuickMaskCommand())
    assert (doc.quick_mask.mask == 255).all()  # без виділення — плівки немає
    doc.quick_mask.mask[:] = 0
    stroke = mk.MaskStroke(doc, 1, (255, 255, 255), BrushSettings(size=4, hardness=1.0))
    stroke.dab_to(10, 5)
    hist.push(stroke.finish("Brush Tool"))
    assert (doc.layers[1].pixels[..., 3] == 255).all()  # шар не змінено
    hist.push(qm.ExitQuickMaskCommand())
    assert doc.selection.contains(10, 5) and not doc.selection.contains(1, 1)


def test_quick_mask_selected_areas_mode():
    doc, hist = red_layer_doc()
    doc.selection = Selection.rect(2, 2, 5, 5, 20, 10)
    hist.push(qm.EnterQuickMaskCommand(masked_areas=False))
    assert doc.quick_mask.mask[3, 3] == 0 and doc.quick_mask.mask[0, 0] == 255
    hist.push(qm.ExitQuickMaskCommand())
    assert doc.selection.bounds() == (2, 2, 5, 5)


def test_quick_mask_without_change_gives_no_selection():
    doc, hist = red_layer_doc()
    hist.push(qm.EnterQuickMaskCommand())
    hist.push(qm.ExitQuickMaskCommand())
    assert doc.selection is None


def test_quick_mask_overlay_tile():
    doc, hist = red_layer_doc()
    doc.layers[1].visible = False
    hist.push(qm.EnterQuickMaskCommand())
    doc.quick_mask.mask[:, :5] = 0
    doc.quick_mask.touch_mask((0, 0, 5, 10))
    tile = TileRenderer(doc).tile(0, 0, 0)
    assert tuple(tile[0, 0]) == (255, 128, 128, 255) and tuple(tile[0, 10]) == (255, 255, 255, 255)


def test_history_jump_keeps_quick_mask():
    doc, hist = red_layer_doc()
    hist.push(qm.EnterQuickMaskCommand())
    hist.jump_to(0)
    assert doc.quick_mask is None
    hist.jump_to(len(hist.steps))
    assert doc.quick_mask is not None
