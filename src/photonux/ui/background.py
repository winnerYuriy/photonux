"""Довга робота (збереження, відкриття) у фоновому потоці.

Раніше збереження великого фото йшло прямо в потоці інтерфейсу: вікно
10–15 с не відповідало, і середовище робочого столу могло запропонувати
«Примусово закрити». Тепер робота йде в окремому потоці, а потік
інтерфейсу тим часом обробляє події: перемальовує вікно, показує рядок
«Збереження…». Натискання клавіш і мишки під час роботи відкладаються
до її кінця, тож документ не змінюється, поки його пишуть.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import TypeVar

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication, QProgressDialog, QWidget

T = TypeVar("T")

DIALOG_DELAY_MS = 400   # коротка робота обходиться без вікна, щоб не блимало
POLL_MS = 20

# Один потік на все: файли пишуться й читаються по черзі
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="photonux-io")


def run_in_background(parent: QWidget | None, label: str, func: Callable[..., T], *args,
                      delay_ms: int = DIALOG_DELAY_MS) -> T:
    """Виконати func(*args) у фоновому потоці й дочекатися результату.

    Поки чекаємо, Qt обробляє події (крім натискань користувача), а якщо
    робота триває довше за delay_ms, з'являється вікно з рядком прогресу.
    Виняток із func перекидається сюди.
    """
    future = _executor.submit(func, *args)
    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(POLL_MS)
    poll.timeout.connect(lambda: future.done() and loop.quit())
    dialog: list[QProgressDialog] = []

    def show_dialog() -> None:
        if future.done():
            return
        box = QProgressDialog(label, "", 0, 0, parent)
        box.setCancelButton(None)   # перервати запис файлу посередині не можна
        box.setWindowTitle("Photonux")
        box.setWindowModality(Qt.WindowModality.ApplicationModal)
        box.setMinimumDuration(0)
        box.show()
        dialog.append(box)

    delay = QTimer()
    delay.setSingleShot(True)
    delay.timeout.connect(show_dialog)
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        if not future.done():
            poll.start()
            delay.start(delay_ms)
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    finally:
        poll.stop()
        delay.stop()
        for box in dialog:
            box.close()
            box.deleteLater()
        QApplication.restoreOverrideCursor()
    return future.result()


@contextmanager
def busy_cursor():
    """Курсор «зачекайте» на час короткої операції, яку не варто виносити в потік."""
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()
