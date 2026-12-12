"""Перетворення кольорів для вибору кольору: RGB (0–255), HSB (H 0–360°, S і B 0–100%),
Lab (L 0–100, a і b −128…127, з білою точкою D50 — так рахує CS5) і HEX.

Функції приймають і окремі числа, і масиви NumPy (для малювання поля кольорів).
"""

from __future__ import annotations

import numpy as np


def rgb_to_hsb(rgb):
    r, g, b = (np.asarray(c, np.float64) / 255.0 for c in rgb)
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    delta = mx - mn
    with np.errstate(divide="ignore", invalid="ignore"):
        h = np.where(delta == 0, 0.0,
            np.where(mx == r, ((g - b) / delta) % 6,
            np.where(mx == g, (b - r) / delta + 2, (r - g) / delta + 4))) * 60.0
        s = np.where(mx == 0, 0.0, delta / mx) * 100.0
    v = mx * 100.0
    return _out((h, s, v))


def hsb_to_rgb(hsb):
    h, s, v = (np.asarray(c, np.float64) for c in hsb)
    h = (h % 360.0) / 60.0
    s, v = s / 100.0, v / 100.0
    c = v * s
    x = c * (1 - np.abs(h % 2 - 1))
    m = v - c
    sector = np.floor(h).astype(int) % 6
    zero = np.zeros_like(c)
    r = np.choose(sector, [c, x, zero, zero, x, c])
    g = np.choose(sector, [x, c, c, x, zero, zero])
    b = np.choose(sector, [zero, zero, x, c, c, x])
    return _out(((r + m) * 255.0, (g + m) * 255.0, (b + m) * 255.0))


# sRGB → XYZ (D65) і пристосування Бредфорда до D50
_RGB_TO_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                        [0.2126729, 0.7151522, 0.0721750],
                        [0.0193339, 0.1191920, 0.9503041]])
_D65_TO_D50 = np.array([[1.0478112, 0.0228866, -0.0501270],
                        [0.0295424, 0.9904844, -0.0170491],
                        [-0.0092345, 0.0150436, 0.7521316]])
_M = _D65_TO_D50 @ _RGB_TO_XYZ
_M_INV = np.linalg.inv(_M)
_WHITE_D50 = np.array([0.96422, 1.0, 0.82521])


def _to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _from_linear(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def _f(t):
    return np.where(t > (6 / 29) ** 3, np.cbrt(t), t / (3 * (6 / 29) ** 2) + 4 / 29)


def _f_inv(t):
    return np.where(t > 6 / 29, t ** 3, 3 * (6 / 29) ** 2 * (t - 4 / 29))


def rgb_to_lab(rgb):
    linear = np.stack([_to_linear(np.asarray(c, np.float64) / 255.0) for c in rgb], -1)
    xyz = linear @ _M.T / _WHITE_D50
    fx, fy, fz = (_f(xyz[..., i]) for i in range(3))
    return _out((116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)))


def lab_to_rgb(lab):
    L, a, b = (np.asarray(c, np.float64) for c in lab)
    fy = (L + 16) / 116
    xyz = np.stack([_f_inv(fy + a / 500), _f_inv(fy), _f_inv(fy - b / 200)], -1) * _WHITE_D50
    linear = xyz @ _M_INV.T
    srgb = _from_linear(linear) * 255.0
    return _out(tuple(srgb[..., i] for i in range(3)))


def _out(values):
    """Для окремих чисел — кортеж float, для масивів — кортеж масивів."""
    if np.ndim(values[0]) == 0:
        return tuple(float(v) for v in values)
    return values


def rgb_to_hex(rgb) -> str:
    return "".join(f"{int(round(c)):02x}" for c in rgb)


def hex_to_rgb(text: str):
    """«ff8000» або «#ff8000» → (255, 128, 0); None, якщо це не колір."""
    text = text.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        return None
    try:
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None
