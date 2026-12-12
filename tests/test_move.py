"""Інструмент «Переміщення» без вікон."""


from photonux.core import layer_commands as lc
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core.move import Mover, auto_select_layer, blocked_reason
from photonux.core.selection import Selection


def doc_with_square():
    doc = Document.new("A", 40, 30, Background.WHITE)
    hist = History(doc, "Новий")
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[10:20, 10:20] = (255, 0, 0, 255)
    return doc, hist


def test_move_whole_layer_and_undo():
    doc, hist = doc_with_square()
    m = Mover(doc, 1, None)
    m.move_to(5, -3)
    hist.push(m.finish())
    px = doc.layers[1].pixels
    assert tuple(px[7, 15]) == (255, 0, 0, 255) and px[17, 10, 3] == 0
    assert hist.names()[-1] == "Переміщення"
    hist.undo()
    assert tuple(doc.layers[1].pixels[10, 10]) == (255, 0, 0, 255)


def test_move_off_canvas_is_cropped():
    doc, _ = doc_with_square()
    m = Mover(doc, 1, None)
    m.move_to(-15, 0)
    assert doc.layers[1].pixels[:, :, 3].sum() == 5 * 10 * 255


def test_move_selection_moves_pixels_and_selection():
    doc, hist = doc_with_square()
    sel = Selection.rect(10, 10, 5, 10, doc.width, doc.height)
    doc.selection = sel
    m = Mover(doc, 1, sel)
    m.move_to(20, 0)
    m.move_to(10, 5)
    hist.push(m.finish())
    px = doc.layers[1].pixels
    assert px[12, 11, 3] == 0                         # дірка
    assert tuple(px[12, 16]) == (255, 0, 0, 255)      # невиділена половина лишилась
    assert tuple(px[17, 21]) == (255, 0, 0, 255)      # пересунуте
    assert px[12, 31, 3] == 0                         # проміжне місце відновлено
    assert doc.selection.bounds() == (20, 15, 5, 10)
    hist.undo()
    assert doc.selection is sel and tuple(doc.layers[1].pixels[12, 11]) == (255, 0, 0, 255)


def test_background_hole_gets_background_color():
    doc = Document.new("A", 20, 20, Background.WHITE)
    sel = Selection.rect(0, 0, 5, 5, 20, 20)
    m = Mover(doc, 0, sel, background_color=(0, 0, 255))
    m.move_to(10, 10)
    assert tuple(doc.layers[0].pixels[2, 2]) == (0, 0, 255, 255)
    assert tuple(doc.layers[0].pixels[12, 12]) == (255, 255, 255, 255)


def test_blocked_and_no_move():
    doc, _ = doc_with_square()
    assert blocked_reason(doc, 0, None) == "locked"
    assert blocked_reason(doc, 0, Selection.all(40, 30)) is None
    m = Mover(doc, 1, None)
    assert m.finish() is None
    assert tuple(doc.layers[1].pixels[10, 10]) == (255, 0, 0, 255)


def test_auto_select_layer():
    doc, _ = doc_with_square()
    assert auto_select_layer(doc, 15, 15) == 1
    assert auto_select_layer(doc, 2, 2) == 0
    assert auto_select_layer(doc, 99, 2) is None
