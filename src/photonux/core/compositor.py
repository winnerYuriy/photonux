"""Зведення шарів у одне зображення.

На фото 20+ Мп повнорозмірні масиви float32 займають сотні мегабайт,
тому зводимо шматками по кілька сотень рядків. Результат усіх шарів
під вибраним (активним) кешується: коли змінюється лише вибраний шар
або шари над ним (непрозорість, видимість, пензель), нижні шари заново не
зводяться. Групи й обтравлювальні маски (етап 10) зводяться деревом
(див. core.groups.build_sources).
"""

from __future__ import annotations

import os
import weakref
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from photonux.core.blend import blend_stack
from photonux.core.groups import build_sources, cache_split, has_structure
from photonux.core.layer_style import GLOBAL_ALTITUDE, GLOBAL_ANGLE, style_active
from photonux.core.mask import effective_mask, mask_key
from photonux.core.style_sources import Styler

DEFAULT_CHUNK_ROWS = 64
MAX_WORKERS = 16


def default_workers() -> int:
    """Скільки потоків брати для зведення: за кількістю ядер.

    NumPy відпускає GIL на важких операціях, тож шматки справді рахуються
    паралельно (так само, як плитки в core.render.TileRenderer).
    """
    return max(1, min(MAX_WORKERS, os.cpu_count() or 1))
# Глобальне освітлення, коли документ невідомий (як у новому документі CS5)
DEFAULT_LIGHT = (GLOBAL_ANGLE, GLOBAL_ALTITUDE)


def doc_light(doc) -> tuple[int, int]:
    """Глобальне освітлення документа (кут, висота)."""
    return (doc.global_angle, doc.global_altitude)


def _layer_key(layer):
    """Усе, від чого залежить внесок шару в зведення."""
    adjustment = None if layer.adjustment is None else layer.adjustment.stamp
    style = None if layer.style is None else layer.style.stamp
    return (weakref.ref(layer.pixels), layer.revision, layer.visible, layer.opacity,
            layer.blend_mode, mask_key(layer), adjustment, layer.is_group, layer.depth,
            layer.clipped, layer.fill_opacity, style)


def _same(keys_a, keys_b) -> bool:
    if keys_a is None or len(keys_a) != len(keys_b):
        return False
    for a, b in zip(keys_a, keys_b, strict=True):
        # масиви порівнюємо як об'єкти (is), решту — за значенням
        if a[0]() is None or a[0]() is not b[0]() or a[1:] != b[1:]:
            return False
    return True


def _sources(layers, rows: slice, cols: slice, lo: int = 0, hi: int | None = None,
             light=DEFAULT_LIGHT):
    """Джерела для blend_stack з шматка rows × cols (з групами, обтравлюванням і стилями)."""
    if not layers:
        return []
    height, width = layers[0].pixels.shape[:2]
    shape = layers[0].pixels[rows, cols].shape[:2]
    origin = (rows.start or 0, cols.start or 0)

    def background():
        bottom = layers[0]
        if bottom.is_background and bottom.visible:
            return bottom.pixels[rows, cols]
        return None

    styler = Styler(layers, light, width, height, lambda piece: piece.alpha[rows, cols],
                    background, origin, shape)

    def leaf(layer):
        mask = effective_mask(layer)
        pixels = layer.adjustment if layer.is_adjustment else layer.pixels[rows, cols]
        return styler.leaf(layer, (pixels, layer.opacity, layer.blend_mode,
                                   None if mask is None else mask[rows, cols]))

    def group_mask(layer):
        mask = effective_mask(layer)
        return None if mask is None else mask[rows, cols]

    return build_sources(layers, leaf, group_mask, lo, hi, styler.group, styler.noise)


def region_composite(layers, rows: slice, cols: slice, lo: int = 0, hi: int | None = None,
                     light=DEFAULT_LIGHT) -> np.ndarray:
    """Звести шари [lo, hi) лише в прямокутнику rows × cols (без кешу)."""
    shape = layers[0].pixels[rows, cols].shape[:2]
    sources = _sources(layers, rows, cols, lo, hi, light)
    if not sources:
        return np.zeros((*shape, 4), np.uint8)
    return blend_stack(sources, None, shape)


def _has_sources(layers, lo, hi) -> bool:
    """Є що зводити (видимі шари) — без малювання ефектів."""
    return bool(build_sources(layers, lambda layer: (None, 1, "normal"), lambda layer: None,
                              lo, hi))


def _composite_range(layers, lo: int, hi: int, width: int, height: int, base=None,
                     chunk_rows: int = DEFAULT_CHUNK_ROWS,
                     light=DEFAULT_LIGHT, workers: int | None = None) -> np.ndarray | None:
    """Звести шари [lo, hi) поверх base. None — немає жодного видимого шару й основи.

    Шматки по chunk_rows рядків рахуються в workers потоках (None — за кількістю ядер).
    """
    every = slice(None)
    if not _has_sources(layers, lo, hi):
        return base
    result = np.empty((height, width, 4), np.uint8)

    def chunk(y0: int) -> None:
        y1 = min(height, y0 + chunk_rows)
        rows = slice(y0, y1)
        result[y0:y1] = blend_stack(_sources(layers, rows, every, lo, hi, light),
                                    None if base is None else base[y0:y1], (y1 - y0, width))

    starts = range(0, height, chunk_rows)
    workers = default_workers() if workers is None else workers
    if workers <= 1 or len(starts) < 2:
        for y0 in starts:
            chunk(y0)
    else:
        with ThreadPoolExecutor(max_workers=min(workers, len(starts))) as pool:
            list(pool.map(chunk, starts))   # list — щоб виняток із потоку дійшов сюди
    return result


def _visible(layers):
    return [layer for layer in layers if layer.visible and layer.opacity > 0]


def _as_is(layer) -> bool:
    """Шар, який у зведенні дорівнює своїм пікселям (можна не копіювати)."""
    # Пікселі текстового шару теж не змінюються на місці (див. core.text_layer)
    return (layer.opacity >= 1.0 and not layer.mask_active
            and (layer.has_pixels or layer.is_text)
            and layer.fill_opacity >= 1.0 and not style_active(layer)
            and layer.blend_mode != "dissolve")


def _single_plain(layers):
    """Єдиний видимий шар, що дорівнює зведенню (без груп і обтравлювання), або None."""
    if has_structure(layers):
        return None
    visible = _visible(layers)
    if len(visible) == 1 and _as_is(visible[0]):
        return visible[0]
    return None


def composite_list(layers, width: int, height: int,
                   chunk_rows: int = DEFAULT_CHUNK_ROWS, light=DEFAULT_LIGHT,
                   workers: int | None = None) -> np.ndarray:
    """Звести довільний список шарів (без кешу) — для об'єднання шарів.

    light — глобальне освітлення документа (для ефектів шарів)."""
    result = _composite_range(layers, 0, len(layers), width, height, None, chunk_rows, light,
                              workers)
    if result is None:
        return np.zeros((height, width, 4), np.uint8)
    return result


def composite_region(layers, rows: slice, cols: slice, light=DEFAULT_LIGHT) -> np.ndarray:
    """Звести лише частину полотна: rows/cols — зрізи (можна з кроком).

    Для піпеток і гістограм коригувального шару: звести все під ним на
    24 Мп — кілька секунд, а клаптик чи кожен 4-й піксель — миттєво.
    """
    if not layers:
        return np.zeros((0, 0, 4), np.uint8)
    shape = layers[0].pixels[rows, cols].shape[:2]
    sources = _sources(layers, rows, cols, light=light)
    if not sources:
        return np.zeros((*shape, 4), np.uint8)
    return blend_stack(sources, None, shape)


def composite(doc, chunk_rows: int = DEFAULT_CHUNK_ROWS,
              workers: int | None = None) -> np.ndarray:
    """Зведене зображення документа (висота × ширина × 4, uint8).

    Результат не можна змінювати: для одного непрозорого шару це самі
    пікселі шару (без копіювання, щоб великі фото не займали зайву пам'ять).
    """
    layers = doc.layers
    single = _single_plain(layers)
    if single is not None:
        return single.pixels

    # Кеш: зведення шарів під верхнім елементом, що містить вибраний шар
    split = cache_split(layers, doc.active)
    below = layers[:split]
    keys = [_layer_key(layer) for layer in below]
    cache = getattr(doc, "_below_cache", None)
    light = doc_light(doc)
    size = (doc.width, doc.height, chunk_rows, light)
    if cache is not None and cache[0] == size and _same(cache[1], keys):
        base = cache[2]
    else:
        plain = _single_plain(below)
        if plain is not None:
            base = plain.pixels  # без копії
        else:
            base = _composite_range(layers, 0, split, doc.width, doc.height, None, chunk_rows,
                                    light, workers)
        doc._below_cache = (size, keys, base)
    result = _composite_range(layers, split, len(layers), doc.width, doc.height, base,
                              chunk_rows, light, workers)
    if result is None:
        return np.zeros((doc.height, doc.width, 4), np.uint8)
    return result
