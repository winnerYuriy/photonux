"""Тести штампа в інтерфейсі: Alt+клік, мазок, повідомлення, палітра «Джерело клонування»."""

from PySide6.QtCore import Qt
from test_painting_ui import drag, mouse, new_canvas


def photo(window, w=100, h=60):
    """Документ: «Фон» — ліва половина червона, права біла."""
    canvas = new_canvas(window, w, h)
    layer = canvas.document.layers[0]
    layer.pixels[:, : w // 2] = (255, 0, 0, 255)
    layer.touch()
    window.toolbox.select("clone_stamp")
    window.tool_settings.clone_stamp.hardness = 1.0
    window.tool_settings.clone_stamp.size = 9
    return canvas, layer


def test_without_source_shows_message(window, monkeypatch):
    canvas, layer = photo(window)
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    drag(canvas, [(75.5, 30.5)])
    assert errors and "Alt" in errors[0]
    assert tuple(layer.pixels[30, 75]) == (255, 255, 255, 255)


def test_alt_click_sets_source_and_stroke_clones(window):
    canvas, layer = photo(window)
    mouse(canvas, "press", 20.5, 30.5, Qt.KeyboardModifier.AltModifier)
    mouse(canvas, "release", 20.5, 30.5, Qt.KeyboardModifier.AltModifier)
    src = window.tool_settings.clone_sources.active
    assert src.is_set and (src.x, src.y) == (20.5, 30.5)
    assert "1" in window.clone_panel.source_label.text()
    drag(canvas, [(75.5, 30.5), (80.5, 30.5)])
    assert tuple(layer.pixels[30, 78]) == (255, 0, 0, 255)
    assert canvas.history.names()[-1] == "Штамп"
    # Зсув після мазка з «Вирівн.» видно в палітрі
    assert window.clone_panel.offset_x.value() == 55
    window.toggle_undo()
    assert tuple(layer.pixels[30, 78]) == (255, 255, 255, 255)


def test_panel_offset_moves_where_clone_takes_pixels(window):
    canvas, layer = photo(window)
    mouse(canvas, "press", 20.5, 30.5, Qt.KeyboardModifier.AltModifier)
    mouse(canvas, "release", 20.5, 30.5, Qt.KeyboardModifier.AltModifier)
    window.clone_panel.offset_x.setValue(30)     # джерело на 30 px лівіше мазка
    drag(canvas, [(75.5, 30.5)])                 # бере з x=45 — червоне
    assert tuple(layer.pixels[30, 75]) == (255, 0, 0, 255)


def test_second_source_button_keeps_own_point(window):
    canvas, _ = photo(window)
    mouse(canvas, "press", 20.5, 30.5, Qt.KeyboardModifier.AltModifier)
    mouse(canvas, "release", 20.5, 30.5, Qt.KeyboardModifier.AltModifier)
    window.clone_panel.source_buttons[1].click()
    sources = window.tool_settings.clone_sources
    assert sources.current == 1 and not sources.active.is_set
    window.clone_panel.source_buttons[0].click()
    assert sources.active.is_set


def test_linked_scale_and_reset(window):
    panel = window.clone_panel
    panel.scale_w.setValue(50.0)
    src = window.tool_settings.clone_sources.active
    assert src.scale_w == src.scale_h == 0.5
    assert panel.scale_h.value() == 50.0
    panel.angle.setValue(15.0)
    panel.reset.click()
    assert (src.scale_w, src.scale_h, src.angle) == (1.0, 1.0, 0.0)


def test_overlay_options_change_settings(window):
    panel = window.clone_panel
    s = window.tool_settings
    panel.show_overlay.setChecked(False)
    panel.overlay_opacity.setValue(40)
    panel.auto_hide.setChecked(True)
    assert not s.clone_overlay and s.clone_overlay_opacity == 0.4 and s.clone_overlay_auto_hide


def test_options_button_toggles_clone_panel(window):
    window.show()
    window.toolbox.select("clone_stamp")
    window.history_dock.raise_()
    window.options_bar.panels["clone_stamp"].source_button.click()
    assert window.clone_dock.isVisible()


def test_overlay_draws_without_errors(window):
    canvas, _ = photo(window)
    window.show()
    mouse(canvas, "press", 20.5, 30.5, Qt.KeyboardModifier.AltModifier)
    mouse(canvas, "release", 20.5, 30.5, Qt.KeyboardModifier.AltModifier)
    mouse(canvas, "move", 70.5, 30.5)
    canvas.viewport().repaint()
    window.tool_settings.clone_overlay_clipped = False
    window.tool_settings.clone_overlay_invert = True
    window.tool_settings.clone_overlay_mode = "difference"
    canvas.viewport().repaint()


def test_options_button_toggles_brush_panel(window):
    window.show()
    window.toolbox.select("clone_stamp")
    window.history_dock.raise_()
    window.options_bar.panels["clone_stamp"].brush_button.click()
    assert window.brush_dock.isVisible()


def test_digits_and_brackets_change_clone_stamp(window):
    window.toolbox.select("clone_stamp")
    window.opacity_from_digit(4)
    assert window.tool_settings.clone_stamp.opacity == 0.4
    assert window.options_bar.panels["clone_stamp"].opacity.value() == 40
    size = window.tool_settings.clone_stamp.size
    window.change_brush_size(True)
    assert window.tool_settings.clone_stamp.size > size
