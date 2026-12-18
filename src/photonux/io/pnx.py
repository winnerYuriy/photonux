"""Власний формат Photonux (.pnx).

Це звичайний ZIP-архів:
    document.json   — розмір, роздільна здатність, список шарів, версія формату
    layers/0.png    — пікселі першого (нижнього) шару, далі 1.png, 2.png…
    masks/0.png     — маска шару 0 (відтінки сірого), лише в шарів із маскою (версія 2)
    коригувальний шар (версія 3) — без файлу пікселів, у document.json поле "adjustment"
    група шарів (версія 4) — без файлу пікселів, поле "group": true; у кожного шару
                    "depth" (вкладеність), "clipped" (обтравлювальна маска), "color";
                    у групи — "expanded" (розгорнута в палітрі)
    outside/0.png   — пікселі шару 0 за межами полотна (версія 6), лише якщо вони є;
                    поле "outside": {"file", "x", "y"} — де в документі лівий верхній
                    кут картинки (x ≤ 0, y ≤ 0; картинка охоплює полотно, ділянка
                    полотна в ній порожня). Для маски — "outside" у полі "mask"
                    (mask_outside/0.png, за полотном — значення маски за межами)
    текстовий шар (версія 8) — поле "text" (опис core.text.TextContent) і, як у
                    звичайного шару, layers/N.png: намальований текст. Відкритий файл
                    показує саме ці пікселі (той самий вигляд навіть без потрібного
                    шрифту), а з опису текст перемальовується лише після зміни.
    exif.bin        — метадані фото (якщо є)
    Thumbnails/thumbnail.png — ескіз зведеного зображення до 256 пікселів по більшій
                    стороні (як в OpenRaster), щоб файлові менеджери могли його
                    показати; Photonux його не читає, лише пише

Вибраний шар — поле "active" (номер шару знизу), вибрані разом із ним — "picked"
(номери шарів; поле необов'язкове, старіші версії його просто пропускають).
Зв'язок маски з шаром — "mask_linked" у полі "mask" шару (версія 2).
Напрямні — "guides": [["h" чи "v", положення в пікселях], …] (поле необов'язкове).

Правило сумісності: нова версія Photonux завжди відкриває файли
старих версій. Якщо формат зміниться, збільшуємо FORMAT_VERSION
і додаємо перетворення старих полів у load().
"""

from __future__ import annotations

import io
import json
import math
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from photonux.core import outside as offcanvas
from photonux.core.document import Document
from photonux.io import limits
from photonux.io.atomic import atomic_write
from photonux.core.adjust_layer import Adjustment
from photonux.core.blend import BLEND_MODES
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.groups import is_valid
from photonux.core.guides import HORIZONTAL, VERTICAL, Guide
from photonux.core.fill_layer import FillContent
from photonux.core import text_layout
from photonux.core.text import TextContent
from photonux.core.layer import COLOR_KEYS, MASK_PROPS, Layer, empty_pixels
from photonux.core.layer_style import LayerStyle

FORMAT_NAME = "photonux"
FORMAT_VERSION = 8  # 2 — маски шарів (етап 5), 3 — коригувальні шари (етап 8),
# 4 — групи шарів, обтравлювальні маски й колір шару (етап 10),
# 5 — стилі шару, «Заливка» і глобальне освітлення (етап 11),
# 6 — пікселі шару й маски за межами полотна
# 7 — шари-заливки й «Карта градієнта» (етап 12а)
# 8 — текстові шари (етап 14)
EXTENSION = ".pnx"

# Найбільший document.json: опис навіть тисяч шарів зі стилями займає кілька мегабайтів
MAX_JSON_BYTES = 16 * 2**20
MAX_EXIF_BYTES = 16 * 2**20
# Ескіз: шлях і розмір такі самі, як в OpenRaster (.ora)
THUMBNAIL_NAME = "Thumbnails/thumbnail.png"
THUMBNAIL_SIZE = 256
# Той самий текст, що й у PSD, тож переклад спільний
NOTE_BLEND = QT_TRANSLATE_NOOP(
    "PsdImport", "Some blend modes are not supported yet and are shown as Normal.")
_BLEND_KEYS = {key for key, _ in BLEND_MODES}


class FormatError(Exception):
    """Файл пошкоджений або створений новішою версією Photonux."""


def save(doc: Document, path: Path, thumbnail: bool = True) -> None:
    """Зберегти документ у .pnx.

    thumbnail — додати ескіз (Thumbnails/thumbnail.png). Копії для відновлення після
    збою пишуться у фоні й без ескізу: їх ніхто не переглядає у файловому менеджері."""
    path = Path(path)
    doc.clamp_active()
    meta = {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "width": doc.width,
        "height": doc.height,
        "resolution": doc.resolution,
        "active": doc.active,
        "picked": picked if len(picked := doc.selected_indices()) > 1 else [],
        "global_light": [doc.global_angle, doc.global_altitude],
        "guides": [[g.orientation, g.position] for g in doc.guides],
        "layers": [],
    }
    # Спершу пишемо у тимчасовий файл, щоб при збої не зіпсувати старий
    with atomic_write(path) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for i, layer in enumerate(doc.layers):
            name = None
            if layer.has_pixels or layer.is_text:
                name = f"layers/{i}.png"
                buf = io.BytesIO()
                Image.fromarray(layer.pixels, "RGBA").save(buf, "PNG", compress_level=1)
                z.writestr(name, buf.getvalue())
            info = {
                "name": layer.name,
                "file": name,
                "visible": layer.visible,
                "opacity": layer.opacity,
                "blend_mode": layer.blend_mode,
                "is_background": layer.is_background,
                "lock_transparency": layer.lock_transparency,
                "lock_all": layer.lock_all,
                "depth": layer.depth,
                "clipped": layer.clipped,
                "color": layer.color,
            }
            if layer.is_group:
                info["group"] = True
                info["expanded"] = layer.expanded
            if layer.is_adjustment:
                info["adjustment"] = layer.adjustment.to_dict()
            if layer.is_fill:
                info["fill"] = layer.fill.to_dict()
            if layer.is_text:
                info["text"] = layer.text.to_dict()
            if layer.fill_opacity < 1.0:
                info["fill_opacity"] = layer.fill_opacity
            if layer.style is not None:
                info["style"] = layer.style.to_dict()
            if layer.mask is not None:
                mask_name = f"masks/{i}.png"
                buf = io.BytesIO()
                Image.fromarray(layer.mask, "L").save(buf, "PNG", compress_level=1)
                z.writestr(mask_name, buf.getvalue())
                info["mask"] = {"file": mask_name, **layer.mask_props()}
                if layer.mask_outside is not None:
                    info["mask"]["outside"] = _write_outside(
                        z, f"mask_outside/{i}.png", layer.mask_outside, "L")
            if layer.has_pixels and layer.outside is not None:
                info["outside"] = _write_outside(z, f"outside/{i}.png", layer.outside, "RGBA")
            meta["layers"].append(info)
        if doc.exif:
            z.writestr("exif.bin", doc.exif)
        if thumbnail:
            png = thumbnail_png(doc)
            if png is not None:
                z.writestr(THUMBNAIL_NAME, png)
        z.writestr("document.json", json.dumps(meta, ensure_ascii=False, indent=2))


def thumbnail_png(doc: Document, size: int = THUMBNAIL_SIZE) -> bytes | None:
    """Ескіз зведеного зображення в PNG (з прозорістю), не більший за size×size.

    None — документ порожній або на зведення забракло пам'яті: тоді файл
    зберігаємо без ескізу, бо головне — зберегти самі шари."""
    if not doc.layers:
        return None
    try:
        image = Image.fromarray(np.ascontiguousarray(doc.composite()), "RGBA")
    except MemoryError:
        return None
    image.thumbnail((size, size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def load(path: Path) -> Document:
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            meta = json.loads(_read(z, "document.json", MAX_JSON_BYTES))
            if not isinstance(meta, dict) or meta.get("format") != FORMAT_NAME:
                raise FormatError("Це не файл Photonux")
            version = int(meta.get("version", 0))
            if version > FORMAT_VERSION:
                raise FormatError("Файл створено новішою версією Photonux")
            width, height = int(meta["width"]), int(meta["height"])
            if width <= 0 or height <= 0:
                raise FormatError(f"Файл пошкоджено: розмір {width}×{height}")
            infos = meta["layers"]
            if not isinstance(infos, list) or not all(isinstance(i, dict) for i in infos):
                raise FormatError("Файл пошкоджено: неправильний список шарів")
            limits.check_size(width, height, layers=len(infos))
            doc = Document(path.name, width, height,
                           resolution=float(meta.get("resolution", 72)), path=path)
            notes: list[str] = []
            for info in infos:
                adjustment = None
                text = None
                if info.get("text"):         # з'явилося у версії 8
                    try:
                        text = TextContent.from_dict(info["text"])
                    except ValueError as error:
                        raise FormatError(f"Файл пошкоджено: опис тексту ({error})") from error
                if info.get("adjustment"):   # з'явилося у версії 3
                    adjustment = Adjustment.from_dict(info["adjustment"])
                    pixels = empty_pixels(doc.width, doc.height)
                elif info.get("group"):      # з'явилося у версії 4
                    pixels = empty_pixels(doc.width, doc.height)
                elif info.get("fill"):       # з'явилося у версії 6
                    fill = FillContent.from_dict(info["fill"])
                    pixels = fill.render(doc.width, doc.height)
                elif text is not None and not info.get("file"):
                    pixels = text_layout.render(text, doc.resolution, doc.width, doc.height)
                else:
                    data = _read(z, info["file"], _png_limit(width, height, 4))
                    with Image.open(io.BytesIO(data)) as img:
                        _check_shape(img, width, height, info.get("name"))
                        pixels = np.asarray(img.convert("RGBA")).copy()
                layer = Layer(
                    name=info.get("name", ""),
                    pixels=pixels,
                    visible=bool(info.get("visible", True)),
                    opacity=_unit(info.get("opacity", 1.0)),
                    blend_mode=_blend(info.get("blend_mode", "normal"), notes),
                    is_background=bool(info.get("is_background", False)),
                    lock_transparency=bool(info.get("lock_transparency", False)),
                    lock_all=bool(info.get("lock_all", False)),
                    # Версія 4; у старіших файлах груп немає — усе на рівні 0
                    is_group=bool(info.get("group", False)),
                    depth=int(info.get("depth", 0)),
                    expanded=bool(info.get("expanded", True)),
                    clipped=bool(info.get("clipped", False)),
                    color=c if (c := str(info.get("color", "none"))) in COLOR_KEYS else "none",
                )
                # Версія 5: стиль шару й «Заливка»
                layer.fill_opacity = _unit(info.get("fill_opacity", 1.0))
                if info.get("style"):
                    layer.style = LayerStyle.from_dict(info["style"])
                if adjustment is not None:
                    layer.adjustment = adjustment
                    layer.edit_mask = True   # на коригувальному шарі малюємо лише в маску
                if info.get("fill"):
                    layer.fill = fill
                    layer.edit_mask = True   # і на шарі-заливці теж
                layer.text = text
                mask_info = info.get("mask")  # з'явилося у версії 2
                if mask_info:
                    data = _read(z, mask_info["file"], _png_limit(width, height, 1))
                    with Image.open(io.BytesIO(data)) as img:
                        _check_shape(img, width, height, info.get("name"), "маска шару")
                        layer.mask = np.asarray(img.convert("L")).copy()
                    types = {"mask_enabled": bool, "mask_linked": bool, "mask_density": float,
                             "mask_feather": float, "mask_default": int}
                    for key in MASK_PROPS:
                        if key in mask_info:
                            setattr(layer, key, types[key](mask_info[key]))
                    if mask_info.get("outside"):   # версія 6
                        layer.mask_outside = _read_outside(z, mask_info["outside"], width,
                                                           height, "L", layer.mask_default)
                if info.get("outside") and layer.has_pixels:   # версія 6
                    layer.outside = _read_outside(z, info["outside"], width, height, "RGBA")
                doc.layers.append(layer)
            if not is_valid(doc.layers):
                raise FormatError("Файл пошкоджено: неправильна будова груп шарів")
            light = meta.get("global_light")
            if light:
                if not isinstance(light, list) or len(light) != 2:
                    raise FormatError("Файл пошкоджено: неправильне глобальне освітлення")
                doc.global_angle, doc.global_altitude = int(light[0]), int(light[1])
            doc.active = int(meta.get("active", len(doc.layers) - 1))
            doc.clamp_active()
            picked = meta.get("picked") or []
            if not isinstance(picked, list):
                raise FormatError("Файл пошкоджено: неправильний список вибраних шарів")
            picked = sorted({int(i) for i in picked if 0 <= int(i) < len(doc.layers)})
            if len(picked) > 1 and doc.active in picked:
                doc.select_layers(picked, active=doc.active)
            doc.guides = _read_guides(meta.get("guides") or [])
            if "exif.bin" in z.namelist():
                doc.exif = _read(z, "exif.bin", MAX_EXIF_BYTES)
            doc.import_notes = list(dict.fromkeys(notes))
    except (FileNotFoundError, PermissionError, IsADirectoryError):
        raise   # файлу немає чи немає доступу — це не пошкодження
    except (zipfile.BadZipFile, KeyError, ValueError, TypeError, AttributeError, IndexError,
            OverflowError, OSError, Image.DecompressionBombError) as error:
        # OSError охоплює і PIL.UnidentifiedImageError (шар — не зображення)
        raise FormatError(f"Файл пошкоджено: {error}") from error
    return doc


def _read_guides(items) -> list[Guide]:
    if not isinstance(items, list):
        raise FormatError("Файл пошкоджено: неправильний список напрямних")
    guides = []
    for item in items:
        orientation, position = item
        if orientation not in (HORIZONTAL, VERTICAL):
            raise FormatError("Файл пошкоджено: неправильна напрямна")
        position = float(position)
        if math.isfinite(position):
            guides.append(Guide(orientation, position))
    return guides


def _write_outside(z: zipfile.ZipFile, name: str, outside, mode: str) -> dict:
    """Записати пікселі за межами полотна; повертає поле для document.json."""
    buf = io.BytesIO()
    Image.fromarray(outside.decoded(), mode).save(buf, "PNG", compress_level=1)
    z.writestr(name, buf.getvalue())
    return {"file": name, "x": outside.x, "y": outside.y}


def _read_outside(z: zipfile.ZipFile, info, width: int, height: int, mode: str,
                  fill: int = 0):
    """Прочитати пікселі за межами полотна (див. _write_outside)."""
    if not isinstance(info, dict):
        raise FormatError("Файл пошкоджено: неправильне поле outside")
    x, y = int(info["x"]), int(info["y"])
    channels = 4 if mode == "RGBA" else 1
    # Розмір наперед невідомий (шар можна відсунути як завгодно далеко), тож
    # обмеження — найбільше зображення, яке Photonux узагалі відкриває
    data = _read(z, info["file"], channels * limits.MAX_PIXELS + 2**20)
    with Image.open(io.BytesIO(data)) as img:
        w, h = img.size
        if x > 0 or y > 0 or x + w < width or y + h < height:
            raise FormatError("Файл пошкоджено: пікселі за полотном не охоплюють його")
        limits.check_size(w, h, layers=1)
        arr = np.asarray(img.convert(mode)).copy()
    return offcanvas.split(arr, x, y, width, height, fill)[1]


def _read(z: zipfile.ZipFile, name: str, limit: int) -> bytes:
    """Прочитати член архіву, якщо розпакований він не більший за limit.

    Розмір беремо із запису архіву до читання: маленький файл не змусить виділити
    гігабайти. Якщо член насправді більший за оголошений, zipfile зупиниться на
    оголошеному розмірі й повідомить про пошкодження.
    """
    size = z.getinfo(name).file_size
    if size > limit:
        raise FormatError(f"Файл пошкоджено: «{name}» займає {size} байтів, "
                          f"а може не більше {limit}")
    return z.read(name)


def _png_limit(width: int, height: int, channels: int) -> int:
    """Найбільший PNG полотна: стиснення може трохи збільшити дані, плюс заголовки."""
    raw = width * height * channels + height   # байт фільтра на кожен рядок
    return raw + raw // 8 + 2**20


def _unit(value) -> float:
    """Непрозорість: скінченне число, обмежене до 0–1."""
    number = float(value)
    if not math.isfinite(number):
        raise FormatError(f"Файл пошкоджено: непрозорість {value}")
    return min(max(number, 0.0), 1.0)


def _blend(mode, notes: list[str]) -> str:
    if mode in _BLEND_KEYS:
        return mode
    notes.append(NOTE_BLEND)
    return "normal"


def _check_shape(img: Image.Image, width: int, height: int, name, what: str = "шар") -> None:
    """Шар і маска мусять бути розміром із документ, інакше зведення впаде пізніше."""
    if img.size != (width, height):
        raise FormatError(f"Файл пошкоджено: {what} «{name}» має розмір "
                          f"{img.width}×{img.height}, а документ {width}×{height}")
