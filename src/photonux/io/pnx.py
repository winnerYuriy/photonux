"""Власний формат Photonux (.pnx).

Це звичайний ZIP-архів:
    document.json   — розмір, роздільна здатність, список шарів, версія формату
    layers/0.png    — пікселі першого (нижнього) шару, далі 1.png, 2.png…
    masks/0.png     — маска шару 0 (відтінки сірого), лише в шарів із маскою (версія 2)
    коригувальний шар (версія 3) — без файлу пікселів, у document.json поле "adjustment"
    група шарів (версія 4) — без файлу пікселів, поле "group": true; у кожного шару
                    "depth" (вкладеність), "clipped" (обтравлювальна маска), "color";
                    у групи — "expanded" (розгорнута в палітрі)
    exif.bin        — метадані фото (якщо є)

Правило сумісності: нова версія Photonux завжди відкриває файли
старих версій. Якщо формат зміниться, збільшуємо FORMAT_VERSION
і додаємо перетворення старих полів у load().
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from photonux.core.document import Document
from photonux.io import limits
from photonux.io.atomic import atomic_write
from photonux.core.adjust_layer import Adjustment
from photonux.core.groups import is_valid
from photonux.core.layer import COLOR_KEYS, MASK_PROPS, Layer, empty_pixels
from photonux.core.layer_style import LayerStyle

FORMAT_NAME = "photonux"
FORMAT_VERSION = 5  # 2 — маски шарів (етап 5), 3 — коригувальні шари (етап 8),
# 4 — групи шарів, обтравлювальні маски й колір шару (етап 10),
# 5 — стилі шару, «Заливка» і глобальне освітлення (етап 11)
EXTENSION = ".pnx"


class FormatError(Exception):
    """Файл пошкоджений або створений новішою версією Photonux."""


def save(doc: Document, path: Path) -> None:
    path = Path(path)
    meta = {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "width": doc.width,
        "height": doc.height,
        "resolution": doc.resolution,
        "active": doc.active,
        "global_light": [doc.global_angle, doc.global_altitude],
        "layers": [],
    }
    # Спершу пишемо у тимчасовий файл, щоб при збої не зіпсувати старий
    with atomic_write(path) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for i, layer in enumerate(doc.layers):
            name = None
            if layer.has_pixels:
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
            meta["layers"].append(info)
        if doc.exif:
            z.writestr("exif.bin", doc.exif)
        z.writestr("document.json", json.dumps(meta, ensure_ascii=False, indent=2))


def load(path: Path) -> Document:
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            meta = json.loads(z.read("document.json"))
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
            for info in infos:
                adjustment = None
                if info.get("adjustment"):   # з'явилося у версії 3
                    adjustment = Adjustment.from_dict(info["adjustment"])
                    pixels = empty_pixels(doc.width, doc.height)
                elif info.get("group"):      # з'явилося у версії 4
                    pixels = empty_pixels(doc.width, doc.height)
                else:
                    with Image.open(io.BytesIO(z.read(info["file"]))) as img:
                        _check_shape(img, width, height, info.get("name"))
                        pixels = np.asarray(img.convert("RGBA")).copy()
                layer = Layer(
                    name=info.get("name", ""),
                    pixels=pixels,
                    visible=bool(info.get("visible", True)),
                    opacity=float(info.get("opacity", 1.0)),
                    blend_mode=info.get("blend_mode", "normal"),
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
                layer.fill_opacity = float(info.get("fill_opacity", 1.0))
                if info.get("style"):
                    layer.style = LayerStyle.from_dict(info["style"])
                if adjustment is not None:
                    layer.adjustment = adjustment
                    layer.edit_mask = True   # на коригувальному шарі малюємо лише в маску
                mask_info = info.get("mask")  # з'явилося у версії 2
                if mask_info:
                    with Image.open(io.BytesIO(z.read(mask_info["file"]))) as img:
                        _check_shape(img, width, height, info.get("name"), "маска шару")
                        layer.mask = np.asarray(img.convert("L")).copy()
                    types = {"mask_enabled": bool, "mask_linked": bool, "mask_density": float,
                             "mask_feather": float, "mask_default": int}
                    for key in MASK_PROPS:
                        if key in mask_info:
                            setattr(layer, key, types[key](mask_info[key]))
                doc.layers.append(layer)
            if not is_valid(doc.layers):
                raise FormatError("Файл пошкоджено: неправильна будова груп шарів")
            light = meta.get("global_light")
            if light:
                doc.global_angle, doc.global_altitude = int(light[0]), int(light[1])
            doc.active = int(meta.get("active", len(doc.layers) - 1))
            doc.clamp_active()
            if "exif.bin" in z.namelist():
                doc.exif = z.read("exif.bin")
    except (zipfile.BadZipFile, KeyError, ValueError, TypeError, AttributeError,
            Image.DecompressionBombError) as error:
        raise FormatError(f"Файл пошкоджено: {error}") from error
    return doc


def _check_shape(img: Image.Image, width: int, height: int, name, what: str = "шар") -> None:
    """Шар і маска мусять бути розміром із документ, інакше зведення впаде пізніше."""
    if img.size != (width, height):
        raise FormatError(f"Файл пошкоджено: {what} «{name}» має розмір "
                          f"{img.width}×{img.height}, а документ {width}×{height}")
