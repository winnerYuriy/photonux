"""Відкриття й збереження файлів."""

from __future__ import annotations

from pathlib import Path

from photonux.core.document import Document
from photonux.io import images, pnx, psd


def open_file(path: Path) -> Document:
    """Відкрити файл будь-якого підтримуваного формату."""
    path = Path(path)
    if path.suffix.lower() == pnx.EXTENSION:
        return pnx.load(path)
    if path.suffix.lower() == psd.EXTENSION:
        return psd.load(path)
    return images.load(path)


def save_file(doc: Document, path: Path, jpeg_quality: int = images.DEFAULT_JPEG_QUALITY) -> None:
    """Зберегти документ; формат визначається розширенням."""
    path = Path(path)
    if path.suffix.lower() == pnx.EXTENSION:
        pnx.save(doc, path)
    else:
        images.save(doc, path, jpeg_quality)
