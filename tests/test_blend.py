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


def test_twelve_implemented_in_cs5_order():
    assert IMPLEMENTED == [
        "normal", "darken", "multiply", "color_burn", "lighten", "screen",
        "color_dodge", "overlay", "soft_light", "hard_light", "difference", "luminosity",
    ]
    order = [key for key, _ in BLEND_MODES if key]
    assert [m for m in order if m in IMPLEMENTED] == IMPLEMENTED
