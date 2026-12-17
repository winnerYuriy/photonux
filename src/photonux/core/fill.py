"""Заливка (G): залити схожі за кольором пікселі основним кольором або візерунком.

Параметри як у CS5: джерело («Основний колір» / «Візерунок»), допуск, «Суміжні
пікселі», «Згладжування», «Усі шари», непрозорість і режим. Візерунок
повторюється від кута документа (як у CS5).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import PatchCommand
from photonux.core.compositor import composite_list, doc_light
from photonux.core.document import Document
from photonux.core.paint import apply_color


@dataclass
class FillSettings:
    tolerance: int = 32          # 0–255, як у CS5 за замовчуванням
    contiguous: bool = True
    anti_alias: bool = True
    all_layers: bool = False
    opacity: float = 1.0
    mode: str = "normal"
    source: str = "foreground"   # «Основний колір» або «Візерунок» ("pattern")
    pattern: object = None       # core.pattern.Pattern; None — перший з набору


def pattern_paint(pattern, x0: int, y0: int, width: int, height: int, alpha: np.ndarray,
                  gray: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Колір (в × ш × 3, 0…1) і сила заливки візерунком у прямокутнику документа.
    Прозорість візерунка зменшує силу; на масці (gray) — сірий прямого кольору,
    непрозорий (як в Imagine)."""
    from photonux.core import pattern as pt

    px = pt.sample(pattern, x0, y0, width, height)
    if gray:
        g = pt.mask_gray(np.clip(np.rint(px * 255), 0, 255).astype(np.uint8)).astype(np.float32)
        color = np.repeat((g / 255)[..., None], 3, axis=2)
        return color, alpha * (px[..., 3] > 0)
    return px[..., :3], alpha * px[..., 3]


def _similar(image: np.ndarray, x: int, y: int, tolerance: int) -> np.ndarray:
    """Пікселі, що відрізняються від (x, y) не більше ніж на допуск у кожному каналі."""
    result = None
    for channel in range(image.shape[2]):
        values = image[..., channel]
        seed = image[y, x, channel]
        # |значення − зразок| без переходу до більших типів (економить пам'ять і час)
        diff = np.maximum(values, seed) - np.minimum(values, seed)
        ok = diff <= tolerance
        result = ok if result is None else (result & ok)
    return result


def _run_ids(mask: np.ndarray) -> np.ndarray:
    """Номер горизонтального відрізка (суцільної ділянки в рядку) для кожного пікселя."""
    starts = mask.copy()
    starts[:, 1:] &= ~mask[:, :-1]
    return np.cumsum(starts.ravel(), dtype=np.int32).reshape(mask.shape)


def _components(n: int, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Зв'язні групи вузлів 0..n-1 за ребрами (a[i], b[i]): номер «кореня» для кожного."""
    parent = np.arange(n, dtype=np.int32)
    while True:
        pa, pb = parent[a], parent[b]
        lo, hi = np.minimum(pa, pb), np.maximum(pa, pb)
        differ = lo != hi
        if not differ.any():
            return parent
        np.minimum.at(parent, hi[differ], lo[differ])
        # стиснення шляхів: кожен вузол указує одразу на корінь
        while True:
            jumped = parent[parent]
            if np.array_equal(jumped, parent):
                break
            parent = jumped


def flood_mask(image: np.ndarray, x: int, y: int, tolerance: int,
               contiguous: bool) -> np.ndarray:
    """Маска пікселів, які заливаються при кліку в (x, y)."""
    similar = _similar(image, x, y, tolerance)
    if not contiguous:
        return similar
    seeds = np.zeros_like(similar)
    seeds[y, x] = True
    return connected_from(similar, seeds)


def connected_from(mask: np.ndarray, seeds: np.ndarray) -> np.ndarray:
    """Ділянки mask (зв'язність за сторонами пікселів), що містять хоч один піксель seeds."""
    # Суцільні відрізки в рядках з'єднуються, якщо перекриваються з відрізками
    # сусіднього рядка; лишаються всі відрізки груп, до яких належить якесь зерно.
    mask = mask.astype(np.bool_)
    if not mask.any():
        return mask
    ids = _run_ids(mask)
    both = mask[:-1] & mask[1:]
    overlap_starts = both.copy()
    overlap_starts[:, 1:] &= ~both[:, :-1]
    a = ids[:-1][overlap_starts]
    b = ids[1:][overlap_starts]
    roots = _components(int(ids[-1, -1]) + 1, a, b)
    seed_roots = np.unique(roots[ids[seeds & mask]])
    keep = np.zeros(roots.shape[0], np.bool_)
    keep[seed_roots] = True
    return mask & keep[roots[ids]]


def _soften(mask: np.ndarray) -> np.ndarray:
    """Згладжування: пікселі на межі зачіпаються частково."""
    m = mask.astype(np.float32)
    padded = np.pad(m, 1, mode="edge")
    box = sum(padded[dy:dy + m.shape[0], dx:dx + m.shape[1]]
              for dy in range(3) for dx in range(3)) / 9.0
    return np.where(mask, 1.0, box).astype(np.float32)


def fill(doc: Document, layer_index: int, x: int, y: int, color: tuple[int, int, int],
         settings: FillSettings, name: str = "Paint Bucket",
         selection=None, pattern=None, gray: bool = False) -> PatchCommand | None:
    """Обчислити заливку. Повертає крок історії (його ще треба виконати) або None.
    pattern — заливати візерунком замість кольору (gray — на масці)."""
    if not (0 <= x < doc.width and 0 <= y < doc.height):
        return None
    layer = doc.layers[layer_index]
    if settings.all_layers:
        source = composite_list(doc.layers, doc.width, doc.height, light=doc_light(doc))
    else:
        source = layer.pixels
    mask = flood_mask(source, x, y, settings.tolerance, settings.contiguous)
    rows = np.flatnonzero(mask.any(axis=1))
    cols = np.flatnonzero(mask.any(axis=0))
    if rows.size == 0:
        return None
    # Ділянка заливки (+1 піксель на згладжений край)
    y0, y1 = max(0, rows[0] - 1), min(doc.height, rows[-1] + 2)
    x0, x1 = max(0, cols[0] - 1), min(doc.width, cols[-1] + 2)
    part = mask[y0:y1, x0:x1]
    alpha = _soften(part) if settings.anti_alias else part.astype(np.float32)
    if selection is not None:
        alpha = alpha * selection.crop(x0, y0, x1, y1)
    if not alpha.any():
        return None
    before = layer.pixels[y0:y1, x0:x1].copy()
    after = np.empty_like(before)
    keep_alpha = layer.is_background or layer.lock_transparency
    paint = np.array(color, np.float32) / 255.0
    if pattern is not None:
        paint, alpha = pattern_paint(pattern, int(x0), int(y0), int(x1 - x0), int(y1 - y0),
                                     alpha, gray)
    apply_color(before, after, alpha * settings.opacity, paint, settings.mode, keep_alpha)
    return PatchCommand(name, layer_index, int(x0), int(y0), before, after)


def fill_selection(doc: Document, layer_index: int, selection, color, name: str,
                   opacity: float = 1.0, mode: str = "normal",
                   preserve: bool = False, pattern=None, gray: bool = False
                   ) -> PatchCommand | None:
    """Залити виділення кольором (Alt/Ctrl+Backspace) або очистити (Delete, color=None).

    Без виділення — увесь шар. На «Фоні» й шарі із замком прозорості очищення
    неможливе — викликач має передати фоновий колір. preserve — «Зберегти
    прозорість» вікна «Виконати заливку»: прозорість пікселів не змінюється.
    """
    layer = doc.layers[layer_index]
    if selection is None:
        x0, y0, x1, y1 = 0, 0, doc.width, doc.height
        alpha = np.ones((doc.height, doc.width), np.float32)
    else:
        x0, y0, w, h = selection.bounds()
        x1, y1 = x0 + w, y0 + h
        alpha = selection.crop(x0, y0, x1, y1)
    before = layer.pixels[y0:y1, x0:x1].copy()
    after = np.empty_like(before)
    keep_alpha = layer.is_background or layer.lock_transparency or preserve
    paint = np.zeros(3, np.float32) if color is None else np.array(color, np.float32) / 255.0
    if pattern is not None:
        paint, alpha = pattern_paint(pattern, x0, y0, x1 - x0, y1 - y0, alpha, gray)
    apply_color(before, after, alpha * opacity, paint, mode, keep_alpha,
                erase=color is None and pattern is None)
    return PatchCommand(name, layer_index, x0, y0, before, after)


# --- «Редагування → Виконати заливку…» (Shift+F5), як у CS5 ---------------------

FILL_NAME = QT_TRANSLATE_NOOP("Commands", "Fill")
CONTENT_AWARE_FILL_NAME = QT_TRANSLATE_NOOP("Commands", "Content-Aware Fill")

# Що заливати («Використати»), у порядку CS5
FOREGROUND = "foreground"
BACKGROUND = "background"
COLOR = "color"
CONTENT_AWARE = "content_aware"
PATTERN = "pattern"
HISTORY = "history"          # «Архівного пензля» ще немає — пункт сірий
BLACK = "black"
GRAY = "gray"
WHITE = "white"
FILL_USES = (FOREGROUND, BACKGROUND, COLOR, CONTENT_AWARE, PATTERN, HISTORY, BLACK, GRAY,
             WHITE)
FIXED_COLORS = {BLACK: (0, 0, 0), GRAY: (128, 128, 128), WHITE: (255, 255, 255)}


def content_aware_patch(doc: Document, layer_index: int, selection, name: str,
                        opacity: float = 1.0, mode: str = "normal", preserve: bool = False,
                        seed: int = 0) -> PatchCommand | None:
    """Заливка виділення «З урахуванням вмісту» на шарі layer_index (крок ще не виконано)."""
    from photonux.core.content_aware import content_aware_window
    from photonux.core.fade import faded

    if selection is None:
        return None
    layer = doc.layers[layer_index]
    hole_mask = selection.full_mask()
    hole = hole_mask > 0
    if not hole.any():
        return None
    x0, y0, w, h = selection.bounds()
    wx, wy, window = content_aware_window(layer.pixels, hole, seed)
    filled = window[y0 - wy:y0 - wy + h, x0 - wx:x0 - wx + w]
    before = layer.pixels[y0:y0 + h, x0:x0 + w].copy()
    after = faded(before, filled, opacity, mode)
    if layer.is_background or layer.lock_transparency or preserve:
        after[..., 3] = before[..., 3]
    alpha = selection.crop(x0, y0, x0 + w, y0 + h)[..., None]
    mixed = before + (after.astype(np.float32) - before) * alpha
    after = np.clip(np.rint(mixed), 0, 255).astype(np.uint8)
    return PatchCommand(name, layer_index, x0, y0, before, after)


def fill_command(doc: Document, use: str, color=None, opacity: float = 1.0,
                 mode: str = "normal", preserve: bool = False, seed: int = 0,
                 pattern=None):
    """Крок «Виконати заливку» для вибраного шару або маски (ще не виконаний).

    color — колір для FOREGROUND/BACKGROUND/COLOR (RGB 0..255); для чорного,
    50 % сірого й білого береться сам. None — заливати нічого."""
    from photonux.core.mask import current_mask, gray_color, patch_for, proxy_for

    on_mask = current_mask(doc) is not None
    work = proxy_for(doc) if on_mask else doc
    index = 0 if on_mask else doc.active
    if use == CONTENT_AWARE:
        patch = content_aware_patch(work, index, doc.selection, CONTENT_AWARE_FILL_NAME,
                                    opacity, mode, preserve, seed)
    elif use == PATTERN:
        if pattern is None:
            return None
        patch = fill_selection(work, index, doc.selection, None, FILL_NAME, opacity, mode,
                               preserve, pattern=pattern, gray=on_mask)
    else:
        color = FIXED_COLORS.get(use, color)
        if color is None:
            return None
        if on_mask:
            color = gray_color(color)
        patch = fill_selection(work, index, doc.selection, tuple(color), FILL_NAME,
                               opacity, mode, preserve)
    if patch is None:
        return None
    return patch_for(doc, patch) if on_mask else patch
