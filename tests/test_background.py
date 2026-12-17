"""Збереження й відкриття у фоновому потоці (знахідка 3а аудиту): вікно не зависає."""

import threading
import time

import pytest
from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QPushButton

from photonux.ui import background
from photonux.ui.new_dialog import NewDocumentParams


def test_returns_result_from_other_thread(qtbot):
    main = threading.current_thread()
    result = background.run_in_background(None, "…", lambda: threading.current_thread())
    assert result is not main


def test_reraises_error(qtbot):
    def broken():
        raise OSError("диск заповнено")
    with pytest.raises(OSError, match="диск заповнено"):
        background.run_in_background(None, "…", broken)


def test_events_are_processed_while_waiting(qtbot):
    """Поки йде довга робота, Qt обробляє події: вікно перемальовується й не «зависає»."""
    fired = []
    QTimer.singleShot(20, lambda: fired.append(True))
    background.run_in_background(None, "…", lambda: time.sleep(0.3))
    assert fired


def test_progress_dialog_appears_for_long_work(qtbot, monkeypatch):
    shown = []
    real = background.QProgressDialog

    class Recording(real):
        def show(self):
            shown.append(self.labelText())
            super().show()
    monkeypatch.setattr(background, "QProgressDialog", Recording)
    background.run_in_background(None, "Збереження…", lambda: time.sleep(0.4), delay_ms=50)
    assert shown == ["Збереження…"]


def test_no_dialog_for_quick_work(qtbot, monkeypatch):
    shown = []
    real = background.QProgressDialog

    class Recording(real):
        def show(self):
            shown.append(True)
            super().show()
    monkeypatch.setattr(background, "QProgressDialog", Recording)
    background.run_in_background(None, "…", lambda: 1, delay_ms=300)
    assert not shown


def test_window_saves_in_background_thread(window, tmp_path, monkeypatch):
    from photonux.ui import file_controller
    threads = []
    real = file_controller.save_file

    def recording(*args, **kwargs):
        threads.append(threading.current_thread())
        return real(*args, **kwargs)
    monkeypatch.setattr(file_controller, "save_file", recording)
    window.create_document(NewDocumentParams(width=20, height=10))
    assert window.save_document_as(tmp_path / "a.pnx")
    assert threads and threads[0] is not threading.main_thread()
    assert not window.current_canvas().history.dirty


def test_window_opens_in_background_thread(window, tmp_path, monkeypatch):
    from photonux.ui import file_controller
    threads = []
    real = file_controller.open_file

    def recording(path, *args):
        threads.append(threading.current_thread())
        return real(path, *args)
    monkeypatch.setattr(file_controller, "open_file", recording)
    path = tmp_path / "a.png"
    Image.new("RGB", (8, 6)).save(path)
    window.open_path(path)
    assert window.tabs.count() == 1
    assert threads and threads[0] is not threading.main_thread()


def test_close_is_refused_while_busy(window, monkeypatch):
    window.create_document(NewDocumentParams(width=20, height=10))
    window._busy = True
    try:
        assert not window.close()
    finally:
        window._busy = False


# --- фільтри у фоновому потоці зі скасуванням (UI-M1) -----------------------

def _press_cancel_when_shown(delay=60):
    """Натиснути «Скасувати» у вікні прогресу, щойно воно з'явиться."""
    from PySide6.QtWidgets import QApplication, QProgressDialog

    def press():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QProgressDialog) and widget.isVisible():
                widget.findChild(QPushButton).click()
                return
        QTimer.singleShot(20, press)
    QTimer.singleShot(delay, press)


def test_cancel_stops_waiting(qtbot):
    release = threading.Event()
    _press_cancel_when_shown()
    start = time.monotonic()
    with pytest.raises(background.Cancelled):
        background.run_in_background(None, "…", lambda: release.wait(5), delay_ms=20,
                                     cancellable=True)
    assert time.monotonic() - start < 2
    release.set()


def test_cancel_button_is_translated(qtbot, monkeypatch):
    labels = []
    real = background.QProgressDialog

    class Recording(real):
        def show(self):
            button = self.findChild(QPushButton)
            labels.append(button.text() if button else None)
            super().show()
    monkeypatch.setattr(background, "QProgressDialog", Recording)
    background.run_in_background(None, "…", lambda: time.sleep(0.3), delay_ms=20,
                                 cancellable=True)
    assert labels == ["Скасувати"]


def test_file_work_still_has_no_cancel(qtbot, monkeypatch):
    """Запис файлу посередині не перериваємо."""
    labels = []
    real = background.QProgressDialog

    class Recording(real):
        def show(self):
            labels.append(self.findChild(QPushButton))
            super().show()
    monkeypatch.setattr(background, "QProgressDialog", Recording)
    background.run_in_background(None, "…", lambda: time.sleep(0.3), delay_ms=20)
    assert labels == [None] or labels and not labels[0].isVisible()


def _slow_filter(monkeypatch, seconds=0.3, release=None):
    from photonux.core import filters as fl
    threads = []
    real = fl.filter_command

    def slow(*args, **kwargs):
        threads.append(threading.current_thread())
        if release is not None:
            release.wait(5)
        else:
            time.sleep(seconds)
        return real(*args, **kwargs)
    monkeypatch.setattr(fl, "filter_command", slow)
    return threads


def test_filter_runs_in_background_and_window_stays_alive(window, monkeypatch):
    """Ctrl+F: фільтр рахується не в потоці інтерфейсу, вікно тим часом живе."""
    from photonux.core import filters as fl
    window.create_document(NewDocumentParams(width=40, height=30))
    threads = _slow_filter(monkeypatch)
    fired = []
    QTimer.singleShot(30, lambda: fired.append(True))
    window.apply_filter(fl.ADD_NOISE, dialog=False)
    assert threads and threads[0] is not threading.main_thread()
    assert fired
    assert len(window.current_canvas().history.steps) >= 1


def test_cancelled_filter_changes_nothing(window, monkeypatch):
    from photonux.core import filters as fl
    window.create_document(NewDocumentParams(width=40, height=30))
    canvas = window.current_canvas()
    before = canvas.document.layers[0].pixels.copy()
    steps = len(canvas.history.steps)
    release = threading.Event()
    _slow_filter(monkeypatch, release=release)
    _press_cancel_when_shown(delay=500)
    window.apply_filter(fl.ADD_NOISE, dialog=False)
    release.set()
    assert len(canvas.history.steps) == steps
    assert (canvas.document.layers[0].pixels == before).all()
    assert not window._busy


def test_filter_dialog_cancelled_ok_keeps_dialog_open(window, monkeypatch):
    """«Скасувати» під час OK: вікно фільтра лишається, документ без змін."""
    from photonux.core import filters as fl
    window.create_document(NewDocumentParams(width=40, height=30))
    canvas = window.current_canvas()
    before = canvas.document.layers[0].pixels.copy()
    dialog = window.apply_filter(fl.GAUSSIAN_BLUR)
    dialog.radius_field.set_value(4.0)

    def cancelled(*args):
        raise background.Cancelled
    monkeypatch.setattr(window, "compute_filter", cancelled)
    dialog.accept()
    assert dialog.isVisible() and window.adjust_dialog is dialog
    assert len(canvas.history.steps) == 0
    assert (canvas.document.layers[0].pixels == before).all()
    dialog.reject()


def test_filter_dialog_cancelled_preview_turns_preview_off(window, monkeypatch):
    from photonux.core import filters as fl
    window.create_document(NewDocumentParams(width=40, height=30))
    before = window.current_canvas().document.layers[0].pixels.copy()
    dialog = window.apply_filter(fl.GAUSSIAN_BLUR)

    def cancelled(*args):
        raise background.Cancelled
    monkeypatch.setattr(window, "compute_filter", cancelled)
    dialog.radius_field.set_value(5.0)
    dialog.update_canvas()
    assert not dialog.preview_check.isChecked()
    assert (window.current_canvas().document.layers[0].pixels == before).all()
    dialog.reject()
