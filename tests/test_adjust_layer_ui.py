"""Тести палітри «Коригування», меню «Шар → Новий коригувальний шар» і кнопки в «Шарах»."""

import numpy as np
from PySide6.QtCore import Qt

from photonux.core import adjust as aj
from photonux.core.selection import SelectCommand, Selection
from test_adjust_ui import gray_canvas
from test_painting_ui import mouse


def panel(window):
    return window.adjustments_panel


def make_curves_layer(window):
    window.new_adjustment_layer("curves", ask=False)
    return panel(window).dialog


def commit_now(window):
    panel(window).flush()


def test_panel_button_creates_layer_and_shows_settings(window):
    canvas, base = gray_canvas(window)
    p = panel(window)
    assert not p.editing()
    p.kind_buttons["curves"].click()
    doc = canvas.document
    assert len(doc.layers) == 2 and doc.layers[1].is_adjustment
    assert doc.layers[1].name == "Криві 1"
    assert canvas.history.names()[-1] == "Новий шар «Криві»"
    assert p.editing() and p.dialog is not None
    assert p.title.text() == "Криві"
    # Кнопок корекцій, яких ще немає, натиснути не можна
    assert not p.kind_buttons["exposure"].isEnabled()


def test_change_shows_at_once_and_goes_to_history_after_pause(window, qtbot):
    canvas, base = gray_canvas(window)
    dialog = make_curves_layer(window)
    steps = len(canvas.history.names())
    dialog.graph.add_point(100, 200)
    tile = canvas.document_item.renderer.tile(0, 0, 0)
    assert tile[0, 0, 0] == 200
    assert base.pixels[0, 0, 0] == 100  # пікселі нижнього шару не змінюються
    assert len(canvas.history.names()) == steps
    qtbot.waitUntil(lambda: len(canvas.history.names()) == steps + 1, timeout=3000)
    assert canvas.history.names()[-1] == "Змінити шар «Криві»"


def test_undo_writes_pending_change_first(window):
    canvas, _ = gray_canvas(window)
    dialog = make_curves_layer(window)
    dialog.graph.add_point(100, 200)
    window.toggle_undo()   # спершу крок «Змінити…», потім його скасування
    layer = canvas.document.layers[1]
    assert layer.is_adjustment
    assert layer.adjustment.settings.points["rgb"] == [(0, 0), (255, 255)]
    p = panel(window)
    assert p.dialog.settings.points["rgb"] == [(0, 0), (255, 255)]
    window.toggle_undo()   # Ctrl+Z ще раз — повернути
    assert (100, 200) in canvas.document.layers[1].adjustment.settings.points["rgb"]
    assert (100, 200) in p.dialog.settings.points["rgb"]


def test_history_jump_and_new_action_flush(window):
    canvas, _ = gray_canvas(window)
    dialog = make_curves_layer(window)
    dialog.graph.add_point(100, 200)
    window.select_all()  # інша дія — зміна шару стає окремим кроком перед нею
    names = canvas.history.names()
    assert names[-2:] == ["Змінити шар «Криві»", "Виділити все"]
    canvas.history.jump_to(len(names) - 3)
    assert canvas.document.layers[1].adjustment.settings.points["rgb"] == [(0, 0), (255, 255)]


def test_selecting_layers_switches_panel(window):
    canvas, _ = gray_canvas(window)
    make_curves_layer(window)
    p = panel(window)
    window.layers_panel.select_layer(0)
    assert not p.editing() and p.dialog is None
    window.layers_panel.select_layer(1)
    assert p.editing() and p.dialog is not None


def test_back_button_and_return(window):
    gray_canvas(window)
    make_curves_layer(window)
    p = panel(window)
    p.back_button.click()
    assert not p.editing() and p.back_button.isEnabled()
    p.back_button.click()
    assert p.editing()


def test_menu_asks_new_layer_dialog(window):
    canvas, _ = gray_canvas(window)
    asked = []

    def ask(name):
        asked.append(name)
        return "Мій шар", "multiply", 0.5

    window.ask_new_layer = ask
    window.menu_actions["new_adjustment_layer:levels"].trigger()
    layer = canvas.document.layers[1]
    assert asked == ["Рівні 1"]
    assert (layer.name, layer.blend_mode, layer.opacity) == ("Мій шар", "multiply", 0.5)
    assert layer.adjustment.kind == "levels"
    assert window.adjustments_dock.isVisible()


def test_menu_cancel_creates_nothing(window):
    canvas, _ = gray_canvas(window)
    window.ask_new_layer = lambda name: None
    window.menu_actions["new_adjustment_layer:curves"].trigger()
    assert len(canvas.document.layers) == 1


def test_new_layer_dialog_values(window):
    from photonux.ui.new_layer_dialog import NewLayerDialog

    dialog = NewLayerDialog("Криві 1", window)
    assert dialog.name.text() == "Криві 1"
    assert dialog.clip.isEnabled()          # обтравлювальні маски є з етапу 10
    dialog.name.setText("Тест")
    dialog.mode.setCurrentIndex(dialog.mode.findData("screen"))
    dialog.opacity.setValue(40)
    assert dialog.values() == ("Тест", "screen", 0.4)


def test_layers_panel_button_menu(window):
    canvas, _ = gray_canvas(window)
    menu = window.layers_panel.adjustment_button.menu()
    actions = {a.objectName(): a for a in menu.actions() if a.objectName()}
    assert not actions["new_adj_exposure"].isEnabled()
    actions["new_adj_hue_saturation"].trigger()
    layer = canvas.document.layers[1]
    assert layer.adjustment.kind == "hue_saturation"
    assert panel(window).title.text() == "Відтінок/насиченість"


def test_layer_row_shows_kind_icon_and_double_click_opens_panel(window, qtbot):
    gray_canvas(window)
    make_curves_layer(window)
    p = panel(window)
    p.back_button.click()
    window.adjustments_dock.hide()
    row = window.layers_panel.row_widget(0)
    assert row.adjustment
    qtbot.mouseDClick(row.thumb, Qt.MouseButton.LeftButton)
    assert window.adjustments_dock.isVisible()
    assert p.editing()
    assert row.editor is None   # подвійний клік по значку не перейменовує шар


def test_thumb_click_keeps_mask_target(window):
    canvas, _ = gray_canvas(window)
    make_curves_layer(window)
    window.layers_panel.set_target(1, False)
    assert canvas.document.layers[1].edit_mask


def test_selection_becomes_mask_and_is_dropped(window):
    canvas, _ = gray_canvas(window)
    doc = canvas.document
    canvas.history.push(SelectCommand("Виділення", Selection.rect(0, 0, 10, 10,
                                                                  doc.width, doc.height)))
    make_curves_layer(window)
    layer = doc.layers[1]
    assert layer.mask[5, 5] == 255 and layer.mask[50, 50] == 0
    assert doc.selection is None


def test_reset_previous_and_visibility_buttons(window):
    canvas, _ = gray_canvas(window)
    dialog = make_curves_layer(window)
    dialog.graph.add_point(100, 200)
    commit_now(window)
    p = panel(window)
    layer = canvas.document.layers[1]
    p.previous_button.pressed.emit()
    assert layer.adjustment.settings.points["rgb"] == [(0, 0), (255, 255)]
    p.previous_button.released.emit()
    assert (100, 200) in layer.adjustment.settings.points["rgb"]
    p.reset_button.click()
    assert p.dialog.settings.points["rgb"] == [(0, 0), (255, 255)]
    commit_now(window)
    assert canvas.document.layers[1].adjustment.settings.points["rgb"] == [(0, 0), (255, 255)]
    p.eye_button.click()
    assert not canvas.document.layers[1].visible


def test_delete_button(window):
    canvas, _ = gray_canvas(window)
    make_curves_layer(window)
    panel(window).delete_button.click()
    assert len(canvas.document.layers) == 1
    assert not panel(window).editing()


def test_preset_in_list_creates_layer_with_it(window):
    canvas, _ = gray_canvas(window)
    tree = panel(window).presets_tree
    group = next(tree.topLevelItem(i) for i in range(tree.topLevelItemCount())
                 if tree.topLevelItem(i).text(0) == "Набори кривих")
    item = group.child(0)
    panel(window)._preset_clicked(item, 0)
    layer = canvas.document.layers[1]
    assert layer.adjustment.kind == "curves"
    assert layer.adjustment.settings.points == aj.CURVES_PRESETS[0][1].points


def test_eyedropper_samples_image_below(window):
    canvas, base = gray_canvas(window)
    base.pixels[:, :50, :3] = (40, 50, 60)
    base.touch()
    dialog = make_curves_layer(window)
    dialog.eyedropper_buttons["black"].click()
    mouse(canvas, "press", 10.5, 10.5)
    mouse(canvas, "release", 10.5, 10.5)
    tile = canvas.document_item.renderer.tile(0, 0, 0)
    assert tuple(tile[10, 10, :3]) == (0, 0, 0)
    assert tuple(base.pixels[10, 10, :3]) == (40, 50, 60)


def test_canvas_clicks_paint_mask_when_no_eyedropper(window):
    canvas, base = gray_canvas(window)
    make_curves_layer(window)
    window.toolbox.select("brush")
    window.colors.set_foreground((0, 0, 0))
    mouse(canvas, "press", 20.5, 20.5)
    mouse(canvas, "release", 20.5, 20.5)
    layer = canvas.document.layers[1]
    assert layer.mask[20, 20] < 255
    assert np.all(base.pixels[..., :3] == 100)


def test_invert_layer_has_no_settings(window):
    canvas, _ = gray_canvas(window)
    window.new_adjustment_layer("invert", ask=False)
    p = panel(window)
    assert p.editing() and p.dialog is None
    assert not p.reset_button.isEnabled()
    tile = canvas.document_item.renderer.tile(0, 0, 0)
    assert tile[0, 0, 0] == 155


def test_image_adjustment_on_adjustment_layer_changes_mask(window):
    canvas, _ = gray_canvas(window)
    make_curves_layer(window)
    window.invert()
    layer = canvas.document.layers[1]
    assert layer.mask[0, 0] == 0


def test_layer_menu_items(window):
    gray_canvas(window)
    window.update_actions()
    assert not window.menu_actions["layer_content_options"].isEnabled()
    make_curves_layer(window)
    window.update_actions()
    assert window.menu_actions["layer_content_options"].isEnabled()
    assert not window.menu_actions["mask_apply"].isEnabled()
