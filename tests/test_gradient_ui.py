"""Інструмент «Градієнт» і «Редактор градієнтів» в інтерфейсі (етап 12а)."""

import numpy as np
from PySide6.QtCore import QPoint, Qt

from photonux.core import gradient as gr
from photonux.core.gradient_presets import GradientLibrary
from photonux.ui.gradient_widgets import GradientBar, GradientEditor, GradientPicker
from tests.test_painting_ui import drag, new_canvas


def test_gradient_tool_drag_is_one_step(window):
    canvas = new_canvas(window, 100, 20)
    window.toolbox.select("gradient")
    window.colors.set_foreground((0, 0, 0))
    window.colors.set_background((255, 255, 255))
    steps = len(canvas.history.names())
    drag(canvas, [(0.0, 10.0), (50.0, 10.0), (100.0, 10.0)])
    row = canvas.document.layers[0].pixels[10, :, 0].astype(int)
    assert row[1] < 10 and row[-2] > 245
    assert len(canvas.history.names()) == steps + 1
    assert canvas.history.names()[-1] == "Градієнт"
    window.toggle_undo()
    assert (canvas.document.layers[0].pixels[..., :3] == 255).all()


def test_click_without_drag_does_nothing(window):
    canvas = new_canvas(window)
    window.toolbox.select("gradient")
    steps = len(canvas.history.names())
    drag(canvas, [(10.0, 10.0)])
    assert len(canvas.history.names()) == steps


def test_gradient_on_mask_is_gray(window):
    canvas = new_canvas(window, 100, 20)
    window.new_layer()
    window.layers_panel.mask_button.click()
    window.colors.set_foreground((255, 0, 0))
    window.colors.set_background((0, 0, 255))
    window.toolbox.select("gradient")
    drag(canvas, [(0.0, 10.0), (100.0, 10.0)])
    layer = canvas.document.layers[1]
    assert layer.mask[10, 1] == 76 and abs(int(layer.mask[10, 98]) - 29) <= 2


def test_options_bar_changes_settings(window):
    window.toolbox.select("gradient")
    panel = window.options_bar.panels["gradient"]
    panel.type_buttons["radial"].click()
    assert window.tool_settings.gradient.kind == "radial"
    panel.reverse.setChecked(True)
    assert window.tool_settings.gradient.reverse
    picker = panel.picker
    picker.presets.chosen.emit(window.gradient_library.gradients[2].copy())
    assert window.tool_settings.gradient.gradient.name == window.gradient_library.gradients[2].name


def test_alt_with_gradient_samples_color(window):
    canvas = new_canvas(window)
    canvas.document.layers[0].pixels[:] = (10, 200, 30, 255)
    window.toolbox.select("gradient")
    drag(canvas, [(5.0, 5.0)], Qt.KeyboardModifier.AltModifier)
    assert tuple(window.colors.foreground) == (10, 200, 30)


def test_bar_add_move_delete_stops(qtbot):
    bar = GradientBar()
    qtbot.addWidget(bar)
    bar.resize(400, 70)
    bar.show()
    g = gr.two_color("x", (0, 0, 0), (255, 255, 255))
    g.smoothness = 0.0
    bar.set_gradient(g)
    bottom = bar._bar().bottom() + 8
    qtbot.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(int(bar._x(0.3)), int(bottom)))
    assert len(bar.gradient.colors) == 3
    added = bar.gradient.colors[-1]
    assert abs(added.color[0] - 77) <= 3 and bar.selection == ("color", 2)
    bar.delete_stop("color", 2)
    assert len(bar.gradient.colors) == 2
    bar.delete_stop("color", 0)          # менше двох точок не буває
    assert len(bar.gradient.colors) == 2


def test_editor_new_and_noise(qtbot):
    lib = GradientLibrary()
    count = len(lib.gradients)
    editor = GradientEditor(lib, lib.gradients[3])
    qtbot.addWidget(editor)
    seen = []
    editor.changed.connect(seen.append)
    editor.smoothness.setValue(40)
    assert editor.gradient.smoothness == 0.4 and seen
    editor.name.setText("Мій")
    editor._new()
    assert len(lib.gradients) == count + 1 and lib.gradients[-1].name == "Мій"
    editor.kind.setCurrentIndex(1)
    editor._kind_changed(1)
    assert editor.gradient.kind == gr.NOISE and editor.pages.currentIndex() == 1
    editor.channel_rows[0][2].setValue(30)
    assert editor.gradient.noise.maximum[0] == 30


def test_picker_shows_reverse(qtbot):
    lib = GradientLibrary()
    picker = GradientPicker(lib)
    qtbot.addWidget(picker)
    picker.set_gradient(gr.two_color("x", (0, 0, 0), (255, 255, 255)))
    image = picker.swatch.icon().pixmap(picker.swatch.iconSize()).toImage()
    left = image.pixelColor(2, 5).red()
    picker.reverse = True
    picker.refresh()
    image = picker.swatch.icon().pixmap(picker.swatch.iconSize()).toImage()
    assert image.pixelColor(2, 5).red() > left
    assert np.isfinite(left)
