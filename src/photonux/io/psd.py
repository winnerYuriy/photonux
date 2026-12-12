"""Відкриття файлів PSD (етап 7а).

Розбір файлу робить бібліотека psd-tools (MIT). Тут — перенесення
шарів PSD у документ Photonux: назви, видимість, непрозорість, режими
накладання, «Фон», замки й маски шарів.

Чого Photonux ще не вміє (групи, текст, коригувальні шари, стилі…),
не губимо мовчки: такі зміни записуємо в doc.import_notes, і після
відкриття програма показує їх списком (див. STAGE-7.md).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QT_TRANSLATE_NOOP
from psd_tools import PSDImage
from psd_tools.api import adjustments
from psd_tools.api.layers import (
    AdjustmentLayer, FillLayer, Group, PixelLayer, ShapeLayer, SmartObjectLayer, TypeLayer,
)
from psd_tools.constants import BlendMode, ChannelID, ColorMode, Resource, Tag

from photonux.core.blend import BLEND_MODES, IMPLEMENTED
from photonux.core.document import Document
from photonux.core.layer import Layer, background_name

EXTENSION = ".psd"

# Режими накладання: ключ Photonux → режим PSD (назви збігаються)
PSD_BLEND_MODES = {key: BlendMode[key.upper()] for key, _ in BLEND_MODES if key}
_FROM_PSD = {mode: key for key, mode in PSD_BLEND_MODES.items()}

# Що змінено під час відкриття (контекст перекладу "PsdImport")
NOTE_GROUPS = QT_TRANSLATE_NOOP(
    "PsdImport", "Layer groups were removed: their layers became ordinary layers.")
NOTE_GROUP_PROPS = QT_TRANSLATE_NOOP(
    "PsdImport", "The opacity, blend mode or mask of some groups was lost.")
NOTE_TEXT = QT_TRANSLATE_NOOP("PsdImport", "Text layers were rasterized.")
NOTE_SMART = QT_TRANSLATE_NOOP("PsdImport", "Smart objects were rasterized.")
NOTE_SHAPES = QT_TRANSLATE_NOOP("PsdImport", "Shape and fill layers were rasterized.")
NOTE_ADJUSTMENTS = QT_TRANSLATE_NOOP("PsdImport", "Adjustment layers were skipped.")
NOTE_EFFECTS = QT_TRANSLATE_NOOP("PsdImport", "Layer styles are not shown.")
NOTE_VECTOR_MASKS = QT_TRANSLATE_NOOP("PsdImport", "Vector masks are not shown.")
NOTE_CLIPPING = QT_TRANSLATE_NOOP("PsdImport", "Clipping masks are not applied.")
NOTE_FILL_OPACITY = QT_TRANSLATE_NOOP(
    "PsdImport", "Fill opacity was combined with layer opacity.")
NOTE_BLEND = QT_TRANSLATE_NOOP(
    "PsdImport", "Some blend modes are not supported yet and are shown as Normal.")
NOTE_OUTSIDE = QT_TRANSLATE_NOOP("PsdImport", "Pixels outside the canvas were cropped.")
NOTE_MODE = QT_TRANSLATE_NOOP("PsdImport", "The image was converted to 8-bit RGB.")
NOTE_EMPTY = QT_TRANSLATE_NOOP("PsdImport", "Layers that could not be read were skipped.")


class PsdError(Exception):
    """Файл не є PSD або пошкоджений."""


def classify(kind: type) -> tuple[str, str | None]:
    """Що робити з шаром цього виду: "pixels", "raster" (раструвати) або "skip"."""
    if issubclass(kind, TypeLayer):
        return "raster", NOTE_TEXT
    if issubclass(kind, SmartObjectLayer):
        return "raster", NOTE_SMART
    if issubclass(kind, (ShapeLayer, FillLayer, adjustments.SolidColorFill)):
        return "raster", NOTE_SHAPES
    if issubclass(kind, AdjustmentLayer):
        return "skip", NOTE_ADJUSTMENTS
    if issubclass(kind, PixelLayer):
        return "pixels", None
    return "skip", NOTE_EMPTY


def resolution_of(info) -> float:
    """Роздільна здатність із ресурсу ResolutionInfo (число з фіксованою комою 16.16,
    завжди в пікселях на дюйм)."""
    if info is None or not getattr(info, "horizontal", 0):
        return 72.0
    return round(info.horizontal / 65536, 3)


def load(path: Path) -> Document:
    path = Path(path)
    try:
        psd = PSDImage.open(path)
    except Exception as error:  # psd-tools кидає різні винятки на пошкоджених файлах
        raise PsdError(str(error) or type(error).__name__) from error

    notes: list[str] = []
    width, height = psd.width, psd.height
    if psd.color_mode != ColorMode.RGB or psd.depth != 8:
        notes.append(NOTE_MODE)
    resources = psd.image_resources
    doc = Document(path.name, width, height,
                   resolution=resolution_of(resources.get_data(Resource.RESOLUTION_INFO)),
                   path=path)
    exif = resources.get_data(Resource.EXIF_DATA_1)
    if isinstance(exif, (bytes, bytearray)) and exif:
        doc.exif = bytes(exif)

    leaves = [layer for layer in psd.descendants() if not layer.is_group()]
    if any(layer.is_group() for layer in psd.descendants()):
        notes.append(NOTE_GROUPS)
        if any(_group_changes_look(g) for g in psd.descendants() if g.is_group()):
            notes.append(NOTE_GROUP_PROPS)

    for record in leaves:
        try:
            layer = _convert(record, width, height, notes)
        except Exception:  # один зіпсований шар не повинен ламати весь файл
            layer = None
            notes.append(NOTE_EMPTY)
        if layer is not None:
            doc.layers.append(layer)

    if not doc.layers:
        # PSD без шарів (збережений без них) — беремо злите зображення
        try:
            image = psd.topil()
            if image is None:
                image = psd.composite()
        except Exception as error:
            raise PsdError(str(error) or type(error).__name__) from error
        flat = Document.from_pixels(path.name, _to_rgba(image), resolution=doc.resolution,
                                    path=path, exif=doc.exif, copy=False)
        flat.import_notes = _unique(notes)
        return flat

    _mark_background(psd, leaves, doc)
    has_groups = NOTE_GROUPS in notes
    doc.active = len(doc.layers) - 1 if has_groups or len(doc.layers) != len(leaves) \
        else _active_index(psd, len(doc.layers))
    doc.import_notes = _unique(notes)
    return doc


# --- перенесення одного шару ---------------------------------------------------------

def _convert(record, width: int, height: int, notes: list[str]) -> Layer | None:
    action, note = classify(type(record))
    if note:
        notes.append(note)
    if action == "skip":
        return None

    pixels = np.zeros((height, width, 4), np.uint8)
    left, top, right, bottom = record.bbox
    image = record.topil() if record.has_pixels() else None
    if image is None and action == "raster":
        image = record.composite()
        if image is not None:
            left, top = record.bbox[:2]
    if image is not None:
        if _place(pixels, _to_rgba(image), left, top):
            notes.append(NOTE_OUTSIDE)

    opacity = record.opacity / 255
    fill = record.tagged_blocks.get_data(Tag.BLEND_FILL_OPACITY)
    if fill is not None and int(fill) < 255:
        # Без стилів «Заливка» діє як ще одна непрозорість (для більшості режимів)
        opacity *= int(fill) / 255
        notes.append(NOTE_FILL_OPACITY)

    mode = _FROM_PSD.get(record.blend_mode)
    if mode is None:
        mode = "normal"
    if mode not in IMPLEMENTED:
        # Режим лишаємо (щоб не загубити при збереженні), а показуємо як «Звичайний»
        notes.append(NOTE_BLEND)

    locks = record.locks
    layer = Layer(
        name=record.name,
        pixels=pixels,
        visible=record.is_visible(),
        opacity=opacity,
        blend_mode=mode,
        lock_transparency=bool(locks and locks.transparency),
        lock_all=bool(locks and locks.complete),
    )
    _convert_mask(record, layer, width, height)

    if record.has_effects() and any(effect.enabled for effect in record.effects):
        notes.append(NOTE_EFFECTS)
    if record.has_vector_mask():
        notes.append(NOTE_VECTOR_MASKS)
    if record.clipping:
        notes.append(NOTE_CLIPPING)
    return layer


def _convert_mask(record, layer: Layer, width: int, height: int) -> None:
    """Маска шару: усе полотно заповнюємо кольором тла маски, а зверху кладемо
    збережений прямокутник."""
    if not record.has_mask():
        return
    mask = record.mask
    image = mask.topil()
    if image is None:  # лише векторна маска
        return
    default = int(mask.background_color) & 255
    data = np.full((height, width), default, np.uint8)
    array = np.asarray(image.convert("L"))
    _place(data, array, mask.left, mask.top)
    layer.mask = data
    layer.mask_default = default
    layer.mask_enabled = not mask.disabled
    params = mask.parameters
    if params is not None:
        if params.user_mask_density is not None:
            layer.mask_density = params.user_mask_density / 255
        if params.user_mask_feather is not None:
            layer.mask_feather = float(params.user_mask_feather)


def _place(dst: np.ndarray, src: np.ndarray, left: int, top: int) -> bool:
    """Покласти src у dst з точки (left, top). True — частина вийшла за полотно."""
    h, w = src.shape[:2]
    H, W = dst.shape[:2]
    x0, y0 = max(left, 0), max(top, 0)
    x1, y1 = min(left + w, W), min(top + h, H)
    if x1 > x0 and y1 > y0:
        dst[y0:y1, x0:x1] = src[y0 - top:y1 - top, x0 - left:x1 - left]
    outside = left < 0 or top < 0 or left + w > W or top + h > H
    if outside and src.ndim == 3:
        # Порожні (прозорі) краї за полотном — не втрата
        visible = src[..., 3] > 0
        inside = np.zeros_like(visible)
        inside[y0 - top:y1 - top, x0 - left:x1 - left] = True
        return bool((visible & ~inside).any())
    return outside


def _to_rgba(image: Image.Image) -> np.ndarray:
    """Будь-який режим PIL (RGB, L, LA, CMYK, I;16…) → RGBA 8 біт."""
    if image.mode in ("I;16", "I;16B", "I", "F"):
        array = np.asarray(image, np.float64)
        top = 65535.0 if image.mode.startswith("I;16") or array.max() > 255 else 255.0
        image = Image.fromarray(np.clip(array / top * 255 + 0.5, 0, 255).astype(np.uint8), "L")
    return np.array(image.convert("RGBA"))


# --- «Фон», вибраний шар -------------------------------------------------------------

def _mark_background(psd: PSDImage, leaves: list, doc: Document) -> None:
    """У CS5 «Фон» — нижній шар без каналу прозорості. Тоді й кількість шарів
    у файлі записано додатним числом (від'ємне — у злитому зображенні є прозорість)."""
    bottom = leaves[0]
    if len(psd) == 0 or bottom is not psd[0]:  # нижній шар має бути поза групами
        return
    count = psd._record.layer_and_mask_information.layer_info.layer_count
    channels = {info.id for info in bottom._record.channel_info}
    if count < 0 and ChannelID.TRANSPARENCY_MASK in channels:
        return
    layer = doc.layers[0]
    if bottom.bbox != (0, 0, doc.width, doc.height) or not (layer.pixels[..., 3] == 255).all():
        return
    layer.is_background = True
    layer.name = background_name() if layer.name in ("Background", background_name()) \
        else layer.name
    layer.opacity, layer.blend_mode = 1.0, "normal"
    # CS5 пише «Фону» замок прозорості й положення; у Photonux «Фон» їх не має
    layer.lock_transparency = False


def _active_index(psd: PSDImage, count: int) -> int:
    """Вибраний шар із ресурсу «Layer state» (номер від низу), інакше — верхній.
    Номер рахує всі записи шарів, тому беремо його лише без груп і пропусків."""
    index = psd.image_resources.get_data(Resource.LAYER_STATE_INFO)
    try:
        index = int(index)
    except (TypeError, ValueError):
        return count - 1
    return index if 0 <= index < count else count - 1


def _group_changes_look(group: Group) -> bool:
    """Чи впливала група на вигляд (крім видимості — її переносимо на шари)."""
    return (group.opacity < 255 or group.blend_mode not in (BlendMode.PASS_THROUGH,
                                                            BlendMode.NORMAL)
            or group.has_mask())


def _unique(notes: list[str]) -> list[str]:
    return list(dict.fromkeys(notes))
