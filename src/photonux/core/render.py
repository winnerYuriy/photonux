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
    if ref is None or ref() is not layer.pixels:
        cache.clear()
        cache["pixels"] = weakref.ref(layer.pixels)
    if level not in cache:
        cache[level] = downsample(_level_pixels(layer, level - 1))
    return cache[level]


def _update_levels(layer, rect) -> None:
    """Оновити зменшені копії шару лише в зміненому прямокутнику."""
    cache = layer.__dict__.get("_levels")
    if not cache:
        return
    ref = cache.get("pixels")
    if ref is None or ref() is not layer.pixels:
        cache.clear()
        return
    x, y, w, h = rect
    level = 1
    while level in cache:
        lx0, ly0 = x // 2, y // 2
        lx1, ly1 = -(-(x + w) // 2), -(-(y + h) // 2)
        source = _level_pixels(layer, level - 1)[2 * ly0:2 * ly1, 2 * lx0:2 * lx1]
        target = cache[level][ly0:ly1, lx0:lx1]
        small = downsample(source)
        target[...] = small[:target.shape[0], :target.shape[1]]
        x, y, w, h = lx0, ly0, lx1 - lx0, ly1 - ly0
        level += 1


def _union(rects):
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[0] + r[2] for r in rects)
    y1 = max(r[1] + r[3] for r in rects)
    return x0, y0, x1 - x0, y1 - y0


def _key(layer):
    # Зміни пікселів «на місці» обробляються окремо (Layer.dirty), тому revision тут немає
    return (weakref.ref(layer.pixels), layer.visible, layer.opacity, layer.blend_mode)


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

    def sync(self) -> None:
        """Врахувати зміни пікселів шарів «на місці» (мазки пензля, скасування):
        оновити зменшені копії й відкинути плитки лише в змінених місцях."""
        changed = []
        for layer in self.doc.layers:
            if not layer.dirty:
                continue
            rects = list(layer.dirty)
            layer.dirty.clear()
            if any(r is None for r in rects):
                layer.__dict__.pop("_levels", None)
                changed.append(None)
                continue
            rect = _union(rects)
            _update_levels(layer, rect)
            changed.append(rect)
        if not changed:
            return
        if None in changed:
            self._tiles.clear()
            return
        for key in list(self._tiles):
            level, tx, ty = key[:3]
            span = TILE * 2 ** level
            tile_x, tile_y = tx * span, ty * span
            for x, y, w, h in changed:
                if x < tile_x + span and tile_x < x + w and y < tile_y + span and tile_y < y + h:
                    del self._tiles[key]
                    break

    def tile(self, level: int, tx: int, ty: int) -> np.ndarray:
        """Плитка (tx, ty) рівня level — масив uint8 RGBA (край може бути меншим)."""
        self.sync()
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
