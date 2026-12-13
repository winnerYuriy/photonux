"""«Виділення → Модифікація»: «Межа…», «Згладити…», «Розширити…», «Стиснути…»,
«Розтушовка…» (Shift+F6).

Правила — з Imagine (src/core/selectmodify.cpp, MIT), які походять з PhotoCraft (MIT).
Як у CS5, за краєм полотна виділення вважається продовженим (тож «Стиснути»
не відступає від країв полотна, якщо виділено все); лише «Межа» рахує край
полотна межею.

Функції приймають маску виділення 0..255 на весь документ і повертають нову.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

# Межі полів, як у вікнах CS5
BORDER_RANGE = (1, 200)
SMOOTH_RANGE = (1, 100)
EXPAND_RANGE = (1, 100)
CONTRACT_RANGE = (1, 100)
FEATHER_RANGE = (0.2, 250.0)

_FAR = 1e9   # «дуже далеко» (квадрат ще вміщується у float32)


def _bounds(mask: np.ndarray):
    rows = np.flatnonzero(mask.any(axis=1))
    if rows.size == 0:
        return None
    cols = np.flatnonzero(mask.any(axis=0))
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def _window(mask: np.ndarray, halo: int, at_canvas_bounds: bool):
    """Прямокутник виділення з полем halo (0..1, float32) і його початок (x, y).

    За межами документа — 0 (at_canvas_bounds) або значення найближчого краю.
    """
    h, w = mask.shape
    x0, y0, x1, y1 = _bounds(mask)
    x0, y0, x1, y1 = x0 - halo, y0 - halo, x1 + halo, y1 + halo
    ys = np.arange(y0, y1)
    xs = np.arange(x0, x1)
    part = mask[np.clip(ys, 0, h - 1)][:, np.clip(xs, 0, w - 1)].astype(np.float32) / 255
    if at_canvas_bounds:
        part[(ys < 0) | (ys >= h)] = 0
        part[:, (xs < 0) | (xs >= w)] = 0
    return part, x0, y0


def _write(values: np.ndarray, x0: int, y0: int, shape) -> np.ndarray:
    """Повернути прямокутник у маску на весь документ."""
    h, w = shape
    out = np.zeros(shape, np.uint8)
    ix0, iy0 = max(x0, 0), max(y0, 0)
    ix1, iy1 = min(x0 + values.shape[1], w), min(y0 + values.shape[0], h)
    if ix1 > ix0 and iy1 > iy0:
        part = values[iy0 - y0:iy1 - y0, ix0 - x0:ix1 - x0]
        out[iy0:iy1, ix0:ix1] = np.clip(part * 255 + 0.5, 0, 255).astype(np.uint8)
    return out


def distance_to(seeds: np.ndarray, limit: int) -> np.ndarray:
    """Евклідова відстань кожного пікселя до найближчого зерна (до limit; далі — велике число).

    Спершу відстань у межах стовпчика, потім мінімум по рядку серед зсувів ±limit.
    """
    h, w = seeds.shape
    rows = np.arange(h)[:, None]
    # найближче зерно згори
    above = np.where(seeds, rows, -_FAR)
    above = np.maximum.accumulate(above, axis=0)
    below = np.where(seeds, rows, _FAR)
    below = np.minimum.accumulate(below[::-1], axis=0)[::-1]
    col = np.minimum(rows - above, below - rows)
    col = np.where(col > limit + 1, _FAR, col).astype(np.float32)
    g2 = col * col
    best = g2.copy()
    tmp = np.empty_like(g2)
    for dx in range(1, min(limit + 1, w - 1) + 1):
        shift = np.float32(dx * dx)
        np.add(g2[:, :-dx], shift, out=tmp[:, :-dx])
        np.minimum(best[:, dx:], tmp[:, :-dx], out=best[:, dx:])
        np.add(g2[:, dx:], shift, out=tmp[:, dx:])
        np.minimum(best[:, :-dx], tmp[:, dx:], out=best[:, :-dx])
    return np.sqrt(best, out=best)


def expand(mask: np.ndarray, radius: int, at_canvas_bounds: bool = False) -> np.ndarray:
    """«Розширити…» на radius пікселів."""
    if radius <= 0 or _bounds(mask) is None:
        return mask.copy()
    win, x0, y0 = _window(mask, radius + 1, at_canvas_bounds)
    d = distance_to(win >= 0.5, radius + 1)
    reach = np.clip(radius + 1 - d, 0, 1)
    return _write(np.maximum(win, reach), x0, y0, mask.shape)


def contract(mask: np.ndarray, radius: int, at_canvas_bounds: bool = False) -> np.ndarray:
    """«Стиснути…» на radius пікселів."""
    if radius <= 0 or _bounds(mask) is None:
        return mask.copy()
    win, x0, y0 = _window(mask, radius + 1, at_canvas_bounds)
    d = distance_to(win < 0.5, radius + 1)
    reach = np.clip(radius + 1 - d, 0, 1)
    return _write(1 - np.maximum(1 - win, reach), x0, y0, mask.shape)


def border(mask: np.ndarray, width: int) -> np.ndarray:
    """«Межа…»: смуга шириною width уздовж краю виділення (з м'яким спадом)."""
    if width <= 0 or _bounds(mask) is None:
        return np.zeros_like(mask)
    win, x0, y0 = _window(mask, width + 1, True)
    inside = win >= 0.5
    out = np.zeros_like(win)
    # Зовнішні пікселі — за відстанню до виділення, внутрішні — до невиділеного
    for seeds, part in ((inside, ~inside), (~inside, inside)):
        d = distance_to(seeds, width + 1)
        out[part] = np.clip(1 - (d[part] - 1) / width, 0, 1)
    return _write(out, x0, y0, mask.shape)


def smooth(mask: np.ndarray, radius: int, at_canvas_bounds: bool = False) -> np.ndarray:
    """«Згладити…»: середнє в квадраті 2r+1, потім поріг 50 %."""
    if _bounds(mask) is None:
        return mask.copy()
    win, x0, y0 = _window(mask, max(radius, 0) + 1, at_canvas_bounds)
    if radius > 0:
        win = _box_mean(_box_mean(win, radius, 1), radius, 0)
    return _write((win >= 0.5).astype(np.float32), x0, y0, mask.shape)


def _box_mean(values: np.ndarray, r: int, axis: int) -> np.ndarray:
    """Середнє вздовж осі у вікні ±r; за краєм повторюється крайове значення."""
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r + 1, r)
    padded = np.pad(values, pad, mode="edge")
    c = np.cumsum(padded, axis=axis, dtype=np.float64)
    n = values.shape[axis]
    upper = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
    lower = np.take(c, np.arange(0, n), axis=axis)
    return ((upper - lower) / (2 * r + 1)).astype(np.float32)


def feather(mask: np.ndarray, radius: float, at_canvas_bounds: bool = False) -> np.ndarray:
    """«Розтушовка…» з радіусом radius пікселів (гаус)."""
    sigma = max(0.0, float(radius))
    if sigma < 0.1 or _bounds(mask) is None:
        return mask.copy()
    if sigma < 1.0:
        sigma = sigma ** 0.57   # виміряна відповідь малих радіусів (PhotoCraft)
    reach = int(np.ceil(sigma * 3))
    win, x0, y0 = _window(mask, 2 * reach + 1, at_canvas_bounds)
    image = Image.fromarray(np.rint(win * 255).astype(np.uint8), "L")
    blurred = np.asarray(image.filter(ImageFilter.GaussianBlur(sigma)), np.float32) / 255
    return _write(blurred, x0, y0, mask.shape)


def has_visible_outline(mask: np.ndarray) -> bool:
    """Чи є пікселі, виділені більш ніж на 50 % (інакше CS5 попереджає)."""
    return bool((mask >= 128).any())
