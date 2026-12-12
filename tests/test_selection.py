"""Тести виділення (без інтерфейсу)."""

import numpy as np
import pytest

from photonux.core.selection import Selection, combine, outline_segments

W, H = 40, 30


def test_rect_selection_crop_and_bounds():
    s = Selection.rect(5, 6, 10, 4, W, H)
    assert s.bounds() == (5, 6, 10, 4)
    full = s.full_mask()
    assert full.shape == (H, W)
    assert full[6, 5] == 255 and full[9, 14] == 255
    assert full[5, 5] == 0 and full[6, 15] == 0
    crop = s.crop(0, 0, 10, 10)
    assert crop.dtype == np.float32 and crop[6, 5] == 1.0 and crop[0, 0] == 0.0


def test_rect_clipped_to_document():
    s = Selection.rect(-5, -5, 20, 20, W, H)
    assert s.bounds() == (0, 0, 15, 15)
    assert Selection.rect(100, 100, 5, 5, W, H) is None


def test_ellipse_antialias_edge():
    s = Selection.ellipse(0, 0, 20, 20, W, H, anti_alias=True)
    m = s.full_mask()
    assert m[10, 10] == 255
    assert m[0, 0] == 0
    values = set(np.unique(m))
    assert any(0 < v < 255 for v in values)
    hard = Selection.ellipse(0, 0, 20, 20, W, H, anti_alias=False).full_mask()
    assert set(np.unique(hard)) <= {0, 255}


def test_polygon_lasso():
    s = Selection.polygon([(0, 0), (20, 0), (0, 20)], W, H, anti_alias=False)
    m = s.full_mask()
    assert m[2, 2] == 255 and m[18, 18] == 0


def test_feather_softens():
    s = Selection.rect(10, 10, 10, 10, W, H, feather=3)
    m = s.full_mask()
    assert m[15, 15] > 200
    assert 0 < m[10, 15] < 255
    assert m[8, 15] > 0  # розтушовка виходить за межу


def test_combine_add_subtract_intersect():
    a = Selection.rect(0, 0, 10, 10, W, H)
    b = Selection.rect(5, 0, 10, 10, W, H)
    assert combine(a, b, "add").bounds() == (0, 0, 15, 10)
    sub = combine(a, b, "subtract")
    assert sub.bounds() == (0, 0, 5, 10)
    inter = combine(a, b, "intersect")
    assert inter.bounds() == (5, 0, 5, 10)
    assert combine(a, Selection.rect(20, 20, 5, 5, W, H), "intersect") is None
    assert combine(None, b, "add").bounds() == b.bounds()
    assert combine(None, b, "subtract") is None
    assert combine(a, b, "new") is b


def test_all_and_inverse():
    a = Selection.all(W, H)
    assert a.bounds() == (0, 0, W, H)
    inv = Selection.rect(0, 0, 10, H, W, H).inverse(W, H)
    assert inv.bounds() == (10, 0, W - 10, H)
    assert Selection.all(W, H).inverse(W, H) is None


def test_offset_is_clipped():
    s = Selection.rect(0, 0, 10, 10, W, H).offset(35, 0, W, H)
    assert s.bounds() == (35, 0, 5, 10)


def test_contains():
    s = Selection.rect(5, 5, 10, 10, W, H)
    assert s.contains(6, 6) and not s.contains(1, 1)


def test_outline_of_rect():
    s = Selection.rect(2, 3, 4, 5, W, H)
    lines = outline_segments(s)
    # чотири сторони прямокутника
    assert sorted(lines) == sorted([(2, 3, 6, 3), (2, 8, 6, 8), (2, 3, 2, 8), (6, 3, 6, 8)])


def test_selection_is_history_step():
    from photonux.core.document import Document
    from photonux.core.history import History
    from photonux.core.selection import SelectCommand
    doc = Document.new("A", W, H)
    hist = History(doc, "Новий")
    hist.push(SelectCommand("Rectangular Marquee", Selection.rect(0, 0, 5, 5, W, H)))
    assert doc.selection.bounds() == (0, 0, 5, 5)
    hist.push(SelectCommand("Deselect", None))
    assert doc.selection is None
    hist.undo()
    assert doc.selection.bounds() == (0, 0, 5, 5)
    hist.jump_to(0)
    assert doc.selection is None


def test_marquee_rect_from_drag():
    from photonux.core.selection import marquee_rect
    assert marquee_rect((10, 10), (4, 20)) == (4, 10, 6, 10)
    # Shift — квадрат
    assert marquee_rect((0, 0), (10, 4), constrain=True) == (0, 0, 10, 10)
    # Alt — від центру
    assert marquee_rect((10, 10), (14, 12), center=True) == (6, 8, 8, 4)
    # фіксовані пропорції 2:1
    assert marquee_rect((0, 0), (10, 10), style="fixed_ratio", style_w=2, style_h=1) == (0, 0, 20, 10)
    # фіксований розмір
    assert marquee_rect((5, 5), (6, 6), style="fixed_size", style_w=30, style_h=20) == (5, 5, 30, 20)


def test_snap_45():
    from photonux.core.selection import snap_45
    assert snap_45((0, 0), (10, 1)) == pytest.approx((10.05, 0), abs=0.1)
    x, y = snap_45((0, 0), (10, 9))
    assert x == pytest.approx(y)
