"""Показ документа на екрані плитками.

Щоб фото 20+ Мп з кількома шарами відгукувалося одразу, на екран
зводиться лише те, що видно, і лише в потрібному масштабі:
- рівень 0 — повний розмір, рівень 1 — удвічі менший, 2 — учетверо і т. д.;
- для кожного шару зменшені копії рахуються один раз (до зміни пікселів);
- зображення ділиться на плитки TILE × TILE; готові плитки й зведення
  шарів під вибраним кешуються, тож зміна вибраного шару не зводить
  нижні шари наново;
- мазок по шару скидає лише плитки під ним, а зведення нижніх шарів у них
  лишається (якщо змінено шар над ними), тож відбиток пензля не зводить
  усі шари документа;
- плитки, яких немає в кеші, рахуються паралельно;
- кеш тримається в межах бюджету пам'яті (найдавніші плитки викидаються першими).
Збереження у файл використовує повне зведення (core.compositor).
"""

from __future__ import annotations

import math
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import weakref

import numpy as np

from photonux.core.blend import blend_stack
from photonux.core.compositor import default_workers
from photonux.core.groups import build_sources, cache_split
from photonux.core.mask import effective_mask
from photonux.core.style_sources import Styler, style_reach_for

TILE = 256
MAX_LEVEL = 5          # найменша копія — 1/32
CACHE_BYTES = 256 * 2 ** 20   # бюджет кешу плиток одного вікна за замовчуванням (256 МБ)

_pool_lock = threading.Lock()
_pool: ThreadPoolExecutor | None = None


def _executor() -> ThreadPoolExecutor:
    """Спільні потоки для плиток (створюються один раз, а не на кожне перемальовування)."""
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=default_workers(),
                                       thread_name_prefix="photonux-tiles")
        return _pool


def _hits(rect, tile_x: int, tile_y: int, span: int) -> bool:
    """Прямокутник (None — увесь шар) зачіпає плитку."""
    if rect is None:
        return True
    x, y, w, h = rect
    return x < tile_x + span and tile_x < x + w and y < tile_y + span and tile_y < y + h


def _entry_bytes(entry: dict) -> int:
    """Скільки пам'яті займає запис кешу (плитка й зведення нижніх шарів)."""
    total = 0
    tile, below = entry["tile"], entry["below"]
    if tile is not None:
        total += tile.nbytes
    if below is not None and below is not tile:
        total += below.nbytes
    return total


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


def _tile_part(rect, level: int, tx: int, ty: int, width: int, height: int):
    """Частина плитки (x, y, ш, в у пікселях рівня, відносно плитки), яку зачіпає
    прямокутник документа rect (None — увесь шар, тобто вся плитка)."""
    x0, y0 = tx * TILE, ty * TILE
    x1, y1 = min(width, x0 + TILE), min(height, y0 + TILE)
    if rect is None:
        return 0, 0, x1 - x0, y1 - y0
    # Так само, як зменшені копії оновлюються в _update_levels: униз і вгору до цілого
    s = 2 ** level
    x, y, w, h = rect
    lx0, ly0 = max(x0, x // s), max(y0, y // s)
    lx1, ly1 = min(x1, -(-(x + w) // s)), min(y1, -(-(y + h) // s))
    if lx1 <= lx0 or ly1 <= ly0:
        return 0, 0, x1 - x0, y1 - y0   # не мало б статися: оновимо всю плитку
    return lx0 - x0, ly0 - y0, lx1 - lx0, ly1 - ly0


def _feather_reach(layer) -> int:
    """На скільки пікселів зміна маски з «Розтушовкою» змінює її дію навколо
    (так само, як core.mask.effective_mask: розмиття на 3 радіуси)."""
    if not layer.mask_active or layer.mask_feather <= 0:
        return 0
    return int(math.ceil(float(layer.mask_feather) * 3)) + 1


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
        self._lock = threading.Lock()   # плитки рахуються в кількох потоках
        # Бюджет пам'яті кешу плиток (байти) і скільки зайнято зараз
        self.budget = CACHE_BYTES
        self._bytes = 0

    def level_size(self, level: int) -> tuple[int, int]:
        s = 2 ** level
        return -(-self.doc.width // s), -(-self.doc.height // s)

    def clear(self) -> None:
        with self._lock:
            self._tiles.clear()
            self._bytes = 0

    @property
    def cached_bytes(self) -> int:
        """Скільки пам'яті зараз займає кеш плиток."""
        return self._bytes

    def set_budget(self, nbytes: int) -> None:
        """Змінити бюджет пам'яті кешу; зайве викидається одразу."""
        with self._lock:
            self.budget = max(0, int(nbytes))
            self._evict()

    def sync(self) -> None:
        """Врахувати зміни пікселів шарів «на місці» (мазки пензля, скасування):
        оновити зменшені копії й скинути плитки лише в змінених місцях.

        Якщо змінено шар над тими, що зведені в плитці заздалегідь («нижні шари»,
        див. core.groups.cache_split), плитка лишає їхнє зведення й перераховує
        лише верхні шари. Інакше запис плитки викидається повністю."""
        changed: list[tuple[int, tuple | None]] = []
        layers = self.doc.layers
        for index, layer in enumerate(layers):
            if not layer.dirty:
                continue
            rects = list(layer.dirty)
            layer.dirty.clear()
            if any(r is None for r in rects):
                layer.__dict__.pop("_levels", None)
                layer.__dict__.pop("_mask_levels", None)
                changed.append((index, None))
                continue
            rect = _union(rects)
            _update_levels(layer, rect)
            _update_mask_levels(layer, rect)
            # Ефекти шару (і груп над ним) змінюють і пікселі навколо (тінь, обведення),
            # а розтушована маска — на 3 радіуси розмиття довкола зміненої ділянки
            reach = style_reach_for(layers, index) + _feather_reach(layer)
            if reach:
                x, y, w, h = rect
                rect = (x - reach, y - reach, w + 2 * reach, h + 2 * reach)
            changed.append((index, rect))
        if not changed:
            return
        splits: dict[int, int] = {}
        with self._lock:
            for key in list(self._tiles):
                level, tx, ty = key[:3]
                span = TILE * 2 ** level
                tile_x, tile_y = tx * span, ty * span
                hit = [index for index, rect in changed if _hits(rect, tile_x, tile_y, span)]
                if not hit:
                    continue
                entry = self._tiles[key]
                active = entry["active"]
                if active not in splits:
                    splits[active] = cache_split(layers, active)
                if min(hit) < splits[active]:
                    # Змінено один із нижніх шарів: їхнє зведення в плитці застаріло
                    self._bytes -= _entry_bytes(entry)
                    del self._tiles[key]
                    continue
                # Змінено лише верхні шари: зведення нижніх лишається, а в плитці
                # перерахуємо тільки змінену ділянку (або всю, якщо шар змінено весь)
                if entry["tile"] is None:
                    continue
                patch = entry.get("patch")
                for index, rect in changed:
                    if index not in hit:
                        continue
                    part = _tile_part(rect, level, tx, ty, *self.level_size(level))
                    patch = part if patch is None else _union((patch, part))
                entry["patch"] = patch

    def tiles(self, level: int, coords: list[tuple[int, int]]) -> list[np.ndarray]:
        """Кілька плиток одразу. Плитки, яких немає в кеші, рахуються паралельно
        (NumPy відпускає GIL і працює на всіх ядрах). Під час перегляду корекції
        плитки не кешуються, тож паралельно рахуються всі."""
        self.sync()
        if len(coords) < 2:
            return [self.tile(level, tx, ty) for tx, ty in coords]
        if self.preview is not None:
            return list(_executor().map(lambda c: self.tile(level, *c), coords))
        state = self._state()
        misses = [c for c in coords if not self._is_cached(level, *c, state)]
        done: dict[tuple[int, int], np.ndarray] = {}
        if len(misses) >= 2:
            # Першу плитку — у цьому потоці: вона готує спільні для всіх плиток кеші
            # (зменшені копії шарів, маски, форми ефектів груп), щоб потоки їх лише читали
            done[misses[0]] = self.tile(level, *misses[0])
            rest = misses[1:]
            for c, tile in zip(rest, _executor().map(lambda c: self.tile(level, *c), rest),
                               strict=True):
                done[c] = tile
        return [done[c] if c in done else self.tile(level, *c) for c in coords]

    def _state(self):
        """Вибраний шар і мітки всіх шарів — те, від чого залежить готова плитка."""
        layers = self.doc.layers
        active = max(0, min(self.doc.active, len(layers) - 1))
        return active, [_key(layer) for layer in layers]

    def _cache_key(self, level: int, tx: int, ty: int) -> tuple:
        doc = self.doc
        return (level, tx, ty, doc.width, doc.height, doc.global_angle, doc.global_altitude)

    def _is_cached(self, level: int, tx: int, ty: int, state) -> bool:
        """Плитка готова в кеші (рахувати не треба)."""
        if self.mask_view == "mask" and self._mask_view_layer() is not None:
            return False
        active, keys = state
        with self._lock:
            entry = self._tiles.get(self._cache_key(level, tx, ty))
        return (entry is not None and entry["tile"] is not None and entry.get("patch") is None
                and entry["active"] == active and _same(entry["keys"], keys))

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
        cache_key = self._cache_key(level, tx, ty)
        preview = self.preview is not None and self.preview.target in ("layer", "mask")
        with self._lock:
            entry = self._tiles.get(cache_key)
            if entry is not None:
                self._tiles.move_to_end(cache_key)
        # Нижні шари — цілі елементи під тим, що містить вибраний шар (див. core.groups)
        split = cache_split(layers, active)
        if entry is not None:
            tile = entry["tile"]
            if tile is not None and entry["active"] == active and _same(entry["keys"], keys) \
                    and not preview:
                patch = entry.get("patch")
                if patch is None:
                    return tile
                return self._repair(entry, tile, patch, level, x0, y0, split)

        below_keys = keys[:split]
        if entry is not None and entry["active"] == active and _same(entry["below_keys"],
                                                                     below_keys):
            below = entry["below"]
        else:
            below_src = self._sources(level, slice(y0, y1), slice(x0, x1), 0, split, preview)
            below = blend_stack(below_src, None, (y1 - y0, x1 - x0)) if below_src else None
        above_src = self._sources(level, slice(y0, y1), slice(x0, x1), split, len(layers),
                                  preview)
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

    def _repair(self, entry: dict, tile: np.ndarray, patch, level: int, x0: int, y0: int,
                split: int) -> np.ndarray:
        """Перерахувати в плитці лише змінену ділянку patch (x, y, ш, в у пікселях рівня,
        відносно плитки): верхні шари поверх збереженого зведення нижніх.

        Плитка — нова копія: стару могли вже віддати на екран."""
        px, py, pw, ph = patch
        rows, cols = slice(y0 + py, y0 + py + ph), slice(x0 + px, x0 + px + pw)
        local = (slice(py, py + ph), slice(px, px + pw))
        below = entry["below"]
        below_part = None if below is None else below[local]
        above_src = self._sources(level, rows, cols, split, len(self.doc.layers), False)
        if not above_src and below_part is not None:
            part = below_part
        else:
            part = blend_stack(above_src, below_part, (ph, pw))
        result = tile.copy()
        result[local] = part
        with self._lock:
            if entry.get("patch") == patch and entry["tile"] is tile:
                entry["tile"] = result
                entry["patch"] = None
        return result

    def _sources(self, level: int, rows: slice, cols: slice, lo: int, hi: int,
                 preview: bool):
        """Джерела для blend_stack: шари [lo, hi) у прямокутнику rows × cols рівня level."""
        doc = self.doc
        layers = doc.layers
        active_layer = layers[max(0, min(doc.active, len(layers) - 1))]
        y0, x0 = rows.start, cols.start

        def background():
            bottom = layers[0]
            if bottom.is_background and bottom.visible:
                return _level_pixels(bottom, level)[rows, cols]
            return None

        styler = Styler(layers, (doc.global_angle, doc.global_altitude), doc.width,
                        doc.height, lambda piece: piece.level(level)[rows, cols],
                        background, (y0, x0), (rows.stop - y0, cols.stop - x0))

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

        return build_sources(layers, leaf, group_mask, lo, hi, styler.group, styler.noise)

    def _store(self, key, entry: dict) -> None:
        with self._lock:
            old = self._tiles.pop(key, None)
            if old is not None:
                self._bytes -= _entry_bytes(old)
            self._tiles[key] = entry
            self._bytes += _entry_bytes(entry)
            self._evict(keep=key)

    def _evict(self, keep=None) -> None:
        """Викинути найдавніші плитки, поки кеш не вкладеться в бюджет (під self._lock).

        Щойно збережену плитку (keep) не викидаємо: її зараз показують."""
        while self._bytes > self.budget and self._tiles:
            key = next(iter(self._tiles))
            if key == keep:
                if len(self._tiles) == 1:
                    break
                self._tiles.move_to_end(key)
                continue
            self._bytes -= _entry_bytes(self._tiles.pop(key))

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
