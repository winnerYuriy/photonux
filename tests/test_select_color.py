"""Тести виділення за кольором і «Модифікації» (етап 13б)."""

import numpy as np

from photonux.core import select_color as sc
from photonux.core import select_modify as sm


def _image(h=20, w=30, color=(100, 100, 100)):
    img = np.zeros((h, w, 4), np.uint8)
    img[..., :3] = color
    img[..., 3] = 255
    return img


# --- чарівна паличка ---------------------------------------------------------

def test_wand_tolerance():
    img = _image()
    img[:, 10:] = (130, 100, 100, 255)   # праворуч — на 30 червоніше
    s = sc.WandSettings(tolerance=32, anti_alias=False)
    assert sc.wand_mask(img, 0, 0, s).all()
    s.tolerance = 29
    m = sc.wand_mask(img, 0, 0, s)
    assert m[:, :10].all() and not m[:, 10:].any()


def test_wand_contiguous_and_global():
    img = _image()
    img[:, 10:12] = (0, 0, 0, 255)       # чорна стіна
    s = sc.WandSettings(anti_alias=False)
    m = sc.wand_mask(img, 0, 0, s)
    assert m[:, :10].all() and not m[:, 12:].any()
    s.contiguous = False
    m = sc.wand_mask(img, 0, 0, s)
    assert m[:, :10].all() and m[:, 12:].all() and not m[:, 10:12].any()


def test_wand_anti_alias_takes_neighbours_partly():
    img = _image()
    img[:, 10:] = (150, 100, 100, 255)
    m = sc.wand_mask(img, 0, 0, sc.WandSettings())
    assert m[5, 9] == 255
    assert m[5, 10] == 255 - 50          # сусід: тим більше, чим ближчий колір
    assert m[5, 11] == 0


def test_wand_within_selection_for_subtract():
    img = _image()
    within = np.zeros(img.shape[:2], np.uint8)
    within[:, :15] = 255
    m = sc.wand_mask(img, 2, 2, sc.WandSettings(anti_alias=False), within)
    assert m[:, :15].all() and not m[:, 15:].any()
    # клік поза виділенням — нічого
    assert not sc.wand_mask(img, 20, 2, sc.WandSettings(), within).any()


def test_wand_transparent_pixels_are_alike():
    img = np.zeros((10, 10, 4), np.uint8)
    img[..., 0] = np.arange(10) * 25      # прихований колір різний
    img[5:, :, 3] = 255
    m = sc.wand_mask(img, 0, 0, sc.WandSettings(anti_alias=False, contiguous=False))
    assert m[:5].all() and not m[5:].any()


# --- «Розширити» і «Подібні відтінки» ---------------------------------------

def test_grow_adds_adjacent_similar_colors():
    img = _image()
    img[:, 15:18] = (0, 0, 0, 255)
    img[:, 25:] = (110, 100, 100, 255)
    sel = np.zeros(img.shape[:2], np.uint8)
    sel[5:8, 2:5] = 255
    grown = sc.grow_mask(img, sel, 32, contiguous=True)
    assert grown[:, :15].all() and not grown[:, 15:].any()
    similar = sc.grow_mask(img, sel, 32, contiguous=False)
    assert similar[:, :15].all() and similar[:, 25:].all() and not similar[:, 15:18].any()


def test_similar_respects_tolerance():
    img = _image()
    img[:, 20:] = (140, 100, 100, 255)
    sel = np.zeros(img.shape[:2], np.uint8)
    sel[0, 0] = 255
    assert not sc.grow_mask(img, sel, 39, contiguous=False)[:, 20:].any()
    assert sc.grow_mask(img, sel, 40, contiguous=False)[:, 20:].all()


# --- «Колірний діапазон» -----------------------------------------------------

def _stripes():
    colors = [(220, 30, 30), (230, 220, 40), (40, 180, 60), (40, 80, 220), (128, 128, 128)]
    img = np.zeros((10, 50, 4), np.uint8)
    for i, c in enumerate(colors):
        img[:, i * 10:(i + 1) * 10, :3] = c
    img[..., 3] = 255
    return img


def test_color_range_presets_pick_their_hue():
    img = _stripes()
    for kind, stripe in ((sc.REDS, 0), (sc.YELLOWS, 1), (sc.GREENS, 2), (sc.BLUES, 3)):
        m = sc.color_range_mask(img, sc.ColorRange(select=kind))
        assert m[5, stripe * 10 + 5] > 128, kind
        others = [m[5, i * 10 + 5] for i in range(5) if i != stripe]
        assert max(others) < 64, kind
    # сіре — жоден колір
    assert sc.color_range_mask(img, sc.ColorRange(select=sc.REDS))[5, 45] == 0


def test_color_range_sampled_and_fuzziness():
    img = _stripes()
    state = sc.ColorRange()
    state.sample(img[5, 35])
    m = sc.color_range_mask(img, state)
    assert m[5, 35] == 255 and m[5, 5] == 0 and m[5, 45] == 0
    state.add(img[5, 5])                  # синій + червоний: коробка росте
    m = sc.color_range_mask(img, state)
    assert m[5, 35] == 255 and m[5, 5] == 255
    state.fuzziness = 0
    state.sample(img[5, 45])
    m = sc.color_range_mask(img, state)
    assert (m[:, 40:] == 255).all() and not m[:, :40].any()


def test_color_range_invert_and_localized():
    img = _image(10, 50)
    state = sc.ColorRange(localized=True, range_percent=20)
    state.sample(img[0, 0], at=(0, 0))
    m = sc.color_range_mask(img, state)
    assert m[0, 0] > 200 and m[0, 40] == 0       # далі за 20 % від 50 пікс. — ні
    state.localized, state.invert = False, True
    assert not sc.color_range_mask(img, state).any()


def test_color_range_subtract_narrows_box():
    img = _stripes()
    state = sc.ColorRange()
    state.sample(img[5, 5])
    state.add(img[5, 15])
    assert sc.color_range_mask(img, state)[5, 15] == 255
    state.subtract(img[5, 15])
    assert sc.color_range_mask(img, state)[5, 15] < 255


def test_highlights_and_shadows():
    img = _image(4, 3)
    img[:, 0, :3] = 250
    img[:, 1, :3] = 128
    img[:, 2, :3] = 10
    hi = sc.color_range_mask(img, sc.ColorRange(select=sc.HIGHLIGHTS))
    sh = sc.color_range_mask(img, sc.ColorRange(select=sc.SHADOWS))
    assert hi[0, 0] == 255 and hi[0, 2] == 0
    assert sh[0, 2] == 255 and sh[0, 0] == 0


# --- «Модифікація» -----------------------------------------------------------

def _square(size=60, x0=20, x1=40):
    m = np.zeros((size, size), np.uint8)
    m[x0:x1, x0:x1] = 255
    return m


def test_expand_and_contract_exact_edges():
    m = _square()
    e = sm.expand(m, 5)
    assert (e[15:45, 20:40] == 255).all() and (e[20:40, 15:45] == 255).all()
    assert e[14, 30] == 0 and e[30, 45] == 0
    c = sm.contract(m, 5)
    assert (c[25:35, 25:35] == 255).all()
    assert c[24, 30] == 0 and c[30, 35] == 0


def test_expand_is_round_at_corners():
    e = sm.expand(_square(), 10)
    # кут: відстань по діагоналі більша за 10 — не виділено
    assert e[11, 11] == 0
    assert e[10, 30] == 255


def test_contract_select_all_keeps_canvas_edges_like_cs5():
    m = np.full((30, 30), 255, np.uint8)
    assert (sm.contract(m, 5) == 255).all()


def test_border_band():
    b = sm.border(_square(), 4)
    assert b[30, 30] == 0                 # усередині далеко від краю
    assert b[20, 30] > 128 and b[19, 30] > 128
    assert b[10, 30] == 0


def test_smooth_removes_specks():
    m = _square()
    m[5, 5] = 255                          # окрема крапка
    s = sm.smooth(m, 2)
    assert s[5, 5] == 0
    assert s[30, 30] == 255


def test_feather_softens_edge():
    f = sm.feather(_square(), 3)
    assert 0 < f[20, 30] < 255
    assert f[30, 30] == 255
    assert not sm.has_visible_outline(sm.feather(_square(60, 29, 31), 20))


def test_distance_is_euclidean():
    seeds = np.zeros((20, 20), bool)
    seeds[10, 10] = True
    d = sm.distance_to(seeds, 10)
    assert d[10, 10] == 0
    assert abs(d[13, 14] - 5) < 1e-5
