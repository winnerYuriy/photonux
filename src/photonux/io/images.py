"""Відкриття та збереження звичайних зображень (PNG, JPG, BMP, WebP, TIFF).

Читання й запис робить бібліотека Pillow. Вона ж зберігає метадані
фото (EXIF: дата зйомки, камера) і правильно повертає фото з телефону.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from photonux.core.document import Document
from photonux.io import limits
from photonux.io.atomic import atomic_write

# Розширення, які можна відкрити
OPEN_EXTENSIONS = [".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"]
# Розширення, у які можна зберегти
SAVE_EXTENSIONS = [".png", ".jpg", ".jpeg"]

DEFAULT_JPEG_QUALITY = 10  # шкала 0–12, як у CS5

EXIF_ORIENTATION = 0x0112


def loses_layers(doc: Document) -> bool:
    """Чи пропаде щось при збереженні в PNG/JPEG: шари, маски, стилі, коригування.

    Ці формати зберігають лише зведену картинку.
    """
    if len(doc.layers) > 1:
        return True
    return any(layer.mask is not None or layer.style is not None
               or layer.is_adjustment or layer.is_group for layer in doc.layers)


def jpeg_quality_to_pillow(quality: int) -> int:
    """Перевести якість 0–12 (CS5) у шкалу Pillow 1–100 (приблизно)."""
    quality = max(0, min(12, quality))
    return round(10 + quality * 7.5)  # 0→10, 8→70, 10→85, 12→100


def load(path: Path) -> Document:
    path = Path(path)
    try:
        img = Image.open(path)
    except Image.DecompressionBombError as error:
        raise limits.TooLargeError(f"Зображення завелике: {_size_from(error)} пікселів. "
                                   f"Photonux відкриває до {limits.MAX_PIXELS // 10**6} Мп.") from error
    with img:
        limits.check_size(img.width, img.height, layers=1)
        img.load()
        dpi = img.info.get("dpi", (72, 72))[0] or 72
        # Повернути фото за EXIF-орієнтацією (фото з телефону)
        upright = ImageOps.exif_transpose(img)
        exif = upright.getexif()
        exif_bytes = exif.tobytes() if len(exif) else None
        rgba = np.array(upright.convert("RGBA"))
    return Document.from_pixels(path.name, rgba, resolution=float(dpi), path=path,
                                exif=exif_bytes, copy=False)


def _size_from(error: Exception) -> str:
    """Розмір із повідомлення Pillow «Image size (W pixels) ...»."""
    numbers = re.findall(r"\d+", str(error))
    return f"{int(numbers[0]):,}".replace(",", " ") if numbers else "?"


def save(doc: Document, path: Path, jpeg_quality: int = DEFAULT_JPEG_QUALITY) -> None:
    """Зберегти зведене зображення. Документ у редакторі не змінюється."""
    path = Path(path)
    ext = path.suffix.lower()
    pixels = doc.composite()
    dpi = (doc.resolution, doc.resolution)
    if ext in (".jpg", ".jpeg"):
        image = _on_white(pixels)
        fmt = "JPEG"
        kwargs = {"quality": jpeg_quality_to_pillow(jpeg_quality), "dpi": dpi}
        exif = _exif_without_orientation(doc.exif)
        if exif is not None:
            kwargs["exif"] = exif
    elif ext == ".png":
        image = Image.fromarray(pixels, "RGBA")
        fmt = "PNG"
        kwargs = {"dpi": dpi}
    else:
        raise ValueError(f"Непідтримуваний формат для збереження: {ext}")
    with atomic_write(path) as tmp:   # збій посеред запису не зіпсує старий файл
        image.save(tmp, fmt, **kwargs)


def _on_white(rgba: np.ndarray) -> Image.Image:
    """JPG не має прозорості: прозорі ділянки стають білими."""
    if (rgba[..., 3] == 255).all():  # звичайне фото без прозорості — без зайвих обчислень
        return Image.fromarray(np.ascontiguousarray(rgba[..., :3]), "RGB")
    rgb = rgba[..., :3].astype(np.float32)
    alpha = rgba[..., 3:4].astype(np.float32) / 255.0
    out = rgb * alpha + 255.0 * (1.0 - alpha)
    return Image.fromarray(np.rint(out).astype(np.uint8), "RGB")


def _exif_without_orientation(exif_bytes: bytes | None) -> Image.Exif | None:
    """Зображення вже повернуте, тому орієнтацію в EXIF скидаємо."""
    if not exif_bytes:
        return None
    exif = Image.Exif()
    exif.load(exif_bytes)
    if EXIF_ORIENTATION in exif:
        exif[EXIF_ORIENTATION] = 1
    return exif
