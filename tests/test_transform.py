"""«Вільне трансформування» без вікон."""

import numpy as np

from photonux.core import layer_commands as lc
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core.selection import Selection
from photonux.core.transform import TransformBox, Transformer, can_transform, warp


def make():
    doc = Document.new("A", 60, 40, Background.WHITE)
    hist = History(doc, "Новий")
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[10:20, 10:30] = (255, 0, 0, 255)
    return doc, hist


def test_identity_warp_keeps_pixels():
    rgba = np.zeros((4, 4, 4), np.uint8)
    rgba[1, 2] = (10, 20, 30, 255)
    out = warp(rgba, (5, 6), np.eye(3), 12, 12)
    assert tuple(out[7, 7]) == (10, 20, 30, 255)


def test_box_handles_and_drag():
    box = TransformBox((10, 10, 20, 10))
    assert box.handles()["se"] == (30, 20)
    start = box.copy()
    box.drag_handle(start, "e", 50, 15)
    assert abs(box.kx - 2.0) < 1e-9 and abs(box.cx - 30) < 1e-9
    box.drag_handle(start, "se", 50, 40, keep_ratio=True)
    assert abs(box.kx - box.ky) < 1e-9
    box.drag_handle(start, "e", 40, 15, from_center=True)
    assert abs(box.cx - 20) < 1e-9 and abs(box.kx - 2.0) < 1e-9


def test_rotate_snaps_15():
    box = TransformBox((0, 0, 10, 10))
    box.rotate_to(box.copy(), (10, 5), 5, 13, snap=True)
    assert box.angle in (75.0, 90.0)


def test_scale_layer_and_undo():
    doc, hist = make()
    t = Transformer(doc, 1, None)
    assert t.box.source == (10, 10, 20, 10)
    t.box.drag_handle(t.box.copy(), "se", 50, 30)    # удвічі
    hist.push(t.finish())
    px = doc.layers[1].pixels
    assert tuple(px[25, 45]) == (255, 0, 0, 255) and px[35, 55, 3] == 0
    assert hist.names()[-1] == "Вільне трансформування"
    hist.undo()
    assert doc.layers[1].pixels[25, 45, 3] == 0


def test_rotate_90_selection_moves_with_pixels():
    doc, hist = make()
    sel = Selection.rect(10, 10, 20, 10, 60, 40)
    doc.selection = sel
    t = Transformer(doc, 1, sel)
    t.box.angle = 90
    hist.push(t.finish())
    px = doc.layers[1].pixels
    assert tuple(px[22, 20]) == (255, 0, 0, 255)      # тепер вертикальна смуга
    assert px[11, 11, 3] == 0
    x, y, w, h = doc.selection.bounds()
    assert w < h


def test_identity_returns_none_and_restores():
    doc, _ = make()
    t = Transformer(doc, 1, None)
    assert t.finish() is None
    assert tuple(doc.layers[1].pixels[15, 15]) == (255, 0, 0, 255)


def test_background_needs_selection():
    doc, _ = make()
    assert can_transform(doc, 0, None) == "locked"
    assert can_transform(doc, 0, Selection.all(60, 40)) is None
