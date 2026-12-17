"""Відкриття (етап 7а) і збереження (етап 7б) файлів PSD.

Розбір файлу робить бібліотека psd-tools (MIT). Тут — перенесення
шарів PSD у документ Photonux: назви, видимість, непрозорість, режими
накладання, «Фон», замки й маски шарів; групи, обтравлювальні маски
й колір шару (етап 10б).

Чого Photonux ще не вміє (текст, смарт-об'єкти, стилі…),
не губимо мовчки: такі зміни записуємо в doc.import_notes, і після
відкриття програма показує їх списком (див. STAGE-7.md).
"""

from __future__ import annotations

import gc
import io
import struct
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api import adjustments
from psd_tools.api.layers import (
    AdjustmentLayer, FillLayer, PixelLayer, ShapeLayer, SmartObjectLayer, TypeLayer,
)
from psd_tools.compression import encode_rle
from psd_tools.psd.descriptor import Bool
from psd_tools.constants import BlendMode, ChannelID, ColorMode, Resource, SectionDivider, Tag

from photonux.core import outside as offcanvas
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.blend import BLEND_MODES, IMPLEMENTED
from photonux.core.document import Document
from photonux.core.guides import HORIZONTAL, VERTICAL, Guide
from photonux.core.groups import (
    PASS_THROUGH, children, clip_base, new_group, parent_index, subtree_start, top_items,
)
from photonux.core.layer import COLOR_KEYS, Layer, background_name, empty_pixels
from photonux.io import pat, psd_adjust, psd_pattern, psd_styles
from photonux.io import limits
from photonux.io.atomic import atomic_write

EXTENSION = ".psd"

# Режими накладання: ключ Photonux → режим PSD (назви збігаються)
PSD_BLEND_MODES = {key: BlendMode[key.upper()] for key, _ in BLEND_MODES if key}
_FROM_PSD = {mode: key for key, mode in PSD_BLEND_MODES.items()}

# Що змінено під час відкриття (контекст перекладу "PsdImport")
NOTE_TEXT = QT_TRANSLATE_NOOP("PsdImport", "Text layers were rasterized.")
NOTE_SMART = QT_TRANSLATE_NOOP("PsdImport", "Smart objects were rasterized.")
NOTE_SHAPES = QT_TRANSLATE_NOOP("PsdImport", "Shape and fill layers were rasterized.")
NOTE_ADJUSTMENTS = QT_TRANSLATE_NOOP(
    "PsdImport", "Adjustment layers that Photonux does not support yet were skipped.")
NOTE_PATTERN_EFFECTS = QT_TRANSLATE_NOOP(
    "PsdImport", "Some layer effects use patterns that are missing from the file: they are "
                 "not shown (but are kept in the file).")
NOTE_NOISE = QT_TRANSLATE_NOOP(
    "PsdImport", "Noise gradients are drawn by Photonux's own generator and may look "
                 "different.")
NOTE_VECTOR_MASKS = QT_TRANSLATE_NOOP("PsdImport", "Vector masks are not shown.")
NOTE_CLIPPING = QT_TRANSLATE_NOOP("PsdImport", "Clipping masks are not applied.")
NOTE_BLEND = QT_TRANSLATE_NOOP(
    "PsdImport", "Some blend modes are not supported yet and are shown as Normal.")
NOTE_MODE = QT_TRANSLATE_NOOP("PsdImport", "The image was converted to 8-bit RGB.")
NOTE_EMPTY = QT_TRANSLATE_NOOP("PsdImport", "Layers that could not be read were skipped.")
NOTE_HUGE_LAYERS = QT_TRANSLATE_NOOP(
    "PsdImport", "Layers far larger than the canvas were left empty.")

# Шар PSD розпаковується цілком, а вже потім ділиться на полотно й те, що за ним. Шар у багато
# разів більший за полотно (12000×12000 на 100×100) забрав би гігабайти пам'яті.
OVERSIZE_FACTOR = 16
MIN_OVERSIZE_PIXELS = 64 * 2**20 // 4   # до 64 МБ RGBA шар відкриваємо завжди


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
    """Відкрити PSD як документ Photonux."""
    path = Path(path)
    try:
        return _load(path)
    finally:
        # psd-tools тримає розібраний файл у циклічних посиланнях: без прибирання
        # він займав би пам'ять ще стільки, скільки всі шари (INFO-3 аудиту)
        gc.collect()


def _load(path: Path) -> Document:
    try:
        psd = PSDImage.open(path)
    except Exception as error:  # psd-tools кидає різні винятки на пошкоджених файлах
        raise PsdError(str(error) or type(error).__name__) from error

    notes: list[str] = []
    width, height = psd.width, psd.height
    # Поки шари перетворюються, psd-tools тримає в пам'яті ще й дані файлу
    limits.check_size(width, height, layers=sum(1 for _ in psd.descendants()),
                      extra=path.stat().st_size)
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
    # Корекції з CMYK чи відтінків сірого мають інші канали — їх не переносимо
    rgb = psd.color_mode == ColorMode.RGB
    by_id: dict[int, Layer] = {}
    # Візерунки документа (блок «Patt»): на них посилаються ефекти й шари-заливки
    with psd_pattern.using(_document_patterns(psd)):
        _read_items(psd, 0, doc.layers, by_id, width, height, notes, rgb)
    _check_clipping(doc.layers, notes)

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
    _read_selection(psd, doc, by_id)
    doc.guides = _load_guides(resources)
    light = psd_styles.read_global_light(resources)
    if light is not None:
        doc.global_angle, doc.global_altitude = light
    doc.import_notes = _unique(notes)
    return doc


def _document_patterns(psd: PSDImage) -> list:
    blocks = psd._record.layer_and_mask_information.tagged_blocks
    out = []
    if blocks is None:
        return out
    for tag in (Tag.PATTERNS1, Tag.PATTERNS2, Tag.PATTERNS3):
        data = blocks.get_data(tag)
        if data is not None:
            try:
                out.extend(pat.read_block(data))
            except Exception:  # пошкоджений блок візерунків не повинен ламати файл
                continue
    return out


def _load_guides(resources) -> list[Guide]:
    try:
        return read_guides(resources.get_data(_GRID_GUIDES))
    except Exception:   # пошкоджений ресурс — просто без напрямних
        return []


# --- групи (етап 10б) ---------------------------------------------------------------

def _read_items(container, depth: int, out: list[Layer], by_id: dict, width: int,
                height: int, notes: list[str], rgb: bool) -> None:
    """Перенести вміст групи (або всього файлу) у плаский список Photonux:
    знизу вгору, група — одразу над своїм вмістом, depth — вкладеність."""
    for record in container:
        if record.is_group():
            _read_items(record, depth + 1, out, by_id, width, height, notes, rgb)
            layer = _convert_group(record, depth, width, height, notes)
        else:
            try:
                layer = _convert(record, width, height, notes, rgb)
            except Exception:  # один зіпсований шар не повинен ламати весь файл
                layer = None
                notes.append(NOTE_EMPTY)
            if layer is None:
                continue
            layer.depth = depth
        layer.clipped = bool(record.clipping)
        layer.color = _color_of(record)
        out.append(layer)
        by_id[record.layer_id] = layer


def _convert_group(record, depth: int, width: int, height: int,
                   notes: list[str] | None = None) -> Layer:
    """Група CS5 → група Photonux: назва, видимість, згорнутість, непрозорість,
    режим, маска, замки й колір."""
    mode = record.blend_mode
    key = PASS_THROUGH if mode == BlendMode.PASS_THROUGH else _FROM_PSD.get(mode, "normal")
    layer = new_group(record.name, width, height, key, record.opacity / 255, depth)
    layer.visible = record.visible
    divider = record.tagged_blocks.get_data(Tag.SECTION_DIVIDER_SETTING)
    kind = getattr(divider, "kind", SectionDivider.OPEN_FOLDER)
    layer.expanded = kind != SectionDivider.CLOSED_FOLDER
    locks = record.locks
    layer.lock_all = bool(locks and locks.complete)
    _convert_mask(record, layer, width, height, notes)
    layer.style = _read_style(record, notes if notes is not None else [])
    return layer


def _read_style(record, notes: list[str]):
    """Стиль шару (етап 11б): ефекти, «Параметри накладання», «Накладати, якщо»."""
    style, unsupported = psd_styles.read_style(record.tagged_blocks)
    style = psd_styles.read_blend_if(record._record, style)
    if unsupported:
        notes.append(NOTE_PATTERN_EFFECTS)
    return style


def _color_of(record) -> str:
    """Колір рядка в палітрі (блок lclr): 0 — немає, 1 — червоний … 7 — сірий."""
    value = record.tagged_blocks.get_data(Tag.SHEET_COLOR_SETTING)
    try:
        index = int(value)
    except (TypeError, ValueError):
        return "none"
    return COLOR_KEYS[index] if 0 <= index < len(COLOR_KEYS) else "none"


def _check_clipping(layers: list[Layer], notes: list[str]) -> None:
    """Обтравлювання, яке Photonux не вміє показати (основа — група чи
    коригувальний шар), лишаємо у файлі, але повідомляємо."""
    for index, layer in enumerate(layers):
        if layer.clipped and clip_base(layers, index) is None and _has_base_below(layers, index):
            notes.append(NOTE_CLIPPING)
            return


def _has_base_below(layers: list[Layer], index: int) -> bool:
    """Чи є під шаром у тій самій групі хоч що-небудь (найнижчий шар групи
    з прапорцем обтравлювання CS5 показує як звичайний — як і Photonux)."""
    parent = parent_index(layers, index)
    siblings = children(layers, parent) if parent is not None else top_items(layers)
    return siblings.index(index) > 0


# --- перенесення одного шару ---------------------------------------------------------

def _convert(record, width: int, height: int, notes: list[str],
             rgb: bool = True) -> Layer | None:
    action, note = classify(type(record))
    if note:
        notes.append(note)
    if action == "skip":
        return None
    fill_content = None
    if action == "raster" and not record.has_vector_mask():
        # Шар-заливка кольором, градієнтом чи візерунком; фігури — растр
        from photonux.io.psd_gradient import read_fill
        fill_content = read_fill(record.tagged_blocks)
        if fill_content is not None:
            if notes and notes[-1] == note:
                notes.pop()   # шар не раструється
            action = "fill"
    adjustment = None
    if action == "adjustment":
        # Коригувальний шар (етап 8б): параметри з блоку шару; невідомі види — пропускаємо
        adjustment = psd_adjust.read(record.tagged_blocks) if rgb else None
        if adjustment is None:
            notes.append(NOTE_ADJUSTMENTS)
            return None

    if adjustment is not None:
        pixels = empty_pixels(width, height)
    elif fill_content is not None:
        pixels = fill_content.render(width, height)
    else:
        pixels = np.zeros((height, width, 4), np.uint8)
    left, top, right, bottom = record.bbox
    huge = _far_larger_than_canvas(record.bbox, width, height)
    if huge:
        notes.append(NOTE_HUGE_LAYERS)
    image = (_layer_image(record) if record.has_pixels() and adjustment is None and not huge
             and fill_content is None else None)
    if image is None and action == "raster" and not huge:
        image = _composite_without_effects(record)
        if image is not None:
            left, top = record.bbox[:2]
    outside = None
    if image is not None:
        rgba = _to_rgba(image)
        h, w = rgba.shape[:2]
        if adjustment is None and (left < 0 or top < 0 or left + w > width
                                   or top + h > height):
            # Як у CS5: пікселі за межами полотна лишаються в шарі (core.outside)
            pixels, outside = offcanvas.split(rgba, left, top, width, height)
        else:
            _place(pixels, rgba, left, top)

    opacity = record.opacity / 255
    fill = record.tagged_blocks.get_data(Tag.BLEND_FILL_OPACITY)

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
        visible=record.visible,
        opacity=opacity,
        blend_mode=mode,
        lock_transparency=bool(locks and locks.transparency),
        lock_all=bool(locks and locks.complete),
    )
    layer.outside = outside
    _convert_mask(record, layer, width, height, notes)
    if adjustment is not None:
        layer.adjustment = adjustment
        layer.edit_mask = layer.mask is not None
        layer.lock_transparency = False   # у коригувального шару пікселів немає
    if fill_content is not None:
        layer.fill = fill_content
        layer.edit_mask = layer.mask is not None
        layer.lock_transparency = False

    if fill is not None:
        layer.fill_opacity = int(fill) / 255
    layer.style = _read_style(record, notes)
    if record.has_vector_mask():
        notes.append(NOTE_VECTOR_MASKS)
    if _uses_noise_gradient(layer):
        notes.append(NOTE_NOISE)
    return layer


def _uses_noise_gradient(layer: Layer) -> bool:
    """Шумовий градієнт у шарі-заливці, «Карті градієнта» чи ефектах шару."""
    from photonux.core import adjust_layer as al
    from photonux.core.gradient import NOISE

    found = []
    if layer.fill is not None:
        found.append(layer.fill.gradient)
    adjustment = layer.adjustment
    if adjustment is not None and adjustment.kind == al.GRADIENT_MAP:
        found.append(adjustment.settings.gradient)
    if layer.style is not None:
        found += [e.params["gradient"] for key, e in layer.style.effects.items()
                  if e.present and (key == "gradient_overlay"
                                    or e.params.get("fill_type") == "gradient")]
    return any(g.kind == NOISE for g in found)


def _far_larger_than_canvas(bbox, width: int, height: int) -> bool:
    """Шар настільки більший за полотно, що розпаковувати його небезпечно для пам'яті."""
    left, top, right, bottom = bbox
    area = max(right - left, 0) * max(bottom - top, 0)
    if area <= max(width * height, MIN_OVERSIZE_PIXELS):
        return False
    if area > OVERSIZE_FACTOR * width * height:
        return True
    limits.check_size(right - left, bottom - top, layers=1)   # чи вміститься в пам'ять
    return False


def _composite_without_effects(record):
    """Растеризувати текст чи фігуру без ефектів: ефекти Photonux малює сам зі стилю,
    інакше обведення й накладання вийшли б двічі."""
    lfx2 = record.tagged_blocks.get_data(Tag.OBJECT_BASED_EFFECTS_LAYER_INFO)
    if lfx2 is None or b"masterFXSwitch" not in lfx2:
        return record.composite()
    switch = lfx2[b"masterFXSwitch"]
    lfx2[b"masterFXSwitch"] = Bool(False)
    try:
        return record.composite()
    finally:
        lfx2[b"masterFXSwitch"] = switch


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


def _convert_mask(record, layer: Layer, width: int, height: int,
                  notes: list[str] | None = None) -> None:
    """Маска шару: усе полотно заповнюємо кольором тла маски, а зверху кладемо
    збережений прямокутник."""
    channels = {info.id for info in record._record.channel_info}
    if not record.has_mask() or ChannelID.USER_LAYER_MASK not in channels:
        return  # маски немає або вона лише векторна
    mask = record.mask
    default = int(mask.background_color) & 255
    data = np.full((height, width), default, np.uint8)
    image = None
    if mask.width and mask.height:
        if _far_larger_than_canvas((mask.left, mask.top, mask.right, mask.bottom), width, height):
            if notes is not None:
                notes.append(NOTE_HUGE_LAYERS)
        else:
            image = mask.topil()
    if image is not None:  # порожній прямокутник — уся маска кольору тла
        values = np.asarray(image.convert("L"))
        h, w = values.shape
        if mask.left < 0 or mask.top < 0 or mask.left + w > width or mask.top + h > height:
            data, layer.mask_outside = offcanvas.split(values, mask.left, mask.top,
                                                       width, height, default)
        else:
            _place(data, values, mask.left, mask.top)
    layer.mask = data
    layer.mask_default = default
    layer.mask_enabled = not mask.disabled
    layer.mask_linked = not _mask_unlinked(mask)
    params = mask.parameters
    if params is not None:
        if params.user_mask_density is not None:
            layer.mask_density = params.user_mask_density / 255
        if params.user_mask_feather is not None:
            layer.mask_feather = float(params.user_mask_feather)


def _mask_unlinked(mask) -> bool:
    """Чи маска відв'язана від шару (у палітрі «Шари» немає ланцюжка).

    Специфікація PSD має для цього лише біт 0 прапорців маски «положення відносно
    шару»; інших місць для зв'язку маски у форматі немає. Координати маски
    при цьому читаємо як завжди — від кута полотна (див. _mask_block)."""
    flags = getattr(mask, "flags", None)
    return bool(getattr(flags, "pos_relative_to_layer", False))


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


def _read_selection(psd: PSDImage, doc: Document, by_id: dict[int, Layer]) -> None:
    """Вибраний шар і вибрані шари, як їх зберіг CS5.

    «Layer selection ID(s)» (1069) — ідентифікатори всіх вибраних шарів; за ними CS5
    сам вибирає шари під час відкриття, і пропущені шари їх не зсувають.
    «Layer state» (1024) — номер вибраного запису від низу. Записи PSD містять і
    службові «кінці груп», а не всі програми їх рахують, тож пробуємо обидва
    способи лічби й беремо той шар, що є серед вибраних. Якщо вибраний один шар,
    вирішує 1069. Нічого не знайшли — вибираємо верхній шар."""
    doc.active = len(doc.layers) - 1
    records = psd._record.layer_and_mask_information.layer_info.layer_records
    resources = psd.image_resources
    picked: list[Layer] = []
    try:
        for i in resources.get_data(Resource.LAYER_SELECTION_IDS) or []:
            layer = by_id.get(int(i))
            if layer is not None and layer not in picked:
                picked.append(layer)
    except (TypeError, ValueError):
        picked = []
    candidates: list[Layer] = []
    try:
        index = int(resources.get_data(Resource.LAYER_STATE_INFO))
    except (TypeError, ValueError):
        index = -1
    if index >= 0:
        real = [r for r in records if not _is_divider(r)]
        for pool in (records, real):              # з «кінцями груп» і без них
            if index < len(pool):
                layer = by_id.get(_record_id(pool[index]))
                if layer is not None:
                    candidates.append(layer)
    if picked:
        active = next((layer for layer in candidates if layer in picked), None)
        if active is None:
            active = max(picked, key=doc.layers.index)   # найвищий із вибраних
    else:
        active = candidates[0] if candidates else None
    if active is None:
        return
    doc.active = doc.layers.index(active)
    if len(picked) > 1:
        doc.picked = sorted(picked, key=doc.layers.index)


def _is_divider(record) -> bool:
    """Службовий запис «кінець групи» (його немає в списку шарів psd-tools)."""
    for tag in (Tag.SECTION_DIVIDER_SETTING, Tag.NESTED_SECTION_DIVIDER_SETTING):
        divider = record.tagged_blocks.get_data(tag)
        if divider is not None:
            return getattr(divider, "kind", None) == SectionDivider.BOUNDING_SECTION_DIVIDER
    return False


def _record_id(record) -> int | None:
    try:
        return int(record.tagged_blocks.get_data(Tag.LAYER_ID))
    except (TypeError, ValueError):
        return None


def _unique(notes: list[str]) -> list[str]:
    return list(dict.fromkeys(notes))


# === Збереження (етап 7б) ============================================================
#
# Файл пишемо самі за відкритою специфікацією формату: так маємо повний контроль
# над «Фоном», юнікодними назвами й масками. Стиснення рядків (RLE) бере
# psd-tools (швидка реалізація на C).

_LAYER_STATE = 1024
_LAYER_SELECTION = 1069
_VERSION_INFO = 1057
_THUMBNAIL = 1036             # ескіз у JPEG, канали RGB (CS5 пише лише цей, не 1033)
THUMBNAIL_SIZE = 160          # як у Photoshop: до 160 пікселів по більшій стороні
_EXIF = 1058
# Найбільша сторона в PSD за специфікацією (більше — лише PSB)
MAX_PSD_SIDE = 30000
_RESOLUTION = 1005
_GRID_GUIDES = 1032           # напрямні: положення в 1/32 пікселя й напрям (0 — вертикальна)


def save(doc: Document, path: Path, maximize: bool = True) -> None:
    """Зберегти документ у PSD (8 біт RGB) з шарами.

    maximize — «Максимальна сумісність» CS5: записати справжнє злите зображення,
    щоб файл могли переглянути програми, які не розуміють шарів."""
    path = Path(path)
    if doc.width > MAX_PSD_SIDE or doc.height > MAX_PSD_SIDE:
        raise limits.TooLargeError(
            f"PSD зберігає до {MAX_PSD_SIDE} пікселів по кожній стороні, а документ "
            f"{doc.width}×{doc.height}. Збережіть його у форматі Photonux (.pnx).")
    has_background = bool(doc.layers) and doc.layers[0].is_background
    channels = 3 if has_background else 4
    # Спершу пишемо у тимчасовий файл, щоб при збої не зіпсувати старий
    with atomic_write(path) as tmp, open(tmp, "wb") as fp:
        fp.write(b"8BPS" + struct.pack(">H6xHIIHH", 1, channels, doc.height, doc.width, 8,
                                       int(ColorMode.RGB)))
        fp.write(struct.pack(">I", 0))                       # дані колірного режиму
        rgba = np.asarray(doc.composite())                    # для ескізу й злитого
        resources = _resources(doc, rgba, maximize)
        fp.write(struct.pack(">I", len(resources)) + resources)
        layers = _layer_info(doc, has_background)
        # Візерунки, які використовують ефекти й шари-заливки, — блок «Patt», як у CS5
        patterns = psd_pattern.used(doc.layers)
        extra = _tagged(b"Patt", pat.block_bytes(patterns)) if patterns else b""
        fp.write(struct.pack(">I", len(layers) + 8 + len(extra))
                 + struct.pack(">I", len(layers)) + layers)
        fp.write(struct.pack(">I", 0))                       # глобальна маска — порожня
        fp.write(extra)
        fp.write(_merged(doc, channels, rgba if maximize else None))


def _resource(key: int, data: bytes) -> bytes:
    block = b"8BIM" + struct.pack(">H", key) + b"\0\0" + struct.pack(">I", len(data)) + data
    return block + (b"\0" if len(data) % 2 else b"")


def _unicode(text: str) -> bytes:
    return struct.pack(">I", len(text)) + text.encode("utf-16-be")


def _resources(doc: Document, rgba: np.ndarray, maximize: bool) -> bytes:
    res = int(round(doc.resolution * 65536))
    out = _resource(_RESOLUTION, struct.pack(">IHHIHH", res, 1, 1, res, 1, 1))
    active, picked = _selection_ids(doc)
    out += _resource(_LAYER_STATE, struct.pack(">H", active))
    out += _resource(_LAYER_SELECTION, struct.pack(">H", len(picked))
                     + b"".join(struct.pack(">I", i) for i in picked))
    out += _resource(_VERSION_INFO, struct.pack(">I?", 1, maximize) + _unicode("Photonux")
                     + _unicode("Photonux") + struct.pack(">I", 1))
    for key, data in psd_styles.global_light_resources(doc.global_angle,
                                                       doc.global_altitude):
        out += _resource(key, data)
    if doc.guides:
        out += _resource(_GRID_GUIDES, guides_resource(doc.guides))
    out += _resource(_THUMBNAIL, thumbnail_resource(rgba))
    if doc.exif:
        out += _resource(_EXIF, doc.exif)
    return out


def guides_resource(guides: list[Guide]) -> bytes:
    """Ресурс 1032: версія, крок сітки (CS5 пише 576 = 18 пікс. × 32) і напрямні."""
    data = struct.pack(">IIII", 1, 576, 576, len(guides))
    for guide in guides:
        data += struct.pack(">iB", int(round(guide.position * 32)),
                            1 if guide.orientation == HORIZONTAL else 0)
    return data


def read_guides(data) -> list[Guide]:
    """Напрямні з ресурсу 1032 (сирі байти або розібраний psd-tools об'єкт)."""
    raw = data if isinstance(data, (bytes, bytearray)) else None
    if raw is None:
        items = getattr(data, "data", None)
        if not items:
            return []
        # psd-tools віддає пари (положення, напрям)
        return [Guide(HORIZONTAL if int(direction) == 1 else VERTICAL, int(location) / 32)
                for location, direction in items]
    if len(raw) < 16:
        return []
    count = struct.unpack(">I", raw[12:16])[0]
    guides = []
    for i in range(min(count, (len(raw) - 16) // 5)):
        location, direction = struct.unpack(">iB", raw[16 + 5 * i:21 + 5 * i])
        guides.append(Guide(HORIZONTAL if direction == 1 else VERTICAL, location / 32))
    return guides


def thumbnail_resource(rgba: np.ndarray, size: int = THUMBNAIL_SIZE) -> bytes:
    """Дані ресурсу ескізу (1036): заголовок із 28 байтів і JPEG.

    Прозорість зводимо на білому тлі, як і злите зображення."""
    image = Image.fromarray(np.ascontiguousarray(_on_white(rgba)), "RGB")
    image.thumbnail((size, size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=85)
    jpeg = buf.getvalue()
    w, h = image.size
    row = (w * 24 + 31) // 32 * 4             # байтів у рядку, вирівняно до 4
    # формат 1 (kJpegRGB), ширина, висота, байти рядка, розмір без стиснення,
    # розмір JPEG, біт на піксель, кількість площин
    return struct.pack(">6IHH", 1, w, h, row, row * h, len(jpeg), 24, 1) + jpeg


def _on_white(rgba: np.ndarray) -> np.ndarray:
    """RGBA → RGB на білому тлі (як CS5 зводить прозорі ділянки)."""
    a = rgba[..., 3:4].astype(np.uint16)
    return ((rgba[..., :3].astype(np.uint16) * a + 255 * (255 - a) + 127) // 255
            ).astype(np.uint8)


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


# Службовий запис «кінець групи» — так його називає й пише CS5
DIVIDER_NAME = "</Layer group>"
# Прапорці запису групи: біт 3 (є біт 4) і біт 4 «пікселі не впливають на вигляд»
_GROUP_FLAGS = 8 | 16


def records_order(layers: list[Layer]) -> list[tuple[str, int]]:
    """Порядок записів у PSD знизу вгору: ("layer", номер) або ("divider", номер групи).

    У Photonux група стоїть одразу над своїм вмістом, а в PSD під вмістом іще
    лежить запис «кінець групи». Для вкладених груп зовнішній «кінець» нижче."""
    starts: dict[int, list[int]] = {}
    for index, layer in enumerate(layers):
        if layer.is_group:
            starts.setdefault(subtree_start(layers, index), []).append(index)
    order: list[tuple[str, int]] = []
    for index in range(len(layers)):
        for group in sorted(starts.get(index, []), key=lambda g: layers[g].depth):
            order.append(("divider", group))
        order.append(("layer", index))
    return order


def _mask_block(layer: Layer) -> tuple[bytes, np.ndarray | None]:
    """Блок маски шару і площина маски для запису (None — маски немає)."""
    if layer.mask is None:
        return b"", None
    # Разом із тим, що за полотном (як у CS5: прямокутник маски може виходити за край)
    mask, ox, oy = offcanvas.mask_full(layer)
    mt, ml, mb, mr = _bbox(mask != layer.mask_default)
    plane = mask[mt:mb, ml:mr]
    if mb > mt:
        mt, ml, mb, mr = mt + oy, ml + ox, mb + oy, mr + ox
    # Біт 0 — маска відв'язана від шару (див. _mask_unlinked); біт 1 — вимкнена
    flags = (0 if layer.mask_linked else 1) | (2 if not layer.mask_enabled else 0)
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
    block = struct.pack(">4iBB", mt, ml, mb, mr, layer.mask_default & 255, flags) + params
    block += b"\0" * max(0, 20 - len(block))
    block += b"\0" * (-len(block) % 2)
    return block, plane


def _record(bounds, planes, mode_key: bytes, opacity: float, clipping: bool, flags: int,
            mask_block: bytes, name: str, blocks: list[tuple[bytes, bytes]],
            ranges: bytes = struct.pack(">I", 0)):
    """Один запис шару PSD і дані його каналів."""
    datas = [_channel(plane) for _, plane in planes]
    record = struct.pack(">4iH", *bounds, len(planes))
    for (cid, _), data in zip(planes, datas, strict=True):
        record += struct.pack(">hI", cid, len(data))
    record += b"8BIM" + mode_key + struct.pack(">BBBx", int(round(opacity * 255)),
                                               1 if clipping else 0, flags)
    extra = struct.pack(">I", len(mask_block)) + mask_block
    extra += ranges                                          # «Накладати, якщо»
    extra += _pascal(name)
    for key, data in blocks:
        extra += _tagged(key, data)
    record += struct.pack(">I", len(extra)) + extra
    return record, datas


def _color_block(layer: Layer | None) -> bytes:
    """Блок lclr: номер кольору (0 — немає … 7 — сірий) і 6 нульових байтів."""
    index = COLOR_KEYS.index(layer.color) if layer is not None and layer.color in COLOR_KEYS \
        else 0
    return struct.pack(">H6x", index)


def _empty_planes() -> list[tuple[int, np.ndarray]]:
    """Канали групи і «кінця групи»: як у CS5 — чотири порожні."""
    empty = np.zeros((0, 0), np.uint8)
    return [(-1, empty), (0, empty), (1, empty), (2, empty)]


def _layer_info(doc: Document, has_background: bool) -> bytes:
    records, images = [], []
    order = records_order(doc.layers)
    for number, (kind, index) in enumerate(order):
        layer = doc.layers[index]
        layer_id = struct.pack(">I", number + 1)
        if kind == "divider":
            record, datas = _record(
                (0, 0, 0, 0), _empty_planes(), BlendMode.NORMAL.value, 1.0, False,
                _GROUP_FLAGS, b"", DIVIDER_NAME,
                [(b"lsct", struct.pack(">I", int(SectionDivider.BOUNDING_SECTION_DIVIDER))),
                 (b"luni", _unicode(DIVIDER_NAME)), (b"lyid", layer_id),
                 (b"lclr", _color_block(None))])
            records.append(record)
            images.extend(datas)
            continue

        locks = (1 if layer.lock_transparency else 0) | (0x80000000 if layer.lock_all else 0)
        mask_block, mask_plane = _mask_block(layer)
        if layer.is_group:
            # Група: без пікселів; режим «Пропускати» CS5 пише в lsct, а в записі — «norm»
            pass_through = layer.blend_mode == PASS_THROUGH
            mode = BlendMode.PASS_THROUGH if pass_through \
                else PSD_BLEND_MODES.get(layer.blend_mode, BlendMode.NORMAL)
            record_mode = BlendMode.NORMAL if pass_through else mode
            folder = SectionDivider.OPEN_FOLDER if layer.expanded \
                else SectionDivider.CLOSED_FOLDER
            planes = _empty_planes()
            if mask_plane is not None:
                planes.append((-2, mask_plane))
            record, datas = _record(
                (0, 0, 0, 0), planes, record_mode.value, layer.opacity, layer.clipped,
                _GROUP_FLAGS | (0 if layer.visible else 2), mask_block, layer.name,
                [(b"lsct", struct.pack(">I", int(folder)) + b"8BIM" + mode.value),
                 (b"luni", _unicode(layer.name)), (b"lyid", layer_id),
                 (b"lspf", struct.pack(">I", locks)), (b"lclr", _color_block(layer)),
                 *psd_styles.blocks(layer.style, 1.0)],
                psd_styles.blending_ranges(layer.style))
            records.append(record)
            images.extend(datas)
            continue

        background = has_background and index == 0
        pixels, ox, oy = layer.pixels, 0, 0
        if background:
            top, left, bottom, right = 0, 0, doc.height, doc.width
        elif layer.is_adjustment:
            top, left, bottom, right = 0, 0, 0, 0             # як у CS5: без пікселів
        else:
            # Разом із пікселями за полотном: у PSD межі шару можуть виходити за край
            pixels, ox, oy = offcanvas.layer_full(layer)
            top, left, bottom, right = _bbox(pixels[..., 3])
            if layer.mask is not None and not layer.mask_linked and bottom > 0:
                # Відв'язана маска: якщо програма вважає її координати відліченими від
                # кута шару, а не полотна, кут шару в (0, 0) дає те саме положення
                top, left = min(top, -oy), min(left, -ox)
        crop = pixels[top:bottom, left:right]
        if bottom > top:
            top, left, bottom, right = top + oy, left + ox, bottom + oy, right + ox
        planes = [] if background else [(-1, crop[..., 3])]
        planes += [(0, crop[..., 0]), (1, crop[..., 1]), (2, crop[..., 2])]
        if mask_plane is not None:
            planes.append((-2, mask_plane))
        mode = PSD_BLEND_MODES.get(layer.blend_mode, BlendMode.NORMAL)
        flags = (1 if layer.lock_transparency else 0) | (0 if layer.visible else 2) | 8
        if layer.is_adjustment:
            flags |= 16                  # як у Photoshop: пікселі шару не впливають на вигляд
        blocks = list(psd_adjust.blocks(layer.adjustment)) if layer.is_adjustment else []
        if layer.is_fill:
            from photonux.io.psd_gradient import fill_block
            blocks.append(fill_block(layer.fill))
        blocks += [(b"luni", _unicode(layer.name)), (b"lyid", layer_id),
                   (b"lspf", struct.pack(">I", locks)), (b"lclr", _color_block(layer))]
        blocks += psd_styles.blocks(layer.style, layer.fill_opacity)
        record, datas = _record((top, left, bottom, right), planes, mode.value, layer.opacity,
                                layer.clipped, flags, mask_block, layer.name, blocks,
                                psd_styles.blending_ranges(layer.style))
        records.append(record)
        images.extend(datas)

    count = len(order) if has_background else -len(order)
    body = struct.pack(">h", count) + b"".join(records) + b"".join(images)
    return body + b"\0" * (-len(body) % 4)


def _selection_ids(doc: Document) -> tuple[int, list[int]]:
    """Номер запису вибраного шару (для «Layer state») і ідентифікатори
    вибраних шарів (для «Layer selection ID(s)»), як їх пише _layer_info."""
    order = records_order(doc.layers)
    number_of = {index: n for n, (kind, index) in enumerate(order) if kind == "layer"}
    active = number_of.get(doc.active, 0)
    picked = [number_of[doc.layers.index(layer)] + 1 for layer in doc.picked
              if layer in doc.layers] if doc.picked else []
    return active, picked or [active + 1]


def _merged(doc: Document, channels: int, rgba: np.ndarray | None) -> bytes:
    """Злите зображення в кінці файлу. Прозорі ділянки CS5 зводить на білому тлі.

    rgba — зведене зображення; None — без «Максимальної сумісності»."""
    h, w = doc.height, doc.width
    if rgba is not None:
        rgb = rgba[..., :3] if channels == 3 else _on_white(rgba)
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
