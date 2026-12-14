"""Збереження й відкриття у фоновому потоці (знахідка 3а аудиту): вікно не зависає."""

import threading
import time

import pytest
from PIL import Image
from PySide6.QtCore import QTimer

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
    from photonux.ui import window_files
    threads = []
    real = window_files.save_file

    def recording(*args, **kwargs):
        threads.append(threading.current_thread())
        return real(*args, **kwargs)
    monkeypatch.setattr(window_files, "save_file", recording)
    window.create_document(NewDocumentParams(width=20, height=10))
    assert window.save_document_as(tmp_path / "a.pnx")
    assert threads and threads[0] is not threading.main_thread()
    assert not window.current_canvas().history.dirty


def test_window_opens_in_background_thread(window, tmp_path, monkeypatch):
    from photonux.ui import window_files
    threads = []
    real = window_files.open_file

    def recording(path):
        threads.append(threading.current_thread())
        return real(path)
    monkeypatch.setattr(window_files, "open_file", recording)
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
