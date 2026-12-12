"""Показ документа на екрані плитками.

Щоб фото 20+ Мп з кількома шарами відгукувалося одразу, на екран
зводиться лише те, що видно, і лише в потрібному масштабі:
- рівень 0 — повний розмір, рівень 1 — удвічі менший, 2 — учетверо і т. д.;
- для кожного шару зменшені копії рахуються один раз (до зміни пікселів);
- зображення ділиться на плитки TILE × TILE; готові плитки й зведення
  шарів під вибраним кешуються, тож зміна вибраного шару не зводить
  нижні шари наново.
Збереження у файл використовує повне зведення (core.compositor).
"""

from __future__ import annotations

import math
from collections import OrderedDict

import weakref

import numpy as np

from photonux.core.blend import blend_stack

TILE = 256
MAX_LEVEL = 5          # найменша копія — 1/32
MAX_TILES = 400        # скільки плиток тримати в кеші (≈ 100–200 МБ)


def level_for_zoom(zoom: float) -> int:
    """Рівень зменшення для масштабу: найдрібніша копія, не менша за екран."""
    if zoom >= 1.0:
        return 0
    return max(0, min(MAX_LEVEL, int(math.floor(math.log2(1.0 / zoom) + 1e-9))))


def downsample(pixels: np.ndarray) -> np.ndarray:
    """Зменшити вдвічі усередненням 2×2 (непарний край повторюється)."""
    h, w = pixels.shape[:2]
    if h % 2 or w % 2:
        pixels = np.pad(pixels, ((0, h % 2), (0, w % 2), (0, 0)), mode="edge")
    total = pixels[0::2, 0::2].astype(np.uint16)
    total += pixels[1::2, 0::2]
    total += pixels[0::2, 1::2]
    total += pixels[1::2, 1::2]
    total >>= 2
    return total.astype(np.uint8)


def _level_pixels(layer, level: int) -> np.ndarray:
    """Зменшена копія пікселів шару (кешується на самому шарі)."""
    if level == 0:
        return layer.pixels
    cache = layer.__dict__.setdefault("_levels", {})
    ref = cache.get("pixels")
    if ref is None or ref() is not layer.pixels or cache.get("revision") != layer.revision:
        cache.clear()
        cache["pixels"] = weakref.ref(layer.pixels)
        cache["revision"] = layer.revision
    if level not in cache:
        cache[level] = downsample(_level_pixels(layer, level - 1))
    return cache[level]


def _key(layer):
    return (weakref.ref(layer.pixels), layer.revision, layer.visible, layer.opacity,
            layer.blend_mode)


def _same(a, b) -> bool:
    if a is None or len(a) != len(b):
        return False
    return all(x[0]() is y[0]() is not None and x[1:] == y[1:] for x, y in zip(a, b))


class TileRenderer:
    """Плитки зведеного зображення документа для екрана."""

    def __init__(self, doc) -> None:
        self.doc = doc
        self._tiles: OrderedDict = OrderedDict()

    def level_size(self, level: int) -> tuple[int, int]:
        s = 2 ** level
        return -(-self.doc.width // s), -(-self.doc.height // s)

    def clear(self) -> None:
        self._tiles.clear()

    def tile(self, level: int, tx: int, ty: int) -> np.ndarray:
        """Плитка (tx, ty) рівня level — масив uint8 RGBA (край може бути меншим)."""
        doc = self.doc
        w, h = self.level_size(level)
        x0, y0 = tx * TILE, ty * TILE
        x1, y1 = min(w, x0 + TILE), min(h, y0 + TILE)
        layers = doc.layers
        active = max(0, min(doc.active, len(layers) - 1))
        keys = [_key(layer) for layer in layers]
        cache_key = (level, tx, ty, doc.width, doc.height)
        entry = self._tiles.get(cache_key)
        if entry is not None:
            self._tiles.move_to_end(cache_key)
            if entry["active"] == active and _same(entry["keys"], keys):
                return entry["tile"]

        def sources(subset):
            return [(_level_pixels(layer, level)[y0:y1, x0:x1], layer.opacity, layer.blend_mode)
                    for layer in subset if layer.visible and layer.opacity > 0]

        below_keys = keys[:active]
        if entry is not None and entry["active"] == active and _same(entry["below_keys"],
                                                                     below_keys):
            below = entry["below"]
        else:
            below_src = sources(layers[:active])
            below = blend_stack(below_src, None, (y1 - y0, x1 - x0)) if below_src else None
        above_src = sources(layers[active:])
        if not above_src and below is not None:
            result = below
        else:
            result = blend_stack(above_src, below, (y1 - y0, x1 - x0))
        self._tiles[cache_key] = {"active": active, "keys": keys, "below_keys": below_keys,
                                  "below": below, "tile": result}
        while len(self._tiles) > MAX_TILES:
            self._tiles.popitem(last=False)
        return result
