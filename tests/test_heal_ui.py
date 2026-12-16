"""Група J в інтерфейсі (етап 9а): відновлювальний пензель, точковий пензель,
латка, червоні очі, панель параметрів."""

import numpy as np
from PySide6.QtCore import Qt
from test_painting_ui import drag, mouse, new_canvas

from photonux.core.selection import Selection


def spotted(window, w=120, h=80):
    """«Фон»: сірий з дрібним шумом і червона пляма 10×10 у (80…90, 30…40)."""
    canvas = new_canvas(window, w, h)
    layer = canvas.document.layers[0]
    rng = np.random.default_rng(3)
    layer.pixels[..., :3] = np.clip(120 + rng.integers(-10, 11, (h, w, 1)), 0, 255)
    layer.pixels[30:40, 80:90, :3] = (250, 20, 20)
    layer.touch()
    return canvas, layer


def no_spot(layer):
    return np.abs(layer.pixels[32:38, 82:88, :3].astype(int) - 120).max() < 40


def test_j_key_selects_group_and_shift_cycles(window):
    window.toolbox.handle_key("J")
    assert window.toolbox.current.id == "spot_healing"
    window.toolbox.handle_key("J", shift=True)
    assert window.toolbox.current.id == "healing_brush"


def test_healing_brush_without_source_shows_message(window, monkeypatch):
    canvas, layer = spotted(window)
    window.toolbox.select("healing_brush")
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    drag(canvas, [(85.5, 35.5)])
    assert errors and "відновлювальним" in errors[0]


def test_healing_brush_alt_click_and_stroke_heals(window):
    canvas, layer = spotted(window)
    window.toolbox.select("healing_brush")
    window.tool_settings.healing_brush.size = 24
    window.tool_settings.healing_brush.hardness = 1.0
    mouse(canvas, "press", 25.5, 35.5, Qt.KeyboardModifier.AltModifier)
    mouse(canvas, "release", 25.5, 35.5, Qt.KeyboardModifier.AltModifier)
    assert window.tool_settings.clone_sources.active.is_set
    drag(canvas, [(85.5, 35.5)])
    assert no_spot(layer)
    assert canvas.history.names()[-1] == "Відновлювальний пензель"
    window.toggle_undo()
    assert tuple(layer.pixels[35, 85, :3]) == (250, 20, 20)


def test_healing_brush_on_empty_layer_with_all_layers(window):
    """Як у CS5: лагодимо на новому порожньому шарі, «Зразок: Усі шари»."""
    canvas, background = spotted(window)
    window.new_layer()
    window.toolbox.select("healing_brush")
    window.tool_settings.healing_sample = "all"
    window.tool_settings.healing_brush.size = 24
    window.tool_settings.healing_brush.hardness = 1.0
    mouse(canvas, "press", 25.5, 35.5, Qt.KeyboardModifier.AltModifier)
    mouse(canvas, "release", 25.5, 35.5, Qt.KeyboardModifier.AltModifier)
    drag(canvas, [(85.5, 35.5)])
    top = canvas.document.layers[1]
    assert top.pixels[35, 85, 3] == 255
    assert np.abs(top.pixels[35, 85, :3].astype(int) - 120).max() < 40
    assert tuple(background.pixels[35, 85, :3]) == (250, 20, 20)   # «Фон» не змінено


def test_spot_healing_stroke(window):
    canvas, layer = spotted(window)
    window.toolbox.select("spot_healing")
    window.tool_settings.spot_healing.size = 20
    window.tool_settings.spot_healing.hardness = 1.0
    drag(canvas, [(85.5, 35.5)])
    assert no_spot(layer)
    assert canvas.history.names()[-1] == "Точковий відновлювальний пензель"


def test_patch_lasso_then_drag_source(window):
    canvas, layer = spotted(window)
    window.toolbox.select("patch")
    # Без виділення латка обводить, як ласо
    drag(canvas, [(77.5, 27.5), (93.5, 27.5), (93.5, 43.5), (77.5, 43.5), (77.5, 27.5)])
    assert canvas.document.selection is not None
    # Тягнемо зсередини на чисте місце — «Джерело»
    drag(canvas, [(85.5, 35.5), (60.5, 35.5), (35.5, 35.5)])
    assert no_spot(layer)
    assert canvas.history.names()[-1] == "Латка"
    assert canvas.document.selection is not None


def test_patch_destination(window):
    canvas, layer = spotted(window)
    doc = canvas.document
    doc.selection = Selection.rect(78, 28, 14, 14, doc.width, doc.height)
    canvas.selection_changed()
    window.toolbox.select("patch")
    window.options_bar.panels["patch"].modes["destination"].setChecked(True)
    assert window.tool_settings.patch_mode == "destination"
    drag(canvas, [(85.5, 35.5), (35.5, 35.5)])
    assert layer.pixels[35, 35, 0] > 170                      # пляма тепер і тут
    assert tuple(layer.pixels[35, 85, :3]) == (250, 20, 20)   # і лишилась на місці


def test_red_eye_click(window):
    canvas = new_canvas(window, 60, 60)
    layer = canvas.document.layers[0]
    layer.pixels[..., :3] = (200, 170, 150)
    ys, xs = np.mgrid[0:60, 0:60]
    layer.pixels[np.hypot(xs - 30, ys - 30) < 5, :3] = (220, 30, 30)
    layer.touch()
    window.toolbox.select("red_eye")
    drag(canvas, [(30.5, 30.5)])
    r, g, b = (int(v) for v in layer.pixels[30, 30, :3])
    assert r < 90 and abs(r - g) < 30
    assert canvas.history.names()[-1] == "Червоні очі"


def test_options_panels(window):
    bar = window.options_bar.panels
    spot = bar["spot_healing"]
    assert spot.types["proximity"].isChecked()
    assert not spot.types["content_aware"].isEnabled()     # етап 9в
    spot.types["texture"].setChecked(True)
    assert window.tool_settings.spot_type == "texture"
    spot.sample_all.setChecked(True)
    assert window.tool_settings.spot_sample_all
    healing = bar["healing_brush"]
    assert healing.sampled.isChecked() and not healing.pattern.isEnabled()
    assert not healing.aligned.isChecked()
    healing.aligned.setChecked(True)
    assert window.tool_settings.healing_aligned
    modes = [healing.mode.itemData(i) for i in range(healing.mode.count())]
    assert modes == ["normal", "replace", "multiply", "screen", "darken", "lighten",
                     "color", "luminosity"]
    red = bar["red_eye"]
    assert red.pupil.value() == 50 and red.darken.value() == 50
    red.darken.spin.setValue(80)
    assert window.tool_settings.red_eye_darken == 80


def test_brackets_change_healing_size(window):
    window.toolbox.select("healing_brush")
    before = window.tool_settings.healing_brush.size
    assert window.tool_settings.change_size("healing_brush", True)
    assert window.tool_settings.healing_brush.size > before
