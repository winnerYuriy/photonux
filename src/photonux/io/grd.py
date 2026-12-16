"""Файли наборів градієнтів .grd («Завантажити / Зберегти градієнти…»), як у CS5.

Будова (версія 5, яку пише CS5): підпис «8BGR», версія 5 (16 біт), далі
дескриптор (з префіксом 16) з ключем «GrdL» — списком об'єктів, у кожного
ключ «Grad» з самим градієнтом (див. io.psd_gradient). Старих файлів
версії 3 (Photoshop 6 і раніше) Photonux не читає.
"""

from __future__ import annotations

import io
import struct
from pathlib import Path

from psd_tools.psd.descriptor import Descriptor, List

from photonux.core.gradient import Gradient
from photonux.io import psd_gradient as pg
from photonux.io.psd_styles import new_descriptor

SIGNATURE = b"8BGR"
EXTENSION = ".grd"


class GrdError(Exception):
    """Файл не схожий на набір градієнтів (або старої версії)."""


def load(path: Path) -> list[Gradient]:
    data = Path(path).read_bytes()
    try:
        return parse(data)
    except GrdError:
        raise
    except Exception as error:   # пошкоджений файл: psd-tools кидає різні винятки
        raise GrdError(str(error) or type(error).__name__) from error


def parse(data: bytes) -> list[Gradient]:
    fp = io.BytesIO(data)
    signature, version = struct.unpack(">4sH", fp.read(6))
    if signature != SIGNATURE:
        raise GrdError("not a gradients file")
    if version != 5:
        raise GrdError(f"unsupported version {version}")
    (descriptor_version,) = struct.unpack(">I", fp.read(4))
    if descriptor_version != 16:
        raise GrdError("unknown descriptor version")
    root = Descriptor.read(fp)
    out = []
    for item in root.get(b"GrdL", []):
        inner = item.get(b"Grad") if hasattr(item, "get") else None
        out.append(pg.read_gradient(inner if inner is not None else item))
    return out


def dumps(gradients: list[Gradient]) -> bytes:
    root = new_descriptor(b"null")
    items = List()
    for gradient in gradients:
        wrapper = new_descriptor(b"Grdn")
        wrapper[b"Grad"] = pg.write_gradient(gradient)
        items.append(wrapper)
    root[b"GrdL"] = items
    buffer = io.BytesIO()
    root.write(buffer)
    return struct.pack(">4sHI", SIGNATURE, 5, 16) + buffer.getvalue()


def save(path: Path, gradients: list[Gradient]) -> None:
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(dumps(gradients))
    tmp.replace(path)
