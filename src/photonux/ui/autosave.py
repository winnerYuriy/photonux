"""Автозбереження відкритих документів (аудит, знахідка 3).

Раз на кілька хвилин (налаштування files/autosave_minutes, типово 5, 0 вимикає)
копія кожного зміненого документа пишеться у теку сесії (див. io.recovery).
Копія пікселів робиться в основному потоці, а стиснення й запис .pnx — у
фоновому, тож робота не зупиняється. Після звичайного збереження чи закриття
вкладки автокопія зникає, після виходу з програми — уся тека сесії.
"""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication

from photonux.io import recovery

log = logging.getLogger(__name__)

SETTING = "files/autosave_minutes"
DEFAULT_MINUTES = 5
RETRY_MS = 10_000   # якщо зараз невчасно (тягнуть мишею, відкрито діалог) — спробувати згодом

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="photonux-autosave")


def _write_all(session: recovery.RecoverySession, jobs) -> list:
    """Фоновий потік: записати копії. Повертає те, що вдалося записати."""
    written = []
    for doc_id, doc, original, canvas, revision in jobs:
        try:
            session.write(doc_id, doc, original)
        except Exception:   # місце закінчилося тощо: решту документів однаково пишемо
            log.warning("Autosave of %s failed", doc.name, exc_info=True)
            continue
        written.append((doc_id, canvas, revision))
    return written


class Autosaver(QObject):
    """Стежить за вкладками вікна і періодично зберігає їхні копії."""

    def __init__(self, window, root: Path | None = None) -> None:
        super().__init__(window)
        self.window = window
        self._root = root
        self._session: recovery.RecoverySession | None = None
        self._ids: dict = {}        # полотно → ідентифікатор файлу автокопії
        self._revision: dict = {}   # полотно → лічильник змін
        self._written: dict = {}    # полотно → лічильник на момент останньої автокопії
        self._future: Future | None = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.save_now)
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.setInterval(RETRY_MS)
        self._retry.timeout.connect(self.save_now)
        self._poll = QTimer(self)
        self._poll.setInterval(50)
        self._poll.timeout.connect(self._check)
        self.apply_settings()

    @property
    def root(self) -> Path:
        return self._root if self._root is not None else recovery.default_root()

    def apply_settings(self) -> None:
        try:
            minutes = int(QSettings().value(SETTING, DEFAULT_MINUTES))
        except (TypeError, ValueError):
            minutes = DEFAULT_MINUTES
        if minutes > 0:
            self.timer.start(minutes * 60 * 1000)
        else:
            self.timer.stop()

    def session_directory(self) -> Path | None:
        return self._session.directory if self._session is not None else None

    # --- вкладки -----------------------------------------------------------------

    def watch(self, canvas) -> None:
        self._ids[canvas] = uuid.uuid4().hex
        self._revision[canvas] = 0
        canvas.history.add_listener(lambda c=canvas: self._changed(c))

    def forget(self, canvas) -> None:
        """Вкладку закрито: її автокопія більше не потрібна."""
        doc_id = self._ids.pop(canvas, None)
        self._revision.pop(canvas, None)
        self._written.pop(canvas, None)
        if doc_id is not None and self._session is not None:
            self._session.remove(doc_id)

    def _changed(self, canvas) -> None:
        if canvas not in self._ids:
            return
        self._revision[canvas] += 1
        if not canvas.history.dirty:
            # Документ збережено (або зміни скасовано до збереженого стану)
            self._written.pop(canvas, None)
            if self._session is not None:
                self._session.remove(self._ids[canvas])

    # --- запис ----------------------------------------------------------------------

    def _bad_moment(self) -> bool:
        """Зараз документ може бути «посередині» дії: мазок, попередній перегляд у діалозі."""
        return (QApplication.mouseButtons() != Qt.MouseButton.NoButton
                or QApplication.activeModalWidget() is not None)

    def save_now(self, wait: bool = False) -> None:
        if self._future is not None:
            if not wait:
                return
            self._check(block=True)
        if self.window._busy:   # файл саме пишеться чи читається
            return
        if not wait and self._bad_moment():
            self._retry.start()
            return
        jobs = []
        for canvas, doc_id in self._ids.items():
            revision = self._revision[canvas]
            if canvas.history.dirty and self._written.get(canvas) != revision:
                document = canvas.document
                jobs.append((doc_id, recovery.snapshot(document), document.path,
                             canvas, revision))
        if not jobs:
            return
        if self._session is None:
            self._session = recovery.RecoverySession(self.root)
        self._future = _executor.submit(_write_all, self._session, jobs)
        if wait:
            self._check(block=True)
        else:
            self._poll.start()

    def _check(self, block: bool = False) -> None:
        future = self._future
        if future is None or (not block and not future.done()):
            return
        self._poll.stop()
        self._future = None
        try:
            written = future.result()
        except Exception:
            log.warning("Autosave failed", exc_info=True)
            return
        for doc_id, canvas, revision in written:
            if canvas in self._ids and canvas.history.dirty:
                self._written[canvas] = revision
            elif self._session is not None:
                # Поки копія писалася, документ зберегли чи закрили
                self._session.remove(doc_id)

    def shutdown(self) -> None:
        """Звичайний вихід: дочекатися запису й прибрати теку сесії."""
        self.timer.stop()
        self._retry.stop()
        if self._future is not None:
            self._check(block=True)
        if self._session is not None:
            self._session.close()
            self._session = None
