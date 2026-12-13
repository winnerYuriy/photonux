"""Тести груп шарів і обтравлювальних масок: будова дерева й зведення (етап 10)."""

import numpy as np
import pytest

from photonux.core import groups as gr
from photonux.core.adjust_layer import Adjustment
from photonux.core.compositor import composite, composite_list
from photonux.core.document import Background, Document
from photonux.core.layer import Layer


def solid(w, h, rgba):
    p = np.zeros((h, w, 4), np.uint8)
    p[:] = rgba
    return p


def layer(name, rgba, w=4, h=3, depth=0, **kw):
    return Layer(name, solid(w, h, rgba), depth=depth, **kw)


def group(name, depth=0, w=4, h=3, **kw):
    g = gr.new_group(name, w, h, depth=depth)
    for key, value in kw.items():
        setattr(g, key, value)
    return g


def make_doc(layers, w=4, h=3):
    doc = Document.new("A", w, h, Background.WHITE)
    doc.layers = layers
    doc.active = len(layers) - 1
    return doc


# --- будова ----------------------------------------------------------------

def nested():
    # знизу вгору: Фон, [Шар 1, [Шар 2] Група 2] Група 1, Шар 3
    return [layer("Фон", (255, 255, 255, 255), is_background=True),
            layer("Шар 1", (255, 0, 0, 255), depth=1),
            layer("Шар 2", (0, 255, 0, 255), depth=2),
            group("Група 2", depth=1),
            group("Група 1"),
            layer("Шар 3", (0, 0, 255, 100))]


def test_structure_helpers():
    layers = nested()
    assert gr.is_valid(layers)
    assert gr.subtree_start(layers, 4) == 1
    assert list(gr.subtree(layers, 3)) == [2, 3]
    assert gr.parent_index(layers, 2) == 3
    assert gr.parent_index(layers, 1) == 4
    assert gr.parent_index(layers, 5) is None
    assert gr.ancestors(layers, 2) == [3, 4]
    assert gr.children(layers, 4) == [1, 3]
    assert gr.top_items(layers) == [0, 4, 5]
    assert gr.is_inside(layers, 2, 4) and not gr.is_inside(layers, 5, 4)


def test_invalid_structure_detected():
    layers = nested()
    layers[5].depth = 1      # верхній шар не на рівні 0
    assert not gr.is_valid(layers)
    layers = nested()
    layers[0].depth = 2      # стрибок глибини не під групою
    assert not gr.is_valid(layers)


def test_hidden_group_hides_its_content():
    layers = nested()
    layers[4].visible = False
    assert not gr.is_shown(layers, 2)
    assert gr.is_shown(layers, 5)


def test_collapsed_group_hides_rows():
    layers = nested()
    layers[3].expanded = False
    assert not gr.is_row_visible(layers, 2)
    assert gr.is_row_visible(layers, 3)


def test_group_numbers():
    layers = nested()
    layers[3].name, layers[4].name = gr.group_name(1), gr.group_name(4)
    assert gr.group_name(1) == "Група 1"
    assert gr.next_group_number(layers) == 5


# --- зведення груп --------------------------------------------------------------

def flat_equivalent(layers):
    """Ті самі шари без груп (щоб порівняти з «Пропускати»)."""
    out = []
    for l in layers:
        if not l.is_group:
            c = l.copy()
            c.depth = 0
            out.append(c)
    return out


def test_pass_through_group_equals_no_group():
    layers = [layer("Фон", (200, 200, 200, 255), is_background=True),
              layer("A", (255, 0, 0, 128), depth=1, blend_mode="multiply"),
              layer("B", (0, 0, 255, 77), depth=1, blend_mode="screen"),
              group("Група 1")]
    a = composite_list(layers, 4, 3)
    b = composite_list(flat_equivalent(layers), 4, 3)
    np.testing.assert_array_equal(a, b)


def test_normal_group_isolates_adjustment_layer():
    # Коригувальний шар «Інверсія» у групі «Звичайний» міняє лише шари групи
    adj = Layer("Інверсія", np.zeros((3, 4, 4), np.uint8), depth=1)
    adj.adjustment = Adjustment.new("invert")
    base = solid(4, 3, (10, 20, 30, 255))
    inner = np.zeros((3, 4, 4), np.uint8)
    inner[:, :2] = (100, 100, 100, 255)        # лише ліва половина
    layers = [Layer("Фон", base, is_background=True),
              Layer("A", inner, depth=1), adj, group("Група 1", blend_mode="normal")]
    out = composite_list(layers, 4, 3)
    assert tuple(out[0, 0]) == (155, 155, 155, 255)   # шар групи інвертовано
    assert tuple(out[0, 3]) == (10, 20, 30, 255)      # фон під групою — ні
    # А в «Пропускати» інверсія діє і на фон
    layers[3].blend_mode = gr.PASS_THROUGH
    out = composite_list(layers, 4, 3)
    assert tuple(out[0, 3]) == (245, 235, 225, 255)


def test_group_opacity_and_mask_apply_to_content():
    for mode in (gr.PASS_THROUGH, "normal"):
        layers = [layer("Фон", (0, 0, 0, 255), is_background=True),
                  layer("A", (255, 255, 255, 255), depth=1),
                  group("Група 1", blend_mode=mode, opacity=0.5)]
        out = composite_list(layers, 4, 3)
        assert tuple(out[0, 0]) == (128, 128, 128, 255), mode
        g = layers[2]
        g.opacity = 1.0
        g.mask = np.full((3, 4), 255, np.uint8)
        g.mask[:, 2:] = 0
        out = composite_list(layers, 4, 3)
        assert tuple(out[0, 0]) == (255, 255, 255, 255), mode
        assert tuple(out[0, 3]) == (0, 0, 0, 255), mode


def test_hidden_group_and_nested_groups():
    layers = nested()
    out = composite_list(layers, 4, 3)
    # Шар 3 (синій 100/255) поверх зеленого Шару 2
    expected = composite_list(flat_equivalent(layers), 4, 3)
    np.testing.assert_array_equal(out, expected)
    layers[4].visible = False
    out = composite_list(layers, 4, 3)
    np.testing.assert_array_equal(out, composite_list([layers[0], layers[5]], 4, 3))


def test_empty_group_changes_nothing():
    layers = [layer("Фон", (1, 2, 3, 255), is_background=True), group("Група 1"),
              group("Група 2", blend_mode="normal", opacity=0.3)]
    np.testing.assert_array_equal(composite_list(layers, 4, 3), solid(4, 3, (1, 2, 3, 255)))


def test_document_composite_uses_cache_inside_group():
    layers = nested()
    doc = make_doc(layers)
    full = composite_list(layers, 4, 3)
    for active in range(len(layers)):
        doc.active = active
        np.testing.assert_array_equal(composite(doc), full)
    # Зміна шару в групі після кешування нижніх шарів
    doc.active = 2
    composite(doc)
    layers[2].pixels[:] = (9, 9, 9, 255)
    layers[2].touch()
    np.testing.assert_array_equal(composite(doc), composite_list(layers, 4, 3))


# --- обтравлювальні маски -------------------------------------------------------

def clip_doc():
    base = np.zeros((3, 4, 4), np.uint8)
    base[:, :2] = (0, 0, 255, 255)             # основа — лише ліва половина
    return [layer("Фон", (255, 255, 255, 255), is_background=True),
            Layer("Основа", base),
            layer("Червоний", (255, 0, 0, 255), clipped=True)]


def test_clipped_layer_shows_only_inside_base():
    layers = clip_doc()
    out = composite_list(layers, 4, 3)
    assert tuple(out[0, 0]) == (255, 0, 0, 255)
    assert tuple(out[0, 3]) == (255, 255, 255, 255)
    assert gr.clip_base(layers, 2) == 1
    assert gr.clipped_above(layers, 1) == [2]


def test_hidden_base_hides_clipped_layers():
    layers = clip_doc()
    layers[1].visible = False
    out = composite_list(layers, 4, 3)
    assert tuple(out[0, 0]) == (255, 255, 255, 255)


def test_base_opacity_applies_to_clipped_layers():
    layers = clip_doc()
    layers[0].pixels[:] = (0, 0, 0, 255)
    layers[1].opacity = 0.5
    out = composite_list(layers, 4, 3)
    assert tuple(out[0, 0]) == (128, 0, 0, 255)


def test_clipped_adjustment_affects_only_base():
    layers = clip_doc()
    adj = Layer("Інверсія", np.zeros((3, 4, 4), np.uint8), clipped=True)
    adj.adjustment = Adjustment.new("invert")
    layers[2] = adj
    layers[0].pixels[:] = (10, 10, 10, 255)
    out = composite_list(layers, 4, 3)
    assert tuple(out[0, 0]) == (255, 255, 0, 255)     # інвертована основа
    assert tuple(out[0, 3]) == (10, 10, 10, 255)      # фон не змінено


def test_clipped_multiply_blends_with_base_only():
    layers = clip_doc()
    layers[2].blend_mode = "multiply"
    layers[2].pixels[:] = (128, 128, 128, 255)
    out = composite_list(layers, 4, 3)
    assert tuple(out[0, 0]) == (0, 0, 128, 255)


def test_clipped_layer_without_base_is_shown_normally():
    # Нижній шар групи й шар над групою не мають основи — видно як звичайні
    layers = [layer("Фон", (255, 255, 255, 255), is_background=True),
              layer("A", (0, 255, 0, 255), depth=1, clipped=True), group("Група 1"),
              layer("B", (255, 0, 0, 128), clipped=True)]
    assert gr.clip_base(layers, 1) is None and gr.clip_base(layers, 3) is None
    flat = [layers[0], Layer("A", layers[1].pixels), Layer("B", layers[3].pixels)]
    np.testing.assert_array_equal(composite_list(layers, 4, 3), composite_list(flat, 4, 3))


def test_cache_split_keeps_clip_chain_together():
    layers = clip_doc()
    assert gr.cache_split(layers, 2) == 1
    layers = nested()
    assert gr.cache_split(layers, 2) == 1
    assert gr.cache_split(layers, 5) == 5
    doc = make_doc(clip_doc())
    for active in range(3):
        doc.active = active
        np.testing.assert_array_equal(composite(doc), composite_list(doc.layers, 4, 3))


@pytest.mark.parametrize("active", [0, 1, 2, 3, 4, 5])
def test_screen_tiles_match_full_composite(active):
    from photonux.core.render import TileRenderer

    layers = nested()
    layers[4].blend_mode = "normal"
    layers[4].opacity = 0.6
    layers[5].clipped = True
    doc = make_doc(layers)
    doc.active = active
    renderer = TileRenderer(doc)
    tile = renderer._composite_tile(0, 0, 0)
    np.testing.assert_array_equal(tile, composite_list(layers, 4, 3))
