"""«Горизонтальний / Вертикальний текст-маска» в інтерфейсі (етап 14б-1)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter

from photonux.core.selection import Selection
from test_painting_ui import drag, new_canvas
from test_type_tool_ui import _commit

ALT = Qt.KeyboardModifier.AltModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def _type_mask(window, qtbot, canvas, text, x=10.0, y=60.0, tool="type_mask_horizontal",
               modifiers=Qt.KeyboardModifier.NoModifier):
    window.toolbox.select(tool)
    drag(canvas, [(x, y)], modifiers)
    assert window.tool_controller.typing.active()
    qtbot.keyClicks(canvas, text)


def test_mask_tools_are_enabled_in_type_group(window, qtbot):
    canvas = new_canvas(window)
    for _ in range(4):
        qtbot.keyClick(canvas, Qt.Key.Key_T, SHIFT)
        if window.toolbox.current.id == "type_mask_horizontal":
            break
    assert window.toolbox.current.id == "type_mask_horizontal"


def test_mask_makes_selection_not_layer(window, qtbot):
    canvas = new_canvas(window, 200, 100)
    layers = len(canvas.document.layers)
    steps = len(canvas.history.names())
    _type_mask(window, qtbot, canvas, "HI")
    _commit(qtbot, canvas)
    doc = canvas.document
    assert len(doc.layers) == layers                 # нового шару немає
    assert doc.selection is not None
    assert len(canvas.history.names()) == steps + 1
    assert canvas.history.names()[-1] == "Текст-маска"
    mask = doc.selection.full_mask()
    ys, xs = mask.nonzero()
    assert xs.min() >= 10 and ys.max() <= 62          # текст від точки кліку, над базовою лінією
    window.toggle_undo()
    assert doc.selection is None


def test_empty_mask_changes_nothing(window, qtbot):
    canvas = new_canvas(window, 200, 100)
    steps = len(canvas.history.names())
    window.toolbox.select("type_mask_horizontal")
    drag(canvas, [(10.0, 60.0)])
    _commit(qtbot, canvas)
    assert canvas.document.selection is None
    assert len(canvas.history.names()) == steps


def test_escape_cancels_mask(window, qtbot):
    canvas = new_canvas(window, 200, 100)
    steps = len(canvas.history.names())
    _type_mask(window, qtbot, canvas, "HI")
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)
    assert not window.tool_controller.typing.active()
    assert canvas.document.selection is None
    assert len(canvas.history.names()) == steps


def test_shift_adds_and_alt_subtracts(window, qtbot):
    canvas = new_canvas(window, 200, 100)
    doc = canvas.document
    doc.selection = Selection.rect(150, 0, 50, 100, 200, 100)
    _type_mask(window, qtbot, canvas, "HI", modifiers=SHIFT)
    _commit(qtbot, canvas)
    mask = doc.selection.full_mask()
    assert mask[50, 175] == 255                      # старе виділення лишилося
    assert mask[:, :100].any()                       # текст додано
    doc.selection = Selection.all(200, 100)
    _type_mask(window, qtbot, canvas, "HI", modifiers=ALT)
    _commit(qtbot, canvas)
    mask = doc.selection.full_mask()
    assert mask[90, 190] == 255
    assert (mask[30:62, 10:60] < 255).any()          # текст віднято


def test_mask_does_not_edit_text_layer(window, qtbot):
    canvas = new_canvas(window, 200, 100)
    window.toolbox.select("type_horizontal")
    drag(canvas, [(10.0, 60.0)])
    qtbot.keyClicks(canvas, "HI")
    _commit(qtbot, canvas)
    layers = len(canvas.document.layers)
    _type_mask(window, qtbot, canvas, "OK", x=12.0, y=58.0)
    typing = window.tool_controller.typing
    assert typing.index is None and typing.draft.text == "OK"
    _commit(qtbot, canvas)
    assert len(canvas.document.layers) == layers
    assert canvas.document.layers[-1].text.text == "HI"


def test_vertical_mask(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    _type_mask(window, qtbot, canvas, "ABC", x=100.0, y=10.0, tool="type_mask_vertical")
    _commit(qtbot, canvas)
    ys, xs = canvas.document.selection.full_mask().nonzero()
    assert ys.max() - ys.min() > xs.max() - xs.min()   # текст іде згори вниз


def test_orientation_button_switches_mask_tool(window, qtbot):
    new_canvas(window, 200, 100)
    window.toolbox.select("type_mask_horizontal")
    window.toggle_type_orientation()
    assert window.toolbox.current.id == "type_mask_vertical"
    window.toggle_type_orientation()
    assert window.toolbox.current.id == "type_mask_horizontal"


def test_cover_is_red_except_text(window, qtbot):
    canvas = new_canvas(window, 200, 100)
    _type_mask(window, qtbot, canvas, "HI")
    image = QImage(200, 100, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    window.tool_controller.typing._draw_cover(canvas, painter)
    painter.end()
    corner = image.pixelColor(190, 5)
    assert corner.red() == 255 and corner.green() < 140    # полотно під червоним
    assert window.tool_controller.typing._cover[1] is not None
    whites = [image.pixelColor(x, y) for x in range(10, 30) for y in range(45, 62)]
    assert any(c.green() >= 240 for c in whites)           # у літерах покриття (майже) немає
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)
