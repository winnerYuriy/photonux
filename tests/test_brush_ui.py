"""Палітри «Пензель» і «Набори пензлів», набори в «Пензель:», «Аерограф»."""

from PySide6.QtCore import Qt

from test_painting_ui import mouse, new_canvas  # тека tests — у sys.path (pytest)


def test_docks_are_tabs_next_to_history(window):
    assert window.brush_dock.windowTitle() == "Пензель"
    assert window.brush_presets_dock.windowTitle() == "Набори пензлів"
    tabs = window.tabifiedDockWidgets(window.history_dock)
    assert window.brush_dock in tabs and window.brush_presets_dock in tabs


def test_f5_menu_action(window):
    action = window.brush_panel_action
    assert action.shortcut().toString() == "F5"
    window.brush_dock.hide()
    action.trigger()
    assert window.brush_dock.isVisible()


def test_panels_follow_tool(window):
    window.toolbox.select("brush")
    assert window.brush_panel.isEnabled() and window.brush_presets_panel.isEnabled()
    window.toolbox.select("paint_bucket")
    assert not window.brush_panel.isEnabled()
    window.toolbox.select("eraser")
    assert window.brush_panel.isEnabled()
    eraser = window.options_bar.panels["eraser"]
    eraser.mode.setCurrentIndex(2)
    eraser.mode.activated.emit(2)        # «Блок»
    assert not window.brush_panel.isEnabled()


def test_choose_preset_sets_tool_brush(window):
    window.toolbox.select("brush")
    brush = window.tool_settings.brush
    brush.opacity = 0.4
    panel = window.brush_presets_panel
    panel.choose(13)                     # М'який круглий 45
    assert brush.size == 45 and brush.hardness == 0.0 and brush.opacity == 0.4
    assert window.options_bar.panels["brush"].picker.text() == "● 45"
    assert panel.size_row.spin.value() == 45
    panel.size_row.spin.setValue(70)
    assert brush.size == 70


def test_picker_popup_lists_presets(window):
    window.toolbox.select("brush")
    picker = window.options_bar.panels["brush"].picker
    assert picker.preset_list.count() == 24
    picker.preset_list.itemClicked.emit(picker.preset_list.item(5))   # Жорсткий круглий 19
    assert window.tool_settings.brush.size == 19
    assert picker.preset_list.item(5).toolTip() == "Жорсткий круглий 19"


def test_new_rename_delete_preset(window):
    window.toolbox.select("brush")
    panel = window.brush_presets_panel
    panel.ask_name = lambda name: name
    window.tool_settings.brush.size = 77
    panel.new_button.click()
    assert window.brush_presets[-1].name == "Пензель 1"
    assert window.brush_presets[-1].settings.size == 77
    assert panel.list.count() == 25
    panel.list.setCurrentRow(24)
    panel.ask_name = lambda name: "Мій"
    panel.rename_selected()
    assert window.brush_presets[-1].name == "Мій"
    panel.list.setCurrentRow(24)
    panel.trash.click()
    assert len(window.brush_presets) == 24


def test_preset_views(window):
    panel = window.brush_presets_panel
    for key in ("text_only", "small_thumbnail", "large_thumbnail", "small_list",
                "large_list", "stroke_thumbnail"):
        panel.set_view(key)
        assert panel.list.count() == 24
    panel.set_view("small_thumbnail")
    assert panel.list.item(0).text() == "1"
    panel.set_view("text_only")
    assert panel.list.item(0).text() == "Жорсткий круглий 1"


def test_reset_save_load_presets(window, tmp_path):
    panel = window.brush_presets_panel
    window.brush_presets.remove(0)
    panel.ask_confirm = lambda text: "replace"
    panel.reset_presets()
    assert len(window.brush_presets) == 24
    path = str(tmp_path / "b.pnxbrush")
    panel.ask_save_path = lambda: path
    panel.save_presets()
    panel.ask_open_path = lambda: path
    panel.load_presets(append=True)
    assert len(window.brush_presets) == 48


def test_presets_kept_between_runs(window, qtbot):
    from photonux.core.brush import BrushSettings
    from photonux.ui.main_window import MainWindow

    window.brush_presets.add("Збережений", BrushSettings(size=33))
    again = MainWindow()
    qtbot.addWidget(again)
    assert again.brush_presets[-1].name == "Збережений"


def test_brush_panel_edits_settings(window):
    window.toolbox.select("brush")
    panel = window.brush_panel
    brush = window.tool_settings.brush
    panel.angle_spin.setValue(45)
    panel.round_spin.setValue(50)
    assert brush.angle == 45 and brush.roundness == 0.5
    panel.spacing_row.spin.setValue(100)
    assert brush.spacing == 1.0
    # Зміна параметра розділу вмикає його прапорець, як у CS5
    panel.show_section("shape")
    row = next(r for r, path, _k in panel._sliders if path == "size_dynamic.jitter")
    row.spin.setValue(30)
    assert brush.size_dynamic.jitter == 0.3 and brush.shape_dynamics
    shape_item = panel.sections.item(1)
    assert shape_item.checkState() == Qt.CheckState.Checked
    shape_item.setCheckState(Qt.CheckState.Unchecked)
    assert not brush.shape_dynamics
    wet = panel.sections.item(8)
    wet.setCheckState(Qt.CheckState.Checked)
    assert brush.wet_edges
    assert not panel.sections.item(3).flags() & Qt.ItemFlag.ItemIsEnabled   # «Текстура» вимкнена
    assert not panel.preview.pixmap().isNull()


def test_brush_panel_new_preset(window):
    window.toolbox.select("brush")
    window.brush_panel.ask_name = lambda name: "З палітри"
    window.brush_panel.new_button.click()
    assert window.brush_presets[-1].name == "З палітри"


def test_airbrush_button_and_buildup(window, qtbot):
    canvas = new_canvas(window)
    window.new_layer()
    window.toolbox.select("brush")
    options = window.options_bar.panels["brush"]
    options.airbrush.setChecked(True)
    brush = window.tool_settings.brush
    assert brush.airbrush
    brush.flow, brush.hardness, brush.size = 0.05, 0.0, 30
    window.brush_panel.refresh()
    assert window.brush_panel.sections.item(9).checkState() == Qt.CheckState.Checked
    mouse(canvas, "press", 50.5, 30.5)
    layer = canvas.document.layers[1]
    first = int(layer.pixels[30, 50, 3])
    # Миша стоїть — фарба накопичується за таймером
    qtbot.waitUntil(lambda: int(layer.pixels[30, 50, 3]) > first + 20, timeout=5000)
    mouse(canvas, "release", 50.5, 30.5)
    assert not window.tool_controller.airbrush_timer.isActive()
