"""Відкриття та збереження звичайних зображень (PNG, JPEG, BMP, GIF, Targa, TIFF, WebP).

Читання й запис робить бібліотека Pillow. Вона ж зберігає метадані
фото (EXIF: дата зйомки, камера) і правильно повертає фото з телефону.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps

from photonux.core.document import Document
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.io import formats, limits
from photonux.io.atomic import atomic_write

# Які розширення відкриваються — див. каталог photonux.io.formats
# Розширення, у які можна зберегти зведене зображення (без шарів)
SAVE_EXTENSIONS = [ext for fmt in formats.save_formats() if fmt.reader == formats.READ_IMAGE
                   for ext in fmt.extensions]

# Формати з власним вікном параметрів (JPEG має своє — JpegDialog)
OPTION_FORMATS = ("tiff", "bmp", "gif", "tga", "webp")

TIFF_COMPRESSIONS = {"none": None, "lzw": "tiff_lzw", "zip": "tiff_adobe_deflate",
                     "jpeg": "jpeg"}

DEFAULT_JPEG_QUALITY = 10  # шкала 0–12, як у CS5

EXIF_ORIENTATION = 0x0112

# Що змінено при відкритті: показується після відкриття, як і для PSD
NOTE_DEPTH = QT_TRANSLATE_NOOP(
    "PsdImport", "The image has 16 bits per channel. Photonux works with 8 bits, "
                 "so tones were rounded.")
NOTE_PAGES = QT_TRANSLATE_NOOP(
    "PsdImport", "The file has several pages. Only the first page was opened.")
NOTE_FRAMES = QT_TRANSLATE_NOOP(
    "PsdImport", "The image is animated. Only the first frame was opened.")
NOTE_PROFILE = QT_TRANSLATE_NOOP(
    "PsdImport", "The file's color profile is not applied. Colors are shown as sRGB.")

# Режими Pillow з цілими понад 8 біт (16-бітні PNG/TIFF у відтінках сірого)
_WIDE_MODES = ("I;16", "I;16L", "I;16B", "I;16N", "I")


@dataclass
class SaveOptions:
    """Параметри збереження з вікон «Параметри …». Типові значення — як у CS5."""

    jpeg_quality: int = DEFAULT_JPEG_QUALITY   # 0–12
    tiff_compression: str = "none"             # none / lzw / zip / jpeg
    tiff_quality: int = DEFAULT_JPEG_QUALITY   # 0–12, для стиснення JPEG
    tiff_transparency: bool = True             # «Зберегти прозорість»
    bmp_depth: int = 24                        # 24 / 32 біти
    gif_colors: int = 256                      # «Індексовані кольори»: 2–256
    gif_dither: bool = True                    # дизеринг «Дифузія»
    gif_transparency: bool = True
    gif_interlaced: bool = False               # «Параметри GIF»: порядок рядків
    tga_depth: int = 24                        # 24 / 32 біти на піксель
    tga_rle: bool = False                      # «Стиснути (RLE)»
    webp_quality: int = 90                     # 0–100 [понад CS5]
    webp_lossless: bool = False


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


# Що робити з вбудованим профілем, відмінним від sRGB (як у CS5 «Невідповідність
# вбудованого профілю»): перетворити кольори в sRGB або відкинути профіль
PROFILE_CONVERT = "convert"
PROFILE_DISCARD = "discard"

# Як CS5 перетворює за замовчуванням: відносний колориметричний метод
# із компенсацією точки чорного
_INTENT = ImageCms.Intent.RELATIVE_COLORIMETRIC
_FLAGS = ImageCms.Flags.BLACKPOINTCOMPENSATION
_SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
SRGB_PROFILE = _SRGB.tobytes()   # вбудовується при збереженні JPEG, PNG, TIFF, WebP


def foreign_profile_name(path: Path) -> str | None:
    """Назва вбудованого профілю, якщо це не sRGB (None — sRGB, немає або не прочитати).

    Читається лише заголовок файлу, тож це швидко: вікно «Невідповідність
    профілю» можна показати ще до того, як файл почне відкриватися.
    """
    try:
        with Image.open(path) as img:
            profile = img.info.get("icc_profile")
    except Exception:   # пошкоджений файл: помилку покаже саме відкриття
        return None
    if not profile or _is_srgb(profile):
        return None
    try:
        name = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(profile)))
    except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
        return None   # зіпсований профіль: після відкриття буде примітка
    return name.strip() or "?"


def load(path: Path, profile: str = PROFILE_CONVERT) -> Document:
    """Відкрити зображення. profile — що робити з профілем, відмінним від sRGB."""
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
        notes: list[str] = []
        icc = img.info.get("icc_profile")
        convert = profile == PROFILE_CONVERT and not _is_srgb(icc)
        if upright.mode in _WIDE_MODES:
            rgba = _wide_gray_to_rgba(upright)
            notes.append(NOTE_DEPTH)
            if convert:
                notes.append(NOTE_PROFILE)
        else:
            source = upright
            if convert:
                converted = _to_srgb(upright, icc or b"")
                if converted is None:
                    notes.append(NOTE_PROFILE)   # профіль не вдалося застосувати
                else:
                    source = converted
            rgba = np.array(source.convert("RGBA"))
        if getattr(img, "n_frames", 1) > 1:
            # Анімація (GIF, WebP, APNG) — кадри, багатосторінковий TIFF — сторінки
            notes.append(NOTE_PAGES if img.format == "TIFF" else NOTE_FRAMES)
    doc = Document.from_pixels(path.name, rgba, resolution=float(dpi), path=path,
                               exif=exif_bytes, copy=False)
    doc.import_notes = notes
    return doc


def _to_srgb(image: Image.Image, profile: bytes) -> Image.Image | None:
    """Перетворити кольори з вбудованого профілю в sRGB (None — не вдалося).

    Профілі RGB, CMYK і відтінків сірого; прозорість зберігається.
    """
    try:
        source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
        space = source.profile.xcolor_space.strip()
        alpha = image.getchannel("A") if "A" in image.getbands() else None
        if space == "RGB":
            image = image.convert("RGB")
        elif space == "CMYK" and image.mode == "CMYK":
            pass
        elif space == "GRAY":
            image = image.convert("L")
        else:
            return None
        result = ImageCms.profileToProfile(image, source, _SRGB, renderingIntent=_INTENT,
                                           outputMode="RGB", flags=_FLAGS)
    except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
        return None
    if result is None:
        return None
    if alpha is not None:
        result.putalpha(alpha)
    return result


def _wide_gray_to_rgba(image: Image.Image) -> np.ndarray:
    """16 біт → 8 біт зі збереженням тонів.

    Pillow при convert("RGBA") обрізає такі значення до 0–255, і майже вся
    картинка стає білою. Тут беремо старші 8 біт діапазону 0…65535.
    """
    values = np.asarray(image).astype(np.int64)
    gray = (np.clip(values, 0, 65535) >> 8).astype(np.uint8)
    rgba = np.empty(gray.shape + (4,), np.uint8)
    rgba[..., :3] = gray[..., None]
    rgba[..., 3] = 255
    return rgba


def _is_srgb(profile: bytes | None) -> bool:
    """Чи кольори файлу вже в sRGB (або профілю немає)."""
    if not profile:
        return True
    try:
        description = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(profile)))
    except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
        return False
    return "srgb" in description.lower()


def _size_from(error: Exception) -> str:
    """Розмір із повідомлення Pillow «Image size (W pixels) ...»."""
    numbers = re.findall(r"\d+", str(error))
    return f"{int(numbers[0]):,}".replace(",", " ") if numbers else "?"


def save(doc: Document, path: Path, jpeg_quality: int = DEFAULT_JPEG_QUALITY,
         options: SaveOptions | None = None) -> None:
    """Зберегти зведене зображення. Документ у редакторі не змінюється."""
    path = Path(path)
    options = options or SaveOptions()
    fmt = formats.format_for(path)
    if fmt is None or not fmt.can_save or fmt.reader != formats.READ_IMAGE:
        raise ValueError(f"Непідтримуваний формат для збереження: {path.suffix.lower()}")
    pixels = doc.composite()
    dpi = (doc.resolution, doc.resolution)
    if fmt.key == "jpeg":
        image = _on_white(pixels)
        kind = "JPEG"
        kwargs = {"quality": jpeg_quality_to_pillow(jpeg_quality), "dpi": dpi,
                  "icc_profile": SRGB_PROFILE}
        exif = _exif_without_orientation(doc.exif)
        if exif is not None:
            kwargs["exif"] = exif
    elif fmt.key == "png":
        image = Image.fromarray(pixels, "RGBA")
        kind = "PNG"
        kwargs = {"dpi": dpi, "icc_profile": SRGB_PROFILE}
    elif fmt.key == "tiff":
        image = _with_alpha(pixels) if options.tiff_transparency else _on_white(pixels)
        kind = "TIFF"
        kwargs = {"dpi": dpi, "icc_profile": SRGB_PROFILE}
        compression = TIFF_COMPRESSIONS.get(options.tiff_compression)
        if compression:
            kwargs["compression"] = compression
        if compression == "jpeg":
            kwargs["quality"] = jpeg_quality_to_pillow(options.tiff_quality)
    elif fmt.key == "bmp":
        image = Image.fromarray(pixels, "RGBA") if options.bmp_depth == 32 else _on_white(pixels)
        kind = "BMP"
        kwargs = {"dpi": dpi}
    elif fmt.key == "gif":
        image, kwargs = _indexed(pixels, options)
        kind = "GIF"
        kwargs["interlace"] = options.gif_interlaced
    elif fmt.key == "tga":
        image = Image.fromarray(pixels, "RGBA") if options.tga_depth == 32 else _on_white(pixels)
        kind = "TGA"
        kwargs = {"compression": "tga_rle" if options.tga_rle else None}
    else:   # webp
        image = _with_alpha(pixels)
        kind = "WEBP"
        kwargs = {"quality": options.webp_quality, "lossless": options.webp_lossless,
                  "icc_profile": SRGB_PROFILE}
    with atomic_write(path) as tmp:   # збій посеред запису не зіпсує старий файл
        image.save(tmp, kind, **kwargs)


def _with_alpha(rgba: np.ndarray) -> Image.Image:
    """Канал прозорості пишемо, лише якщо він потрібен (як CS5)."""
    if (rgba[..., 3] == 255).all():
        return Image.fromarray(np.ascontiguousarray(rgba[..., :3]), "RGB")
    return Image.fromarray(rgba, "RGBA")


def _indexed(rgba: np.ndarray, options: SaveOptions) -> tuple[Image.Image, dict]:
    """Спрощена «Індексовані кольори» CS5: локальна палітра до 256 кольорів.

    Напівпрозорі пікселі змішуються з білим (матовий колір CS5 за замовчуванням),
    пікселі з непрозорістю менше 50 % стають прозорими.
    """
    rgb = _on_white(rgba)
    clear = rgba[..., 3] < 128 if options.gif_transparency else None
    has_clear = clear is not None and bool(clear.any())
    colors = max(1, min(256, options.gif_colors) - (1 if has_clear else 0))
    dither = Image.Dither.FLOYDSTEINBERG if options.gif_dither else Image.Dither.NONE
    image = rgb.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=dither)
    if not has_clear:
        return image, {}
    palette = (image.getpalette() or [])[:colors * 3]
    palette += [0] * (colors * 3 - len(palette))
    index = np.array(image)
    index[clear] = colors
    indexed = Image.fromarray(index.astype(np.uint8), "P")
    indexed.putpalette(palette + [255, 255, 255])
    return indexed, {"transparency": colors}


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
