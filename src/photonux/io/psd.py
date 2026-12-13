"""Відкриття (етап 7а) і збереження (етап 7б) файлів PSD.

Розбір файлу робить бібліотека psd-tools (MIT). Тут — перенесення
шарів PSD у документ Photonux: назви, видимість, непрозорість, режими
накладання, «Фон», замки й маски шарів.

Чого Photonux ще не вміє (групи, текст, коригувальні шари, стилі…),
не губимо мовчки: такі зміни записуємо в doc.import_notes, і після
відкриття програма показує їх списком (див. STAGE-7.md).
"""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QT_TRANSLATE_NOOP
from psd_tools import PSDImage
from psd_tools.api import adjustments
from psd_tools.api.layers import (
    AdjustmentLayer, FillLayer, Group, PixelLayer, ShapeLayer, SmartObjectLayer, TypeLayer,
)
from psd_tools.compression import encode_rle
from psd_tools.constants import BlendMode, ChannelID, ColorMode, Resource, Tag

from photonux.core.blend import BLEND_MODES, IMPLEMENTED
from photonux.core.document import Document
from photonux.core.layer import Layer, background_name, empty_pixels
from photonux.io import psd_adjust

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
NOTE_ADJUSTMENTS = QT_TRANSLATE_NOOP(
    "PsdImport", "Adjustment layers that Photonux does not support yet were skipped.")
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
        return "adjustment", None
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

    # Корекції з CMYK чи відтінків сірого мають інші канали — їх не переносимо
    rgb = psd.color_mode == ColorMode.RGB
    for record in leaves:
        try:
            layer = _convert(record, width, height, notes, rgb)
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

def _convert(record, width: int, height: int, notes: list[str],
             rgb: bool = True) -> Layer | None:
    action, note = classify(type(record))
    if note:
        notes.append(note)
    if action == "skip":
        return None
    adjustment = None
    if action == "adjustment":
        # Коригувальний шар (етап 8б): параметри з блоку шару; невідомі види — пропускаємо
        adjustment = psd_adjust.read(record.tagged_blocks) if rgb else None
        if adjustment is None:
            notes.append(NOTE_ADJUSTMENTS)
            return None

    if adjustment is not None:
        pixels = empty_pixels(width, height)
    else:
        pixels = np.zeros((height, width, 4), np.uint8)
    left, top, right, bottom = record.bbox
    image = _layer_image(record) if record.has_pixels() and adjustment is None else None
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
    if adjustment is not None:
        layer.adjustment = adjustment
        layer.edit_mask = layer.mask is not None
        layer.lock_transparency = False   # у коригувального шару пікселів немає

    if record.has_effects() and any(effect.enabled for effect in record.effects):
        notes.append(NOTE_EFFECTS)
    if record.has_vector_mask():
        notes.append(NOTE_VECTOR_MASKS)
    if record.clipping:
        notes.append(NOTE_CLIPPING)
    return layer


def _layer_image(record) -> Image.Image | None:
    """Пікселі шару разом із прозорістю.

    Для CMYK-файлів без ICC-профілю psd-tools віддає шар у режимі CMYK без
    каналу прозорості (у Pillow CMYK його не має). Тоді прозорі ділянки
    ставали суцільними: текст — білими плашками, а краї вирізаних фото —
    «сміттям», яке в CS5 сховане. Тому прозорість читаємо окремо й
    накладаємо після перетворення в RGB."""
    image = record.topil()
    if image is None or "A" in image.getbands():
        return image
    channels = {info.id for info in record._record.channel_info}
    if ChannelID.TRANSPARENCY_MASK not in channels:
        return image
    alpha = record.topil(channel=ChannelID.TRANSPARENCY_MASK)
    if alpha is None or alpha.size != image.size:
        return image
    image = image.convert("RGB")
    image.putalpha(alpha.convert("L"))
    return image


def _convert_mask(record, layer: Layer, width: int, height: int) -> None:
    """Маска шару: усе полотно заповнюємо кольором тла маски, а зверху кладемо
    збережений прямокутник."""
    channels = {info.id for info in record._record.channel_info}
    if not record.has_mask() or ChannelID.USER_LAYER_MASK not in channels:
        return  # маски немає або вона лише векторна
    mask = record.mask
    default = int(mask.background_color) & 255
    data = np.full((height, width), default, np.uint8)
    image = mask.topil() if mask.width and mask.height else None
    if image is not None:  # порожній прямокутник — уся маска кольору тла
        _place(data, np.asarray(image.convert("L")), mask.left, mask.top)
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


# === Збереження (етап 7б) ============================================================
#
# Файл пишемо самі за відкритою специфікацією формату: так маємо повний контроль
# над «Фоном», юнікодними назвами й масками. Стиснення рядків (RLE) бере
# psd-tools (швидка реалізація на C).

_LAYER_STATE = 1024
_VERSION_INFO = 1057
_EXIF = 1058
_RESOLUTION = 1005


def save(doc: Document, path: Path, maximize: bool = True) -> None:
    """Зберегти документ у PSD (8 біт RGB) з шарами.

    maximize — «Максимальна сумісність» CS5: записати справжнє злите зображення,
    щоб файл могли переглянути програми, які не розуміють шарів."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    has_background = bool(doc.layers) and doc.layers[0].is_background
    channels = 3 if has_background else 4
    with open(tmp, "wb") as fp:
        fp.write(b"8BPS" + struct.pack(">H6xHIIHH", 1, channels, doc.height, doc.width, 8,
                                       int(ColorMode.RGB)))
        fp.write(struct.pack(">I", 0))                       # дані колірного режиму
        resources = _resources(doc, maximize)
        fp.write(struct.pack(">I", len(resources)) + resources)
        layers = _layer_info(doc, has_background)
        fp.write(struct.pack(">I", len(layers) + 8) + struct.pack(">I", len(layers)) + layers)
        fp.write(struct.pack(">I", 0))                       # глобальна маска — порожня
        fp.write(_merged(doc, channels, maximize))
    tmp.replace(path)


def _resource(key: int, data: bytes) -> bytes:
    block = b"8BIM" + struct.pack(">H", key) + b"\0\0" + struct.pack(">I", len(data)) + data
    return block + (b"\0" if len(data) % 2 else b"")


def _unicode(text: str) -> bytes:
    return struct.pack(">I", len(text)) + text.encode("utf-16-be")


def _resources(doc: Document, maximize: bool) -> bytes:
    res = int(round(doc.resolution * 65536))
    out = _resource(_RESOLUTION, struct.pack(">IHHIHH", res, 1, 1, res, 1, 1))
    out += _resource(_LAYER_STATE, struct.pack(">H", max(0, doc.active)))
    out += _resource(_VERSION_INFO, struct.pack(">I?", 1, maximize) + _unicode("Photonux")
                     + _unicode("Photonux") + struct.pack(">I", 1))
    if doc.exif:
        out += _resource(_EXIF, doc.exif)
    return out


def _rle(plane: np.ndarray) -> tuple[bytes, bytes]:
    """Стиснути площину (висота × ширина) → (довжини рядків, дані)."""
    h, w = plane.shape
    if h == 0 or w == 0:
        return b"", b""
    encoded = encode_rle(np.ascontiguousarray(plane).tobytes(), w, h, 8, 1)
    return encoded[:2 * h], encoded[2 * h:]


def _channel(plane: np.ndarray) -> bytes:
    if plane.size == 0:
        return struct.pack(">H", 0)                          # без даних
    counts, data = _rle(plane)
    return struct.pack(">H", 1) + counts + data


def _bbox(alpha: np.ndarray) -> tuple[int, int, int, int]:
    """(top, left, bottom, right) непрозорих пікселів; (0,0,0,0) — шар порожній."""
    rows = np.flatnonzero(alpha.any(axis=1))
    if rows.size == 0:
        return 0, 0, 0, 0
    cols = np.flatnonzero(alpha.any(axis=0))
    return int(rows[0]), int(cols[0]), int(rows[-1]) + 1, int(cols[-1]) + 1


def _pascal(name: str) -> bytes:
    raw = name.encode("mac_roman", errors="replace")[:255]
    data = bytes([len(raw)]) + raw
    return data + b"\0" * (-len(data) % 4)


def _tagged(key: bytes, data: bytes) -> bytes:
    data += b"\0" * (-len(data) % 2)
    return b"8BIM" + key + struct.pack(">I", len(data)) + data


def _layer_info(doc: Document, has_background: bool) -> bytes:
    records, images = [], []
    # Групи шарів у PSD — етап 10б; поки що їхні шари пишемо як звичайні
    written = [layer for layer in doc.layers if not layer.is_group]
    for index, layer in enumerate(written):
        background = has_background and index == 0
        pixels = layer.pixels
        if background:
            top, left, bottom, right = 0, 0, doc.height, doc.width
        elif layer.is_adjustment:
            top, left, bottom, right = 0, 0, 0, 0             # як у CS5: без пікселів
        else:
            top, left, bottom, right = _bbox(pixels[..., 3])
        crop = pixels[top:bottom, left:right]
        planes = [] if background else [(-1, crop[..., 3])]
        planes += [(0, crop[..., 0]), (1, crop[..., 1]), (2, crop[..., 2])]

        mask_block = b""
        if layer.mask is not None:
            mask = layer.mask
            mt, ml, mb, mr = _bbox(mask != layer.mask_default)
            planes.append((-2, mask[mt:mb, ml:mr]))
            flags = (2 if not layer.mask_enabled else 0)
            params = b""
            density = int(round(layer.mask_density * 255))
            if density < 255 or layer.mask_feather > 0:
                flags |= 16
                which = (1 if density < 255 else 0) | (2 if layer.mask_feather > 0 else 0)
                params = bytes([which])
                if density < 255:
                    params += bytes([density])
                if layer.mask_feather > 0:
                    params += struct.pack(">d", float(layer.mask_feather))
            mask_block = struct.pack(">4iBB", mt, ml, mb, mr, layer.mask_default & 255,
                                     flags) + params
            mask_block += b"\0" * max(0, 20 - len(mask_block))
            mask_block += b"\0" * (-len(mask_block) % 2)

        datas = [_channel(plane) for _, plane in planes]
        record = struct.pack(">4iH", top, left, bottom, right, len(planes))
        for (cid, _), data in zip(planes, datas):
            record += struct.pack(">hI", cid, len(data))
        mode = PSD_BLEND_MODES.get(layer.blend_mode, BlendMode.NORMAL)
        flags = (1 if layer.lock_transparency else 0) | (0 if layer.visible else 2) | 8
        if layer.is_adjustment:
            flags |= 16                  # як у Photoshop: пікселі шару не впливають на вигляд
        record += b"8BIM" + mode.value + struct.pack(">BBBx", int(round(layer.opacity * 255)),
                                                     0, flags)
        locks = (1 if layer.lock_transparency else 0) | (0x80000000 if layer.lock_all else 0)
        extra = struct.pack(">I", len(mask_block)) + mask_block
        extra += struct.pack(">I", 0)                         # діапазони накладання
        extra += _pascal(layer.name)
        if layer.is_adjustment:
            for key, data in psd_adjust.blocks(layer.adjustment):
                extra += _tagged(key, data)
        extra += _tagged(b"luni", _unicode(layer.name))
        extra += _tagged(b"lyid", struct.pack(">I", index + 1))
        extra += _tagged(b"lspf", struct.pack(">I", locks))
        record += struct.pack(">I", len(extra)) + extra
        records.append(record)
        images.extend(datas)

    count = len(written) if has_background else -len(written)
    body = struct.pack(">h", count) + b"".join(records) + b"".join(images)
    return body + b"\0" * (-len(body) % 4)


def _merged(doc: Document, channels: int, maximize: bool) -> bytes:
    """Злите зображення в кінці файлу. Прозорі ділянки CS5 зводить на білому тлі."""
    h, w = doc.height, doc.width
    if maximize:
        rgba = doc.composite()
        if channels == 3:
            rgb = rgba[..., :3]
        else:
            a = rgba[..., 3:4].astype(np.uint16)
            rgb = ((rgba[..., :3].astype(np.uint16) * a + 255 * (255 - a) + 127) // 255
                   ).astype(np.uint8)
        planes = [rgb[..., 0], rgb[..., 1], rgb[..., 2]]
        if channels == 4:
            planes.append(rgba[..., 3])
    else:
        # Без «Максимальної сумісності» CS5 пише порожнє (біле) зображення
        white = np.full((h, w), 255, np.uint8)
        planes = [white] * 3 + ([np.zeros((h, w), np.uint8)] if channels == 4 else [])
    encoded = [_rle(plane) for plane in planes]
    return (struct.pack(">H", 1) + b"".join(c for c, _ in encoded)
            + b"".join(d for _, d in encoded))
