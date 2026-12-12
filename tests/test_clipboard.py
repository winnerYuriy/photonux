"""Копіювання й вставлення без вікон."""

from photonux.core import layer_commands as lc
from photonux.core.clipboard import (
    PASTE_NAME, VIA_COPY_NAME, VIA_CUT_NAME, NewLayerFromPixelsCommand, merged_pixels,
    paste_position, selected_pixels,
)
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core.selection import Selection


def make():
    doc = Document.new("A", 40, 30, Background.WHITE)
    hist = History(doc, "Новий")
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[10:20, 10:20] = (255, 0, 0, 255)
    return doc, hist


def test_selected_pixels_and_merged():
    doc, _ = make()
    sel = Selection.rect(5, 5, 10, 10, 40, 30)
    part, x, y = selected_pixels(doc.layers[1].pixels, sel)
    assert (x, y, part.shape[:2]) == (5, 5, (10, 10))
    assert part[0, 0, 3] == 0 and tuple(part[9, 9]) == (255, 0, 0, 255)
    merged = merged_pixels(doc)
    assert tuple(merged[0, 0]) == (255, 255, 255, 255)


def test_layer_via_copy_and_cut():
    doc, hist = make()
    doc.selection = Selection.rect(10, 10, 5, 10, 40, 30)
    part, x, y = selected_pixels(doc.layers[1].pixels, doc.selection)
    hist.push(NewLayerFromPixelsCommand(VIA_CUT_NAME, part, x, y, cut=True))
    assert len(doc.layers) == 3 and doc.active == 2
    assert tuple(doc.layers[2].pixels[12, 12]) == (255, 0, 0, 255)
    assert doc.layers[2].pixels[12, 17, 3] == 0
    assert doc.layers[1].pixels[12, 12, 3] == 0          # вирізано
    assert doc.selection is None
    hist.undo()
    assert len(doc.layers) == 2 and doc.layers[1].pixels[12, 12, 3] == 255
    assert doc.selection is not None
    hist.push(NewLayerFromPixelsCommand(VIA_COPY_NAME, part, x, y))
    assert doc.layers[1].pixels[12, 12, 3] == 255


def test_paste_centered_and_cropped():
    doc, hist = make()
    rgba = doc.layers[1].pixels[10:20, 10:20].copy()
    x, y = paste_position(doc, 10, 10)
    assert (x, y) == (15, 10)
    hist.push(NewLayerFromPixelsCommand(PASTE_NAME, rgba, 35, 25))
    assert doc.layers[-1].pixels[29, 39, 3] == 255
    assert hist.names()[-1] == "Вставити"
