"""Автозбереження і відновлення після збою.

Кожен запущений Photonux має власну теку сесії:

    <дані програми>/autosave/session-<id>/
        lock          — QLockFile: поки процес живий, тека «зайнята»
        <doc>.pnx     — остання автокопія документа
        <doc>.json    — назва документа, шлях до оригіналу, час копії

Після звичайного виходу тека зникає. Якщо програма впала, тека лишається,
а її замок більше нікому не належить (процесу вже немає). Наступний запуск
знаходить такі теки (find_orphans) і пропонує відновити документи.
"""

from __future__ import annotations

import json
import shutil
import time
import uuid
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QLockFile, QStandardPaths

from photonux.core.document import Document
from photonux.io import pnx
from photonux.io.atomic import atomic_write

PREFIX = "session-"
LOCK_NAME = "lock"


def default_root() -> Path:
    """Тека для автозбережень у даних програми (~/.local/share/Photonux/autosave)."""
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(base) / "autosave"


def _lock(directory: Path) -> QLockFile:
    lock = QLockFile(str(directory / LOCK_NAME))
    # 0 — замок живого процесу ніколи не вважається застарілим через вік
    # (типово Qt вважає застарілим будь-який замок, старший за 30 секунд)
    lock.setStaleLockTime(0)
    return lock


def _remove(directory: Path, lock: QLockFile) -> None:
    """Видалити теку, якою володіє lock: спершу вміст, потім замок, потім саму теку."""
    for item in directory.iterdir():
        if item.name.startswith(LOCK_NAME):
            continue
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        else:
            item.unlink(missing_ok=True)
    lock.unlock()
    try:
        directory.rmdir()
    except OSError:
        pass


def snapshot(doc: Document) -> Document:
    """Копія документа для запису у фоновому потоці.

    Пікселі шарів копіюються (ощадливо, лише непорожня частина), тож подальше
    малювання не зачепить файл, який саме пишеться.
    """
    return replace(doc, layers=[layer.copy(sparse=True) for layer in doc.layers],
                   quick_mask=None, last_selection=None, import_notes=[], picked=[])


class RecoverySession:
    """Тека автозбережень цього запуску. Створюється під час першого запису."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.directory = self.root / f"{PREFIX}{uuid.uuid4().hex}"
        self._lock: QLockFile | None = None

    def _ensure(self) -> None:
        if self._lock is not None:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        lock = _lock(self.directory)
        if not lock.tryLock(0):
            raise OSError(f"cannot lock {self.directory}")
        self._lock = lock

    def write(self, doc_id: str, doc: Document, original: Path | None) -> None:
        """Записати копію документа. Можна викликати з фонового потоку."""
        self._ensure()
        pnx.save(doc, self.directory / f"{doc_id}.pnx", thumbnail=False)
        info = {"name": doc.name, "path": str(original) if original else None,
                "time": time.time()}
        with atomic_write(self.directory / f"{doc_id}.json") as tmp:
            tmp.write_text(json.dumps(info, ensure_ascii=False), "utf-8")

    def remove(self, doc_id: str) -> None:
        for suffix in (".pnx", ".json"):
            (self.directory / f"{doc_id}{suffix}").unlink(missing_ok=True)

    def close(self) -> None:
        """Звичайний вихід: прибрати теку сесії."""
        if self._lock is None:
            return
        _remove(self.directory, self._lock)
        self._lock = None

    def release_lock_for_tests(self) -> None:
        """Зняти замок, лишивши файли, — так тека виглядає після збою."""
        if self._lock is not None:
            self._lock.unlock()
            self._lock = None


@dataclass
class Recovered:
    """Документ, що лишився після збою."""
    session_dir: Path
    document_path: Path
    name: str
    original_path: Path | None
    saved_at: float


def _read(session_dir: Path) -> list[Recovered]:
    found = []
    for info_path in sorted(session_dir.glob("*.json")):
        document_path = info_path.with_suffix(".pnx")
        if not document_path.exists():
            continue
        try:
            info = json.loads(info_path.read_text("utf-8"))
            name = str(info["name"])
            original = Path(info["path"]) if info.get("path") else None
            saved_at = float(info.get("time", 0))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        found.append(Recovered(session_dir, document_path, name, original, saved_at))
    return found


def find_orphans(root: Path) -> list[Recovered]:
    """Документи з тек, чий процес уже не працює. Порожні такі теки прибирає."""
    root = Path(root)
    if not root.is_dir():
        return []
    orphans = []
    for directory in sorted(root.glob(f"{PREFIX}*")):
        if not directory.is_dir():
            continue
        lock = _lock(directory)
        if not lock.tryLock(0):
            continue   # тека живого Photonux (можна запускати кілька вікон)
        found = _read(directory)
        if found:
            orphans.extend(found)
            lock.unlock()
        else:
            _remove(directory, lock)
    return orphans


def discard(session_dir: Path) -> None:
    """Видалити теку покинутої сесії (документи відновлено або відкинуто)."""
    lock = _lock(Path(session_dir))
    if lock.tryLock(0):
        _remove(Path(session_dir), lock)
