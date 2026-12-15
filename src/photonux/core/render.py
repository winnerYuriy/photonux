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
import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import weakref

import numpy as np

from photonux.core.blend import blend_stack
from photonux.core.groups import build_sources, cache_split
from photonux.core.mask import effective_mask
from photonux.core.style_sources import Styler, style_reach_for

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


def downsample_mask(mask: np.ndarray) -> np.ndarray:
    """Зменшити маску (висота × ширина) вдвічі усередненням 2×2."""
    return downsample(mask[..., None])[..., 0]


def _level_mask(layer, level: int) -> np.ndarray | None:
    """Зменшена копія маски шару, як вона діє на зведення (None — маски немає)."""
    mask = effective_mask(layer)
    if mask is None or level == 0:
        return mask
    cache = layer.__dict__.setdefault("_mask_levels", {})
    ref = cache.get("mask")
    if ref is None or ref() is not mask:
        cache.clear()
        cache["mask"] = weakref.ref(mask)
    if level not in cache:
        cache[level] = downsample_mask(_level_mask(layer, level - 1))
    return cache[level]


def _update_mask_levels(layer, rect) -> None:
    """Оновити зменшені копії маски в зміненому прямокутнику."""
    cache = layer.__dict__.get("_mask_levels")
    if not cache:
        return
    ref = cache.get("mask")
    mask = effective_mask(layer)
    if ref is None or mask is None or ref() is not mask:
        cache.clear()
        return
    x, y, w, h = rect
    level = 1
    while level in cache:
        lx0, ly0 = x // 2, y // 2
        lx1, ly1 = -(-(x + w) // 2), -(-(y + h) // 2)
        source = _level_mask(layer, level - 1)[2 * ly0:2 * ly1, 2 * lx0:2 * lx1]
        target = cache[level][ly0:ly1, lx0:lx1]
        small = downsample_mask(source)
        target[...] = small[:target.shape[0], :target.shape[1]]
        x, y, w, h = lx0, ly0, lx1 - lx0, ly1 - ly0
        level += 1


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
    mask = None if layer.mask is None else (id(layer.mask), layer.mask_enabled,
                                            layer.mask_density, layer.mask_feather)
    # Коригувальний шар: мітка параметрів (змінюються без Layer.dirty — плитки нижніх
    # шарів лишаються в кеші, перераховується лише сама корекція)
    adjustment = None if layer.adjustment is None else layer.adjustment.stamp
    # Стиль шару: мітка параметрів (ефекти, змінені «на місці» мазком, оновлюються
    # через Layer.dirty із запасом на розмір ефекту, див. sync)
    style = None if layer.style is None else layer.style.stamp
    return (weakref.ref(layer.pixels), layer.visible, layer.opacity, layer.blend_mode, mask,
            adjustment, layer.is_group, layer.depth, layer.clipped, layer.fill_opacity, style)


def _same(a, b) -> bool:
    if a is None or len(a) != len(b):
        return False
    return all(x[0]() is y[0]() is not None and x[1:] == y[1:] for x, y in zip(a, b, strict=True))


class Preview:
    """Перегляд корекції в діалозі («Перегляд»): змінює лише плитки на екрані.

    func     — нові пікселі: для шару RGBA (h × w × 4), для маски — сірі (h × w);
    target   — "layer" (вибраний шар), "mask" (його маска) або "quick" («Швидка маска»);
    selection — виділення документа (корекція діє лише в ньому) або None.
    """

    def __init__(self, func, target: str = "layer", selection=None) -> None:
        self.func = func
        self.target = target
        self.selection = selection
        self._levels: dict[int, np.ndarray] = {}

    def _selection_level(self, level: int) -> np.ndarray:
        if level not in self._levels:
            if level == 0:
                self._levels[0] = self.selection.full_mask()
            else:
                self._levels[level] = downsample_mask(self._selection_level(level - 1))
        return self._levels[level]

    def apply(self, data: np.ndarray, level: int, x0: int, y0: int) -> np.ndarray:
        """Пікселі плитки після корекції (з урахуванням виділення)."""
        after = self.func(data)
        if self.selection is None:
            return after
        h, w = data.shape[:2]
        alpha = self._selection_level(level)[y0:y0 + h, x0:x0 + w] * np.float32(1 / 255)
        if not alpha.any():
            return data
        a = alpha[..., None] if data.ndim == 3 else alpha
        mixed = data + (after.astype(np.float32) - data) * a
        return np.clip(np.rint(mixed), 0, 255).astype(np.uint8)


class TileRenderer:
    """Плитки зведеного зображення документа для екрана."""

    def __init__(self, doc) -> None:
        self.doc = doc
        self._tiles: OrderedDict = OrderedDict()
        # Показ маски вибраного шару: None — звичайне зображення,
        # "mask" — сама маска чорно-білою (Alt+клік по мініатюрі),
        # "overlay" — червона плівка поверх зображення (клавіша \)
        self.mask_view: str | None = None
        self.overlay_color = (255, 0, 0)
        self.overlay_opacity = 0.5
        # Перегляд корекції (діалоги «Криві», «Рівні»…): плитки не кешуються
        self.preview: Preview | None = None
        self._lock = threading.Lock()   # плитки перегляду рахуються в кількох потоках

    def level_size(self, level: int) -> tuple[int, int]:
        s = 2 ** level
        return -(-self.doc.width // s), -(-self.doc.height // s)

    def clear(self) -> None:
        self._tiles.clear()

    def sync(self) -> None:
        """Врахувати зміни пікселів шарів «на місці» (мазки пензля, скасування):
        оновити зменшені копії й відкинути плитки лише в змінених місцях."""
        changed = []
        layers = self.doc.layers
        for index, layer in enumerate(layers):
            if not layer.dirty:
                continue
            rects = list(layer.dirty)
            layer.dirty.clear()
            if any(r is None for r in rects):
                layer.__dict__.pop("_levels", None)
                layer.__dict__.pop("_mask_levels", None)
                changed.append(None)
                continue
            rect = _union(rects)
            _update_levels(layer, rect)
            _update_mask_levels(layer, rect)
            # Ефекти шару (і груп над ним) змінюють і пікселі навколо (тінь, обведення)
            reach = style_reach_for(layers, index)
            if reach:
                x, y, w, h = rect
                rect = (x - reach, y - reach, w + 2 * reach, h + 2 * reach)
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

    def tiles(self, level: int, coords: list[tuple[int, int]]) -> list[np.ndarray]:
        """Кілька плиток одразу. Під час перегляду корекції плитки не кешуються,
        тож рахуємо їх паралельно (NumPy працює на всіх ядрах)."""
        if self.preview is None or len(coords) < 2:
            return [self.tile(level, tx, ty) for tx, ty in coords]
        self.sync()
        with ThreadPoolExecutor(max_workers=os.cpu_count() or 2) as pool:
            return list(pool.map(lambda c: self.tile(level, *c), coords))

    def tile(self, level: int, tx: int, ty: int) -> np.ndarray:
        """Плитка (tx, ty) рівня level — масив uint8 RGBA (край може бути меншим).

        Поверх зведення — плівка маски шару (клавіша \\) і «Швидкої маски» (Q).
        """
        result = self._composite_tile(level, tx, ty)
        if self.mask_view == "mask" and self._mask_view_layer() is not None:
            return result
        w, h = self.level_size(level)
        x0, y0 = tx * TILE, ty * TILE
        x1, y1 = min(w, x0 + TILE), min(h, y0 + TILE)
        view = self._mask_view_layer()
        if view is not None and self.mask_view == "overlay":
            mask = view.mask if level == 0 else _raw_mask_level(view, level)
            result = overlay_tile(result, self._previewed(mask[y0:y1, x0:x1], "mask", level,
                                                          x0, y0),
                                  self.overlay_color, self.overlay_opacity)
        quick = getattr(self.doc, "quick_mask", None)
        if quick is not None:
            mask = quick.mask if level == 0 else _raw_mask_level(quick, level)
            result = overlay_tile(result, self._previewed(mask[y0:y1, x0:x1], "quick", level,
                                                          x0, y0),
                                  quick.color, quick.opacity)
        return result

    def _previewed(self, data: np.ndarray, target: str, level: int, x0: int,
                   y0: int) -> np.ndarray:
        """Пікселі з переглядом корекції, якщо вона діє саме на target."""
        if self.preview is None or self.preview.target != target:
            return data
        return self.preview.apply(data, level, x0, y0)

    def _composite_tile(self, level: int, tx: int, ty: int) -> np.ndarray:
        self.sync()
        doc = self.doc
        w, h = self.level_size(level)
        x0, y0 = tx * TILE, ty * TILE
        x1, y1 = min(w, x0 + TILE), min(h, y0 + TILE)
        layers = doc.layers
        active = max(0, min(doc.active, len(layers) - 1))
        view = self._mask_view_layer()
        if view is not None and self.mask_view == "mask":
            # Сама маска — без кешу плиток: це просто сірі пікселі
            raw = view.mask if level == 0 else _raw_mask_level(view, level)
            gray = self._previewed(raw[y0:y1, x0:x1], "mask", level, x0, y0)
            return _gray_tile(gray, 0, 0, x1 - x0, y1 - y0)
        keys = [_key(layer) for layer in layers]
        cache_key = (level, tx, ty, doc.width, doc.height, doc.global_angle,
                     doc.global_altitude)
        preview = self.preview is not None and self.preview.target in ("layer", "mask")
        with self._lock:
            entry = self._tiles.get(cache_key)
            if entry is not None:
                self._tiles.move_to_end(cache_key)
        if entry is not None:
            if entry["active"] == active and _same(entry["keys"], keys) and not preview:
                return entry["tile"]

        active_layer = layers[active]
        rows, cols = slice(y0, y1), slice(x0, x1)

        def background():
            bottom = layers[0]
            if bottom.is_background and bottom.visible:
                return _level_pixels(bottom, level)[rows, cols]
            return None

        styler = Styler(layers, (doc.global_angle, doc.global_altitude), doc.width,
                        doc.height, lambda piece: piece.level(level)[rows, cols],
                        background, (y0, x0), (y1 - y0, x1 - x0))

        def leaf(layer):
            if layer.is_adjustment:
                pixels = layer.adjustment
            else:
                pixels = _level_pixels(layer, level)[rows, cols]
            mask = _level_mask(layer, level)
            mask = None if mask is None else mask[rows, cols]
            if preview and layer is active_layer and not layer.is_adjustment:
                if self.preview.target == "layer":
                    pixels = self.preview.apply(pixels, level, x0, y0)
                elif mask is not None:
                    mask = self.preview.apply(mask, level, x0, y0)
            return styler.leaf(layer, (pixels, layer.opacity, layer.blend_mode, mask))

        def group_mask(layer):
            mask = _level_mask(layer, level)
            mask = None if mask is None else mask[rows, cols]
            if preview and layer is active_layer and mask is not None \
                    and self.preview.target == "mask":
                mask = self.preview.apply(mask, level, x0, y0)
            return mask

        def sources(lo, hi):
            return build_sources(layers, leaf, group_mask, lo, hi, styler.group, styler.noise)

        # Нижні шари — цілі елементи під тим, що містить вибраний шар (див. core.groups)
        split = cache_split(layers, active)
        below_keys = keys[:split]
        if entry is not None and entry["active"] == active and _same(entry["below_keys"],
                                                                     below_keys):
            below = entry["below"]
        else:
            below_src = sources(0, split)
            below = blend_stack(below_src, None, (y1 - y0, x1 - x0)) if below_src else None
        above_src = sources(split, len(layers))
        if not above_src and below is not None:
            result = below
        else:
            result = blend_stack(above_src, below, (y1 - y0, x1 - x0))
        if preview:
            if entry is None or entry["below"] is not below:
                # Нижні шари кешуємо й під час перегляду: вони не змінюються
                self._store(cache_key, {"active": active, "keys": None,
                                        "below_keys": below_keys, "below": below,
                                        "tile": None})
            return result
        self._store(cache_key, {"active": active, "keys": keys, "below_keys": below_keys,
                                "below": below, "tile": result})
        return result

    def _store(self, key, entry: dict) -> None:
        with self._lock:
            self._tiles[key] = entry
            while len(self._tiles) > MAX_TILES:
                self._tiles.popitem(last=False)

    def _mask_view_layer(self):
        """Шар, маску якого показуємо (None — показуємо звичайне зображення)."""
        if self.mask_view is None or not self.doc.layers:
            return None
        layer = self.doc.layers[max(0, min(self.doc.active, len(self.doc.layers) - 1))]
        return layer if layer.mask is not None else None


def _raw_mask_level(layer, level: int) -> np.ndarray:
    """Зменшена копія самої маски (без щільності й розтушовки) — для її показу.

    layer — шар із маскою або «Швидка маска». Після мазка зменшені копії
    оновлюються лише в змінених прямокутниках (див. layer.mark_raw_dirty)."""
    cache = layer.__dict__.setdefault("_raw_mask_levels", {})
    pending = layer.__dict__.setdefault("_raw_dirty", [])
    ref = cache.get("mask")
    if ref is None or ref() is not layer.mask or None in pending:
        cache.clear()
        cache["mask"] = weakref.ref(layer.mask)
        pending.clear()
    elif pending:
        rects, pending[:] = list(pending), []
        _update_raw_levels(layer, cache, _union(rects))
    if level not in cache:
        source = layer.mask if level == 1 else _raw_mask_level(layer, level - 1)
        cache[level] = downsample_mask(source)
    return cache[level]


def _update_raw_levels(layer, cache, rect) -> None:
    x, y, w, h = rect
    level = 1
    while level in cache:
        lx0, ly0 = x // 2, y // 2
        lx1, ly1 = -(-(x + w) // 2), -(-(y + h) // 2)
        source = (layer.mask if level == 1 else cache[level - 1])[2 * ly0:2 * ly1,
                                                                   2 * lx0:2 * lx1]
        target = cache[level][ly0:ly1, lx0:lx1]
        small = downsample_mask(source)
        target[...] = small[:target.shape[0], :target.shape[1]]
        x, y, w, h = lx0, ly0, lx1 - lx0, ly1 - ly0
        level += 1


def _gray_tile(mask: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
    part = mask[y0:y1, x0:x1]
    out = np.empty(part.shape + (4,), np.uint8)
    out[..., 0] = part
    out[..., 1] = part
    out[..., 2] = part
    out[..., 3] = 255
    return out


def overlay_tile(tile: np.ndarray, mask: np.ndarray, color, opacity: float) -> np.ndarray:
    """Плівка кольору color там, де маска приховує (0 — повністю, 255 — немає плівки)."""
    a = (255 - mask.astype(np.float32)) * np.float32(opacity / 255)
    a = a[..., None]
    out = tile.copy()
    # Плитка може бути прозорою: під плівкою показуємо зображення як є
    rgb = out[..., :3].astype(np.float32)
    rgb += (np.array(color, np.float32) - rgb) * a
    out[..., :3] = np.clip(np.rint(rgb), 0, 255)
    alpha = out[..., 3:4].astype(np.float32)
    alpha += (255.0 - alpha) * a
    out[..., 3:4] = np.clip(np.rint(alpha), 0, 255)
    return out
