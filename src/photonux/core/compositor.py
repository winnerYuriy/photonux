"""Зведення шарів у одне зображення.

На фото 20+ Мп повнорозмірні масиви float32 займають сотні мегабайт,
тому зводимо шматками по кілька сотень рядків. Результат усіх шарів
під вибраним (активним) кешується: коли змінюється лише вибраний шар
або шари над ним (непрозорість, видимість, пензель), нижні шари заново не
зводяться. Групи й обтравлювальні маски (етап 10) зводяться деревом
(див. core.groups.build_sources).
"""

from __future__ import annotations

import weakref

import numpy as np

from photonux.core.blend import blend_stack
from photonux.core.groups import build_sources, cache_split, has_structure
from photonux.core.mask import effective_mask, mask_key

DEFAULT_CHUNK_ROWS = 64


def _layer_key(layer):
    """Усе, від чого залежить внесок шару в зведення."""
    adjustment = None if layer.adjustment is None else layer.adjustment.stamp
    return (weakref.ref(layer.pixels), layer.revision, layer.visible, layer.opacity,
            layer.blend_mode, mask_key(layer), adjustment, layer.is_group, layer.depth,
            layer.clipped)


def _same(keys_a, keys_b) -> bool:
    if keys_a is None or len(keys_a) != len(keys_b):
        return False
    for a, b in zip(keys_a, keys_b):
        # масиви порівнюємо як об'єкти (is), решту — за значенням
        if a[0]() is None or a[0]() is not b[0]() or a[1:] != b[1:]:
            return False
    return True


def _sources(layers, rows: slice, cols: slice, lo: int = 0, hi: int | None = None):
    """Джерела для blend_stack з шматка rows × cols (з групами й обтравлюванням)."""
    def leaf(layer):
        mask = effective_mask(layer)
        pixels = layer.adjustment if layer.is_adjustment else layer.pixels[rows, cols]
        return (pixels, layer.opacity, layer.blend_mode,
                None if mask is None else mask[rows, cols])

    def group_mask(layer):
        mask = effective_mask(layer)
        return None if mask is None else mask[rows, cols]

    return build_sources(layers, leaf, group_mask, lo, hi)


def _composite_range(layers, lo: int, hi: int, width: int, height: int, base=None,
                     chunk_rows: int = DEFAULT_CHUNK_ROWS) -> np.ndarray | None:
    """Звести шари [lo, hi) поверх base. None — немає жодного видимого шару й основи."""
    every = slice(None)
    if not _sources(layers, slice(0, 0), every, lo, hi):
        return base
    result = np.empty((height, width, 4), np.uint8)
    for y0 in range(0, height, chunk_rows):
        y1 = min(height, y0 + chunk_rows)
        rows = slice(y0, y1)
        result[y0:y1] = blend_stack(_sources(layers, rows, every, lo, hi),
                                    None if base is None else base[y0:y1], (y1 - y0, width))
    return result


def _visible(layers):
    return [layer for layer in layers if layer.visible and layer.opacity > 0]


def _as_is(layer) -> bool:
    """Шар, який у зведенні дорівнює своїм пікселям (можна не копіювати)."""
    return (layer.opacity >= 1.0 and not layer.mask_active and layer.has_pixels)


def _single_plain(layers):
    """Єдиний видимий шар, що дорівнює зведенню (без груп і обтравлювання), або None."""
    if has_structure(layers):
        return None
    visible = _visible(layers)
    if len(visible) == 1 and _as_is(visible[0]):
        return visible[0]
    return None


def composite_list(layers, width: int, height: int,
                   chunk_rows: int = DEFAULT_CHUNK_ROWS) -> np.ndarray:
    """Звести довільний список шарів (без кешу) — для об'єднання шарів."""
    result = _composite_range(layers, 0, len(layers), width, height, None, chunk_rows)
    if result is None:
        return np.zeros((height, width, 4), np.uint8)
    return result


def composite_region(layers, rows: slice, cols: slice) -> np.ndarray:
    """Звести лише частину полотна: rows/cols — зрізи (можна з кроком).

    Для піпеток і гістограм коригувального шару: звести все під ним на
    24 Мп — кілька секунд, а клаптик чи кожен 4-й піксель — миттєво.
    """
    if not layers:
        return np.zeros((0, 0, 4), np.uint8)
    shape = layers[0].pixels[rows, cols].shape[:2]
    sources = _sources(layers, rows, cols)
    if not sources:
        return np.zeros((*shape, 4), np.uint8)
    return blend_stack(sources, None, shape)


def composite(doc, chunk_rows: int = DEFAULT_CHUNK_ROWS) -> np.ndarray:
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
    size = (doc.width, doc.height, chunk_rows)
    if cache is not None and cache[0] == size and _same(cache[1], keys):
        base = cache[2]
    else:
        plain = _single_plain(below)
        if plain is not None:
            base = plain.pixels  # без копії
        else:
            base = _composite_range(layers, 0, split, doc.width, doc.height, None, chunk_rows)
        doc._below_cache = (size, keys, base)
    result = _composite_range(layers, split, len(layers), doc.width, doc.height, base,
                              chunk_rows)
    if result is None:
        return np.zeros((doc.height, doc.width, 4), np.uint8)
    return result
