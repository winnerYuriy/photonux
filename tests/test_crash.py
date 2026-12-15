"""Глобальний обробник помилок (знахідка 3в аудиту): діалог і журнал замість мовчазного збою."""

import logging
import sys
import threading

import pytest

from photonux.ui import crash


@pytest.fixture
def log_file(tmp_path):
    path = tmp_path / "logs" / "photonux.log"
    crash.setup_logging(path)
    yield path
    crash.teardown_logging()


def _raise_and_catch():
    try:
        raise ValueError("зламано")
    except ValueError:
        return sys.exc_info()


def test_setup_logging_creates_file(log_file):
    logging.getLogger("photonux").warning("перевірка")
    crash.flush_logging()
    assert "перевірка" in log_file.read_text(encoding="utf-8")


def test_handler_logs_traceback_and_shows(log_file):
    shown = []
    handler = crash.ErrorHandler(lambda text, details: shown.append((text, details)),
                                 log_file)
    handler(*_raise_and_catch())
    crash.flush_logging()
    log = log_file.read_text(encoding="utf-8")
    assert "ValueError: зламано" in log
    assert "Traceback" in log
    assert len(shown) == 1
    text, details = shown[0]
    assert "зламано" in text
    assert str(log_file) in text
    assert "Traceback" in details


def test_handler_passes_keyboard_interrupt(log_file, monkeypatch):
    shown, default = [], []
    monkeypatch.setattr(sys, "__excepthook__", lambda *args: default.append(args))
    handler = crash.ErrorHandler(lambda *a: shown.append(a), log_file)
    try:
        raise KeyboardInterrupt
    except KeyboardInterrupt:
        handler(*sys.exc_info())
    assert default and not shown


def test_handler_survives_broken_dialog(log_file):
    calls = []

    def broken(text, details):
        calls.append(text)
        raise RuntimeError("діалог теж зламався")
    handler = crash.ErrorHandler(broken, log_file)
    handler(*_raise_and_catch())   # не мусить кинути виняток чи зациклитися
    handler(*_raise_and_catch())
    crash.flush_logging()
    assert len(calls) == 2
    assert "діалог теж зламався" in log_file.read_text(encoding="utf-8")


def test_install_and_uninstall(log_file):
    old_hook, old_thread_hook = sys.excepthook, threading.excepthook
    handler = crash.install(lambda *a: None, log_file)
    try:
        assert sys.excepthook is handler
        assert threading.excepthook is not old_thread_hook
    finally:
        crash.uninstall()
    assert sys.excepthook is old_hook
    assert threading.excepthook is old_thread_hook


def test_thread_errors_are_logged(log_file):
    crash.install(lambda *a: None, log_file)
    try:
        worker = threading.Thread(target=lambda: 1 / 0)
        worker.start()
        worker.join()
    finally:
        crash.uninstall()
    crash.flush_logging()
    assert "ZeroDivisionError" in log_file.read_text(encoding="utf-8")


def test_error_box_has_details(qtbot, tmp_path):
    box = crash.make_error_box(None, "Щось сталося", "Traceback: ...")
    assert box.detailedText() == "Traceback: ..."
    assert "Щось сталося" in box.text()


def test_default_log_path_is_writable_location():
    path = crash.default_log_path()
    assert path.name == "photonux.log"


def test_message_is_translated(log_file):
    shown = []
    handler = crash.ErrorHandler(lambda text, details: shown.append(text), log_file)
    handler(*_raise_and_catch())
    assert "Сталася неочікувана помилка" in shown[0]


def test_log_hides_home_folder(log_file, monkeypatch, tmp_path):
    # INFO-5 аудиту: журнал можна прикласти до звіту, не розкриваючи домашню теку
    home = tmp_path / "home" / "ivan"
    monkeypatch.setattr(crash.Path, "home", classmethod(lambda cls: home))
    logging.getLogger("photonux").error("Не вдалося відкрити %s", home / "Фото" / "відпустка.psd")
    try:
        open(home / "нема.png", "rb")
    except OSError:
        logging.getLogger("photonux").exception("Помилка")
    crash.flush_logging()
    log = log_file.read_text(encoding="utf-8")
    assert str(home) not in log
    assert "~/Фото/відпустка.psd" in log
    assert "~/нема.png" in log
