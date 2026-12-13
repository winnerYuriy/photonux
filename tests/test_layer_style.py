"""Тести стилів шару (етап 11): ефекти на простих фігурах, «Заливка», «Нокаут»,
«Канали», «Накладати, якщо», групи, обтравлення й оновлення лише змінених місць."""

import numpy as np
import pytest

from photonux.core import groups as gr
from photonux.core.compositor import composite, composite_list
from photonux.core.document import Background, Document
from photonux.core.layer import Layer
from photonux.core.layer_style import EFFECT_KEYS, LayerStyle, style_active
from photonux.core.render import TileRenderer

W, H = 60, 50


def square_layer(x0=20, y0=15, x1=40, y1=35, color=(0, 120, 255), name="Шар 1"):
    p = np.zeros((H, W, 4), np.uint8)
    p[y0:y1, x0:x1, :3] = color
    p[y0:y1, x0:x1, 3] = 255
    return Layer(name, p)


def make_doc(*layers, background=(255, 255, 255)):
    doc = Document.new("A", W, H, background)
    doc.layers.extend(layers)
    doc.active = len(doc.layers) - 1
    return doc


def with_effect(layer, key, **params):
    if layer.style is None:
        layer.style = LayerStyle()
    effect = layer.style.effects[key]
    effect.enabled = effect.present = True
    effect.params.update(params)
    layer.style.touch()
    return layer


def rgb(img, x, y):
    return tuple(int(v) for v in img[y, x, :3])


# --- модель ----------------------------------------------------------------------

def test_new_style_has_ten_effects_off_and_cs5_defaults():
    style = LayerStyle()
    assert list(style.effects) == EFFECT_KEYS and len(EFFECT_KEYS) == 10
    assert style.active_keys() == []
    shadow = style.effects["drop_shadow"].params
    assert (shadow["mode"], shadow["opacity"], shadow["angle"], shadow["distance"],
            shadow["size"]) == ("multiply", 75, 120, 5, 5)
    stroke = style.effects["stroke"].params
    assert (stroke["size"], stroke["position"], stroke["color"]) == (3, "outside", (255, 0, 0))
    assert style.is_empty()


def test_style_round_trip_dict_and_copy():
    layer = with_effect(square_layer(), "stroke", size=7, color=(1, 2, 3))
    layer.style.knockout = "deep"
    layer.style.blend_if["gray"]["this"] = (10, 40, 200, 250)
    again = LayerStyle.from_dict(layer.style.to_dict())
    assert again == layer.style
    assert again.effects["stroke"].params["color"] == (1, 2, 3)
    copy = layer.copy()
    assert copy.style == layer.style and copy.style is not layer.style


def test_scaled_style_multiplies_distances():
    layer = with_effect(square_layer(), "drop_shadow", distance=10, size=4)
    scaled = layer.style.scaled(2.0)
    assert scaled.effects["drop_shadow"].params["distance"] == 20
    assert scaled.effects["drop_shadow"].params["size"] == 8
    assert scaled.effects["drop_shadow"].params["opacity"] == 75


# --- ефекти ----------------------------------------------------------------------

def test_without_style_nothing_changes():
    doc = make_doc(square_layer())
    before = composite(doc).copy()
    doc.layers[1].style = LayerStyle()
    assert not style_active(doc.layers[1])
    assert np.array_equal(composite(doc), before)


def test_drop_shadow_falls_down_right_at_120_degrees():
    layer = with_effect(square_layer(), "drop_shadow", size=0, distance=5, opacity=100)
    out = composite(make_doc(layer))
    assert rgb(out, 30, 25) == (0, 120, 255)          # сам шар не змінився
    assert rgb(out, 42, 37) == (0, 0, 0)              # тінь праворуч унизу
    assert rgb(out, 18, 13) == (255, 255, 255)        # ліворуч угорі тіні немає


def test_global_light_turns_the_shadow():
    layer = with_effect(square_layer(), "drop_shadow", size=0, distance=5, opacity=100)
    doc = make_doc(layer)
    doc.global_angle = -60             # світло справа знизу — тінь ліворуч угорі
    out = composite(doc)
    assert rgb(out, 18, 13) == (0, 0, 0)
    assert rgb(out, 42, 37) == (255, 255, 255)


def test_stroke_outside_inside_center():
    out = composite(make_doc(with_effect(square_layer(), "stroke", size=3)))
    assert rgb(out, 18, 25) == (255, 0, 0)            # 2 px зовні
    assert rgb(out, 15, 25) == (255, 255, 255)        # 5 px зовні — нічого
    assert rgb(out, 21, 25) == (0, 120, 255)          # усередині — шар
    out = composite(make_doc(with_effect(square_layer(), "stroke", size=3,
                                         position="inside")))
    assert rgb(out, 21, 25) == (255, 0, 0)
    assert rgb(out, 18, 25) == (255, 255, 255)
    out = composite(make_doc(with_effect(square_layer(), "stroke", size=4,
                                         position="center")))
    assert rgb(out, 19, 25) == (255, 0, 0) and rgb(out, 20, 25) == (255, 0, 0)


def test_fill_zero_hides_content_but_not_shadow_or_stroke():
    layer = with_effect(square_layer(), "stroke", size=2)
    layer.fill_opacity = 0.0
    out = composite(make_doc(layer))
    assert rgb(out, 30, 25) == (255, 255, 255)        # вмісту немає
    assert rgb(out, 19, 25) == (255, 0, 0)            # обведення лишилося


def test_fill_without_style_works_like_opacity():
    a = square_layer()
    a.fill_opacity = 0.5
    b = square_layer()
    b.opacity = 0.5
    assert np.array_equal(composite(make_doc(a)), composite(make_doc(b)))


def test_color_overlay_recolors_only_the_shape():
    out = composite(make_doc(with_effect(square_layer(), "color_overlay", color=(0, 255, 0))))
    assert rgb(out, 30, 25) == (0, 255, 0)
    assert rgb(out, 10, 10) == (255, 255, 255)


def test_outer_glow_around_but_not_inside_with_zero_fill():
    layer = with_effect(square_layer(), "outer_glow", mode="normal", color=(255, 0, 0),
                        opacity=100, size=6)
    layer.fill_opacity = 0.0
    out = composite(make_doc(layer))
    near = rgb(out, 19, 25)
    assert near[0] == 255 and near[1] < 200            # біля краю — червонувате
    assert rgb(out, 30, 25) == (255, 255, 255)         # усередині — нічого
    assert rgb(out, 5, 5) == (255, 255, 255)           # далеко — нічого


def test_inner_shadow_and_inner_glow_stay_inside():
    out = composite(make_doc(with_effect(square_layer(), "inner_shadow", opacity=100)))
    # біля лівого верхнього краю темніше, ніж біля правого нижнього
    assert sum(rgb(out, 21, 16)) < sum(rgb(out, 38, 33)) - 100
    assert rgb(out, 30, 25) == (0, 120, 255)           # середина — без змін
    assert rgb(out, 18, 13) == (255, 255, 255)         # зовні нічого
    out = composite(make_doc(with_effect(square_layer(), "inner_glow", mode="normal",
                                         color=(255, 255, 0), opacity=100)))
    edge = rgb(out, 20, 25)
    assert edge[0] > 60                                # біля краю жовтіше
    assert rgb(out, 30, 25) == (0, 120, 255)           # у центрі — шар
    assert rgb(out, 18, 25) == (255, 255, 255)


def test_bevel_lights_top_left_and_shades_bottom_right():
    layer = with_effect(square_layer(color=(128, 128, 128)), "bevel", size=5)
    out = composite(make_doc(layer))
    top_left = sum(rgb(out, 21, 25)) + sum(rgb(out, 30, 16))
    bottom_right = sum(rgb(out, 38, 25)) + sum(rgb(out, 30, 33))
    assert top_left > 3 * 128 * 2 > bottom_right
    assert rgb(out, 30, 25) == (128, 128, 128)          # пласка середина без змін


def test_satin_changes_inside_only():
    layer = with_effect(square_layer(color=(200, 200, 200)), "satin", opacity=100)
    out = composite(make_doc(layer))
    inside = out[15:35, 20:40, :3].astype(int)
    assert (inside != 200).any()
    assert rgb(out, 10, 10) == (255, 255, 255)


def test_hidden_effects_and_master_switch():
    layer = with_effect(square_layer(), "stroke", size=3)
    plain = composite(make_doc(square_layer()))
    layer.style.visible = False
    layer.style.touch()
    assert np.array_equal(composite(make_doc(layer)), plain)
    layer.style.visible = True
    layer.style.effects["stroke"].enabled = False      # око в палітрі
    layer.style.touch()
    assert np.array_equal(composite(make_doc(layer)), plain)
    assert layer.style.present_keys() == ["stroke"]


# --- «Параметри накладання» ------------------------------------------------------

def _knockout_doc(knockout):
    middle = square_layer(10, 10, 50, 40, color=(0, 200, 0), name="Середній")
    top = square_layer(color=(0, 0, 255), name="Верхній")
    top.style = LayerStyle()
    top.style.knockout = knockout
    top.style.touch()
    top.fill_opacity = 0.0
    return make_doc(middle, top, background=(200, 50, 50))


def test_knockout_deep_shows_background():
    assert rgb(composite(_knockout_doc("none")), 30, 25) == (0, 200, 0)
    assert rgb(composite(_knockout_doc("deep")), 30, 25) == (200, 50, 50)
    assert rgb(composite(_knockout_doc("deep")), 12, 12) == (0, 200, 0)


def test_knockout_shallow_stops_at_group():
    doc = _knockout_doc("shallow")
    middle, top = doc.layers[1], doc.layers[2]
    middle.depth = 1
    top.depth = 1
    doc.layers.append(gr.new_group("Група 1", W, H))
    out = composite(doc)
    assert rgb(out, 30, 25) == (200, 50, 50)            # «Пропускати»: дно — під групою


def test_channels_keep_unchecked_from_below():
    layer = square_layer(color=(0, 0, 0))
    layer.style = LayerStyle()
    layer.style.channels = (False, True, True)
    layer.style.touch()
    out = composite(make_doc(layer, background=(200, 100, 50)))
    assert rgb(out, 30, 25) == (200, 0, 0)


def test_blend_if_this_layer_hides_dark_pixels():
    p = np.zeros((H, W, 4), np.uint8)
    p[..., 3] = 255
    p[:, :30, :3] = 40          # темна половина
    p[:, 30:, :3] = 220         # світла
    layer = Layer("Шар 1", p)
    layer.style = LayerStyle()
    layer.style.blend_if["gray"]["this"] = (100, 100, 255, 255)
    layer.style.touch()
    out = composite(make_doc(layer, background=(255, 0, 0)))
    assert rgb(out, 10, 10) == (255, 0, 0)               # темне сховано
    assert rgb(out, 45, 10) == (220, 220, 220)


def test_blend_if_split_slider_is_smooth():
    p = np.zeros((H, W, 4), np.uint8)
    p[..., 3] = 255
    p[..., :3] = np.linspace(0, 255, W).astype(np.uint8)[None, :, None]
    layer = Layer("Шар 1", p)
    layer.style = LayerStyle()
    layer.style.blend_if["gray"]["this"] = (50, 150, 255, 255)
    layer.style.touch()
    out = composite(make_doc(layer, background=(255, 0, 0)))
    reds = out[10, :, 1].astype(int)       # зелений канал = частка шару
    middle = [x for x in range(W) if 50 < p[10, x, 0] < 150]
    assert all(0 < reds[x] < p[10, x, 1] for x in middle[1:-1])


def test_layer_mask_shapes_effects_unless_mask_hides_effects():
    layer = with_effect(square_layer(), "stroke", size=2)
    mask = np.full((H, W), 255, np.uint8)
    mask[:, :30] = 0                       # ховаємо ліву половину шару
    layer.mask = mask
    out = composite(make_doc(layer))
    assert rgb(out, 29, 25) == (255, 0, 0)               # обведення по краю маски
    assert rgb(out, 18, 25) == (255, 255, 255)
    layer.style.mask_hides = True
    layer.style.touch()
    out = composite(make_doc(layer))
    assert rgb(out, 29, 25) == (255, 255, 255)           # маска ховає і шар, і обведення
    assert rgb(out, 41, 25) == (255, 0, 0)               # обведення праворуч лишилося


# --- групи й обтравлення -------------------------------------------------------------

def test_group_with_stroke_strokes_the_whole_content():
    a = square_layer(10, 10, 20, 20, name="A")
    b = square_layer(40, 30, 50, 40, name="B")
    a.depth = b.depth = 1
    group = gr.new_group("Група 1", W, H)
    with_effect(group, "stroke", size=2)
    out = composite(make_doc(a, b, group))
    assert rgb(out, 9, 15) == (255, 0, 0)
    assert rgb(out, 51, 35) == (255, 0, 0)
    assert rgb(out, 30, 25) == (255, 255, 255)


def test_clipped_layer_on_styled_base_lies_under_its_stroke():
    base = with_effect(square_layer(name="Основа"), "stroke", size=3, position="inside")
    photo = Layer("Фото", np.full((H, W, 4), (0, 255, 0, 255), np.uint8), clipped=True)
    out = composite(make_doc(base, photo))
    assert rgb(out, 30, 25) == (0, 255, 0)               # обтравлене видно в основі
    assert rgb(out, 21, 25) == (255, 0, 0)               # обведення основи — зверху
    assert rgb(out, 10, 10) == (255, 255, 255)           # поза основою — нічого


def test_merge_bakes_effects():
    layer = with_effect(square_layer(), "stroke", size=2)
    doc = make_doc(layer)
    merged = composite_list(doc.layers, W, H)
    assert rgb(merged, 19, 25) == (255, 0, 0)


# --- оновлення лише змінених місць, екран ---------------------------------------------

def test_painting_updates_effects_only_around_change_and_matches_full_render():
    layer = with_effect(square_layer(), "drop_shadow", size=3, distance=4)
    with_effect(layer, "stroke", size=2)
    doc = make_doc(layer)
    composite(doc)                                         # намальовано й закешовано
    layer.pixels[5:9, 5:9] = (255, 255, 0, 255)            # «мазок»
    layer.touch((5, 5, 4, 4))
    incremental = composite(doc).copy()
    fresh = layer.copy()
    full = composite(make_doc(fresh))
    assert np.array_equal(incremental, full)
    assert rgb(incremental, 4, 7) == (255, 0, 0)           # обведення нового мазка


def test_screen_tiles_match_full_composite_with_styles():
    layer = with_effect(square_layer(), "drop_shadow")
    with_effect(layer, "bevel")
    with_effect(layer, "stroke", size=2)
    doc = make_doc(layer)
    tiles = TileRenderer(doc)
    tile = tiles.tile(0, 0, 0)
    assert np.array_equal(tile, composite(doc)[:tile.shape[0], :tile.shape[1]])
    small = tiles.tile(1, 0, 0)
    assert small.shape[:2] == (H // 2, W // 2)


def test_dissolve_is_stable_between_chunks():
    p = np.zeros((H, W, 4), np.uint8)
    p[..., :3] = 0
    p[..., 3] = 128
    layer = Layer("Шар 1", p, blend_mode="dissolve")
    doc = make_doc(layer)
    whole = composite_list(doc.layers, W, H)
    chunked = composite_list(doc.layers, W, H, chunk_rows=7)
    assert np.array_equal(whole, chunked)
    values = set(np.unique(whole[..., 0]).tolist())
    assert values == {0, 255}


@pytest.mark.parametrize("key", ["drop_shadow", "inner_shadow", "outer_glow", "inner_glow",
                                 "bevel", "satin", "color_overlay", "stroke"])
def test_every_effect_draws_something(key):
    plain = composite(make_doc(square_layer()))
    params = {} if key == "bevel" else {"opacity": 100, "mode": "normal"}
    out = composite(make_doc(with_effect(square_layer(), key, **params)))
    assert not np.array_equal(out, plain)


def test_eyedropper_sees_layer_effects():
    """Піпетка «Усі шари» бере колір зведеного зображення — разом з ефектами."""
    from photonux.core.document import Document
    from photonux.core.layer import Layer
    from photonux.core.layer_style import LayerStyle
    from photonux.core.sample import sample_color

    base = np.full((40, 40, 4), 255, np.uint8)
    doc = Document.from_pixels("a.png", base)
    pixels = np.zeros((40, 40, 4), np.uint8)
    pixels[10:20, 10:20] = (0, 0, 255, 255)
    layer = Layer("A", pixels)
    style = LayerStyle()
    overlay = style.effects["color_overlay"]
    overlay.enabled = overlay.present = True
    overlay.params["color"] = (255, 0, 0)
    overlay.params["mode"] = "normal"
    overlay.params["opacity"] = 100
    style.touch()
    layer.style = style
    doc.layers.append(layer)
    assert sample_color(doc, 15, 15) == (255, 0, 0)
    assert sample_color(doc, 30, 30) == (255, 255, 255)


def test_effect_in_dissolve_mode_renders():
    """Ефект у режимі «Розчинення» на малій частині полотна (швидкий шлях) не падає."""
    from photonux.core.compositor import composite
    from photonux.core.document import Document
    from photonux.core.layer_style import LayerStyle

    doc = Document.from_pixels("a.png", np.full((60, 60, 4), 255, np.uint8))
    pixels = np.zeros((60, 60, 4), np.uint8)
    pixels[28:32, 28:32] = (0, 0, 255, 255)
    layer = Layer("A", pixels)
    style = LayerStyle()
    stroke = style.effects["stroke"]
    stroke.enabled = stroke.present = True
    stroke.params.update(mode="dissolve", opacity=50, size=2, color=(255, 0, 0))
    style.touch()
    layer.style = style
    doc.layers.append(layer)
    out = composite(doc)
    ring = out[26:28, 26:34, :3].reshape(-1, 3)
    assert {tuple(c) for c in ring} <= {(255, 0, 0), (255, 255, 255)}
