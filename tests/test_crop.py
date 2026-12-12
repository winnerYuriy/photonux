"""Інструмент «Рамка» без вікон."""

from photonux.core import layer_commands as lc
from photonux.core.crop import CropCommand, normalize
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core.selection import Selection


def make():
    doc = Document.new("A", 40, 30, Background.WHITE)
    hist = History(doc, "Новий")
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[10:20, 10:20] = (255, 0, 0, 255)
    return doc, hist


def test_crop_and_undo():
    doc, hist = make()
    doc.selection = Selection.all(40, 30)
    hist.push(CropCommand((10, 10, 10, 5)))
    assert (doc.width, doc.height) == (10, 5)
    assert tuple(doc.layers[1].pixels[0, 0]) == (255, 0, 0, 255)
    assert doc.selection is None
    assert hist.names()[-1] == "Рамка"
    hist.undo()
    assert (doc.width, doc.height) == (40, 30)
    assert doc.layers[0].pixels.shape == (30, 40, 4)


def test_crop_beyond_canvas_enlarges():
    doc, hist = make()
    hist.push(CropCommand((-5, 0, 50, 30), background_color=(0, 0, 255)))
    assert doc.width == 50
    assert tuple(doc.layers[0].pixels[0, 0]) == (0, 0, 255, 255)
    assert doc.layers[1].pixels[0, 0, 3] == 0


def test_crop_with_size_and_resolution():
    doc, hist = make()
    hist.push(CropCommand((10, 10, 10, 10), size=(20, 20), resolution=300))
    assert (doc.width, doc.height) == (20, 20) and doc.resolution == 300
    assert tuple(doc.layers[1].pixels[10, 10]) == (255, 0, 0, 255)
    hist.undo()
    assert doc.resolution == 72


def test_normalize_ratio():
    assert normalize((10, 10), (0, 0)) == (0, 0, 10, 10)
    assert normalize((0, 0), (40, 10), ratio=2.0) == (0, 0, 20, 10)
