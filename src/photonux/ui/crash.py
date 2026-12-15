"""Глобальний обробник помилок: журнал і зрозуміле повідомлення замість мовчазного збою.

Непередбачений виняток у Qt-слоті без обробника PySide6 лише друкує в
термінал, якого користувач AppImage не бачить. Тут ми записуємо його в
журнал (photonux.log) і показуємо вікно з порадою зберегти роботу в новий
файл. Програма після цього працює далі.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
import threading
import traceback
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QStandardPaths
from PySide6.QtWidgets import QMessageBox, QWidget

from photonux.core.i18n import fill

LOGGER = logging.getLogger("photonux")
LOG_NAME = "photonux.log"
LOG_MAX_BYTES = 1_000_000
LOG_BACKUPS = 3

ShowError = Callable[[str, str], None]

_handler: logging.Handler | None = None
_previous: tuple | None = None


def default_log_path() -> Path:
    """Тека даних програми: ~/.local/share/Photonux/Photonux на Linux."""
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(base or Path.home() / ".photonux") / LOG_NAME


class _HomeHidingFormatter(logging.Formatter):
    """Домашня тека в журналі пишеться як «~» (INFO-5 аудиту): журнал можна
    прикласти до звіту про помилку, не розкриваючи ім'я користувача."""

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        home = str(Path.home())
        return text.replace(home, "~") if len(home) > 1 else text


def setup_logging(path: Path) -> None:
    """Писати журнал photonux у файл (до 1 МБ, ще 3 старі копії)."""
    global _handler
    teardown_logging()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8")
    _handler.setFormatter(_HomeHidingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    LOGGER.addHandler(_handler)
    LOGGER.setLevel(logging.INFO)


def flush_logging() -> None:
    if _handler is not None:
        _handler.flush()


def teardown_logging() -> None:
    global _handler
    if _handler is not None:
        LOGGER.removeHandler(_handler)
        _handler.close()
        _handler = None


class ErrorHandler:
    """Замінник sys.excepthook: записати виняток у журнал і показати повідомлення."""

    def __init__(self, show: ShowError, log_path: Path) -> None:
        self.show = show
        self.log_path = Path(log_path)
        self._showing = False

    def __call__(self, exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        LOGGER.critical("Неперехоплений виняток:\n%s", details.rstrip())
        flush_logging()
        if self._showing:   # помилка всередині самого вікна — лише в журнал
            return
        text = fill(QCoreApplication.translate(
                        "ErrorHandler",
                        "An unexpected error occurred: %1\n\nPhotonux will keep running, but it is "
                        "safer to save your work to a new file now.\n\n"
                        "Details were written to the log:\n%2"),
                    f"{exc_type.__name__}: {exc_value}", self.log_path)
        self._showing = True
        try:
            self.show(text, details)
        except Exception:   # вікно не мусить зламати обробник
            LOGGER.exception("Не вдалося показати повідомлення про помилку")
            flush_logging()
        finally:
            self._showing = False


def _thread_hook(args: threading.ExceptHookArgs) -> None:
    """Помилки фонових потоків: вікно звідти показати не можна, тож лише журнал."""
    if args.exc_type is SystemExit:
        return
    details = "".join(traceback.format_exception(args.exc_type, args.exc_value,
                                                 args.exc_traceback))
    name = args.thread.name if args.thread is not None else "?"
    LOGGER.error("Виняток у потоці %s:\n%s", name, details.rstrip())
    flush_logging()


def install(show: ShowError, log_path: Path) -> ErrorHandler:
    """Поставити обробник для головного потоку й фонових потоків."""
    global _previous
    if _previous is None:
        _previous = (sys.excepthook, threading.excepthook)
    handler = ErrorHandler(show, log_path)
    sys.excepthook = handler
    threading.excepthook = _thread_hook
    return handler


def uninstall() -> None:
    global _previous
    if _previous is not None:
        sys.excepthook, threading.excepthook = _previous
        _previous = None


def make_error_box(parent: QWidget | None, text: str, details: str) -> QMessageBox:
    """Вікно «Помилка» з технічними подробицями під кнопкою «Показати подробиці»."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle("Photonux")
    box.setText(text)
    box.setDetailedText(details)
    box.setStandardButtons(QMessageBox.StandardButton.Ok)
    return box
