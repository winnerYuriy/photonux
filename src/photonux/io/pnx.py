"""Власний формат Photonux (.pnx).

Це звичайний ZIP-архів:
    document.json   — розмір, роздільна здатність, список шарів, версія формату
    layers/0.png    — пікселі першого (нижнього) шару, далі 1.png, 2.png…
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
from photonux.core.layer import Layer

FORMAT_NAME = "photonux"
FORMAT_VERSION = 1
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
        "layers": [],
    }
    # Спершу пишемо у тимчасовий файл, щоб при збої не зіпсувати старий
    tmp = path.with_suffix(path.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for i, layer in enumerate(doc.layers):
            name = f"layers/{i}.png"
            buf = io.BytesIO()
            Image.fromarray(layer.pixels, "RGBA").save(buf, "PNG", compress_level=1)
            z.writestr(name, buf.getvalue())
            meta["layers"].append({
                "name": layer.name,
                "file": name,
                "visible": layer.visible,
                "opacity": layer.opacity,
                "blend_mode": layer.blend_mode,
                "is_background": layer.is_background,
                "lock_transparency": layer.lock_transparency,
                "lock_all": layer.lock_all,
            })
        if doc.exif:
            z.writestr("exif.bin", doc.exif)
        z.writestr("document.json", json.dumps(meta, ensure_ascii=False, indent=2))
    tmp.replace(path)


def load(path: Path) -> Document:
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            meta = json.loads(z.read("document.json"))
            if meta.get("format") != FORMAT_NAME:
                raise FormatError("Це не файл Photonux")
            version = int(meta.get("version", 0))
            if version > FORMAT_VERSION:
                raise FormatError("Файл створено новішою версією Photonux")
            doc = Document(path.name, int(meta["width"]), int(meta["height"]),
                           resolution=float(meta.get("resolution", 72)), path=path)
            for info in meta["layers"]:
                with Image.open(io.BytesIO(z.read(info["file"]))) as img:
                    pixels = np.asarray(img.convert("RGBA")).copy()
                doc.layers.append(Layer(
                    name=info.get("name", ""),
                    pixels=pixels,
                    visible=bool(info.get("visible", True)),
                    opacity=float(info.get("opacity", 1.0)),
                    blend_mode=info.get("blend_mode", "normal"),
                    is_background=bool(info.get("is_background", False)),
                    lock_transparency=bool(info.get("lock_transparency", False)),
                    lock_all=bool(info.get("lock_all", False)),
                ))
            doc.active = int(meta.get("active", len(doc.layers) - 1))
            doc.clamp_active()
            if "exif.bin" in z.namelist():
                doc.exif = z.read("exif.bin")
    except (zipfile.BadZipFile, KeyError, ValueError) as error:
        raise FormatError(f"Файл пошкоджено: {error}") from error
    return doc
