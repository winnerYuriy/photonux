"""Тести дій з групами, кількома шарами й обтравлювальними масками (етап 10)."""

import numpy as np
import pytest

from photonux.core import group_commands as gc
from photonux.core import groups as gr
from photonux.core import layer_commands as lc
from photonux.core.compositor import composite, composite_list
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core.layer import Layer


def solid(w, h, rgba):
    p = np.zeros((h, w, 4), np.uint8)
    p[:] = rgba
    return p


def doc_with(n=3, w=4, h=3):
    """«Фон» і n шарів різних кольорів (напівпрозорих), щоб зведення залежало від порядку."""
    doc = Document.new("A", w, h, Background.WHITE)
    hist = History(doc, "Новий")
    for k in range(n):
        hist.push(lc.NewLayerCommand())
        doc.layers[-1].pixels[:] = ((60 * k) % 256, 100, 200 - 40 * k, 120)
    return doc, hist


def names(doc):
    return [(l.name, l.depth) for l in doc.layers]


def structure(doc):
    return [(id(l), l.depth, l.clipped) for l in doc.layers]


def check_undo_redo(doc, hist, command):
    before = structure(doc), composite(doc).copy()
    hist.push(command)
    after = structure(doc), composite(doc).copy()
    assert gr.is_valid(doc.layers)
    hist.undo()
    assert structure(doc) == before[0]
    np.testing.assert_array_equal(composite(doc), before[1])
    hist.redo()
    assert structure(doc) == after[0]
    np.testing.assert_array_equal(composite(doc), after[1])


# --- вибір кількох шарів -----------------------------------------------------------

def test_selected_indices_follow_active():
    doc, _ = doc_with(3)
    assert doc.selected_indices() == [3]
    doc.select_layers([1, 3])
    assert doc.selected_indices() == [1, 3] and doc.active == 3
    doc.active = 2               # вибрано інший шар — вибір кількох скинуто
    assert doc.selected_indices() == [2]


# --- нові групи --------------------------------------------------------------------

def test_new_group_above_active_and_new_layer_inside_group():
    doc, hist = doc_with(1)
    hist.push(gc.NewGroupCommand())
    assert names(doc) == [("Фон", 0), ("Шар 1", 0), (gr.group_name(1), 0)]
    assert doc.active == 2 and doc.layers[2].blend_mode == gr.PASS_THROUGH
    # Новий шар, коли вибрано групу, — у групу вгору (як у CS5)
    hist.push(lc.NewLayerCommand())
    assert names(doc)[2:] == [("Шар 2", 1), (gr.group_name(1), 0)]
    assert doc.active == 2
    hist.undo()
    hist.undo()
    assert names(doc) == [("Фон", 0), ("Шар 1", 0)]


def test_group_layers_ctrl_g_keeps_look_and_undo():
    doc, hist = doc_with(3)
    doc.select_layers([1, 3])
    check_undo_redo(doc, hist, gc.GroupLayersCommand([1, 3]))
    assert names(doc) == [("Фон", 0), ("Шар 2", 0), ("Шар 1", 1), ("Шар 3", 1),
                          (gr.group_name(1), 0)]
    assert doc.active == 4 and doc.layers[4].is_group


def test_group_layers_not_allowed_with_background():
    doc, _ = doc_with(1)
    assert not gc.GroupLayersCommand.allowed(doc, [0, 1])
    assert gc.GroupLayersCommand.allowed(doc, [1])


def test_ungroup_restores_layers():
    doc, hist = doc_with(2)
    hist.push(gc.GroupLayersCommand([1, 2]))
    check_undo_redo(doc, hist, gc.UngroupLayersCommand([doc.active]))
    assert names(doc) == [("Фон", 0), ("Шар 1", 0), ("Шар 2", 0)]
    assert doc.selected_indices() == [1, 2]


def test_nested_group_layers():
    doc, hist = doc_with(2)
    hist.push(gc.GroupLayersCommand([2]))
    hist.push(gc.GroupLayersCommand([3]))
    assert names(doc)[2:] == [("Шар 2", 2), (gr.group_name(1), 1), (gr.group_name(2), 0)]
    assert gr.is_valid(doc.layers)


def test_depth_limit():
    doc, hist = doc_with(1)
    for _ in range(gr.MAX_DEPTH):
        hist.push(gc.GroupLayersCommand([1 if doc.active == 1 else doc.active]))
    assert max(l.depth for l in doc.layers) == gr.MAX_DEPTH
    assert not gc.GroupLayersCommand.allowed(doc, [doc.active])


# --- перенесення ---------------------------------------------------------------------

def test_move_into_group_and_out():
    doc, hist = doc_with(3)
    hist.push(gc.GroupLayersCommand([3]))         # «Група 1» з «Шар 3»
    g = doc.active
    check_undo_redo(doc, hist, gc.MoveItemsCommand([1], g, "into"))
    assert names(doc) == [("Фон", 0), ("Шар 2", 0), ("Шар 3", 1), ("Шар 1", 1),
                          (gr.group_name(1), 0)]
    # Назад — над групою
    hist.push(gc.MoveItemsCommand([3], 4, "above"))
    assert names(doc)[-1] == ("Шар 1", 0)


def test_move_group_with_content_and_not_into_itself():
    doc, hist = doc_with(3)
    hist.push(gc.GroupLayersCommand([2, 3]))
    g = doc.active
    assert not gc.MoveItemsCommand.allowed(doc, [g], 2, "above")
    check_undo_redo(doc, hist, gc.MoveItemsCommand([g], 1, "below"))
    assert names(doc) == [("Фон", 0), ("Шар 2", 1), ("Шар 3", 1), (gr.group_name(1), 0),
                          ("Шар 1", 0)]


def test_nothing_goes_below_background():
    doc, _ = doc_with(2)
    assert not gc.MoveItemsCommand.allowed(doc, [2], 0, "below")
    assert not gc.MoveItemsCommand.allowed(doc, [2], None, "bottom")
    assert not gc.MoveItemsCommand.allowed(doc, [0], 2, "above")


@pytest.mark.parametrize("how,expected", [
    ("forward", ["Фон", "Шар 1", "Шар 3", "Шар 2"]),
    ("backward", ["Фон", "Шар 2", "Шар 1", "Шар 3"]),
    ("front", ["Фон", "Шар 1", "Шар 3", "Шар 2"]),
    ("back", ["Фон", "Шар 2", "Шар 1", "Шар 3"]),
])
def test_arrange_flat(how, expected):
    doc, hist = doc_with(3)
    doc.active = 2
    anchor, where = gc.arrange_plan(doc, how)
    hist.push(gc.MoveItemsCommand([2], anchor, where))
    assert [n for n, _ in names(doc)] == expected
    assert doc.layers[doc.active].name == "Шар 2"


def test_arrange_leaves_and_enters_groups():
    doc, hist = doc_with(3)
    hist.push(gc.GroupLayersCommand([2]))   # Фон, Шар 1, [Шар 2] Група 1, Шар 3
    doc.active = 2
    # Ctrl+] з верху групи — шар виходить з неї над групою
    hist.push(gc.MoveItemsCommand([2], *gc.arrange_plan(doc, "forward")))
    assert names(doc) == [("Фон", 0), ("Шар 1", 0), (gr.group_name(1), 0), ("Шар 2", 0),
                          ("Шар 3", 0)]
    # Ctrl+[ над розгорнутою групою — шар заходить у неї вгору
    hist.push(gc.MoveItemsCommand([3], *gc.arrange_plan(doc, "backward")))
    assert names(doc)[2:4] == [("Шар 2", 1), (gr.group_name(1), 0)]


# --- видалення й дублювання --------------------------------------------------------------

def test_delete_group_with_content_or_group_only():
    doc, hist = doc_with(3)
    hist.push(gc.GroupLayersCommand([2, 3]))
    g = doc.active
    check_undo_redo(doc, hist, gc.DeleteItemsCommand([g]))
    assert names(doc) == [("Фон", 0), ("Шар 1", 0)]
    hist.undo()
    check_undo_redo(doc, hist, gc.DeleteItemsCommand([g], group_only=True))
    assert names(doc) == [("Фон", 0), ("Шар 1", 0), ("Шар 2", 0), ("Шар 3", 0)]


def test_delete_several_layers():
    doc, hist = doc_with(3)
    doc.select_layers([1, 3])
    check_undo_redo(doc, hist, gc.DeleteItemsCommand([1, 3]))
    assert names(doc) == [("Фон", 0), ("Шар 2", 0)]
    assert not gc.DeleteItemsCommand.allowed(doc, [0, 1])   # хоч один шар лишається


def test_duplicate_group_copies_content():
    doc, hist = doc_with(2)
    hist.push(gc.GroupLayersCommand([1, 2]))
    check_undo_redo(doc, hist, gc.DuplicateItemsCommand([doc.active]))
    assert names(doc) == [("Фон", 0), ("Шар 1", 1), ("Шар 2", 1), (gr.group_name(1), 0),
                          ("Шар 1", 1), ("Шар 2", 1), (gr.group_name(1) + " копія", 0)]
    assert doc.layers[4].pixels is not doc.layers[1].pixels
    assert doc.layers[doc.active].name.endswith("копія")


# --- об'єднання ------------------------------------------------------------------------------

def test_merge_layers_keeps_look():
    doc, hist = doc_with(3)
    before = composite(doc).copy()
    doc.select_layers([2, 3])
    hist.push(gc.MergeLayersCommand([2, 3]))
    assert names(doc) == [("Фон", 0), ("Шар 1", 0), ("Шар 3", 0)]
    np.testing.assert_allclose(composite(doc).astype(int), before.astype(int), atol=1)
    hist.undo()
    assert len(doc.layers) == 4


def test_merge_group_bakes_opacity_and_mode():
    doc, hist = doc_with(2)
    hist.push(gc.GroupLayersCommand([1, 2]))
    group = doc.layers[doc.active]
    group.opacity = 0.5
    before = composite(doc).copy()
    assert gc.MergeGroupCommand.allowed(doc)
    hist.push(gc.MergeGroupCommand())
    assert names(doc) == [("Фон", 0), (gr.group_name(1), 0)]
    merged = doc.layers[1]
    assert not merged.is_group and merged.blend_mode == "normal" and merged.opacity == 1.0
    np.testing.assert_allclose(composite(doc).astype(int), before.astype(int), atol=1)


def test_merge_down_only_with_sibling():
    doc, hist = doc_with(2)
    hist.push(gc.GroupLayersCommand([2]))   # Фон, Шар 1, [Шар 2] Група 1
    doc.active = 2
    assert not lc.MergeDownCommand.allowed(doc)       # нижче — шар поза групою
    doc.active = 3
    assert not lc.MergeDownCommand.allowed(doc)       # вибрано групу


def test_merge_visible_and_flatten_with_groups():
    doc, hist = doc_with(3)
    hist.push(gc.GroupLayersCommand([2, 3]))
    doc.layers[2].visible = False                     # Шар 2 у групі схований
    before = composite(doc).copy()
    hist.push(lc.MergeVisibleCommand())
    assert [l.is_group for l in doc.layers] == [False, False]
    assert any(not l.visible for l in doc.layers)
    np.testing.assert_array_equal(composite(doc), before)
    hist.undo()
    assert gr.is_valid(doc.layers) and doc.layers[-1].is_group


# --- обтравлювальні маски ------------------------------------------------------------------------

def test_create_and_release_clipping_mask():
    doc, hist = doc_with(3)
    doc.layers[1].pixels[:, 2:] = 0         # основа «Шар 1» — лише ліва половина
    assert gc.ClippingMaskCommand.allowed(doc, [2], True)
    check_undo_redo(doc, hist, gc.ClippingMaskCommand([2], True))
    hist.push(gc.ClippingMaskCommand([3], True))
    assert [l.clipped for l in doc.layers] == [False, False, True, True]
    out = composite(doc)
    assert tuple(out[0, 3]) == (255, 255, 255, 255)   # поза основою видно лише фон
    # Звільнити «Шар 2» — звільняються й шари над ним
    hist.push(gc.ClippingMaskCommand([2], False))
    assert [l.clipped for l in doc.layers] == [False, False, False, False]


def test_cannot_clip_bottom_layer_group_or_onto_group():
    doc, hist = doc_with(2)
    assert not gc.can_clip(doc, 0)          # «Фон»
    hist.push(gc.GroupLayersCommand([2]))   # Фон, Шар 1, [Шар 2] Група 1
    assert not gc.can_clip(doc, 2)          # нижній шар групи
    assert not gc.can_clip(doc, 3)          # сама група
    hist.push(lc.NewLayerCommand())         # у групу над «Шар 2»
    hist.push(gc.MoveItemsCommand([doc.active], 4, "above"))   # над групою
    assert not gc.can_clip(doc, doc.active)  # під ним група


def test_new_layer_inside_clipping_mask_is_clipped():
    doc, hist = doc_with(2)
    hist.push(gc.ClippingMaskCommand([2], True))
    doc.active = 1                          # основа
    hist.push(lc.NewLayerCommand())
    assert doc.layers[2].clipped


def test_merge_clipping_mask():
    doc, hist = doc_with(2)
    doc.layers[1].pixels[:, 2:] = 0
    hist.push(gc.ClippingMaskCommand([2], True))
    doc.active = 1
    before = composite(doc).copy()
    assert gc.MergeClippingMaskCommand.allowed(doc)
    hist.push(gc.MergeClippingMaskCommand())
    assert names(doc) == [("Фон", 0), ("Шар 1", 0)]
    np.testing.assert_allclose(composite(doc).astype(int), before.astype(int), atol=1)
    hist.undo()
    assert doc.layers[2].clipped


# --- видимість і замки -----------------------------------------------------------------------------

def test_hide_several_layers_and_lock_group():
    doc, hist = doc_with(3)
    hist.push(gc.SetManyPropsCommand(gc.HIDE_LAYERS_NAME, [1, 3], visible=False))
    assert [l.visible for l in doc.layers] == [True, False, True, False]
    hist.undo()
    assert all(l.visible for l in doc.layers)
    hist.push(gc.GroupLayersCommand([1, 2]))
    hist.push(gc.lock_group_command(doc, doc.active, True, True))
    assert all(doc.layers[i].lock_all for i in (1, 2, 3))
    assert all(doc.layers[i].lock_transparency for i in (1, 2))
    hist.undo()
    assert not any(l.lock_all for l in doc.layers)


# --- переміщення й трансформування групи ---------------------------------------------------

def dot_doc():
    doc = Document.new("A", 8, 6, Background.WHITE)
    hist = History(doc, "Новий")
    for k in range(2):
        hist.push(lc.NewLayerCommand())
        doc.layers[-1].pixels[1 + k, 1] = (255, 0, 0, 255)
    hist.push(gc.GroupLayersCommand([1, 2]))
    return doc, hist


def test_move_group_moves_all_content_and_undo():
    from photonux.core.mask_tools import items_move_blocked, new_items_mover

    doc, hist = dot_doc()
    indices = doc.selected_indices()
    assert items_move_blocked(doc, indices, None) is None
    mover = new_items_mover(doc, indices, None)
    mover.move_to(3, 0)
    hist.push(mover.finish())
    assert doc.layers[1].pixels[1, 4, 3] == 255 and doc.layers[2].pixels[2, 4, 3] == 255
    hist.undo()
    assert doc.layers[1].pixels[1, 1, 3] == 255 and doc.layers[1].pixels[1, 4, 3] == 0


def test_locked_layer_in_group_blocks_move():
    from photonux.core.mask_tools import items_move_blocked

    doc, _ = dot_doc()
    doc.layers[1].lock_all = True
    assert items_move_blocked(doc, doc.selected_indices(), None) == "locked"
    doc.layers[1].lock_all = False
    doc.layers[3].lock_all = True           # замок групи діє на вміст
    assert items_move_blocked(doc, doc.selected_indices(), None) == "locked"


def test_transform_group_with_one_box():
    from photonux.core.mask_tools import new_items_transformer

    doc, hist = dot_doc()
    t = new_items_transformer(doc, doc.selected_indices(), None)
    assert t.box.source == (1, 1, 1, 2)
    t.box.cx += 4
    hist.push(t.finish())
    assert doc.layers[1].pixels[1, 5, 3] > 0 and doc.layers[2].pixels[2, 5, 3] > 0
    hist.undo()
    assert doc.layers[1].pixels[1, 1, 3] == 255


def test_auto_select_group():
    from photonux.core.move import auto_select_layer

    doc, _ = dot_doc()
    assert auto_select_layer(doc, 1, 2, "layer") == 2
    assert auto_select_layer(doc, 1, 2, "group") == 3
    assert auto_select_layer(doc, 6, 5, "group") == 0
