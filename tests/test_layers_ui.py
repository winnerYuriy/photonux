"""Тести палітри «Шари» та меню «Шар»."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence

from photonux.core.blend import IMPLEMENTED
from photonux.ui.new_dialog import NewDocumentParams


def names_in_panel(window):
    panel = window.layers_panel
    return [panel.row_widget(r).name.text() for r in range(panel.list.count())]


def new_doc(window):
    return window.create_document(NewDocumentParams(width=20, height=10))


def test_panel_lists_layers_top_first(window):
    new_doc(window)
    window.new_layer()
    window.new_layer()
    assert names_in_panel(window) == ["Шар 2", "Шар 1", "Фон"]
    assert window.layers_panel.list.currentRow() == 0


def test_new_layer_undo(window):
    canvas = new_doc(window)
    window.new_layer()
    assert len(canvas.document.layers) == 2
    assert canvas.history.names()[-1] == "Новий шар"
    window.toggle_undo()
    assert names_in_panel(window) == ["Фон"]


def test_click_row_selects_layer_without_history_step(window):
    canvas = new_doc(window)
    window.new_layer()
    steps = len(canvas.history.steps)
    window.layers_panel.list.setCurrentRow(1)
    assert canvas.document.active == 0
    assert len(canvas.history.steps) == steps


def test_eye_hides_layer(window):
    canvas = new_doc(window)
    window.new_layer()
    window.layers_panel.row_widget(0).eye.click()
    assert not canvas.document.layers[1].visible
    assert canvas.history.names()[-1] == "Сховати шар"


def test_opacity_field_one_step(window):
    canvas = new_doc(window)
    window.new_layer()
    window.layers_panel.opacity.setValue(40)
    assert canvas.document.layers[1].opacity == 0.4
    assert canvas.history.names()[-1] == "Зміна непрозорості"


def test_slider_drag_is_one_history_step(window):
    canvas = new_doc(window)
    window.new_layer()
    panel = window.layers_panel
    steps = len(canvas.history.steps)
    panel._slider_pressed()
    for v in (90, 70, 50, 30):
        panel._slider_moved(v)
    assert len(canvas.history.steps) == steps
    panel._slider_released()
    assert len(canvas.history.steps) == steps + 1
    assert canvas.document.layers[1].opacity == 0.3
    window.toggle_undo()
    assert canvas.document.layers[1].opacity == 1.0


def test_background_controls_disabled(window):
    new_doc(window)
    panel = window.layers_panel
    assert not panel.opacity.isEnabled()
    assert not panel.blend.isEnabled()
    assert not panel.delete_button.isEnabled()


def test_blend_list_has_twelve_enabled_modes(window):
    combo = window.layers_panel.blend
    model = combo.model()
    view = combo.view()
    # «Пропускати» (рядок 0) — лише для груп; для шару він схований
    assert combo.itemData(0) == "pass_through" and view.isRowHidden(0)
    enabled = [combo.itemData(i) for i in range(1, combo.count())
               if combo.itemData(i) and model.item(i).isEnabled()]
    assert enabled == IMPLEMENTED
    assert combo.itemText(1) == "Звичайний"


def test_choose_blend_mode(window):
    canvas = new_doc(window)
    window.new_layer()
    combo = window.layers_panel.blend
    combo.activated.emit(combo.findData("multiply"))
    assert canvas.document.layers[1].blend_mode == "multiply"
    assert canvas.history.names()[-1] == "Зміна режиму"


def test_double_click_background_makes_layer_0(window):
    canvas = new_doc(window)
    panel = window.layers_panel
    panel.list.itemDoubleClicked.emit(panel.list.item(0))
    assert names_in_panel(window) == ["Шар 0"]
    assert not canvas.document.layers[0].is_background


def test_rename_layer(window):
    canvas = new_doc(window)
    window.new_layer()
    panel = window.layers_panel
    panel.list.itemDoubleClicked.emit(panel.list.item(0))
    row = panel.row_widget(0)
    row.editor.setText("Небо")
    row.editor.editingFinished.emit()
    assert canvas.document.layers[1].name == "Небо"
    assert canvas.history.names()[-1] == "Перейменувати шар"


def test_drag_reorder_moves_layer(window):
    canvas = new_doc(window)
    window.new_layer()
    window.new_layer()
    window.layers_panel.list.moved.emit(0, 1)  # «Шар 2» нижче «Шар 1»
    assert names_in_panel(window) == ["Шар 1", "Шар 2", "Фон"]
    window.layers_panel.list.moved.emit(0, 2)  # нижче фону не можна
    assert names_in_panel(window) == ["Шар 1", "Шар 2", "Фон"]
    assert canvas.history.names()[-1] == "Порядок шарів"


def test_arrange_and_select_shortcuts(window):
    canvas = new_doc(window)
    for _ in range(3):
        window.new_layer()
    window.send_to_back()
    assert names_in_panel(window) == ["Шар 2", "Шар 1", "Шар 3", "Фон"]
    window.bring_to_front()
    assert names_in_panel(window) == ["Шар 3", "Шар 2", "Шар 1", "Фон"]
    window.send_backward()
    assert names_in_panel(window)[1] == "Шар 3"
    window.bring_forward()
    assert names_in_panel(window)[0] == "Шар 3"
    window.select_layer_step(-1)
    assert canvas.document.active == 2
    window.select_layer_step(-5)
    assert canvas.document.active == 0


def test_layer_menu_shortcuts(window):
    actions = window.menu_actions
    assert actions["new_layer"].shortcut() == QKeySequence("Shift+Ctrl+N")
    assert actions["layer_via_copy"].shortcut() == QKeySequence("Ctrl+J")
    assert actions["merge_down"].shortcut() == QKeySequence("Ctrl+E")
    assert actions["merge_visible"].shortcut() == QKeySequence("Shift+Ctrl+E")
    assert actions["bring_forward"].shortcut() == QKeySequence("Ctrl+]")
    assert actions["send_to_back"].shortcut() == QKeySequence("Shift+Ctrl+[")


def test_layer_menu_disables_impossible_items(window):
    new_doc(window)
    window.update_actions()
    assert not window.menu_actions["merge_down"].isEnabled()
    assert not window.menu_actions["delete_layer"].isEnabled()
    assert window.menu_actions["new_layer"].isEnabled()
    # Як у CS5: сірий пункт лишається сірим і для гарячої клавіші, доки стан не зміниться
    window.new_layer()
    assert window.menu_actions["merge_down"].isEnabled()


def test_ctrl_j_merge_flatten(window):
    canvas = new_doc(window)
    window.layer_via_copy()
    assert names_in_panel(window) == ["Фон копія", "Фон"]
    window.merge_down()
    assert names_in_panel(window) == ["Фон"]
    window.new_layer()
    window.flatten_image()
    assert names_in_panel(window) == ["Фон"]
    assert canvas.history.names()[-1] == "Звести зображення"


def test_digit_keys_set_opacity_except_paint_tools(window):
    canvas = new_doc(window)
    window.new_layer()
    window.opacity_from_digit(5)
    assert canvas.document.layers[1].opacity == 0.5
    window.opacity_from_digit(0)
    assert canvas.document.layers[1].opacity == 1.0
    window.toolbox.handle_key("B", False)
    window.opacity_from_digit(3)
    assert canvas.document.layers[1].opacity == 1.0


def test_switching_tabs_switches_panel(window):
    new_doc(window)
    window.new_layer()
    new_doc(window)
    assert names_in_panel(window) == ["Фон"]
    window.tabs.setCurrentIndex(0)
    assert names_in_panel(window) == ["Шар 1", "Фон"]


def test_no_document_panel_disabled(window):
    assert window.layers_panel.list.count() == 0
    assert not window.layers_panel.new_button.isEnabled()
    window.new_layer()  # без документа нічого не відбувається
