"""Атомарний запис файлу.

Спершу пишемо в тимчасовий файл у тій самій теці, потім одним кроком
підміняємо ним старий. Якщо запис зірвався (закінчилося місце, збій,
помилка в коді), старий файл лишається цілим, а тимчасовий прибираємо.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def _default_mode() -> int:
    """Права нового файлу за umask, як у звичайного open()."""
    mask = os.umask(0)
    os.umask(mask)
    return 0o666 & ~mask


@contextmanager
def atomic_write(path: Path) -> Iterator[Path]:
    """with atomic_write(path) as tmp: записати все в tmp — і tmp стане path.

    Права наявного файлу зберігаються; новий файл отримує права за umask.
    Якщо path — символьне посилання, записується файл, на який воно вказує,
    а саме посилання лишається на місці.
    """
    path = Path(os.path.realpath(path))
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())   # дані справді на диску до підміни
        try:
            mode = path.stat().st_mode & 0o7777
        except FileNotFoundError:
            mode = _default_mode()
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    _fsync_dir(path.parent)


def _fsync_dir(directory: Path) -> None:
    """Записати на диск і саму підміну (запис у теці). Не всюди можливо."""
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
