"""Тести полотна: документи, масштаб, рука."""

import pytest

from photonux.ui.new_dialog import NewDocumentParams
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


@pytest.fixture
def doc_window(window):
    window.create_document(NewDocumentParams())
    return window


def test_starts_without_documents(window):
    assert window.tabs.count() == 0


def test_new_document(doc_window):
    w = doc_window
    assert w.tabs.count() == 1
    title = w.tabs.tabText(0)
    assert title.startswith("Без назви-1 @ ") and title.endswith("% (RGB/8)")
    assert w.current_canvas().document.size() == (1920, 1080)


def test_second_document_numbering(doc_window):
    doc_window.create_document(NewDocumentParams())
    assert doc_window.tabs.tabText(1).startswith("Без назви-2")


def test_zoom_steps_and_tab_title(doc_window):
    w = doc_window
    canvas = w.current_canvas()
    canvas.set_zoom(1.0)
    w.zoom_in()
    assert canvas.zoom == 2.0
    assert "@ 200%" in w.tabs.tabText(0)
    w.zoom_out()
    w.zoom_out()
    assert canvas.zoom == pytest.approx(2 / 3)
    w.actual_pixels()
    assert canvas.zoom == 1.0


def test_fit_on_screen(doc_window):
    w = doc_window
    w.fit_on_screen()
    canvas = w.current_canvas()
    shown = canvas.mapFromScene(canvas.document_rect()).boundingRect()
    assert shown.width() <= canvas.viewport().width()
    assert shown.height() <= canvas.viewport().height()


def test_status_bar_shows_zoom_and_size(doc_window):
    w = doc_window
    w.current_canvas().set_zoom(0.5)
    assert w.zoom_label.text() == "50%"
    assert w.size_label.text() == "1920 × 1080 пікс."


def test_space_gives_temporary_hand(doc_window):
    canvas = doc_window.current_canvas()
    canvas.setFocus()
    assert not canvas.hand_active()
    QTest.keyPress(canvas, Qt.Key.Key_Space)
    assert canvas.hand_active()
    QTest.keyRelease(canvas, Qt.Key.Key_Space)
    assert not canvas.hand_active()


def test_hand_tool(doc_window):
    w = doc_window
    w.toolbox.select("hand")
    assert w.current_canvas().hand_active()


def test_close_document(doc_window):
    doc_window.close_document()
    assert doc_window.tabs.count() == 0
