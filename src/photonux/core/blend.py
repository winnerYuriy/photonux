"""Режими накладання шарів.

Формули — зі специфікації W3C Compositing and Blending Level 1; вони
відповідають поведінці режимів у CS5. Усі функції працюють з масивами
float32 у діапазоні 0..1 (висота × ширина × 3): b — нижнє зображення
(основа), s — шар, що накладається (джерело).
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QT_TRANSLATE_NOOP

# Повний список режимів у порядку CS5 (порожній ключ — роздільник у списку).
# Назви перекладаються в контексті "BlendModes".
BLEND_MODES: list[tuple[str, str]] = [
    ("normal", QT_TRANSLATE_NOOP("BlendModes", "Normal")),
    ("dissolve", QT_TRANSLATE_NOOP("BlendModes", "Dissolve")),
    ("", ""),
    ("darken", QT_TRANSLATE_NOOP("BlendModes", "Darken")),
    ("multiply", QT_TRANSLATE_NOOP("BlendModes", "Multiply")),
    ("color_burn", QT_TRANSLATE_NOOP("BlendModes", "Color Burn")),
    ("linear_burn", QT_TRANSLATE_NOOP("BlendModes", "Linear Burn")),
    ("darker_color", QT_TRANSLATE_NOOP("BlendModes", "Darker Color")),
    ("", ""),
    ("lighten", QT_TRANSLATE_NOOP("BlendModes", "Lighten")),
    ("screen", QT_TRANSLATE_NOOP("BlendModes", "Screen")),
    ("color_dodge", QT_TRANSLATE_NOOP("BlendModes", "Color Dodge")),
    ("linear_dodge", QT_TRANSLATE_NOOP("BlendModes", "Linear Dodge (Add)")),
    ("lighter_color", QT_TRANSLATE_NOOP("BlendModes", "Lighter Color")),
    ("", ""),
    ("overlay", QT_TRANSLATE_NOOP("BlendModes", "Overlay")),
    ("soft_light", QT_TRANSLATE_NOOP("BlendModes", "Soft Light")),
    ("hard_light", QT_TRANSLATE_NOOP("BlendModes", "Hard Light")),
    ("vivid_light", QT_TRANSLATE_NOOP("BlendModes", "Vivid Light")),
    ("linear_light", QT_TRANSLATE_NOOP("BlendModes", "Linear Light")),
    ("pin_light", QT_TRANSLATE_NOOP("BlendModes", "Pin Light")),
    ("hard_mix", QT_TRANSLATE_NOOP("BlendModes", "Hard Mix")),
    ("", ""),
    ("difference", QT_TRANSLATE_NOOP("BlendModes", "Difference")),
    ("exclusion", QT_TRANSLATE_NOOP("BlendModes", "Exclusion")),
    ("subtract", QT_TRANSLATE_NOOP("BlendModes", "Subtract")),
    ("divide", QT_TRANSLATE_NOOP("BlendModes", "Divide")),
    ("", ""),
    ("hue", QT_TRANSLATE_NOOP("BlendModes", "Hue")),
    ("saturation", QT_TRANSLATE_NOOP("BlendModes", "Saturation")),
    ("color", QT_TRANSLATE_NOOP("BlendModes", "Color")),
    ("luminosity", QT_TRANSLATE_NOOP("BlendModes", "Luminosity")),
]

# Режими лише для інструментів малювання (у списку після «Розчинення»)
PAINT_ONLY_MODES: list[tuple[str, str]] = [
    ("behind", QT_TRANSLATE_NOOP("BlendModes", "Behind")),
    ("clear", QT_TRANSLATE_NOOP("BlendModes", "Clear")),
]


def _soft_light(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    d = np.where(b <= 0.25, ((16 * b - 12) * b + 4) * b, np.sqrt(b))
    return np.where(s <= 0.5, b - (1 - 2 * s) * b * (1 - b), b + (2 * s - 1) * (d - b))


def _hard_light(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    return np.where(s <= 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s))


def _color_dodge(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.minimum(1.0, b / (1 - s))
    return np.where(b == 0, 0.0, np.where(s >= 1, 1.0, r))


def _color_burn(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        r = 1 - np.minimum(1.0, (1 - b) / s)
    return np.where(b >= 1, 1.0, np.where(s <= 0, 0.0, r))


def _lum(c: np.ndarray) -> np.ndarray:
    return 0.3 * c[..., 0:1] + 0.59 * c[..., 1:2] + 0.11 * c[..., 2:3]


def _set_lum(c: np.ndarray, lum: np.ndarray) -> np.ndarray:
    """Змінити яскравість кольору, не змінюючи відтінку (з обрізанням до 0..1)."""
    c = c + (lum - _lum(c))
    l = _lum(c)
    n = c.min(axis=-1, keepdims=True)
    x = c.max(axis=-1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        low = np.where(n < 0, l + (c - l) * l / (l - n), c)
        c = np.where(x > 1, l + (low - l) * (1 - l) / (x - l), low)
    return np.nan_to_num(c, nan=0.0)


_FUNCTIONS = {
    "normal": lambda b, s: s,
    "darken": np.minimum,
    "multiply": lambda b, s: b * s,
    "color_burn": _color_burn,
    "lighten": np.maximum,
    "screen": lambda b, s: b + s - b * s,
    "color_dodge": _color_dodge,
    "overlay": lambda b, s: _hard_light(s, b),  # «перекриття» = жорстке світло з переставленими шарами
    "soft_light": _soft_light,
    "hard_light": _hard_light,
    "difference": lambda b, s: np.abs(b - s),
    "luminosity": lambda b, s: _set_lum(b, _lum(s)),
}

# Режими, які вже працюють, у порядку CS5 (решта поки неактивні у списку)
IMPLEMENTED: list[str] = [key for key, _ in BLEND_MODES if key in _FUNCTIONS]


def blend_rgb(mode: str, b: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Результат змішування кольорів B(b, s) без урахування прозорості.

    Режим, якого ще немає (може прийти з PSD), показуємо як «Звичайний»."""
    function = _FUNCTIONS.get(mode)
    if function is None:
        return s.astype(np.float32, copy=False)
    return function(b, s).astype(np.float32, copy=False)


def composite_over(dst_rgb: np.ndarray, dst_a: np.ndarray,
                   src_rgb: np.ndarray, src_a: np.ndarray, mode: str) -> None:
    """Накласти шар на основу на місці (змінює dst_rgb і dst_a).

    Кольори не помножені на прозорість; src_a уже враховує непрозорість шару.
    co = cs·as·(1−ab) + cb·ab·(1−as) + as·ab·B(cb, cs);  ao = as + ab·(1−as)
    """
    if mode == "normal":
        mixed = src_rgb
    else:
        # (1−ab)·cs + ab·B(cb, cs): над прозорою основою режим діє як «Звичайний»
        mixed = blend_rgb(mode, dst_rgb, src_rgb) - src_rgb
        mixed *= dst_a
        mixed += src_rgb
    keep = dst_a * (1 - src_a)          # частка основи, що просвічує
    out_a = src_a + keep
    rgb = mixed * src_a
    rgb += dst_rgb * keep
    np.divide(rgb, out_a, out=dst_rgb, where=out_a > 0)
    dst_rgb[np.broadcast_to(out_a <= 0, dst_rgb.shape)] = 0.0
    np.copyto(dst_a, out_a)


def _adjust_over(rgb: np.ndarray, adjustment, opacity: float, mode: str,
                 mask: np.ndarray | None) -> None:
    """Коригувальний шар (етап 8): змінює кольори зведеного під ним, прозорість та сама.
    Сила дії — непрозорість × маска, режим накладання — між старим і новим кольором."""
    if mask is not None and not mask.any():
        return
    new = adjustment.adjust_rgb(rgb)
    if mode != "normal":
        new = blend_rgb(mode, rgb, new)
    new -= rgb
    if mask is None:
        new *= np.float32(opacity)
    else:
        new *= mask[..., None].astype(np.float32) * np.float32(opacity / 255)
    rgb += new


def blend_stack(sources, base: np.ndarray | None, shape: tuple[int, int]) -> np.ndarray:
    """Звести шматок: sources — список (пікселі uint8 RGBA, непрозорість, режим[, маска]),
    base — уже зведена основа (uint8 RGBA) або None (прозоро). Результат — uint8 RGBA.

    Замість пікселів може бути корекція (core.adjust_layer.Adjustment) — коригувальний шар.
    Маска — шматок маски шару (uint8, висота × ширина) або None: прозорість шару
    множиться на маску / 255."""
    h, w = shape
    if base is None and len(sources) == 1 and isinstance(sources[0][0], np.ndarray):
        pixels, opacity = sources[0][:2]
        mask = sources[0][3] if len(sources[0]) > 3 else None
        if opacity >= 1.0 and mask is None:
            # Один шар над прозорим тлом: зведення — самі пікселі (режим тут не діє)
            out = pixels.copy()
            out[out[..., 3] == 0] = 0
            return out
    if base is None:
        rgb = np.zeros((h, w, 3), np.float32)
        alpha = np.zeros((h, w, 1), np.float32)
    else:
        rgb = base[..., :3].astype(np.float32)
        rgb *= 1 / 255
        alpha = base[..., 3:4].astype(np.float32)
        alpha *= 1 / 255
    for source in sources:
        pixels, opacity, mode = source[:3]
        mask = source[3] if len(source) > 3 else None
        if not isinstance(pixels, np.ndarray):
            _adjust_over(rgb, pixels, opacity, mode, mask)
            continue
        a8 = pixels[..., 3:4]
        if not a8.any() or (mask is not None and not mask.any()):
            continue  # порожній (або повністю прихований маскою) шматок нічого не змінює
        src_rgb = pixels[..., :3].astype(np.float32)
        src_rgb *= 1 / 255
        src_a = a8.astype(np.float32)
        if mask is None:
            src_a *= np.float32(opacity / 255)
        else:
            src_a *= mask[..., None]
            src_a *= np.float32(opacity / (255 * 255))
        composite_over(rgb, alpha, src_rgb, src_a, mode)
    out = np.empty((h, w, 4), np.uint8)
    rgb *= 255
    alpha *= 255
    np.rint(rgb, out=rgb)
    np.rint(alpha, out=alpha)
    out[..., :3] = np.clip(rgb, 0, 255)
    out[..., 3:4] = np.clip(alpha, 0, 255)
    return out
