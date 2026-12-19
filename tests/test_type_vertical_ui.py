"""«Вертикальний текст» в інтерфейсі (етап 14б-1)."""

from PySide6.QtCore import Qt

from photonux.core import text as tx
from test_painting_ui import drag, new_canvas
from test_type_tool_ui import _commit

ALT = Qt.KeyboardModifier.AltModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier


def _type_vertical(window, qtbot, canvas, text, x=100.0, y=10.0):
    window.toolbox.select("type_vertical")
    drag(canvas, [(x, y)])
    assert window.tool_controller.typing.active()
    qtbot.keyClicks(canvas, text)


def test_shift_t_reaches_vertical_tool(window, qtbot):
    canvas = new_canvas(window)
    qtbot.keyClick(canvas, Qt.Key.Key_T)
    qtbot.keyClick(canvas, Qt.Key.Key_T, SHIFT)
    assert window.toolbox.current.id == "type_vertical"


def test_vertical_tool_makes_vertical_type_layer(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    _type_vertical(window, qtbot, canvas, "ABC")
    _commit(qtbot, canvas)
    layer = canvas.document.layers[1]
    assert layer.is_text and layer.text.orientation == tx.VERTICAL
    ys, xs = layer.pixels[..., 3].nonzero()
    assert ys.max() - ys.min() > xs.max() - xs.min()   # текст іде згори вниз


def test_vertical_arrows(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    _type_vertical(window, qtbot, canvas, "AB")
    qtbot.keyClick(canvas, Qt.Key.Key_Return)
    qtbot.keyClicks(canvas, "CD")
    typing = window.tool_controller.typing
    qtbot.keyClick(canvas, Qt.Key.Key_Up)               # ↑ — на символ угору
    assert typing.cursor == 4
    qtbot.keyClick(canvas, Qt.Key.Key_Right)            # → — у попередній (правіший) стовпець
    assert typing.cursor == 1
    qtbot.keyClick(canvas, Qt.Key.Key_Left)             # ← — у наступний стовпець
    assert typing.cursor == 4
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)


def test_vertical_alt_arrows_kern_and_lead(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    _type_vertical(window, qtbot, canvas, "AB")
    typing = window.tool_controller.typing
    qtbot.keyClick(canvas, Qt.Key.Key_Up)
    qtbot.keyClick(canvas, Qt.Key.Key_Down, ALT)        # кернінг між A і B
    assert typing.draft.char_styles()[0].kerning == 20
    qtbot.keyClick(canvas, Qt.Key.Key_A, CTRL)
    qtbot.keyClick(canvas, Qt.Key.Key_Left, ALT)        # інтерліньяж +2 пт
    assert typing.draft.style_at(1).leading is not None
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)


def test_options_bar_orientation_switches_tool_and_layer(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    window.toolbox.select("type_horizontal")
    window.options_bar.panels["type_horizontal"].orientation.click()
    assert window.toolbox.current.id == "type_vertical"
    _type_vertical(window, qtbot, canvas, "AB")
    _commit(qtbot, canvas)
    steps = len(canvas.history.names())
    window.update_actions()
    window.options_bar.panels["type_vertical"].orientation.click()
    layer = canvas.document.layers[1]
    assert layer.text.orientation == tx.HORIZONTAL
    assert len(canvas.history.names()) == steps + 1
    assert canvas.history.names()[-1] == "Змінити орієнтацію тексту"
    window.toggle_undo()
    assert canvas.document.layers[1].text.orientation == tx.VERTICAL


def test_orientation_while_typing(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    _type_vertical(window, qtbot, canvas, "AB")
    window.options_bar.panels["type_vertical"].orientation.click()
    typing = window.tool_controller.typing
    assert typing.active() and typing.draft.orientation == tx.HORIZONTAL
    qtbot.keyClick(canvas, Qt.Key.Key_Z, CTRL)          # Ctrl+Z повертає орієнтацію
    assert typing.draft.orientation == tx.VERTICAL
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)


def test_layer_type_menu(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    horizontal = window.menu_actions["type_orientation:horizontal"]
    vertical = window.menu_actions["type_orientation:vertical"]
    window.update_actions()
    assert not horizontal.isEnabled() and not vertical.isEnabled()
    _type_vertical(window, qtbot, canvas, "AB")
    _commit(qtbot, canvas)
    window.update_actions()
    assert vertical.isEnabled() and vertical.isChecked() and not horizontal.isChecked()
    horizontal.trigger()
    assert canvas.document.layers[1].text.orientation == tx.HORIZONTAL
    window.update_actions()
    assert horizontal.isChecked()


def test_thumbnail_edit_picks_tool_by_orientation(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    _type_vertical(window, qtbot, canvas, "AB")
    _commit(qtbot, canvas)
    window.toolbox.select("move")
    window.layers_panel.type_edit_requested.emit(1)
    assert window.toolbox.current.id == "type_vertical"
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)


def test_vertical_alignment_buttons_turn(window):
    window.toolbox.select("type_vertical")
    panel = window.options_bar.panels["type_vertical"]
    panel.refresh()
    assert panel.align_buttons[tx.ALIGN_LEFT].toolTip() == "Вирівнювання тексту вгору"


def test_vertical_paragraph_box(window, qtbot):
    canvas = new_canvas(window, 200, 200)
    window.toolbox.select("type_vertical")
    drag(canvas, [(20.0, 20.0), (80.0, 100.0), (120.0, 180.0)])
    qtbot.keyClicks(canvas, "abc def")
    _commit(qtbot, canvas)
    content = canvas.document.layers[1].text
    assert content.kind == tx.PARAGRAPH and content.orientation == tx.VERTICAL
