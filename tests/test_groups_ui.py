"""Тести груп шарів в інтерфейсі: палітра «Шари», меню «Шар», клавіші (етап 10)."""

from PySide6.QtCore import Qt

from photonux.core import groups as gr
from photonux.ui.new_dialog import NewDocumentParams


def new_doc(window, layers=3):
    canvas = window.create_document(NewDocumentParams(width=20, height=10))
    for _ in range(layers):
        window.new_layer()
    return canvas


def rows(window):
    panel = window.layers_panel
    return [panel.row_widget(r).name.text() for r in range(panel.list.count())]


def select_rows(window, *row_numbers):
    """Вибрати кілька рядків, як Ctrl+клік у палітрі."""
    panel = window.layers_panel
    panel.list.setCurrentRow(row_numbers[0])
    for r in row_numbers[1:]:
        panel.list.item(r).setSelected(True)


def test_ctrl_click_selects_several_layers(window):
    canvas = new_doc(window)
    select_rows(window, 0, 2)                   # «Шар 3» і «Шар 1»
    assert canvas.document.selected_indices() == [1, 3]


def test_ctrl_g_groups_selected_layers_and_panel_shows_tree(window):
    canvas = new_doc(window)
    select_rows(window, 0, 1)                   # «Шар 3», «Шар 2»
    window.group_layers()
    doc = canvas.document
    assert doc.layers[doc.active].is_group
    assert rows(window) == ["Група 1", "Шар 3", "Шар 2", "Шар 1", "Фон"]
    panel = window.layers_panel
    assert panel.row_widget(0).expand is not None
    assert canvas.history.names()[-1] == "Згрупувати шари"
    # Згорнути групу — її вміст зникає з палітри
    panel.row_widget(0).expand.click()
    assert rows(window) == ["Група 1", "Шар 1", "Фон"]
    window.toggle_undo()
    assert rows(window) == ["Шар 3", "Шар 2", "Шар 1", "Фон"]


def test_ungroup_shift_ctrl_g(window):
    canvas = new_doc(window, 2)
    window.group_layers()
    window.ungroup_layers()
    assert not any(l.is_group for l in canvas.document.layers)
    assert canvas.history.names()[-1] == "Розгрупувати шари"


def test_group_button_and_alt_dialog(window, monkeypatch):
    canvas = new_doc(window, 1)
    panel = window.layers_panel
    panel.group_button.click()
    doc = canvas.document
    assert doc.layers[doc.active].is_group
    assert doc.layers[doc.active].blend_mode == gr.PASS_THROUGH
    asked = []
    monkeypatch.setattr(window, "ask_new_group",
                        lambda name, title=None: asked.append(name) or
                        ("Мої шари", "normal", 0.5, {"color": "red"}))
    window.new_group_dialog()
    group = doc.layers[doc.active]
    assert asked == ["Група 2"]
    assert (group.name, group.blend_mode, group.opacity, group.color) == \
        ("Мої шари", "normal", 0.5, "red")


def test_pass_through_shown_in_blend_list_only_for_group(window):
    new_doc(window, 1)
    panel = window.layers_panel
    assert panel.blend.view().isRowHidden(0)
    window.new_group()
    assert not panel.blend.view().isRowHidden(0)
    assert panel.blend.currentData() == gr.PASS_THROUGH
    assert not panel.lock_transparency.isEnabled()


def test_delete_group_asks_like_cs5(window, monkeypatch):
    canvas = new_doc(window, 2)
    select_rows(window, 0, 1)
    window.group_layers()
    monkeypatch.setattr(window, "ask_delete_group", lambda name: None)
    window.delete_layer()
    assert len(canvas.document.layers) == 4          # «Скасувати»
    monkeypatch.setattr(window, "ask_delete_group", lambda name: "group")
    window.delete_layer()
    assert rows(window) == ["Шар 2", "Шар 1", "Фон"]
    window.toggle_undo()
    monkeypatch.setattr(window, "ask_delete_group", lambda name: "all")
    window.layers_panel.delete_button.click()
    assert rows(window) == ["Фон"]


def test_drop_layer_into_group(window):
    canvas = new_doc(window, 2)
    window.layers_panel.list.setCurrentRow(0)        # «Шар 2»
    window.group_layers()                            # Група 1 [Шар 2], Шар 1, Фон
    panel = window.layers_panel
    panel.list.setCurrentRow(2)                      # «Шар 1»
    panel.list.dropped.emit(0, "on")                 # на рядок групи
    doc = canvas.document
    assert [(l.name, l.depth) for l in doc.layers] == [
        ("Фон", 0), ("Шар 2", 1), ("Шар 1", 1), ("Група 1", 0)]
    assert rows(window) == ["Група 1", "Шар 1", "Шар 2", "Фон"]


def test_clipping_mask_menu_and_alt_click_border(window):
    canvas = new_doc(window, 2)
    doc = canvas.document
    window.clipping_mask()                           # «Шар 2» до «Шар 1»
    assert doc.layers[2].clipped
    assert window.menu_actions["clipping_mask"].text().replace("&", "") == \
        "Звільнити обтравлювальну маску"
    panel = window.layers_panel
    assert panel.row_widget(0).clip_arrow is not None
    assert panel.row_widget(1).name.font().underline()
    panel.list.border_alt_clicked.emit(0)            # Alt+клік по межі — звільнити
    assert not doc.layers[2].clipped


def test_merge_texts_follow_selection(window):
    new_doc(window, 2)
    action = window.menu_actions["merge_down"]
    window.update_actions()
    assert action.text().replace("&", "") == "Об'єднати з нижнім"
    select_rows(window, 0, 1)
    window.update_actions()
    assert action.text().replace("&", "") == "Об'єднати шари"
    window.group_layers()
    window.update_actions()
    assert action.text().replace("&", "") == "Об'єднати групу"
    assert window.menu_actions["duplicate_layer"].text().replace("&", "") == "Дублювати групу"


def test_group_blocks_pixel_tools_and_adjustments(window, monkeypatch):
    canvas = new_doc(window, 1)
    window.new_group()
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    # Корекції й фільтри з групою сірі, як у CS5
    assert not window.menu_actions["curves"].isEnabled()
    assert not window.menu_actions["apply_filter:gaussian_blur"].isEnabled()
    # На групі без маски малювати нікуди
    from photonux.core.brush import Stroke
    assert Stroke.blocked_reason(canvas.document, canvas.document.active) == "not_editable"
    canvas.document.selection = None
    window.select_all()
    window.layer_via_cut()
    assert errors   # «вміст шару не можна змінювати напряму»


def test_select_all_layers_and_hide_layers(window):
    canvas = new_doc(window, 2)
    window.select_all_layers()
    doc = canvas.document
    assert doc.selected_indices() == [1, 2]
    window.hide_layers()
    assert not doc.layers[1].visible and not doc.layers[2].visible
    assert canvas.history.names()[-1] == "Сховати шари"


def test_layer_properties_color(window, monkeypatch):
    canvas = new_doc(window, 1)
    monkeypatch.setattr(window, "ask_layer_properties",
                        lambda name, color, group: ("Небо", "blue"))
    window.layer_properties()
    layer = canvas.document.layers[1]
    assert (layer.name, layer.color) == ("Небо", "blue")
    assert "background" in window.layers_panel.row_widget(0).eye.styleSheet()


def test_new_layer_dialog_clip_option(window, monkeypatch):
    canvas = new_doc(window, 1)
    monkeypatch.setattr(window, "ask_new_layer",
                        lambda name: (name, "normal", 1.0, {"clip": True, "color": "none"}))
    window.new_adjustment_layer("invert")
    doc = canvas.document
    assert doc.layers[2].is_adjustment and doc.layers[2].clipped


def test_alt_brackets_skip_collapsed_groups(window):
    canvas = new_doc(window, 2)
    window.layers_panel.list.setCurrentRow(0)
    window.group_layers()                          # Фон, Шар 1, [Шар 2] Група 1
    doc = canvas.document
    doc.layers[3].expanded = False
    window.layers_panel.refresh()
    window.select_layer_step(-1)
    assert doc.layers[doc.active].name == "Шар 1"
    window.select_layer_step(1)
    assert doc.layers[doc.active].name == "Група 1"


def test_adjustments_panel_clip_button(window):
    canvas = new_doc(window, 1)
    window.new_adjustment_layer("invert", ask=False)
    panel = window.adjustments_panel
    doc = canvas.document
    assert panel.clip_button.isEnabled()
    panel.clip_button.click()
    assert doc.layers[2].clipped
    panel.clip_button.click()
    assert not doc.layers[2].clipped


def test_move_tool_moves_whole_group(window):
    canvas = new_doc(window, 2)
    doc = canvas.document
    doc.layers[1].pixels[2, 2] = (255, 0, 0, 255)
    doc.layers[2].pixels[3, 3] = (0, 255, 0, 255)
    select_rows(window, 0, 1)
    window.group_layers()
    window.toolbox.select("move")
    window.tool_controller.nudge(canvas, 1, 0)
    assert doc.layers[1].pixels[2, 3, 3] == 255 and doc.layers[2].pixels[3, 4, 3] == 255
