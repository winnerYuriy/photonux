"""«Яскравість/контраст» і «Відтінок/насиченість» проти програми-еталона.

Пари «піксель до → піксель після» взято з еталонних зображень тестових
PSD бібліотеки psd-tools (злите зображення, яке зберегла програма-еталон).
Самі файли в репозиторій не входять. Допуск — кілька рівнів, бо формули
підібрано наближено (див. THIRD_PARTY.md).
"""

import numpy as np
import pytest

from photonux.core import adjust as aj
from photonux.core import hue_sat as hs

TOLERANCE = 6
# Найбільші розбіжності на всьому еталонному зображенні: «Яскравість/контраст»
# −95/−50 — до 13 рівнів, шість діапазонів разом — до 32 (у середньому ~1).
WIDE_TOLERANCE = 12


def apply_bc(rgb, brightness, contrast, legacy=False):
    lut = aj.brightness_contrast_lut(brightness, contrast, legacy)
    return tuple(int(lut[v]) for v in rgb)


@pytest.mark.parametrize("b, c, before, after", [
    (-95, -50, (38, 53, 56), (28, 38, 40)),
    (-95, -50, (83, 59, 80), (57, 42, 55)),
    (-31, 47, (148, 168, 180), (120, 143, 157)),
    (23, 70, (119, 99, 111), (142, 108, 129)),
    (23, 70, (183, 177, 187), (222, 217, 225)),
    (150, -21, (74, 85, 100), (178, 196, 215)),
    (150, -21, (113, 86, 80), (226, 197, 188)),
])
def test_brightness_contrast_matches_reference(b, c, before, after):
    got = apply_bc(before, b, c)
    assert max(abs(g - a) for g, a in zip(got, after, strict=True)) <= TOLERANCE, got


def test_brightness_contrast_dark_strong_case():
    got = apply_bc((231, 167, 172), -95, -50)
    assert max(abs(g - a) for g, a in zip(got, (153, 104, 107), strict=True)) <= WIDE_TOLERANCE, got


def test_legacy_brightness_contrast_formula():
    """Старий алгоритм: пряма через 127, крутизна 100 / (100 − c), зсув — до неї."""
    lut = aj.brightness_contrast_lut(20, 57, True)
    x = np.arange(256)
    expected = np.clip(np.rint((x + 20 - 127) * 100 / 43 + 127), 0, 255)
    assert np.abs(lut.astype(int) - expected).max() <= 1


def run_hs(settings, before):
    px = np.array([[[*before, 255]]], np.uint8)
    return tuple(int(v) for v in hs.apply(px, settings)[0, 0, :3])


def colorize(hue, sat, light):
    s = hs.HueSaturation()
    s.colorize = True
    s.colorize_hue, s.colorize_saturation, s.colorize_lightness = hue, sat, light
    return s


def master(hue, sat, light):
    s = hs.HueSaturation()
    s.master = hs.HueAdjust(hue, sat, light)
    return s


@pytest.mark.parametrize("settings, before, after", [
    (colorize(242, 45, 14), (76, 63, 54), (53, 51, 132)),
    (colorize(206, 66, -24), (118, 145, 179), (39, 122, 188)),
    (colorize(254, 25, 46), (103, 87, 89), (157, 147, 190)),
    (colorize(31, 100, -47), (138, 165, 182), (170, 88, 0)),
    (master(122, 100, -37), (47, 50, 45), (0, 28, 60)),
    (master(122, 100, -37), (180, 157, 154), (0, 211, 32)),
])
def test_hue_saturation_matches_reference(settings, before, after):
    got = run_hs(settings, before)
    assert max(abs(g - a) for g, a in zip(got, after, strict=True)) <= TOLERANCE, got


def test_hue_saturation_ranges_match_reference():
    """Шість діапазонів разом (порядок і поєднання насиченостей важливі)."""
    s = hs.HueSaturation()
    s.master = hs.HueAdjust(-27, 0, 10)
    values = [(19, 14, 26, (315, 345, 15, 90)), (-38, 93, 27, (330, 359, 29, 59)),
              (0, 0, 0, (330, 359, 29, 57)), (-17, 20, -91, (135, 165, 195, 225)),
              (38, -78, 43, (222, 260, 353, 23)), (36, 0, -26, (275, 311, 50, 137))]
    s.ranges = [hs.HueAdjust(h, sa, li, hs.HueRange(*r)) for h, sa, li, r in values]
    for before, after in [((33, 10, 15), (81, 53, 20)), ((109, 110, 127), (128, 131, 138)),
                          ((33, 22, 19), (102, 27, 0))]:
        got = run_hs(s, before)
        assert max(abs(g - a) for g, a in zip(got, after, strict=True)) <= WIDE_TOLERANCE, (before, got)
