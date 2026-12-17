"""Каталог форматів файлів — одне джерело для всього, що стосується форматів.

З нього будуються фільтри вікон «Відкрити» і «Зберегти як», перевірка
перетягнутих файлів і вибір, чим читати файл. Тести звіряють із ним список MimeType у
.desktop і перелік форматів у README та на сайті, щоб вони не розходилися.

Ідея однієї таблиці форматів (не код) — з Kooka Pictura (GPL-3.0).
Назви й порядок фільтрів — як у вікнах «Відкрити» і «Зберегти як» CS5:
спершу «рідний» формат, далі за абеткою.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from photonux.core.i18n import QT_TRANSLATE_NOOP

# Чим читається файл
READ_PNX = "pnx"
READ_PSD = "psd"      # PSD і PSB — psd-tools
READ_IMAGE = "image"  # усе інше — Pillow

# Тип для .psb: у shared-mime-info його немає, реєструємо свій
# (packaging/appimage/photonux-mime.xml)
PSB_MIME = "image/x-photoshop-large-document"


@dataclass(frozen=True)
class FileFormat:
    key: str
    label: str                      # назва у фільтрі вікна (контекст перекладу "Formats")
    short: str                      # коротка назва для README і сайту
    extensions: tuple[str, ...]     # перше — основне
    mime_types: tuple[str, ...]
    reader: str
    can_save: bool = True           # є у «Зберегти як»

    def pattern(self) -> str:
        """«*.jpg *.jpeg *.jpe» — для фільтра вікна."""
        return " ".join("*" + ext for ext in self.extensions)


FORMATS: tuple[FileFormat, ...] = (
    FileFormat("pnx", QT_TRANSLATE_NOOP("Formats", "Photonux"), ".pnx",
               (".pnx",), ("application/x-photonux",), READ_PNX),
    FileFormat("psd", QT_TRANSLATE_NOOP("Formats", "Photoshop"), "PSD",
               (".psd",), ("image/vnd.adobe.photoshop",), READ_PSD),
    FileFormat("bmp", QT_TRANSLATE_NOOP("Formats", "BMP"), "BMP",
               (".bmp", ".dib"), ("image/bmp",), READ_IMAGE),
    FileFormat("gif", QT_TRANSLATE_NOOP("Formats", "CompuServe GIF"), "GIF",
               (".gif",), ("image/gif",), READ_IMAGE),
    FileFormat("jpeg", QT_TRANSLATE_NOOP("Formats", "JPEG"), "JPEG",
               (".jpg", ".jpeg", ".jpe"), ("image/jpeg",), READ_IMAGE),
    FileFormat("psb", QT_TRANSLATE_NOOP("Formats", "Large Document Format"), "PSB",
               (".psb",), (PSB_MIME,), READ_PSD, can_save=False),
    FileFormat("png", QT_TRANSLATE_NOOP("Formats", "PNG"), "PNG",
               (".png",), ("image/png",), READ_IMAGE),
    FileFormat("tga", QT_TRANSLATE_NOOP("Formats", "Targa"), "Targa",
               (".tga", ".vda", ".icb", ".vst"), ("image/x-tga",), READ_IMAGE),
    FileFormat("tiff", QT_TRANSLATE_NOOP("Formats", "TIFF"), "TIFF",
               (".tif", ".tiff"), ("image/tiff",), READ_IMAGE),
    FileFormat("webp", QT_TRANSLATE_NOOP("Formats", "WebP"), "WebP",
               (".webp",), ("image/webp",), READ_IMAGE),
)

# Назва першого фільтра вікна «Відкрити»
ALL_FORMATS = QT_TRANSLATE_NOOP("Formats", "All Formats")

_BY_EXTENSION = {ext: fmt for fmt in FORMATS for ext in fmt.extensions}


class UnsupportedFormatError(ValueError):
    """Файл з розширенням, якого немає в каталозі."""


def format_for(path: Path | str) -> FileFormat | None:
    """Формат файлу за розширенням (без урахування регістру) або None."""
    return _BY_EXTENSION.get(Path(path).suffix.lower())


def can_open(path: Path | str) -> bool:
    return format_for(path) is not None


def open_extensions() -> list[str]:
    """Усі розширення, які відкриває Photonux, у порядку каталогу."""
    return [ext for fmt in FORMATS for ext in fmt.extensions]


def save_formats() -> list[FileFormat]:
    """Формати «Зберегти як» у порядку вікна."""
    return [fmt for fmt in FORMATS if fmt.can_save]


def can_save(path: Path | str) -> bool:
    fmt = format_for(path)
    return fmt is not None and fmt.can_save


def mime_types() -> list[str]:
    """Типи файлів для MimeType у .desktop."""
    return [mime for fmt in FORMATS for mime in fmt.mime_types]
