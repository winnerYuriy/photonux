"""Тести заливки й піпетки."""

import numpy as np
import pytest

from photonux.core.document import Background, Document
from photonux.core.fill import FillSettings, fill, flood_mask
from photonux.core.history import History
from photonux.core.sample import SAMPLE_SIZES, sample_color


def two_halves():
    doc = Document.new("A", 10, 6, Background.WHITE)
    doc.layers[0].pixels[:, 5:] = (0, 0, 0, 255)
    return doc


def test_flood_contiguous_stops_at_edge():
    img = np.zeros((5, 5, 4), np.uint8)
    img[:, 2] = 255  # стіна посередині
    mask = flood_mask(img, 0, 0, tolerance=0, contiguous=True)
    assert mask[:, :2].all() and not mask[:, 2:].any()


def test_flood_non_contiguous_takes_all_similar():
    img = np.zeros((5, 5, 4), np.uint8)
    img[:, 2] = 255
    mask = flood_mask(img, 0, 0, tolerance=0, contiguous=False)
    assert mask[:, 3:].all() and not mask[:, 2].any()


def test_flood_follows_winding_path():
    img = np.full((7, 7, 4), 255, np.uint8)
    path = [(0, 0), (0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (0, 6), (1, 6), (2, 6), (2, 5),
            (2, 4), (2, 3), (2, 2), (2, 1), (2, 0), (3, 0), (4, 0), (4, 1), (4, 2), (4, 3)]
    for y, x in path:
        img[y, x] = 0
    mask = flood_mask(img, 0, 0, tolerance=0, contiguous=True)
    assert mask.sum() == len(path)
    assert mask[4, 3] and not mask[6, 6]


def test_tolerance():
    img = np.zeros((1, 3, 4), np.uint8)
    img[0, 0] = (100, 100, 100, 255)
    img[0, 1] = (120, 100, 100, 255)
    img[0, 2] = (140, 100, 100, 255)
    assert flood_mask(img, 0, 0, tolerance=20, contiguous=True).tolist() == [[True, True, False]]


def test_fill_paints_region_and_undo():
    doc = two_halves()
    hist = History(doc, "Новий")
    cmd = fill(doc, 0, 1, 1, (255, 0, 0), FillSettings(anti_alias=False))
    hist.push(cmd)
    assert tuple(doc.layers[0].pixels[1, 1]) == (255, 0, 0, 255)
    assert tuple(doc.layers[0].pixels[1, 7]) == (0, 0, 0, 255)
    hist.undo()
    assert tuple(doc.layers[0].pixels[1, 1]) == (255, 255, 255, 255)


def test_fill_opacity_and_antialias_edge():
    doc = two_halves()
    fill(doc, 0, 1, 1, (255, 0, 0), FillSettings(opacity=0.5, anti_alias=False)).do(doc)
    assert tuple(doc.layers[0].pixels[1, 1]) == (255, 128, 128, 255)
    doc = two_halves()
    fill(doc, 0, 1, 1, (255, 0, 0), FillSettings(anti_alias=True)).do(doc)
    edge = doc.layers[0].pixels[2, 5]
    assert 0 < edge[0] < 255  # край зачеплено частково


def test_fill_all_layers_samples_composite():
    from photonux.core import layer_commands as lc
    doc = two_halves()
    hist = History(doc, "Новий")
    hist.push(lc.NewLayerCommand())
    cmd = fill(doc, 1, 1, 1, (255, 0, 0), FillSettings(all_layers=True, anti_alias=False))
    cmd.do(doc)
    assert doc.layers[1].pixels[1, 1, 3] == 255
    assert doc.layers[1].pixels[1, 7, 3] == 0


def test_fill_outside_document_does_nothing():
    doc = two_halves()
    assert fill(doc, 0, -1, 3, (255, 0, 0), FillSettings()) is None


def test_eyedropper_point_and_average():
    doc = two_halves()
    assert sample_color(doc, 1, 1, "point", all_layers=True) == (255, 255, 255)
    assert sample_color(doc, 5, 1, "point", all_layers=False) == (0, 0, 0)
    r, g, b = sample_color(doc, 5, 2, "3x3", all_layers=True)
    assert r == pytest.approx(85, abs=1)  # стовпчик 4 білий, 5 і 6 чорні
    assert "point" in SAMPLE_SIZES


def test_eyedropper_ignores_transparent_and_outside():
    doc = Document.new("A", 4, 4, Background.TRANSPARENT)
    assert sample_color(doc, 1, 1, "point", all_layers=True) is None
    assert sample_color(doc, 10, 1, "point", all_layers=True) is None


def test_large_area_fast_path_matches_full_calculation():
    from photonux.core.paint import _apply, apply_color
    rng = np.random.default_rng(5)
    original = rng.integers(0, 256, (300, 300, 4), dtype=np.uint8)
    alpha = np.where(rng.random((300, 300)) < 0.5, 1.0, rng.random((300, 300))).astype(np.float32)
    alpha[:10] = 0
    color = np.array([0.2, 0.4, 0.9], np.float32)
    for mode in ("normal", "multiply", "behind"):
        for keep in (False, True):
            fast = np.empty_like(original)
            slow = np.empty_like(original)
            apply_color(original, fast, alpha, color, mode, keep)
            _apply(original, slow, alpha, color, mode, keep, False)
            # колір повністю прозорих пікселів не видно — порівнюємо видиме
            visible = slow[..., 3] > 0
            assert (fast[..., 3] == slow[..., 3]).all()
            assert np.abs(fast[visible].astype(int) - slow[visible]).max() <= 1


def test_fill_only_inside_selection():
    from photonux.core.selection import Selection
    doc = two_halves()
    sel = Selection.rect(0, 0, 3, 6, 10, 6)
    fill(doc, 0, 1, 1, (255, 0, 0), FillSettings(anti_alias=False), selection=sel).do(doc)
    assert tuple(doc.layers[0].pixels[1, 1]) == (255, 0, 0, 255)
    assert tuple(doc.layers[0].pixels[1, 4]) == (255, 255, 255, 255)


def test_fill_and_clear_selection():
    from photonux.core import layer_commands as lc
    from photonux.core.fill import fill_selection
    from photonux.core.selection import Selection
    doc = two_halves()
    hist = History(doc, "Новий")
    sel = Selection.rect(0, 0, 2, 2, 10, 6)
    hist.push(fill_selection(doc, 0, sel, (255, 0, 0), "Fill"))
    assert tuple(doc.layers[0].pixels[1, 1]) == (255, 0, 0, 255)
    assert tuple(doc.layers[0].pixels[3, 3]) == (255, 255, 255, 255)
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[:] = (0, 0, 255, 255)
    hist.push(fill_selection(doc, 1, sel, None, "Clear"))
    assert doc.layers[1].pixels[1, 1, 3] == 0 and doc.layers[1].pixels[3, 3, 3] == 255
    hist.push(fill_selection(doc, 1, None, None, "Clear"))  # без виділення — увесь шар
    assert (doc.layers[1].pixels[..., 3] == 0).all()
