"""Тести «Яскравість/контраст», «Відтінок/насиченість», «Інверсія», «Знебарвити», «Авто…»."""

import numpy as np
from PySide6.QtCore import Qt

from photonux.core import hue_sat as hs
from test_painting_ui import mouse, new_canvas


def colored(window, color=(200, 60, 40)):
    canvas = new_canvas(window)
    layer = canvas.document.layers[0]
    layer.pixels[..., :3] = color
    layer.touch()
    return canvas, layer


def test_brightness_contrast_dialog(window):
    canvas, layer = colored(window, (100, 100, 100))
    dialog = window.brightness_contrast()
    assert not dialog.preset.isVisible() and not dialog.auto_button.isVisible()
    dialog.brightness.spin.setValue(60)
    assert canvas.document_item.renderer.tile(0, 0, 0)[0, 0, 0] > 100
    assert layer.pixels[0, 0, 0] == 100
    dialog.accept()
    assert layer.pixels[0, 0, 0] > 100
    assert canvas.history.names()[-1] == "Яскравість/контраст"


def test_brightness_legacy(window):
    canvas, layer = colored(window, (100, 100, 100))
    dialog = window.brightness_contrast()
    dialog.legacy.setChecked(True)
    dialog.brightness.spin.setValue(30)
    dialog.accept()
    assert layer.pixels[0, 0, 0] == 130


def test_hue_saturation_master(window):
    canvas, layer = colored(window, (255, 0, 0))
    dialog = window.hue_saturation()
    dialog.hue.spin.setValue(120)
    assert tuple(canvas.document_item.renderer.tile(0, 0, 0)[0, 0, :3]) == (0, 255, 0)
    dialog.accept()
    assert tuple(layer.pixels[0, 0, :3]) == (0, 255, 0)
    assert canvas.history.names()[-1] == "Відтінок/насиченість"
    window.toggle_undo()
    assert tuple(layer.pixels[0, 0, :3]) == (255, 0, 0)


def test_hue_saturation_range_and_bar(window):
    canvas, layer = colored(window, (40, 60, 220))
    layer.pixels[:, :50, :3] = (220, 40, 40)
    layer.touch()
    dialog = window.hue_saturation()
    dialog._set_edit(hs.BLUES)
    assert dialog.picks["sample"].isEnabled() and dialog.bar.range is not None
    dialog.saturation.spin.setValue(-100)
    dialog.accept()
    blue, red = layer.pixels[0, 80], layer.pixels[0, 10]
    assert blue[0] == blue[1] == blue[2]
    assert tuple(red[:3]) == (220, 40, 40)


def test_hue_eyedropper_sets_range(window):
    canvas, layer = colored(window, (40, 220, 220))   # блакитний, 180°
    dialog = window.hue_saturation()
    dialog._set_edit(hs.REDS)
    dialog.picks["sample"].click()
    mouse(canvas, "press", 10.5, 10.5)
    mouse(canvas, "release", 10.5, 10.5)
    r = dialog.settings.ranges[hs.REDS].range
    assert r.weights(np.array([180.0], np.float32))[0] == 1
    dialog.reject()


def test_on_image_tool_drags_saturation(window):
    canvas, layer = colored(window, (40, 60, 220))
    dialog = window.hue_saturation()
    dialog.on_image.setChecked(True)
    mouse(canvas, "press", 10.5, 10.5)
    mouse(canvas, "move", 40.5, 10.5)
    mouse(canvas, "release", 40.5, 10.5)
    assert dialog.edit_index == hs.BLUES
    assert dialog.settings.ranges[hs.BLUES].saturation > 0
    dialog.reject()


def test_colorize(window):
    canvas, layer = colored(window, (128, 128, 128))
    dialog = window.hue_saturation()
    dialog.colorize.setChecked(True)
    assert not dialog.edit.isEnabled()
    assert dialog.hue.spin.maximum() == 360
    dialog.hue.spin.setValue(0)
    dialog.saturation.spin.setValue(80)
    dialog.accept()
    px = layer.pixels[0, 0]
    assert px[0] > px[1] and px[1] == px[2]


def test_hue_preset_and_save(window, tmp_path, monkeypatch):
    monkeypatch.setattr("photonux.ui.adjust_dialog.presets_dir", lambda kind: str(tmp_path))
    colored(window)
    dialog = window.hue_saturation()
    index = dialog.preset.findData("builtin:2")     # «Сепія»
    dialog.preset.setCurrentIndex(index)
    dialog._preset_chosen(index)
    assert dialog.settings.colorize and dialog.colorize.isChecked()
    monkeypatch.setattr("photonux.ui.adjust_dialog.QFileDialog.getSaveFileName",
                        lambda *a, **k: (str(tmp_path / "Сепія2"), ""))
    dialog.save_preset()
    assert (tmp_path / "Сепія2.phs").exists()
    dialog.reject()


def test_alt_ctrl_u_last(window):
    colored(window)
    dialog = window.hue_saturation()
    dialog.saturation.spin.setValue(-30)
    dialog.accept()
    dialog = window.hue_saturation(last=True)
    assert dialog.settings.master.saturation == -30
    dialog.reject()


def test_invert_and_desaturate(window):
    canvas, layer = colored(window, (200, 60, 40))
    window.menu_actions["invert"].trigger()
    assert tuple(layer.pixels[0, 0, :3]) == (55, 195, 215)
    assert canvas.history.names()[-1] == "Інвертувати"
    window.menu_actions["desaturate"].trigger()
    px = layer.pixels[0, 0]
    assert px[0] == px[1] == px[2] == 135
    assert canvas.history.names()[-1] == "Знебарвити"


def test_invert_on_mask(window):
    canvas, _ = colored(window)
    window.new_layer()
    window.layers_panel.mask_button.click()
    window.invert()
    assert (canvas.document.layers[1].mask == 0).all()


def test_auto_menu_items(window):
    canvas = new_canvas(window)
    layer = canvas.document.layers[0]
    layer.pixels[..., :3] = np.linspace(60, 180, 100).astype(np.uint8)[None, :, None]
    layer.touch()
    window.menu_actions["auto_contrast"].trigger()
    assert layer.pixels[0, 0, 0] < 5 and layer.pixels[0, 99, 0] > 250
    assert canvas.history.names()[-1] == "Автоконтраст"
    assert window.menu_actions["auto_tone"].shortcut().toString() == "Ctrl+Shift+L"
    assert window.menu_actions["auto_color"].shortcut().toString() == "Ctrl+Shift+B"


def test_adjustments_menu_order(window):
    menu = window.menu_actions["curves"].parent()
    texts = [a.text().replace("&", "") for a in menu.actions() if not a.isSeparator()]
    assert texts[:4] == ["Яскравість/контраст...", "Рівні...", "Криві...", "Експозиція..."]
    assert "Інверсія" in texts and "Знебарвити" in texts
    assert window.menu_actions["hue_saturation"].shortcut().toString() == "Ctrl+U"


def test_dialog_keeps_mask_preview_on_mask(window):
    canvas, _ = colored(window)
    window.new_layer()
    window.layers_panel.mask_button.click()
    dialog = window.hue_saturation()
    dialog.lightness.spin.setValue(-50)
    assert dialog.make_preview().target == "mask"
    dialog.accept()
    assert (canvas.document.layers[1].mask < 255).all()


def test_ctrl_click_on_image_with_on_image_tool_changes_hue(window):
    canvas, _ = colored(window, (40, 60, 220))
    dialog = window.hue_saturation()
    dialog.on_image.setChecked(True)
    mouse(canvas, "press", 10.5, 10.5, Qt.KeyboardModifier.ControlModifier)
    mouse(canvas, "move", 30.5, 10.5, Qt.KeyboardModifier.ControlModifier)
    mouse(canvas, "release", 30.5, 10.5, Qt.KeyboardModifier.ControlModifier)
    assert dialog.settings.ranges[hs.BLUES].hue > 0
    dialog.reject()
