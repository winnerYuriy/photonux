"""Зведення шарів у одне зображення.

На фото 20+ Мп повнорозмірні масиви float32 займають сотні мегабайт,
тому зводимо шматками по кілька сотень рядків. Результат усіх шарів
під вибраним (активним) кешується: коли змінюється лише вибраний шар
або шари над ним (непрозорість, видимість, а згодом — пензель), нижні
шари заново не зводяться.
"""

from __future__ import annotations

import weakref

import numpy as np

from photonux.core.blend import blend_stack
from photonux.core.mask import effective_mask, mask_key

DEFAULT_CHUNK_ROWS = 64


def _layer_key(layer):
    """Усе, від чого залежить внесок шару в зведення."""
    adjustment = None if layer.adjustment is None else layer.adjustment.stamp
    return (weakref.ref(layer.pixels), layer.revision, layer.visible, layer.opacity,
            layer.blend_mode, mask_key(layer), adjustment)


def _same(keys_a, keys_b) -> bool:
    if keys_a is None or len(keys_a) != len(keys_b):
        return False
    for a, b in zip(keys_a, keys_b):
        # масиви порівнюємо як об'єкти (is), решту — за значенням
        if a[0]() is None or a[0]() is not b[0]() or a[1:] != b[1:]:
            return False
    return True


def _blend_rows(layers, base: np.ndarray | None, y0: int, y1: int, width: int) -> np.ndarray:
    """Звести рядки y0..y1 шарів поверх base (uint8 RGBA або None — прозоро)."""
    sources = []
    for layer in layers:
        mask = effective_mask(layer)
        pixels = layer.adjustment if layer.is_adjustment else layer.pixels[y0:y1]
        sources.append((pixels, layer.opacity, layer.blend_mode,
                        None if mask is None else mask[y0:y1]))
    return blend_stack(sources, None if base is None else base[y0:y1], (y1 - y0, width))


def _composite_layers(layers, width: int, height: int, base=None,
                      chunk_rows: int = DEFAULT_CHUNK_ROWS) -> np.ndarray | None:
    """Звести список видимих шарів. None — немає жодного шару й основи."""
    if not layers:
        return base
    result = np.empty((height, width, 4), np.uint8)
    for y0 in range(0, height, chunk_rows):
        y1 = min(height, y0 + chunk_rows)
        result[y0:y1] = _blend_rows(layers, base, y0, y1, width)
    return result


def _visible(layers):
    return [layer for layer in layers if layer.visible and layer.opacity > 0]


def _as_is(layer) -> bool:
    """Шар, який у зведенні дорівнює своїм пікселям (можна не копіювати)."""
    return layer.opacity >= 1.0 and not layer.mask_active and not layer.is_adjustment


def composite_list(layers, width: int, height: int,
                   chunk_rows: int = DEFAULT_CHUNK_ROWS) -> np.ndarray:
    """Звести довільний список шарів (без кешу) — для об'єднання шарів."""
    result = _composite_layers(_visible(layers), width, height, None, chunk_rows)
    if result is None:
        return np.zeros((height, width, 4), np.uint8)
    return result


def composite_region(layers, rows: slice, cols: slice) -> np.ndarray:
    """Звести лише частину полотна: rows/cols — зрізи (можна з кроком).

    Для піпеток і гістограм коригувального шару: звести все під ним на
    24 Мп — кілька секунд, а клаптик чи кожен 4-й піксель — миттєво.
    """
    sources = []
    shape = None
    for layer in _visible(layers):
        mask = effective_mask(layer)
        if layer.is_adjustment:
            pixels = layer.adjustment
        else:
            pixels = layer.pixels[rows, cols]
            shape = pixels.shape[:2]
        if mask is not None:
            mask = mask[rows, cols]
            shape = mask.shape
        sources.append((pixels, layer.opacity, layer.blend_mode, mask))
    if shape is None:
        if not layers:
            return np.zeros((0, 0, 4), np.uint8)
        shape = layers[0].pixels[rows, cols].shape[:2]
    if not sources:
        return np.zeros((*shape, 4), np.uint8)
    return blend_stack(sources, None, shape)


def composite(doc, chunk_rows: int = DEFAULT_CHUNK_ROWS) -> np.ndarray:
    """Зведене зображення документа (висота × ширина × 4, uint8).

    Результат не можна змінювати: для одного непрозорого шару це самі
    пікселі шару (без копіювання, щоб великі фото не займали зайву пам'ять).
    """
    visible = _visible(doc.layers)
    if len(visible) == 1 and _as_is(visible[0]):
        return visible[0].pixels
    if not visible:
        return np.zeros((doc.height, doc.width, 4), np.uint8)

    # Кеш: зведення шарів під активним
    active = max(0, min(doc.active, len(doc.layers) - 1))
    below = doc.layers[:active]
    above = doc.layers[active:]
    keys = [_layer_key(layer) for layer in below]
    cache = getattr(doc, "_below_cache", None)
    size = (doc.width, doc.height, chunk_rows)
    if cache is not None and cache[0] == size and _same(cache[1], keys):
        base = cache[2]
    else:
        visible_below = _visible(below)
        if len(visible_below) == 1 and _as_is(visible_below[0]):
            base = visible_below[0].pixels  # без копії
        else:
            base = _composite_layers(visible_below, doc.width, doc.height, None, chunk_rows)
        doc._below_cache = (size, keys, base)
    result = _composite_layers(_visible(above), doc.width, doc.height, base, chunk_rows)
    if result is None:
        return np.zeros((doc.height, doc.width, 4), np.uint8)
    return result
