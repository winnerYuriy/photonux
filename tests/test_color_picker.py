"""Тести діалогу вибору кольору й палітри «Колір»."""

import pytest

from photonux.ui.color_picker import ColorPickerDialog, ColorState, field_image, strip_image


def test_state_keeps_hue_for_grey():
    s = ColorState((255, 0, 0))
    s.set(h=200.0)
    s.set(s=0.0)
    assert s.get("h") == pytest.approx(200)
    assert s.rgb8() == (255, 255, 255)


def test_field_and_strip_images():
    s = ColorState((255, 0, 0))
    img = field_image("h", s)
    assert img.width() == 256
    # у режимі H: справа вгорі — повна насиченість і яскравість (чистий червоний)
    assert img.pixelColor(255, 0).name() == "#ff0000"
    assert img.pixelColor(0, 0).name() == "#ffffff"
    assert img.pixelColor(0, 255).name() == "#000000"
    strip = strip_image("h", s)
    assert strip.pixelColor(5, 0).name() == "#ff0000"


def test_dialog_fields(qtbot):
    d = ColorPickerDialog((255, 0, 0), "Вибір кольору")
    qtbot.addWidget(d)
    assert d.spins["h"].value() == 0 and d.spins["s"].value() == 100
    assert d.hex.text() == "ff0000"
    d.spins["g"].setValue(128)
    assert d.color() == (255, 128, 0)
    assert d.hex.text() == "ff8000"
    d.hex.setText("#336699")
    d.hex.editingFinished.emit()
    assert d.color() == (51, 102, 153)
    assert d.spins["r"].value() == 51


def test_dialog_field_click_and_modes(qtbot):
    d = ColorPickerDialog((0, 0, 0), "Вибір кольору")
    qtbot.addWidget(d)
    d.radios["h"].setChecked(True)
    d._strip_picked(0.0)          # угорі смуги H = 360° (червоний)
    d._field_picked(1.0, 0.0)     # S=100, B=100
    assert d.color() == (255, 0, 0)
    d.radios["r"].setChecked(True)
    d._field_picked(0.0, 0.0)     # режим R: x — синій (0), y — зелений (255)
    assert d.color() == (255, 255, 0)


def test_web_colors_snap(qtbot):
    d = ColorPickerDialog((250, 10, 130), "Вибір кольору")
    qtbot.addWidget(d)
    d.web_only.setChecked(True)
    assert d.color() == (255, 0, 153)


def test_click_on_swatch_opens_picker(window, monkeypatch):
    asked = []
    monkeypatch.setattr(window, "ask_color", lambda color, title: asked.append(color) or (1, 2, 3))
    window.toolbox_widget.swatches.pick_requested.emit(True)
    assert window.colors.foreground == (1, 2, 3)
    window.toolbox_widget.swatches.pick_requested.emit(False)
    assert window.colors.background == (1, 2, 3)
    assert asked == [(0, 0, 0), (255, 255, 255)]


def test_color_panel_sliders_and_spectrum(window):
    panel = window.color_panel
    panel.spins[0].setValue(200)
    assert window.colors.foreground == (200, 0, 0)
    panel.sliders[1].moved.emit(100)
    assert window.colors.foreground == (200, 100, 0)
    window.colors.set_foreground((1, 2, 3))
    assert [s.value() for s in panel.spins] == [1, 2, 3]
    panel._square_clicked(False)   # перейти до фонового
    panel.spins[2].setValue(0)
    assert window.colors.background == (255, 255, 0)
    panel.spectrum.resize(200, 36)
    panel.spectrum.picked.emit(panel.spectrum.color_at(0, 18))
    assert window.colors.background == (255, 0, 0)


def test_color_panel_second_click_opens_picker(window, monkeypatch):
    monkeypatch.setattr(window, "ask_color", lambda color, title: (9, 9, 9))
    window.color_panel._square_clicked(True)
    assert window.colors.foreground == (9, 9, 9)


def test_add_to_swatches(qtbot):
    from photonux.core.swatches import SwatchList

    swatches = SwatchList([])
    d = ColorPickerDialog((10, 20, 30), "Вибір кольору", swatches=swatches)
    qtbot.addWidget(d)
    names = []
    d.ask_name = lambda name: names.append(name) or "Мій колір"
    d.add_swatch_button.click()
    assert names == ["Зразок 1"]
    assert swatches[0].name == "Мій колір" and swatches[0].rgb == (10, 20, 30)
    d.ask_name = lambda name: None  # «Скасувати»
    d.add_swatch_button.click()
    assert len(swatches) == 1


def test_add_to_swatches_disabled_without_palette(qtbot):
    d = ColorPickerDialog((0, 0, 0), "Вибір кольору")
    qtbot.addWidget(d)
    assert not d.add_swatch_button.isEnabled()


def test_color_libraries(qtbot):
    d = ColorPickerDialog((250, 100, 70), "Вибір кольору")
    qtbot.addWidget(d)
    d.show()
    assert not d.libraries_shown()
    d.libraries_button.click()
    assert d.libraries_shown() and d.picker_page.isHidden()
    assert d.libraries_button.text() == "Палітра кольорів"
    # Найближчий колір книги CSS до (250, 100, 70) — tomato
    assert d.book_list.currentItem().text() == "tomato"
    assert d.color() == (255, 99, 71)
    d.book_list.keyboardSearch("navy")
    assert d.color() == (0, 0, 128)
    d.book_combo.setCurrentIndex(2)      # «Відтінки сірого»
    assert d.book_list.count() == 101
    d.book_strip.picked.emit(100)
    assert d.color() == (0, 0, 0)
    d.libraries_button.click()           # «Палітра кольорів» — назад
    assert not d.libraries_shown()
    assert d.hex.text() == "000000"
