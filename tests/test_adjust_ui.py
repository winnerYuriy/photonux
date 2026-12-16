"""Тести діалогів «Криві» й «Рівні»: перегляд, «Так», «Скасувати», піпетки, набори."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from photonux.core import adjust as aj
from photonux.core.selection import Selection
from test_painting_ui import mouse, new_canvas


def gray_canvas(window, value=100):
    canvas = new_canvas(window)
    layer = canvas.document.layers[0]
    layer.pixels[..., :3] = value
    layer.touch()
    return canvas, layer


def test_curves_preview_does_not_change_pixels_until_ok(window):
    canvas, layer = gray_canvas(window)
    dialog = window.curves()
    dialog.graph.add_point(100, 200)
    assert canvas.document_item.renderer.preview is not None
    tile = canvas.document_item.renderer.tile(0, 0, 0)
    assert tile[0, 0, 0] == 200
    assert layer.pixels[0, 0, 0] == 100
    dialog.accept()
    assert layer.pixels[0, 0, 0] == 200
    assert canvas.history.names()[-1] == "Криві"
    assert canvas.document_item.renderer.preview is None
    window.toggle_undo()
    assert layer.pixels[0, 0, 0] == 100


def test_cancel_changes_nothing(window):
    canvas, layer = gray_canvas(window)
    steps = len(canvas.history.names())
    dialog = window.curves()
    dialog.graph.add_point(100, 200)
    dialog.reject()
    assert layer.pixels[0, 0, 0] == 100 and len(canvas.history.names()) == steps
    assert canvas.document_item.renderer.preview is None
    assert window.adjust_dialog is None


def test_preview_checkbox(window):
    canvas, _ = gray_canvas(window)
    dialog = window.curves()
    dialog.graph.add_point(100, 200)
    dialog.preview_check.setChecked(False)
    assert canvas.document_item.renderer.preview is None
    dialog.preview_check.setChecked(True)
    assert canvas.document_item.renderer.preview is not None
    dialog.reject()


def test_fields_move_selected_point(window):
    gray_canvas(window)
    dialog = window.curves()
    dialog.graph.add_point(100)
    dialog.output.setValue(30)
    assert (100, 30) in dialog.settings.points["rgb"]
    assert dialog.preset.currentData() == "custom"
    dialog.reject()


def test_alt_ctrl_m_opens_with_last_settings(window):
    gray_canvas(window)
    dialog = window.curves()
    dialog.graph.add_point(100, 150)
    dialog.accept()
    dialog = window.curves(last=True)
    assert (100, 150) in dialog.settings.points["rgb"]
    dialog.reject()
    dialog = window.curves()
    assert dialog.settings.points["rgb"] == [(0, 0), (255, 255)]
    dialog.reject()


def test_eyedropper_clicked_on_image(window):
    canvas, layer = gray_canvas(window)
    layer.pixels[:, :50, :3] = (40, 50, 60)
    layer.touch()
    dialog = window.curves()
    dialog.eyedropper_buttons["black"].click()
    mouse(canvas, "press", 10.5, 10.5)
    mouse(canvas, "release", 10.5, 10.5)
    dialog.accept()
    assert tuple(layer.pixels[10, 10, :3]) == (0, 0, 0)


def test_ctrl_click_on_image_adds_point(window):
    canvas, _ = gray_canvas(window, 90)
    dialog = window.curves()
    mouse(canvas, "press", 10.5, 10.5, Qt.KeyboardModifier.ControlModifier)
    mouse(canvas, "release", 10.5, 10.5, Qt.KeyboardModifier.ControlModifier)
    assert any(x == 90 for x, _ in dialog.settings.points["rgb"])
    dialog.reject()


def test_other_window_parts_ignore_clicks_while_open(window):
    canvas, _ = gray_canvas(window)
    window.toolbox.select("brush")
    dialog = window.curves()
    mouse(canvas, "press", 30.5, 30.5)
    mouse(canvas, "release", 30.5, 30.5)
    assert canvas.history.names()[-1] != "Пензель"
    dialog.reject()


def test_curves_on_selection_and_mask(window):
    canvas, layer = gray_canvas(window)
    canvas.document.selection = Selection.rect(0, 0, 10, 10, 100, 60)
    dialog = window.curves()
    dialog.graph.add_point(100, 200)
    dialog.accept()
    assert layer.pixels[5, 5, 0] == 200 and layer.pixels[30, 50, 0] == 100
    canvas.document.selection = None
    window.new_layer()
    window.layers_panel.mask_button.click()
    dialog = window.curves()
    assert dialog.channel.count() == 1    # на масці — лише «Сірий»
    dialog.graph.set_points([(0, 0), (255, 128)])
    dialog.settings_changed()
    dialog.accept()
    assert (canvas.document.layers[1].mask == 128).all()


def test_locked_layer_shows_message(window, monkeypatch):
    canvas, layer = gray_canvas(window)
    layer.lock_all = True
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    assert window.curves() is None and errors


def test_pencil_and_smooth(window):
    gray_canvas(window)
    dialog = window.curves()
    dialog.pencil_mode.click()
    assert dialog.smooth_button.isEnabled()
    dialog.settings.pencil["rgb"] = np.zeros(256)
    dialog.smooth()
    dialog.points_mode.click()
    assert dialog.settings.pencil["rgb"] is None
    assert len(dialog.settings.points["rgb"]) == 9
    dialog.reject()


def test_builtin_preset(window):
    canvas, layer = gray_canvas(window)
    dialog = window.curves()
    index = dialog.preset.findData("builtin:4")   # «Негатив»
    dialog.preset.setCurrentIndex(index)
    dialog._preset_chosen(index)
    dialog.accept()
    assert layer.pixels[0, 0, 0] == 155


def test_save_and_load_preset(window, tmp_path, monkeypatch):
    monkeypatch.setattr("photonux.ui.adjust_dialog.presets_dir", lambda kind: str(tmp_path))
    gray_canvas(window)
    dialog = window.curves()
    dialog.graph.add_point(100, 160)
    monkeypatch.setattr("photonux.ui.adjust_dialog.QFileDialog.getSaveFileName",
                        lambda *a, **k: (str(tmp_path / "Мій"), ""))
    dialog.save_preset()
    assert (tmp_path / "Мій.acv").exists()
    assert dialog.preset.currentText() == "Мій"
    dialog.reject()
    dialog = window.curves()
    dialog.load_preset(str(tmp_path / "Мій.acv"))
    assert (100, 160) in dialog.settings.points["rgb"]
    dialog.reject()


def test_alt_channel_shortcuts(window):
    gray_canvas(window)
    dialog = window.curves()
    dialog._set_channel(2)
    assert dialog.graph.channel == "g"
    dialog.reject()


def test_levels_dialog(window):
    canvas, layer = gray_canvas(window, 128)
    dialog = window.levels()
    dialog.in_black.setValue(28)
    dialog.in_white.setValue(228)
    tile = canvas.document_item.renderer.tile(0, 0, 0)
    assert tile[0, 0, 0] == 128
    dialog.gamma.setValue(2.0)
    assert dialog.input_bar.handles[1][0] < 128
    dialog.out_white.setValue(200)
    dialog.accept()
    expected = aj.LevelsChannel(28, 228, 2.0, 0, 200).lut()[128]
    assert layer.pixels[0, 0, 0] == expected
    assert canvas.history.names()[-1] == "Рівні"


def test_levels_auto_and_options(window, monkeypatch):
    canvas = new_canvas(window)
    layer = canvas.document.layers[0]
    layer.pixels[..., :3] = np.linspace(60, 180, 100).astype(np.uint8)[None, :, None]
    layer.touch()
    dialog = window.levels()
    dialog.auto()
    assert 58 <= dialog.settings.channels["r"].in_black <= 62
    assert dialog.settings.channels["r"].in_white >= 178
    dialog.accept()
    assert layer.pixels[0, 0, 0] < 5 and layer.pixels[0, 99, 0] > 250


def test_levels_bar_drag(window):
    canvas, _ = gray_canvas(window)
    dialog = window.levels()
    dialog._input_moved(0, 40.0)
    dialog._input_moved(1, 120.0)
    assert dialog.settings.channels["rgb"].in_black == 40
    assert dialog.settings.channels["rgb"].gamma != 1.0
    dialog.reject()


def test_auto_options_dialog_changes_algorithm(window, monkeypatch):
    from photonux.ui.adjust_dialog import AutoOptionsDialog
    dialog = AutoOptionsDialog(window.auto_options, lambda c: None)
    dialog.mono.setChecked(True)
    dialog.clip_shadows.setValue(0.5)
    options = dialog.result_options()
    assert options.algorithm == aj.AUTO_MONOCHROMATIC and options.clip_shadows == 0.5


def test_menu_and_keys(window):
    gray_canvas(window)
    assert window.menu_actions["curves"].shortcut().toString() == "Ctrl+M"
    assert window.menu_actions["levels"].shortcut().toString() == "Ctrl+L"
    window.menu_actions["curves"].trigger()
    assert window.adjust_dialog is not None
    window.adjust_dialog.reject()
    QApplication.processEvents()
