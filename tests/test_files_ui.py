"""Тести роботи з файлами у вікні: відкрити, зберегти, історія, незбережені зміни."""

import re

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from photonux.ui.new_dialog import NewDocumentParams


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "photo.jpg"
    Image.new("RGB", (60, 40), (200, 100, 50)).save(path, quality=95)
    return path


def test_open_shows_photo(window, photo):
    window.open_path(photo)
    canvas = window.current_canvas()
    assert canvas.document.size() == (60, 40)
    assert window.tabs.tabText(0).startswith("photo.jpg @ ")
    assert window.history_panel.count() == 1
    assert window.history_panel.item(0).text() == "Відкрити"


def test_open_same_file_switches_tab(window, photo):
    window.open_path(photo)
    window.create_document(NewDocumentParams())
    window.open_path(photo)
    assert window.tabs.count() == 2
    assert window.tabs.currentIndex() == 0


def test_rotate_undo_and_dirty_mark(window, photo):
    window.open_path(photo)
    window.rotate_cw()
    canvas = window.current_canvas()
    assert canvas.document.size() == (40, 60)
    assert window.tabs.tabText(0).endswith("*")
    assert window.history_panel.count() == 2
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)  # Ctrl+Z
    assert canvas.document.size() == (60, 40)
    assert not window.tabs.tabText(0).endswith("*")
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)  # ще раз — повернути
    assert canvas.document.size() == (40, 60)


def test_save_as_png_and_pnx(window, photo, tmp_path):
    window.open_path(photo)
    window.flip_horizontal()
    out = tmp_path / "result.pnx"
    window.save_document_as(out)
    assert out.exists()
    assert window.tabs.tabText(0).startswith("result.pnx @ ")
    assert not window.tabs.tabText(0).endswith("*")
    png = tmp_path / "copy.png"
    window.save_document_as(png)
    assert Image.open(png).size == (60, 40)


def test_save_uses_existing_path(window, tmp_path):
    window.create_document(NewDocumentParams(width=10, height=10))
    out = tmp_path / "a.pnx"
    window.save_document_as(out)
    window.rotate_180()
    window.save_document()
    assert not window.current_canvas().history.dirty


def test_save_jpg_asks_quality(window, photo, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(window, "ask_jpeg_quality", lambda: asked.append(1) or 12)
    window.open_path(photo)
    window.save_document_as(tmp_path / "q.jpg")
    assert asked == [1]


def test_recent_files(window, photo):
    window.open_path(photo)
    assert window.recent_files()[0] == str(photo)


def test_close_dirty_asks(window, photo, monkeypatch):
    window.open_path(photo)
    window.rotate_cw()
    monkeypatch.setattr(window, "ask_save_changes", lambda name: "cancel")
    window.close_document()
    assert window.tabs.count() == 1
    monkeypatch.setattr(window, "ask_save_changes", lambda name: "discard")
    window.close_document()
    assert window.tabs.count() == 0


def test_close_clean_does_not_ask(window, photo, monkeypatch):
    window.open_path(photo)
    monkeypatch.setattr(window, "ask_save_changes", lambda name: pytest.fail("не мало питати"))
    window.close_document()
    assert window.tabs.count() == 0


def test_open_broken_file_shows_error(window, tmp_path, monkeypatch):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not an image")
    errors = []
    monkeypatch.setattr(window, "show_error", lambda text: errors.append(text))
    window.open_path(bad)
    assert window.tabs.count() == 0
    assert errors


def test_canvas_shows_real_pixels(window, tmp_path):
    path = tmp_path / "red.png"
    Image.new("RGBA", (8, 8), (255, 0, 0, 255)).save(path)
    window.open_path(path)
    canvas = window.current_canvas()
    canvas.set_zoom(8.0)
    canvas.centerOn(canvas.document_rect().center())
    image = canvas.viewport().grab().toImage()
    center = image.pixelColor(image.width() // 2, image.height() // 2)
    assert center.red() == 255 and center.green() == 0


# --- Знахідка 1 аудиту: PNG/JPEG не зберігає шари ---

def test_flat_export_of_layered_document_stays_dirty(window, photo, tmp_path):
    """PNG не зберігає шари: документ лишається незбереженим і зі старою назвою."""
    window.open_path(photo)
    window.new_layer()
    canvas = window.current_canvas()
    window.save_document_as(tmp_path / "copy.png")
    assert (tmp_path / "copy.png").exists()
    assert canvas.history.dirty
    assert canvas.document.path == photo.resolve()
    assert window.tabs.tabText(0).startswith("photo.jpg @ ")


def test_close_after_flat_export_asks(window, photo, tmp_path, monkeypatch):
    window.open_path(photo)
    window.new_layer()
    window.save_document_as(tmp_path / "copy.png")
    asked = []
    monkeypatch.setattr(window, "ask_save_changes", lambda name: asked.append(name) or "cancel")
    window.close_document()
    assert asked
    assert window.tabs.count() == 1


def test_save_layered_flat_file_asks_where(window, photo, tmp_path, monkeypatch):
    """Ctrl+S для JPEG із шарами відкриває «Зберегти як», а не пише JPEG мовчки."""
    window.open_path(photo)
    window.new_layer()
    out = tmp_path / "work.pnx"
    monkeypatch.setattr(window, "ask_save_path", lambda document: out)
    assert window.save_document()
    assert out.exists()
    assert not window.current_canvas().history.dirty


def test_flat_export_of_single_layer_marks_saved(window, photo, tmp_path):
    window.open_path(photo)
    window.flip_horizontal()
    window.save_document_as(tmp_path / "copy.png")
    canvas = window.current_canvas()
    assert not canvas.history.dirty
    assert canvas.document.path == (tmp_path / "copy.png").resolve()


# --- PNX-H1 повного аудиту: закриття зі збереженням у PNG/JPEG ---

def _layered_dirty(window, photo):
    window.open_path(photo)
    window.new_layer()
    return window.current_canvas()


@pytest.mark.parametrize("suffix", [".png", ".jpg"])
def test_close_with_save_to_flat_file_warns_before_losing_layers(
        window, photo, tmp_path, monkeypatch, suffix):
    """«Зберегти» при закритті у PNG/JPEG: шари не зникають мовчки, Photonux перепитує."""
    _layered_dirty(window, photo)
    out = tmp_path / ("out" + suffix)
    monkeypatch.setattr(window, "ask_save_changes", lambda name: "save")
    monkeypatch.setattr(window, "ask_save_path", lambda document: out)
    warned = []
    monkeypatch.setattr(window, "ask_close_without_layers",
                        lambda name, file: warned.append((name, file)) or "cancel")
    assert not window._close_tab(0)
    assert out.exists()
    assert warned == [("photo.jpg", out.name)]
    assert window.tabs.count() == 1


def test_close_without_layers_can_save_again_with_layers(window, photo, tmp_path, monkeypatch):
    canvas = _layered_dirty(window, photo)
    paths = iter([tmp_path / "out.png", tmp_path / "work.pnx"])
    monkeypatch.setattr(window, "ask_save_changes", lambda name: "save")
    monkeypatch.setattr(window, "ask_save_path", lambda document: next(paths))
    monkeypatch.setattr(window, "ask_close_without_layers", lambda name, file: "save")
    assert window._close_tab(0)
    assert (tmp_path / "work.pnx").exists()
    assert canvas.document.path == (tmp_path / "work.pnx").resolve()
    assert window.tabs.count() == 0


def test_close_without_layers_can_discard(window, photo, tmp_path, monkeypatch):
    _layered_dirty(window, photo)
    monkeypatch.setattr(window, "ask_save_changes", lambda name: "save")
    monkeypatch.setattr(window, "ask_save_path", lambda document: tmp_path / "out.png")
    monkeypatch.setattr(window, "ask_close_without_layers", lambda name, file: "discard")
    assert window._close_tab(0)
    assert window.tabs.count() == 0


@pytest.mark.parametrize("suffix", [".pnx", ".psd"])
def test_close_with_save_to_layered_file_closes(window, photo, tmp_path, monkeypatch, suffix):
    _layered_dirty(window, photo)
    monkeypatch.setattr(window, "ask_save_changes", lambda name: "save")
    monkeypatch.setattr(window, "ask_save_path", lambda document: tmp_path / ("out" + suffix))
    monkeypatch.setattr(window, "ask_close_without_layers",
                        lambda name, file: pytest.fail("не мало питати"))
    assert window._close_tab(0)
    assert window.tabs.count() == 0
    from photonux.io import open_file
    assert len(open_file(tmp_path / ("out" + suffix)).layers) == 2


def test_quit_with_save_to_flat_file_warns(window, photo, tmp_path, monkeypatch):
    """Те саме при закритті всього вікна: «Скасувати» зупиняє вихід."""
    _layered_dirty(window, photo)
    monkeypatch.setattr(window, "ask_save_changes", lambda name: "save")
    monkeypatch.setattr(window, "ask_save_path", lambda document: tmp_path / "out.png")
    monkeypatch.setattr(window, "ask_close_without_layers", lambda name, file: "cancel")
    assert not window.close()
    assert window.tabs.count() == 1


def test_close_without_layers_question_is_translated(window):
    from PySide6.QtCore import QCoreApplication
    assert QCoreApplication.translate("MainWindow", "Save with Layers…") == "Зберегти з шарами…"


# --- UI-L3 аудиту (T-42): «%2» у назві файлу не підмінюється текстом помилки ---

def test_open_error_keeps_percent_in_file_name(window, tmp_path, monkeypatch):
    bad = tmp_path / "звіт %2 копія.jpg"
    bad.write_bytes(b"not an image")
    errors = []
    monkeypatch.setattr(window, "show_error", lambda text: errors.append(text))
    window.open_path(bad)
    assert len(errors) == 1
    # назва файлу в лапках — як є, без тексту помилки всередині
    assert re.search(r"[«“]звіт %2 копія\.jpg[»”]", errors[0]), errors[0]
