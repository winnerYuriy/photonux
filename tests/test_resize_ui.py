"""Тести діалогів «Розмір зображення» і «Розмір полотна»."""

import pytest

from photonux.core import resize as rs
from photonux.ui.image_size_dialog import CanvasSizeDialog, ImageSizeDialog
from test_painting_ui import new_canvas


def run_dialog(window, monkeypatch, setup):
    """Підмінити показ діалогу: setup(dialog) заповнює поля, далі «Так»."""
    seen = {}

    def fake_exec(dialog):
        seen["dialog"] = dialog
        setup(dialog)
        return True

    monkeypatch.setattr(window, "exec_dialog", fake_exec)
    return seen


def test_image_size_pixels_constrained(window, monkeypatch):
    canvas = new_canvas(window, 100, 60)
    run_dialog(window, monkeypatch, lambda d: d.px_width.setValue(50))
    window.image_size()
    doc = canvas.document
    assert (doc.width, doc.height) == (50, 30)
    assert doc.layers[0].pixels.shape[:2] == (30, 50)
    assert canvas.history.names()[-1] == "Розмір зображення"
    canvas.history.undo()
    assert (doc.width, doc.height) == (100, 60)


def test_image_size_unconstrained_and_method(window, monkeypatch):
    canvas = new_canvas(window, 100, 60)

    def setup(d):
        d.constrain.setChecked(False)
        d.method.setCurrentIndex(d.method.findData(rs.NEAREST))
        d.px_height.setValue(20)
        assert d.px_width.value() == 100

    run_dialog(window, monkeypatch, setup)
    window.image_size()
    assert (canvas.document.width, canvas.document.height) == (100, 20)


def test_image_size_percent(window, monkeypatch):
    canvas = new_canvas(window, 100, 60)

    def setup(d):
        d.px_width_unit.setCurrentIndex(d.px_width_unit.findData("percent"))
        # як у CS5: «відсотки» вмикаються для обох полів разом
        assert d.px_height_unit.currentData() == "percent"
        assert d.px_width.value() == pytest.approx(100)
        d.px_width.setValue(200)

    run_dialog(window, monkeypatch, setup)
    window.image_size()
    assert (canvas.document.width, canvas.document.height) == (200, 120)


def test_image_size_without_resample_changes_resolution(window, monkeypatch):
    canvas = new_canvas(window, 100, 60)
    doc = canvas.document
    old_res = doc.resolution

    def setup(d):
        d.resample.setChecked(False)
        assert not d.px_width.isEnabled()
        d.doc_res.setValue(old_res * 2)
        # пікселів стільки ж, документ удвічі менший
        assert d.px_width.value() == 100
        assert d.command().width == 100

    run_dialog(window, monkeypatch, setup)
    window.image_size()
    assert (doc.width, doc.height) == (100, 60)
    assert doc.resolution == pytest.approx(old_res * 2)


def test_image_size_document_width_in_inches(window, monkeypatch):
    canvas = new_canvas(window, 100, 60)
    doc = canvas.document

    def setup(d):
        d.doc_width_unit.setCurrentIndex(d.doc_width_unit.findData("in"))
        d.doc_width.setValue(2 * 100 / doc.resolution)  # удвічі ширше

    run_dialog(window, monkeypatch, setup)
    window.image_size()
    assert (doc.width, doc.height) == (200, 120)


def test_image_size_unchanged_does_nothing(window, monkeypatch):
    canvas = new_canvas(window)
    count = len(canvas.history.names())
    run_dialog(window, monkeypatch, lambda d: None)
    window.image_size()
    assert len(canvas.history.names()) == count


def test_image_size_title_shows_old_size(window):
    canvas = new_canvas(window, 1000, 1000)
    d = ImageSizeDialog(canvas.document, window)
    assert "(" not in d.pixel_box.title()
    d.px_width.setValue(2000)
    assert "(" in d.pixel_box.title()


def test_canvas_size_relative_anchor_color(window, monkeypatch):
    canvas = new_canvas(window, 100, 60)
    doc = canvas.document

    def setup(d):
        d.unit.setCurrentIndex(d.unit.findData("px"))
        d.relative.setChecked(True)
        assert d.width.value() == 0
        d.width.setValue(20)
        d.height.setValue(10)
        d.anchor_buttons[(0, 0)].click()
        assert d.anchor_buttons[(1, 1)].text() == "↘"
        d.extension.setCurrentIndex(d.extension.findData("black"))

    run_dialog(window, monkeypatch, setup)
    window.canvas_size()
    assert (doc.width, doc.height) == (120, 70)
    background = doc.layers[0].pixels
    assert tuple(background[65, 110, :3]) == (0, 0, 0)          # нова смуга — чорна
    assert tuple(background[0, 0, :3]) == (255, 255, 255)       # старе — на місці
    assert canvas.history.names()[-1] == "Розмір полотна"


def test_canvas_size_percent(window, monkeypatch):
    canvas = new_canvas(window, 100, 60)

    def setup(d):
        d.unit.setCurrentIndex(d.unit.findData("percent"))
        assert d.width.value() == pytest.approx(100)
        d.width.setValue(150)

    run_dialog(window, monkeypatch, setup)
    window.canvas_size()
    assert (canvas.document.width, canvas.document.height) == (150, 60)


def test_canvas_size_smaller_asks(window):
    canvas = new_canvas(window, 100, 60)
    d = CanvasSizeDialog(canvas.document, window.colors, lambda c: None, window)
    d.unit.setCurrentIndex(d.unit.findData("px"))
    d.width.setValue(50)
    asked = []
    d.confirm_clip = lambda: asked.append(True) or False
    d.accept()
    assert asked and d.result() == 0          # «Скасувати» — діалог лишився відкритим
    d.confirm_clip = lambda: True
    d.accept()
    assert d.command().width == 50


def test_canvas_size_other_color(window):
    canvas = new_canvas(window, 100, 60)
    d = CanvasSizeDialog(canvas.document, window.colors, lambda c: (1, 2, 3), window)
    d._extension_chosen(d.extension.findData("other"))
    assert d.extension.currentData() == "other"
    assert d.extension_color() == (1, 2, 3)


def test_menu_shortcuts(window):
    assert window.menu_actions["image_size"].shortcut().toString() == "Ctrl+Alt+I"
    assert window.menu_actions["canvas_size"].shortcut().toString() == "Ctrl+Alt+C"
    assert not window.menu_actions["image_size"].isEnabled()   # без документа сірий (CS5)
    new_canvas(window)
    assert window.menu_actions["image_size"].isEnabled()
