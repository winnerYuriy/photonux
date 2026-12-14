"""Контури ефектів (етап 11): форма спаду тіні, світіння, глянцю, тиснення.

Контур — крива, як у «Кривих» (core.adjust): вхід 0…255 → вихід 0…255.
Для тіні вхід — «наскільки близько до краю» (255 — біля самого краю), вихід —
прозорість. Набір контурів власний (прості математичні форми), без файлів Adobe.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QCoreApplication

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.adjust import curve_values

# Набір контурів: ключ, назва (контекст "Contours"), точки кривої
PRESETS = [
    ("linear", QT_TRANSLATE_NOOP("Contours", "Linear"), [(0, 0), (255, 255)]),
    ("cone", QT_TRANSLATE_NOOP("Contours", "Cone"), [(0, 0), (128, 255), (255, 0)]),
    ("cone_inverted", QT_TRANSLATE_NOOP("Contours", "Cone - Inverted"),
     [(0, 255), (128, 0), (255, 255)]),
    ("gaussian", QT_TRANSLATE_NOOP("Contours", "Gaussian"),
     [(0, 0), (64, 18), (128, 128), (191, 237), (255, 255)]),
    ("half_round", QT_TRANSLATE_NOOP("Contours", "Half Round"),
     [(0, 0), (40, 112), (100, 200), (180, 246), (255, 255)]),
    ("cove_deep", QT_TRANSLATE_NOOP("Contours", "Cove - Deep"),
     [(0, 0), (90, 20), (180, 80), (255, 255)]),
    ("cove_shallow", QT_TRANSLATE_NOOP("Contours", "Cove - Shallow"),
     [(0, 0), (128, 64), (255, 255)]),
    ("ring", QT_TRANSLATE_NOOP("Contours", "Ring"),
     [(0, 0), (64, 255), (128, 0), (191, 255), (255, 0)]),
    ("ring_double", QT_TRANSLATE_NOOP("Contours", "Ring - Double"),
     [(0, 0), (32, 255), (64, 0), (96, 255), (128, 0), (160, 255), (192, 0), (224, 255),
      (255, 0)]),
    ("rolling_slope", QT_TRANSLATE_NOOP("Contours", "Rolling Slope - Descending"),
     [(0, 255), (64, 200), (128, 150), (191, 60), (255, 0)]),
    ("steps", QT_TRANSLATE_NOOP("Contours", "Rounded Steps"),
     [(0, 0), (60, 10), (70, 120), (130, 130), (140, 240), (255, 255)]),
    ("sawtooth", QT_TRANSLATE_NOOP("Contours", "Sawtooth"),
     [(0, 0), (85, 255), (86, 0), (170, 255), (171, 0), (255, 255)]),
]
PRESET_KEYS = [key for key, _, _ in PRESETS]


def preset_points(key: str) -> list[tuple[int, int]]:
    for k, _, points in PRESETS:
        if k == key:
            return list(points)
    raise KeyError(key)


def preset_name(key: str) -> str:
    for k, name, _ in PRESETS:
        if k == key:
            return QCoreApplication.translate("Contours", name)
    raise KeyError(key)


def preset_for(points) -> str | None:
    """Ключ набору, якщо точки збігаються з ним (для показу назви), інакше None."""
    plain = [tuple(int(v) for v in p) for p in points]
    for key, _, pts in PRESETS:
        if plain == list(pts):
            return key
    return None


_cache: dict[tuple, np.ndarray] = {}


def contour_lut(points, anti_alias: bool = False) -> np.ndarray:
    """Таблиця контуру: 256 значень float32 0…1.

    anti_alias — «Згладжування»: пом'якшити різкі злами кривої."""
    key = (tuple(tuple(int(v) for v in p) for p in points), anti_alias)
    lut = _cache.get(key)
    if lut is None:
        values = np.clip(curve_values(points), 0, 255) / 255
        if anti_alias:
            kernel = np.ones(5) / 5
            values = np.convolve(np.pad(values, 2, mode="edge"), kernel, mode="valid")
        lut = values.astype(np.float32)
        if len(_cache) > 64:
            _cache.clear()
        _cache[key] = lut
    return lut


def is_linear(points) -> bool:
    return [tuple(int(v) for v in p) for p in points] == [(0, 0), (255, 255)]


def apply_contour(values: np.ndarray, points, anti_alias: bool = False) -> np.ndarray:
    """Пропустити значення 0…1 (float32) крізь контур."""
    if is_linear(points):
        return values
    lut = contour_lut(points, anti_alias)
    position = np.clip(values, 0, 1) * 255
    low = np.floor(position).astype(np.intp)
    high = np.minimum(low + 1, 255)
    t = (position - low).astype(np.float32)
    return lut[low] * (1 - t) + lut[high] * t
