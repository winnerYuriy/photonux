"""Тести режимів накладання на відомих значеннях (формули W3C Compositing, як у CS5)."""

import numpy as np
import pytest

from photonux.core.blend import BLEND_MODES, IMPLEMENTED, blend_rgb


def one(mode, backdrop, source):
    b = np.array([[backdrop]], np.float32)
    s = np.array([[source]], np.float32)
    return blend_rgb(mode, b, s)[0, 0]


@pytest.mark.parametrize("mode,b,s,expected", [
    ("normal", 0.2, 0.6, 0.6),
    ("darken", 0.2, 0.6, 0.2),
    ("lighten", 0.2, 0.6, 0.6),
    ("multiply", 0.5, 0.5, 0.25),
    ("screen", 0.5, 0.5, 0.75),
    ("overlay", 0.25, 0.5, 0.25),       # b<=0.5: 2*b*s
    ("overlay", 0.75, 0.5, 0.75),       # b>0.5: screen
    ("hard_light", 0.5, 0.25, 0.25),    # s<=0.5: 2*b*s
    ("difference", 0.2, 0.7, 0.5),
    ("color_dodge", 0.5, 0.5, 1.0),     # b/(1-s)
    ("color_dodge", 0.25, 0.5, 0.5),
    ("color_burn", 0.5, 0.5, 0.0),      # 1-(1-b)/s
    ("color_burn", 0.75, 0.5, 0.5),
    ("soft_light", 0.5, 0.5, 0.5),      # s=0.5 нічого не змінює
])
def test_separable_modes(mode, b, s, expected):
    r = one(mode, (b, b, b), (s, s, s))
    assert r[0] == pytest.approx(expected, abs=1e-5)


def test_soft_light_darkens_and_lightens():
    assert one("soft_light", (0.5,) * 3, (0.2,) * 3)[0] < 0.5
    assert one("soft_light", (0.5,) * 3, (0.8,) * 3)[0] > 0.5


def test_luminosity_takes_brightness_of_source_keeps_color_of_backdrop():
    backdrop = (1.0, 0.0, 0.0)      # червоний
    source = (0.9, 0.9, 0.9)        # світло-сірий
    r = one("luminosity", backdrop, source)
    lum = 0.3 * r[0] + 0.59 * r[1] + 0.11 * r[2]
    assert lum == pytest.approx(0.9, abs=1e-3)
    assert r[0] > r[1]  # лишився червонуватим


def test_all_27_modes_implemented_in_cs5_order():
    order = [key for key, _ in BLEND_MODES if key]
    assert len(order) == 27
    assert IMPLEMENTED == order


@pytest.mark.parametrize("mode,b,s,expected", [
    ("linear_burn", 0.7, 0.5, 0.2),       # b + s − 1
    ("linear_burn", 0.2, 0.3, 0.0),
    ("linear_dodge", 0.3, 0.4, 0.7),      # b + s
    ("linear_dodge", 0.8, 0.5, 1.0),
    ("vivid_light", 0.5, 0.25, 0.0),      # s<=0.5: затемнення 1−(1−b)/(2s)
    ("vivid_light", 0.25, 0.75, 0.5),     # s>0.5: освітлення b/(2(1−s))
    ("linear_light", 0.5, 0.75, 1.0),     # b + 2s − 1
    ("linear_light", 0.5, 0.25, 0.0),
    ("pin_light", 0.8, 0.25, 0.5),        # s<=0.5: min(b, 2s)
    ("pin_light", 0.2, 0.75, 0.5),        # s>0.5: max(b, 2s−1)
    ("hard_mix", 0.6, 0.5, 1.0),
    ("hard_mix", 0.4, 0.5, 0.0),
    ("exclusion", 0.5, 0.5, 0.5),         # b + s − 2bs
    ("exclusion", 1.0, 0.25, 0.75),
    ("subtract", 0.7, 0.2, 0.5),
    ("subtract", 0.2, 0.7, 0.0),
    ("divide", 0.25, 0.5, 0.5),
    ("divide", 0.8, 0.4, 1.0),
    ("divide", 0.3, 0.0, 1.0),            # ділення на 0 — біле
])
def test_new_separable_modes(mode, b, s, expected):
    r = one(mode, (b, b, b), (s, s, s))
    assert r[0] == pytest.approx(expected, abs=1e-5)


def test_darker_and_lighter_color_take_whole_color():
    dark, light = (0.1, 0.8, 0.1), (0.9, 0.9, 0.2)
    assert tuple(one("darker_color", light, dark)) == pytest.approx(dark)
    assert tuple(one("darker_color", dark, light)) == pytest.approx(dark)
    assert tuple(one("lighter_color", dark, light)) == pytest.approx(light)


def _lum(c):
    return 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]


def test_color_keeps_brightness_of_backdrop_takes_hue_of_source():
    backdrop, source = (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)
    r = one("color", backdrop, source)
    assert _lum(r) == pytest.approx(0.5, abs=1e-3)
    assert r[0] > r[1] == pytest.approx(r[2])


def test_hue_and_saturation():
    backdrop = (0.8, 0.4, 0.2)     # помаранчевий
    source = (0.2, 0.4, 0.8)       # синій тієї самої насиченості
    r = one("hue", backdrop, source)
    assert r[2] > r[0]                                  # відтінок синій
    assert _lum(r) == pytest.approx(_lum(backdrop), abs=1e-3)
    grey = one("saturation", backdrop, (0.5, 0.5, 0.5))  # нульова насиченість шару
    assert grey[0] == pytest.approx(grey[1]) == pytest.approx(grey[2])
    assert _lum(grey) == pytest.approx(_lum(backdrop), abs=1e-3)


def test_dissolve_makes_pixels_fully_visible_or_hidden():
    from photonux.core.blend import composite_over
    rgb = np.zeros((50, 50, 3), np.float32)
    alpha = np.ones((50, 50, 1), np.float32)
    src = np.ones((50, 50, 3), np.float32)
    noise = np.random.default_rng(1).random((50, 50, 1), dtype=np.float32)
    composite_over(rgb, alpha, src, np.float32(0.3), "dissolve", noise)
    values = np.unique(rgb[..., 0])
    assert set(values.tolist()) <= {0.0, 1.0}
    assert 0.2 < rgb[..., 0].mean() < 0.4


def test_position_noise_negative_coordinates():
    """Ефект за межами полотна (від'ємні координати) — без переповнення, той самий шум."""
    from photonux.core.blend import position_noise
    whole = position_noise(-5, -3, 10, 8)
    part = position_noise(0, 0, 5, 5)
    assert np.array_equal(whole[5:, 3:], part)
