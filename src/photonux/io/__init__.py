"""Відкриття й збереження файлів."""

from __future__ import annotations

from pathlib import Path

from photonux.core.document import Document
from photonux.io import formats, images, pnx, psd


def open_file(path: Path, profile: str = images.PROFILE_CONVERT) -> Document:
    """Відкрити файл будь-якого підтримуваного формату.

    profile — що робити з вбудованим профілем, відмінним від sRGB (для зображень).
    """
    path = Path(path)
    fmt = formats.format_for(path)
    if fmt is None:
        raise formats.UnsupportedFormatError(
            f"Photonux не відкриває файли «{path.suffix or path.name}».")
    if fmt.reader == formats.READ_PNX:
        return pnx.load(path)
    if fmt.reader == formats.READ_PSD:
        return psd.load(path)    # PSD і PSB (великий документ) читає psd-tools
    return images.load(path, profile)


def save_file(doc: Document, path: Path, jpeg_quality: int = images.DEFAULT_JPEG_QUALITY,
              maximize: bool = True, options: images.SaveOptions | None = None) -> None:
    """Зберегти документ; формат визначається розширенням."""
    path = Path(path)
    if path.suffix.lower() == pnx.EXTENSION:
        pnx.save(doc, path)
    elif path.suffix.lower() == psd.EXTENSION:
        psd.save(doc, path, maximize)
    else:
        images.save(doc, path, jpeg_quality, options)
