"""Тести інструментів малювання на полотні (миша, клавіші, панель параметрів)."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from photonux.ui.new_dialog import NewDocumentParams


def new_canvas(window, w=100, h=60):
    canvas = window.create_document(NewDocumentParams(width=w, height=h))
    canvas.set_zoom(1.0)
    canvas.centerOn(canvas.document_rect().center())
    return canvas


def mouse(canvas, kind, x, y, modifiers=Qt.KeyboardModifier.NoModifier):
    pos = canvas.mapFromScene(QPointF(x - 0.5, y - 0.5))  # полотно додає півпікселя
    types = {"press": QMouseEvent.Type.MouseButtonPress, "move": QMouseEvent.Type.MouseMove,
             "release": QMouseEvent.Type.MouseButtonRelease}
    buttons = Qt.MouseButton.NoButton if kind == "release" else Qt.MouseButton.LeftButton
    event = QMouseEvent(types[kind], QPointF(pos), QPointF(canvas.viewport().mapToGlobal(pos)),
                        Qt.MouseButton.LeftButton, buttons, modifiers)
    QApplication.sendEvent(canvas.viewport(), event)


def drag(canvas, points, modifiers=Qt.KeyboardModifier.NoModifier):
    mouse(canvas, "press", *points[0], modifiers)
    for p in points[1:]:
        mouse(canvas, "move", *p, modifiers)
    mouse(canvas, "release", *points[-1], modifiers)


def test_brush_stroke_paints_and_is_one_history_step(window):
    canvas = new_canvas(window)
    window.new_layer()
    window.toolbox.select("brush")
    window.colors.set_foreground((255, 0, 0))
    drag(canvas, [(10.5, 30.5), (50.5, 30.5), (90.5, 30.5)])
    layer = canvas.document.layers[1]
    assert tuple(layer.pixels[30, 50]) == (255, 0, 0, 255)
    assert canvas.history.names()[-1] == "Пензель"
    window.toggle_undo()
    assert layer.pixels[30, 50, 3] == 0 or canvas.document.layers[1].pixels[30, 50, 3] == 0


def test_shift_click_draws_straight_line(window):
    canvas = new_canvas(window)
    window.toolbox.select("brush")
    drag(canvas, [(10.5, 10.5)])
    drag(canvas, [(90.5, 10.5)], Qt.KeyboardModifier.ShiftModifier)
    assert (canvas.document.layers[0].pixels[10, 11:90, 0] == 0).all()


def test_locked_layer_shows_message(window, monkeypatch):
    canvas = new_canvas(window)
    window.new_layer()
    canvas.document.layers[1].lock_all = True
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    window.toolbox.select("brush")
    drag(canvas, [(10.5, 10.5)])
    assert errors and "заблоковано" in errors[0]
    assert canvas.document.layers[1].pixels[10, 10, 3] == 0


def test_eraser_on_background_uses_background_color(window):
    canvas = new_canvas(window)
    window.colors.set_background((0, 0, 255))
    window.toolbox.select("eraser")
    drag(canvas, [(20.5, 20.5)])
    assert tuple(canvas.document.layers[0].pixels[20, 20]) == (0, 0, 255, 255)
    assert canvas.history.names()[-1] == "Гумка"


def test_eyedropper_sets_foreground_and_alt_background(window):
    canvas = new_canvas(window)
    canvas.document.layers[0].pixels[:, 50:] = (10, 20, 30, 255)
    canvas.document.layers[0].touch()
    window.toolbox.select("eyedropper")
    drag(canvas, [(60.5, 10.5)])
    assert window.colors.foreground == (10, 20, 30)
    drag(canvas, [(10.5, 10.5)], Qt.KeyboardModifier.AltModifier)
    assert window.colors.background == (255, 255, 255)
    assert len(canvas.history.steps) == 0


def test_alt_with_brush_samples_color(window):
    canvas = new_canvas(window)
    canvas.document.layers[0].pixels[:] = (7, 8, 9, 255)
    window.toolbox.select("brush")
    drag(canvas, [(10.5, 10.5)], Qt.KeyboardModifier.AltModifier)
    assert window.colors.foreground == (7, 8, 9)
    assert len(canvas.history.steps) == 0


def test_paint_bucket_fills(window):
    canvas = new_canvas(window)
    canvas.document.layers[0].pixels[:, 50] = (0, 0, 0, 255)
    window.toolbox.select("paint_bucket")
    window.colors.set_foreground((0, 255, 0))
    drag(canvas, [(10.5, 10.5)])
    px = canvas.document.layers[0].pixels
    assert tuple(px[10, 10]) == (0, 255, 0, 255)
    assert tuple(px[10, 80]) == (255, 255, 255, 255)
    assert canvas.history.names()[-1] == "Заливка"


def test_pencil_auto_erase(window):
    canvas = new_canvas(window)
    window.toolbox.select("pencil")
    window.tool_settings.pencil_auto_erase = True
    window.colors.set_foreground((255, 255, 255))
    window.colors.set_background((0, 0, 0))
    drag(canvas, [(10.5, 10.5)])  # білий фон = основний колір → малює фоновим
    assert tuple(canvas.document.layers[0].pixels[10, 10]) == (0, 0, 0, 255)


def test_bracket_keys_change_brush_size_in_options_bar(window):
    window.toolbox.select("brush")
    window.change_brush_size(True)
    panel = window.options_bar.panels["brush"]
    assert window.tool_settings.brush.size == 20
    assert "20" in panel.picker.text()
    window.change_brush_size(False)
    assert window.tool_settings.brush.size == 10


def test_digits_set_brush_opacity_in_options_bar(window):
    window.toolbox.select("brush")
    window.opacity_from_digit(4)
    assert window.tool_settings.brush.opacity == 0.4
    assert window.options_bar.panels["brush"].opacity.value() == 40


def test_options_bar_shows_panel_for_tool(window):
    window.toolbox.select("paint_bucket")
    bar = window.options_bar
    actions = bar._panel_actions
    assert actions["paint_bucket"].isVisible()
    assert not actions["brush"].isVisible()
    window.toolbox.select("hand")
    assert not actions["paint_bucket"].isVisible()
    assert bar.tool_name() == "Рука"


def test_eraser_block_mode_disables_opacity(window):
    window.toolbox.select("eraser")
    panel = window.options_bar.panels["eraser"]
    panel.mode.activated.emit(panel.mode.findData("block"))
    assert window.tool_settings.eraser_mode == "block"
    assert not panel.opacity.isEnabled()
    assert not panel.flow.isEnabled()


def test_brush_picker_changes_hardness(window):
    window.toolbox.select("brush")
    picker = window.options_bar.panels["brush"].picker
    picker.hard_spin.setValue(30)
    assert window.tool_settings.brush.hardness == 0.3


def test_hand_still_works_with_space_over_brush(window):
    canvas = new_canvas(window)
    window.toolbox.select("brush")
    canvas._space_held = True
    canvas._update_drag_mode()
    assert not canvas._painting_tool()
