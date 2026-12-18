"""Інструмент «Горизонтальний текст» в інтерфейсі (етап 14а)."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from photonux.core import text as tx
from test_painting_ui import drag, mouse, new_canvas

CTRL = Qt.KeyboardModifier.ControlModifier


def _type_text(window, qtbot, canvas, text, x=10.0, y=40.0):
    window.toolbox.select("type_horizontal")
    drag(canvas, [(x, y)])
    assert window.tool_controller.typing.active()
    qtbot.keyClicks(canvas, text)


def _commit(qtbot, canvas):
    qtbot.keyClick(canvas, Qt.Key.Key_Return, CTRL)


def test_t_key_selects_type_tool(window, qtbot):
    canvas = new_canvas(window)
    qtbot.keyClick(canvas, Qt.Key.Key_T)
    assert window.toolbox.current.id == "type_horizontal"


def test_click_type_commit_makes_one_type_layer_step(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    window.colors.set_foreground((200, 0, 0))
    steps = len(canvas.history.names())
    _type_text(window, qtbot, canvas, "Hello")
    # Під час набору документ ще не змінено: текст лише на накладці
    assert len(canvas.document.layers) == 1
    _commit(qtbot, canvas)
    typing = window.tool_controller.typing
    assert not typing.active()
    doc = canvas.document
    assert len(doc.layers) == 2 and doc.layers[1].is_text
    assert doc.layers[1].name == "Hello"
    assert doc.layers[1].text.text == "Hello"
    assert doc.layers[1].text.kind == tx.POINT
    assert doc.layers[1].text.style_at(1).color == (200, 0, 0)
    assert doc.layers[1].pixels[..., 3].any()
    assert len(canvas.history.names()) == steps + 1
    assert canvas.history.names()[-1] == "Текстовий шар"
    window.toggle_undo()
    assert len(canvas.document.layers) == 1


def test_escape_cancels_new_text(window, qtbot):
    canvas = new_canvas(window)
    steps = len(canvas.history.names())
    _type_text(window, qtbot, canvas, "abc")
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)
    assert not window.tool_controller.typing.active()
    assert len(canvas.document.layers) == 1
    assert len(canvas.history.names()) == steps


def test_empty_text_makes_no_layer(window, qtbot):
    canvas = new_canvas(window)
    window.toolbox.select("type_horizontal")
    drag(canvas, [(10.0, 30.0)])
    _commit(qtbot, canvas)
    assert len(canvas.document.layers) == 1


def test_enter_starts_new_paragraph_and_backspace_erases(window, qtbot):
    canvas = new_canvas(window, 200, 120)
    _type_text(window, qtbot, canvas, "ab")
    qtbot.keyClick(canvas, Qt.Key.Key_Return)
    qtbot.keyClicks(canvas, "cd")
    qtbot.keyClick(canvas, Qt.Key.Key_Backspace)
    typing = window.tool_controller.typing
    assert typing.draft.text == "ab\nc"
    assert len(typing.draft.paragraphs) == 2
    _commit(qtbot, canvas)
    assert canvas.document.layers[1].text.text == "ab\nc"


def test_ctrl_z_while_typing_is_local(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "ab")
    steps = len(canvas.history.names())
    qtbot.keyClick(canvas, Qt.Key.Key_Z, CTRL)
    typing = window.tool_controller.typing
    assert typing.active() and typing.draft.text == "a"
    assert len(canvas.history.names()) == steps


def test_click_on_text_edits_layer_one_step(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "Hello", 10.0, 40.0)
    _commit(qtbot, canvas)
    steps = len(canvas.history.names())
    drag(canvas, [(12.0, 35.0)])              # усередині першої літери
    typing = window.tool_controller.typing
    assert typing.active() and typing.index == 1
    qtbot.keyClick(canvas, Qt.Key.Key_End)
    qtbot.keyClicks(canvas, "!")
    # Шар оновлюється відразу, як у CS5
    assert canvas.document.layers[1].text.text == "Hello!"
    _commit(qtbot, canvas)
    assert len(canvas.history.names()) == steps + 1
    assert canvas.history.names()[-1] == "Редагування текстового шару"
    assert canvas.document.layers[1].name == "Hello!"
    window.toggle_undo()
    assert canvas.document.layers[1].text.text == "Hello"
    assert canvas.document.layers[1].name == "Hello"


def test_cancel_edit_restores_layer(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "Hi")
    _commit(qtbot, canvas)
    before = canvas.document.layers[1].pixels.copy()
    drag(canvas, [(12.0, 35.0)])
    qtbot.keyClicks(canvas, "xyz")
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)
    assert canvas.document.layers[1].text.text == "Hi"
    assert np.array_equal(canvas.document.layers[1].pixels, before)


def test_deleting_all_text_deletes_layer(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "Hi")
    _commit(qtbot, canvas)
    window.edit_type_layer(1)                 # усе виділено
    qtbot.keyClick(canvas, Qt.Key.Key_Delete)
    _commit(qtbot, canvas)
    assert len(canvas.document.layers) == 1
    window.toggle_undo()
    assert canvas.document.layers[1].text.text == "Hi"


def test_drag_makes_paragraph_text(window, qtbot):
    canvas = new_canvas(window, 200, 120)
    window.toolbox.select("type_horizontal")
    drag(canvas, [(10.0, 10.0), (60.0, 40.0), (110.0, 70.0)])
    typing = window.tool_controller.typing
    assert typing.active() and typing.draft.kind == tx.PARAGRAPH
    qtbot.keyClicks(canvas, "box")
    _commit(qtbot, canvas)
    content = canvas.document.layers[1].text
    assert content.kind == tx.PARAGRAPH
    # Розмір рамки — у пунктах (72 пт на дюйм)
    scale = 72.0 / canvas.document.resolution
    assert abs(content.box[0] - 100 * scale) < 1e-6
    assert abs(content.box[1] - 60 * scale) < 1e-6


def test_switching_tool_commits_typing(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "ok")
    window.toolbox.select("brush")
    assert not window.tool_controller.typing.active()
    assert canvas.document.layers[1].text.text == "ok"


def test_options_bar_changes_size_of_selection(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "abcd")
    qtbot.keyClick(canvas, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    qtbot.keyClick(canvas, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    window.type_option_changed("char", {"size": 30.0})
    draft = window.tool_controller.typing.draft
    assert draft.style_at(1).size == 12.0
    assert draft.style_at(4).size == 30.0
    _commit(qtbot, canvas)


def test_options_bar_without_typing_changes_whole_layer(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "abcd")
    _commit(qtbot, canvas)
    steps = len(canvas.history.names())
    window.type_option_changed("paragraph", {"alignment": tx.ALIGN_CENTER})
    window.type_option_changed("char", {"size": 20.0})
    content = canvas.document.layers[1].text
    assert content.paragraphs[0].alignment == tx.ALIGN_CENTER
    assert all(style.size == 20.0 for style in content.char_styles())
    assert len(canvas.history.names()) == steps + 2


def test_options_bar_panel_follows_typing(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    window.toolbox.select("type_horizontal")
    panel = window.options_bar.panels["type_horizontal"]
    # Панель може бути в схованій частині вузької смуги, тому дивимось isHidden()
    assert panel.commit.isHidden()
    drag(canvas, [(10.0, 40.0)])
    assert not panel.commit.isHidden() and not panel.cancel.isHidden()
    qtbot.keyClicks(canvas, "a")
    panel.commit.click()
    assert not window.tool_controller.typing.active()
    assert canvas.document.layers[1].text.text == "a"


def test_thumbnail_double_click_edits_with_all_selected(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "abc")
    _commit(qtbot, canvas)
    window.toolbox.select("move")
    window.layers_panel.type_edit_requested.emit(1)
    typing = window.tool_controller.typing
    assert window.toolbox.current.id == "type_horizontal"
    assert typing.active() and typing.selection() == (0, 3)
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)


def test_brush_on_type_layer_asks_to_rasterize(window, qtbot, monkeypatch):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "abc")
    _commit(qtbot, canvas)
    window.toolbox.select("brush")
    asked = []

    def cancel(*args, **kwargs):
        asked.append(args)
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(QMessageBox, "question", cancel)
    drag(canvas, [(5.0, 5.0), (30.0, 5.0)])
    assert asked and canvas.document.layers[1].is_text

    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Ok)
    drag(canvas, [(5.0, 5.0), (30.0, 5.0)])
    layer = canvas.document.layers[1]
    assert not layer.is_text and layer.pixels[5, 15, 3] > 0
    assert "Растрування тексту" in canvas.history.names()


def test_rasterize_type_menu_item(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    action = window.menu_actions["rasterize_type"]
    assert not action.isEnabled()
    _type_text(window, qtbot, canvas, "abc")
    _commit(qtbot, canvas)
    window.update_actions()
    assert action.isEnabled()
    action.trigger()
    assert not canvas.document.layers[1].is_text
    assert canvas.document.layers[1].pixels[..., 3].any()
    window.update_actions()
    assert not action.isEnabled()
    window.toggle_undo()
    assert canvas.document.layers[1].is_text


def test_type_layer_survives_pnx_round_trip(window, qtbot, tmp_path):
    from photonux.io import pnx

    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "PNX")
    _commit(qtbot, canvas)
    path = tmp_path / "t.pnx"
    pnx.save(canvas.document, path)
    loaded = pnx.load(path)
    assert loaded.layers[1].is_text and loaded.layers[1].text == canvas.document.layers[1].text


def test_mouse_move_without_press_keeps_state(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    window.toolbox.select("type_horizontal")
    mouse(canvas, "move", 50.0, 50.0)
    assert not window.tool_controller.typing.active()
