"""Інструмент «Рамка» у вікні."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_painting_ui import drag, new_canvas


def test_drag_and_enter_crops(window):
    canvas = new_canvas(window)
    window.toolbox.select("crop")
    panel = window.options_bar.panels["crop"]
    assert panel.before.isVisibleTo(panel) and not panel.during.isVisibleTo(panel)
    drag(canvas, [(10, 10), (30, 20), (50, 40)])
    rect = window.tool_controller.cropping.rect
    assert rect is not None
    assert panel.during.isVisibleTo(panel)
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Return)
    doc = canvas.document
    assert (doc.width, doc.height) == (round(rect[2]), round(rect[3]))
    assert canvas.history.names()[-1] == "Рамка"
    assert window.tool_controller.cropping.rect is None


def test_escape_cancels(window):
    canvas = new_canvas(window)
    window.toolbox.select("crop")
    drag(canvas, [(10, 10), (50, 40)])
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Escape)
    assert window.tool_controller.cropping.rect is None
    assert canvas.document.width == 100


def test_move_and_resize_box(window):
    canvas = new_canvas(window)
    window.toolbox.select("crop")
    drag(canvas, [(10, 10), (50, 40)])
    x, y, w, h = window.tool_controller.cropping.rect
    drag(canvas, [(30, 25), (40, 30)])          # усередині — пересунути
    x2, y2, w2, h2 = window.tool_controller.cropping.rect
    assert (round(x2 - x), round(y2 - y), w2, h2) == (10, 5, w, h)
    drag(canvas, [(x2 + w2, y2 + h2 / 2), (x2 + w2 + 20, y2 + h2 / 2)])   # права ручка
    assert round(window.tool_controller.cropping.rect[2] - w2) == 20


def test_fixed_size_and_commit_button(window):
    canvas = new_canvas(window)
    window.toolbox.select("crop")
    panel = window.options_bar.panels["crop"]
    panel.width_spin.setValue(40)
    panel.height_spin.setValue(20)
    drag(canvas, [(10, 10), (60, 50)])
    rect = window.tool_controller.cropping.rect
    assert abs(rect[2] / rect[3] - 2.0) < 0.01
    panel.commit_button.click()
    assert (canvas.document.width, canvas.document.height) == (40, 20)
    canvas.history.undo()
    assert canvas.document.width == 100


def test_front_image_and_clear(window):
    new_canvas(window)
    window.toolbox.select("crop")
    panel = window.options_bar.panels["crop"]
    panel._front_image()
    s = window.tool_settings
    assert (s.crop_width, s.crop_height) == (100, 60)
    panel._clear()
    assert s.crop_width == 0 and panel.width_spin.text() == " "


def test_tool_change_cancels_box(window):
    canvas = new_canvas(window)
    window.toolbox.select("crop")
    drag(canvas, [(10, 10), (50, 40)])
    window.toolbox.select("brush")
    assert window.tool_controller.cropping.rect is None
