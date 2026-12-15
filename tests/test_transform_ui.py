"""«Вільне трансформування» у вікні."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_painting_ui import drag, new_canvas


def _layer(window, canvas):
    window.new_layer()
    canvas.document.layers[1].pixels[10:30, 10:50] = (255, 0, 0, 255)
    canvas.document.layers[1].touch()


def test_ctrl_t_scale_and_enter(window):
    canvas = new_canvas(window)
    _layer(window, canvas)
    window.free_transform()
    tr = window.tool_controller.transforming
    assert tr.active() and window.options_bar.transforming
    drag(canvas, [(50, 30), (70, 40), (90, 50)])      # ручка «пд-сх» — удвічі
    assert abs(tr.box.kx - 2.0) < 0.1 and abs(tr.box.ky - 2.0) < 0.1
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Return)
    assert not tr.active() and not window.options_bar.transforming
    px = canvas.document.layers[1].pixels
    assert tuple(px[45, 85]) == (255, 0, 0, 255)
    assert canvas.history.names()[-1] == "Вільне трансформування"


def test_drag_inside_moves_outside_rotates(window):
    canvas = new_canvas(window)
    _layer(window, canvas)
    window.free_transform()
    tr = window.tool_controller.transforming
    drag(canvas, [(30, 20), (40, 30)])
    assert (round(tr.box.cx), round(tr.box.cy)) == (40, 30)
    drag(canvas, [(90, 30), (40, 58)], Qt.KeyboardModifier.ShiftModifier)
    assert tr.box.angle % 15 == 0 and tr.box.angle != 0


def test_escape_and_undo_cancel(window):
    canvas = new_canvas(window)
    _layer(window, canvas)
    window.free_transform()
    assert canvas.document.layers[1].pixels[15, 15, 3] == 0   # вміст «піднято»
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Escape)
    assert tuple(canvas.document.layers[1].pixels[15, 15]) == (255, 0, 0, 255)
    window.free_transform()
    window.toggle_undo()
    assert not window.tool_controller.transforming.active()
    assert tuple(canvas.document.layers[1].pixels[15, 15]) == (255, 0, 0, 255)


def test_options_fields_and_buttons(window):
    canvas = new_canvas(window)
    _layer(window, canvas)
    window.free_transform()
    fields = window.options_bar.transform
    assert fields.spins["w"].value() == 100.0
    fields.spins["angle"].setValue(90)
    assert window.tool_controller.transforming.box.angle == 90
    fields.commit_button.click()
    px = canvas.document.layers[1].pixels
    assert tuple(px[35, 30]) == (255, 0, 0, 255) and px[15, 45, 3] == 0


def test_background_without_selection_locked(window, monkeypatch):
    new_canvas(window)
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    window.free_transform()
    assert errors and not window.tool_controller.transforming.active()


def test_tool_change_applies(window):
    canvas = new_canvas(window)
    _layer(window, canvas)
    window.free_transform()
    window.options_bar.transform.spins["x"].setValue(40)     # центр 30 → 40
    window.toolbox.select("brush")
    assert not window.tool_controller.transforming.active()
    assert tuple(canvas.document.layers[1].pixels[15, 55]) == (255, 0, 0, 255)
