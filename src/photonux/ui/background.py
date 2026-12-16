"""Довга робота (збереження, відкриття) у фоновому потоці.

Раніше збереження великого фото йшло прямо в потоці інтерфейсу: вікно
10–15 с не відповідало, і середовище робочого столу могло запропонувати
«Примусово закрити». Тепер робота йде в окремому потоці, а потік
інтерфейсу тим часом обробляє події: перемальовує вікно, показує рядок
«Збереження…». Натискання клавіш і мишки під час роботи відкладаються
до її кінця, тож документ не змінюється, поки його пишуть.

Фільтри теж рахуються тут, але їх можна скасувати: вікно прогресу має
кнопку «Скасувати». Обчислення лише читає документ, тож після скасування
його результат просто відкидається.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import TypeVar

from PySide6.QtCore import QCoreApplication, QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication, QProgressDialog, QWidget

T = TypeVar("T")

DIALOG_DELAY_MS = 400   # коротка робота обходиться без вікна, щоб не блимало
POLL_MS = 20

# Один потік на все: файли пишуться й читаються по черзі
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="photonux-io")
# Окремий потік для обчислень, які можна скасувати: скасований фільтр ще
# дораховує на тлі, але не затримує збереження файлу
_work_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="photonux-work")

_SHOW_ALL_EVENTS = 1   # код виходу з циклу: вікно прогресу вже показане


class Cancelled(Exception):
    """Користувач натиснув «Скасувати» у вікні прогресу."""


def run_in_background(parent: QWidget | None, label: str, func: Callable[..., T], *args,
                      delay_ms: int = DIALOG_DELAY_MS, cancellable: bool = False) -> T:
    """Виконати func(*args) у фоновому потоці й дочекатися результату.

    Поки чекаємо, Qt обробляє події (крім натискань користувача), а якщо
    робота триває довше за delay_ms, з'являється вікно з рядком прогресу.
    Виняток із func перекидається сюди.

    cancellable: у вікні є «Скасувати»; натискання дає виняток Cancelled,
    а результат func, коли той дорахує, відкидається. Лише для робіт, які
    нічого не змінюють (запис файлу посередині не переривається).
    """
    future = (_work_executor if cancellable else _executor).submit(func, *args)
    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(POLL_MS)
    poll.timeout.connect(lambda: future.done() and loop.quit())
    dialog: list[QProgressDialog] = []
    cancelled: list[bool] = []
    finished: list[bool] = []

    def cancel() -> None:
        if not finished:   # закриття вікна наприкінці теж шле canceled
            cancelled.append(True)
            loop.quit()

    def show_dialog() -> None:
        if future.done():
            return
        cancel_text = QCoreApplication.translate("Background", "Cancel") if cancellable else ""
        box = QProgressDialog(label, cancel_text, 0, 0, parent)
        if cancellable:
            box.canceled.connect(cancel)
        else:
            box.setCancelButton(None)   # перервати запис файлу посередині не можна
        box.setWindowTitle("Photonux")
        box.setWindowModality(Qt.WindowModality.ApplicationModal)
        box.setMinimumDuration(0)
        box.show()
        dialog.append(box)
        if cancellable:
            # Тепер вікно модальне: кліки дійдуть лише до «Скасувати»
            loop.exit(_SHOW_ALL_EVENTS)

    delay = QTimer()
    delay.setSingleShot(True)
    delay.timeout.connect(show_dialog)
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        if not future.done():
            poll.start()
            delay.start(delay_ms)
            flags = QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            while not future.done() and not cancelled:
                if loop.exec(flags) == _SHOW_ALL_EVENTS:
                    flags = QEventLoop.ProcessEventsFlag.AllEvents
    finally:
        finished.append(True)
        poll.stop()
        delay.stop()
        for box in dialog:
            box.close()
            box.deleteLater()
        QApplication.restoreOverrideCursor()
    if cancelled and not future.done():
        future.cancel()
        raise Cancelled
    return future.result()


@contextmanager
def busy_cursor():
    """Курсор «зачекайте» на час короткої операції, яку не варто виносити в потік."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()
