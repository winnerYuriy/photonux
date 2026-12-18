"""Палітри «Символ» і «Абзац» та клавіші форматування тексту (етап 14а)."""

from PySide6.QtCore import Qt

from photonux.core import text as tx
from test_painting_ui import drag, new_canvas
from test_type_tool_ui import _commit, _type_text

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier


def _select_last(qtbot, canvas, count):
    for _ in range(count):
        qtbot.keyClick(canvas, Qt.Key.Key_Left, SHIFT)


def _show_panels(window):
    window.toggle_type_panels()
    assert window.character_dock.isVisible() and window.paragraph_dock.isVisible()


def test_panels_hidden_by_default_and_in_window_menu(window):
    assert not window.character_dock.isVisible()
    assert not window.paragraph_dock.isVisible()
    texts = [a.text() for a in window.menuBar().actions()[-2].menu().actions()]
    assert "Символ" in texts and "Абзац" in texts


def test_options_bar_button_toggles_panels(window):
    window.toolbox.select("type_horizontal")
    panel = window.options_bar.panels["type_horizontal"]
    assert panel.panels.isEnabled()
    panel.panels.click()
    assert window.character_dock.isVisible()
    panel.panels.click()
    assert not window.character_dock.isVisible()
    assert not window.paragraph_dock.isVisible()


def test_reset_workspace_hides_type_panels(window):
    _show_panels(window)
    window.reset_workspace()
    assert not window.character_dock.isVisible()


def test_character_panel_sets_style_for_new_text(window, qtbot):
    _show_panels(window)
    panel = window.character_panel
    panel.v_scale.setText("150")
    panel.v_scale.editingFinished.emit()
    assert window.tool_settings.type_style.v_scale == 150.0
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "ab")
    _commit(qtbot, canvas)
    assert canvas.document.layers[1].text.style_at(1).v_scale == 150.0


def test_character_panel_changes_selection_while_typing(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _show_panels(window)
    _type_text(window, qtbot, canvas, "abcd")
    _select_last(qtbot, canvas, 2)
    panel = window.character_panel
    panel.toggles["faux_bold"].click()
    panel.tracking.setEditText("50")
    panel.tracking.lineEdit().editingFinished.emit()
    draft = window.tool_controller.typing.draft
    assert not draft.style_at(1).faux_bold and draft.style_at(4).faux_bold
    assert draft.style_at(4).tracking == 50 and draft.style_at(1).tracking == 0
    _commit(qtbot, canvas)


def test_mixed_values_show_empty_field(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _show_panels(window)
    _type_text(window, qtbot, canvas, "abcd")
    _select_last(qtbot, canvas, 2)
    window.type_option_changed("char", {"size": 30.0})
    qtbot.keyClick(canvas, Qt.Key.Key_A, CTRL)
    assert window.character_panel.size.currentText() == ""
    assert window.character_panel.family.currentText() != ""
    _commit(qtbot, canvas)
    # Вибраний шар без набору: теж кілька кеглів — поле порожнє
    window.update_actions()
    assert window.character_panel.size.currentText() == ""


def test_paragraph_panel_whole_layer_and_point_justify(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _show_panels(window)
    _type_text(window, qtbot, canvas, "ab")
    _commit(qtbot, canvas)
    window.update_actions()
    panel = window.paragraph_panel
    # Точковий текст: «за шириною» сірі, як у CS5
    assert not panel.align_buttons[tx.JUSTIFY_ALL].isEnabled()
    steps = len(canvas.history.names())
    panel.align_buttons[tx.ALIGN_RIGHT].click()
    panel.fields["indent_left"].setText("12")
    panel.fields["indent_left"].editingFinished.emit()
    paragraph = canvas.document.layers[1].text.paragraphs[0]
    assert paragraph.alignment == tx.ALIGN_RIGHT and paragraph.indent_left == 12.0
    assert len(canvas.history.names()) == steps + 2
    assert panel.align_buttons[tx.ALIGN_RIGHT].isChecked()


def test_paragraph_text_enables_justify(window, qtbot):
    canvas = new_canvas(window, 200, 120)
    _show_panels(window)
    window.toolbox.select("type_horizontal")
    drag(canvas, [(10.0, 10.0), (110.0, 70.0)])
    panel = window.paragraph_panel
    assert panel.align_buttons[tx.JUSTIFY_LEFT].isEnabled()
    panel.align_buttons[tx.JUSTIFY_LEFT].click()
    assert window.tool_controller.typing.draft.paragraphs[0].alignment == tx.JUSTIFY_LEFT
    assert not panel.hyphenate.isEnabled()
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)


def test_size_shortcuts(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "ab")
    qtbot.keyClick(canvas, Qt.Key.Key_A, CTRL)
    qtbot.keyClick(canvas, Qt.Key.Key_Greater, CTRL | SHIFT)
    draft = window.tool_controller.typing.draft
    assert draft.style_at(1).size == 14.0
    qtbot.keyClick(canvas, Qt.Key.Key_Less, CTRL | SHIFT | ALT)
    assert draft.style_at(1).size == 4.0
    # Курсор і виділення лишаються, «Історія» — без змін до завершення
    assert window.tool_controller.typing.selection() == (0, 2)


def test_style_and_alignment_shortcuts(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "ab")
    qtbot.keyClick(canvas, Qt.Key.Key_A, CTRL)
    typing = window.tool_controller.typing
    qtbot.keyClick(canvas, Qt.Key.Key_B, CTRL | SHIFT)
    assert typing.draft.style_at(1).faux_bold
    qtbot.keyClick(canvas, Qt.Key.Key_B, CTRL | SHIFT)
    assert not typing.draft.style_at(1).faux_bold
    qtbot.keyClick(canvas, Qt.Key.Key_K, CTRL | SHIFT)
    assert typing.draft.style_at(1).all_caps
    qtbot.keyClick(canvas, Qt.Key.Key_Plus, CTRL | SHIFT)
    assert typing.draft.style_at(1).position == tx.POSITION_SUPER
    qtbot.keyClick(canvas, Qt.Key.Key_C, CTRL | SHIFT)
    assert typing.draft.paragraphs[0].alignment == tx.ALIGN_CENTER
    # Shift+Ctrl+C під час набору — не «Скопіювати злиті дані»
    assert typing.active()
    _commit(qtbot, canvas)
    assert canvas.document.layers[1].text.style_at(1).all_caps


def test_kerning_tracking_leading_shortcuts(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "abc")
    typing = window.tool_controller.typing
    qtbot.keyClick(canvas, Qt.Key.Key_Left)                 # курсор між «b» і «c»
    qtbot.keyClick(canvas, Qt.Key.Key_Right, ALT)
    assert typing.draft.char_styles()[1].kerning == 20
    assert typing.cursor == 2                               # курсор не зрушив
    qtbot.keyClick(canvas, Qt.Key.Key_Left, ALT | CTRL)
    assert typing.draft.char_styles()[1].kerning == -80
    qtbot.keyClick(canvas, Qt.Key.Key_A, CTRL)
    qtbot.keyClick(canvas, Qt.Key.Key_Right, ALT)
    assert all(st.tracking == 20 for st in typing.draft.char_styles())
    qtbot.keyClick(canvas, Qt.Key.Key_Down, ALT)            # інтерліньяж: «Авто» 14,4 → 16,4
    assert abs(typing.draft.style_at(1).leading - 16.4) < 1e-9
    qtbot.keyClick(canvas, Qt.Key.Key_A, CTRL | SHIFT | ALT)
    assert typing.draft.style_at(1).leading is None
    qtbot.keyClick(canvas, Qt.Key.Key_Up, ALT | SHIFT)
    assert typing.draft.style_at(1).baseline_shift == 2.0
    qtbot.keyClick(canvas, Qt.Key.Key_Q, CTRL | SHIFT)
    assert typing.draft.style_at(1).tracking == 0
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)


def test_shortcut_without_selection_sets_typing_style(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _type_text(window, qtbot, canvas, "a")
    qtbot.keyClick(canvas, Qt.Key.Key_Greater, CTRL | SHIFT)
    qtbot.keyClicks(canvas, "b")
    draft = window.tool_controller.typing.draft
    assert draft.style_at(1).size == 12.0 and draft.style_at(2).size == 14.0
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)


def test_panel_follows_cursor(window, qtbot):
    canvas = new_canvas(window, 200, 80)
    _show_panels(window)
    _type_text(window, qtbot, canvas, "ab")
    qtbot.keyClick(canvas, Qt.Key.Key_Left, SHIFT)
    qtbot.keyClick(canvas, Qt.Key.Key_Greater, CTRL | SHIFT)
    assert window.character_panel.size.currentText().startswith("14")
    qtbot.keyClick(canvas, Qt.Key.Key_Home)
    qtbot.keyClick(canvas, Qt.Key.Key_Right)
    assert window.character_panel.size.currentText().startswith("12")
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)
