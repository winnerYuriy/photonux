"""Градієнти (етап 12а), як у CS5.

Градієнт — це опис, а не пікселі: контрольні точки кольору й непрозорості,
середні точки між ними і «Гладкість» (суцільний градієнт) або параметри
шумового градієнта. З опису рахується таблиця з TABLE_SIZE кольорів, а
інструмент «Градієнт», шар-заливка, «Карта градієнта» й стилі шару беруть
з неї колір за положенням t (0 — лівий край смуги, 1 — правий).

Правила інтерполяції (середня точка, «Гладкість» як суміш лінійної
інтерполяції й сплайна Катмулла — Рома, без виходу за кольори відрізка)
і розміщення градієнта в рамці шару перенесено з Imagine
(src/core/gradientbake.cpp, src/core/filllayer.cpp, коміт 55e2a54), який
сам узяв їх з PhotoCraft; обидва під MIT, див. THIRD_PARTY.md. Беремо лише
«класичний» метод (інтерполяція в sRGB): інших методів у CS5 немає.

Шумовий градієнт — власний генератор (як рахує CS5, не описано): усі
параметри CS5 працюють, але смуги для того самого «зерна» інші, ніж у CS5.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import numpy as np

TABLE_SIZE = 4096          # стільки кроків у таблиці (і в PSD: розташування 0…4096)

# Типи градієнта, як кнопки на панелі параметрів CS5
LINEAR = "linear"
RADIAL = "radial"
ANGLE = "angle"
REFLECTED = "reflected"
DIAMOND = "diamond"
SHAPE_BURST = "shape_burst"   # лише в «Обведенні»
TYPES = (LINEAR, RADIAL, ANGLE, REFLECTED, DIAMOND)

USER = "user"              # довільний колір точки
FOREGROUND = "foreground"  # основний колір (змінюється разом з палітрою інструментів)
BACKGROUND = "background"  # фоновий колір

SOLID = "solid"
NOISE = "noise"

MODEL_RGB = "rgb"
MODEL_HSB = "hsb"
MODEL_LAB = "lab"


@dataclass
class ColorStop:
    """Контрольна точка кольору. location — 0..1; midpoint — середня точка
    відрізка до наступної точки (частка відрізка, 0.05..0.95)."""
    location: float
    color: tuple = (0, 0, 0)
    kind: str = USER
    midpoint: float = 0.5


@dataclass
class OpacityStop:
    """Контрольна точка непрозорості (opacity 0..1)."""
    location: float
    opacity: float = 1.0
    midpoint: float = 0.5


@dataclass
class NoiseSettings:
    """Шумовий градієнт, як у CS5: «Шорсткість» (0..1), «Колірна модель»,
    межі повзунків каналів (0..100, четвертий — прозорість), «Обмежити
    кольори», «Додати прозорість» і «зерно» кнопки «Випадково»."""
    roughness: float = 0.5
    model: str = MODEL_RGB
    minimum: tuple = (0, 0, 0, 0)
    maximum: tuple = (100, 100, 100, 100)
    restrict: bool = False
    transparency: bool = False
    seed: int = 1


@dataclass
class Gradient:
    name: str = ""
    kind: str = SOLID
    smoothness: float = 1.0          # «Гладкість», 0..1 (CS5: 100 %)
    colors: list = field(default_factory=list)      # ColorStop, у будь-якому порядку
    opacities: list = field(default_factory=list)   # OpacityStop
    noise: NoiseSettings = field(default_factory=NoiseSettings)

    def copy(self) -> "Gradient":
        return copy.deepcopy(self)

    def uses_colors(self) -> bool:
        """Залежить від основного чи фонового кольору."""
        return self.kind == SOLID and any(s.kind != USER for s in self.colors)

    # --- файл .pnx, налаштування, стилі -----------------------------------------------

    def to_dict(self) -> dict:
        return {
            "name": self.name, "kind": self.kind, "smoothness": self.smoothness,
            "colors": [[s.location, list(s.color), s.kind, s.midpoint] for s in self.colors],
            "opacities": [[s.location, s.opacity, s.midpoint] for s in self.opacities],
            "noise": {"roughness": self.noise.roughness, "model": self.noise.model,
                      "minimum": list(self.noise.minimum),
                      "maximum": list(self.noise.maximum),
                      "restrict": self.noise.restrict,
                      "transparency": self.noise.transparency, "seed": self.noise.seed},
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Gradient":
        noise = data.get("noise") or {}
        return cls(
            name=str(data.get("name", "")),
            kind=NOISE if data.get("kind") == NOISE else SOLID,
            smoothness=float(data.get("smoothness", 1.0)),
            colors=[ColorStop(float(c[0]), tuple(int(v) for v in c[1]), str(c[2]), float(c[3]))
                    for c in data.get("colors", [])],
            opacities=[OpacityStop(float(o[0]), float(o[1]), float(o[2]))
                       for o in data.get("opacities", [])],
            noise=NoiseSettings(
                float(noise.get("roughness", 0.5)), str(noise.get("model", MODEL_RGB)),
                tuple(int(v) for v in noise.get("minimum", (0, 0, 0, 0))),
                tuple(int(v) for v in noise.get("maximum", (100, 100, 100, 100))),
                bool(noise.get("restrict", False)), bool(noise.get("transparency", False)),
                int(noise.get("seed", 1))),
        )


def two_color(name: str, a, b, kind_a: str = USER, kind_b: str = USER) -> Gradient:
    """Простий градієнт з двох кольорів, непрозорий."""
    return Gradient(name, colors=[ColorStop(0.0, tuple(a), kind_a), ColorStop(1.0, tuple(b), kind_b)],
                    opacities=[OpacityStop(0.0, 1.0), OpacityStop(1.0, 1.0)])


def foreground_to_background(name: str = "") -> Gradient:
    """«Основний → фоновий» — градієнт за замовчуванням, як у CS5."""
    return two_color(name, (0, 0, 0), (255, 255, 255), FOREGROUND, BACKGROUND)


def from_value(value) -> Gradient:
    """Градієнт з параметрів ефекту чи шару (словник або вже Gradient; None —
    «Основний → фоновий»)."""
    if isinstance(value, Gradient):
        return value
    if isinstance(value, dict):
        return Gradient.from_dict(value)
    return foreground_to_background()


# --- таблиця кольорів -----------------------------------------------------------------

def _stop_rgb(stop: ColorStop, foreground, background) -> np.ndarray:
    color = {FOREGROUND: foreground, BACKGROUND: background}.get(stop.kind, stop.color)
    return np.asarray(color, np.float64)[:3] / 255.0


def _interpolate(locations: np.ndarray, values: np.ndarray, mids: np.ndarray,
                 smooth: float, t: np.ndarray) -> np.ndarray:
    """Значення (n × k) у точках t за правилами Imagine/PhotoCraft (класичний метод)."""
    n = len(locations)
    if n == 1:
        return np.repeat(values[:1], len(t), axis=0)
    # відрізок для кожного t: між точками i та i+1
    i = np.clip(np.searchsorted(locations, t, side="right") - 1, 0, n - 2)
    t0, t1 = locations[i], locations[i + 1]
    h = np.maximum(t1 - t0, 1e-6)
    u = np.clip((t - t0) / h, 0.0, 1.0)
    # середня точка: там відрізок досягає 50 %
    mid = np.clip(mids[i], 0.05, 0.95)
    u = np.where(u <= mid, 0.5 * u / mid, 0.5 + 0.5 * (u - mid) / (1 - mid))
    p0, p1 = values[i], values[i + 1]
    uu = u[:, None]
    linear = p0 + (p1 - p0) * uu
    if smooth > 0:
        # дотичні Катмулла — Рома; на краях — половина нахилу хорди
        tangents = np.empty_like(values)
        for k in range(n):
            a, b = (0, 1) if k == 0 else (n - 2, n - 1) if k == n - 1 else (k - 1, k + 1)
            d = max(locations[b] - locations[a], 1e-6)
            half = 0.5 if k in (0, n - 1) else 1.0
            tangents[k] = (values[b] - values[a]) / d * half
        m0, m1 = tangents[i], tangents[i + 1]
        u2, u3 = uu * uu, uu * uu * uu
        hh = h[:, None]
        spline = ((2 * u3 - 3 * u2 + 1) * p0 + (u3 - 2 * u2 + uu) * hh * m0
                  + (-2 * u3 + 3 * u2) * p1 + (u3 - u2) * hh * m1)
        linear = linear + (spline - linear) * smooth
        # без кольорів поза кольорами відрізка
        linear = np.clip(linear, np.minimum(p0, p1), np.maximum(p0, p1))
    before = t <= locations[0]
    after = t >= locations[-1]
    linear[before] = values[0]
    linear[after] = values[-1]
    return linear


def _sorted(stops):
    return sorted(stops, key=lambda s: s.location)   # sorted стабільне, як у CS5


def solid_table(gradient: Gradient, foreground=(0, 0, 0), background=(255, 255, 255),
                size: int = TABLE_SIZE) -> tuple[np.ndarray, np.ndarray]:
    """Таблиця суцільного градієнта: RGB (size × 3, 0..1) і непрозорість (size)."""
    t = np.linspace(0.0, 1.0, size)
    smooth = float(np.clip(gradient.smoothness, 0.0, 1.0))
    colors = _sorted(gradient.colors) or [ColorStop(0.0, (0, 0, 0)), ColorStop(1.0, (255, 255, 255))]
    rgb = _interpolate(np.array([s.location for s in colors]),
                       np.array([_stop_rgb(s, foreground, background) for s in colors]),
                       np.array([s.midpoint for s in colors]), smooth, t)
    opacities = _sorted(gradient.opacities) or [OpacityStop(0.0, 1.0)]
    alpha = _interpolate(np.array([s.location for s in opacities]),
                         np.array([[s.opacity] for s in opacities], np.float64),
                         np.array([s.midpoint for s in opacities]), smooth, t)[:, 0]
    return np.clip(rgb, 0, 1).astype(np.float32), np.clip(alpha, 0, 1).astype(np.float32)


def noise_table(noise: NoiseSettings, size: int = TABLE_SIZE) -> tuple[np.ndarray, np.ndarray]:
    """Шумовий градієнт (власний генератор): для кожного каналу моделі —
    випадкові вузли в межах повзунків; що більша «Шорсткість», то більше
    вузлів і різкіші переходи між ними."""
    from photonux.core import color_models as cm

    rng = np.random.default_rng(int(noise.seed) & 0xFFFFFFFF)
    roughness = float(np.clip(noise.roughness, 0.0, 1.0))
    knots = 3 + int(round(roughness * 61))
    t = np.linspace(0.0, 1.0, size)
    channels = []
    for c in range(4):
        lo, hi = sorted((noise.minimum[c] / 100.0, noise.maximum[c] / 100.0))
        x = np.concatenate([[0.0], np.sort(rng.random(knots - 2)), [1.0]])
        y = lo + (hi - lo) * rng.random(knots)
        v = np.interp(t, x, y)
        if roughness < 1.0:
            # гладкість: згладжуємо ламану тим сильніше, чим менша шорсткість
            width = max(1, int(size / knots * (1.0 - roughness)))
            kernel = np.ones(width) / width
            v = np.convolve(np.pad(v, (width, width), mode="edge"), kernel, "same")[width:-width]
        channels.append(v)
    a, b, c3, alpha = channels
    if noise.model == MODEL_HSB:
        rgb = np.stack(cm.hsb_to_rgb((a * 360.0, b * 100.0, c3 * 100.0)), -1) / 255.0
    elif noise.model == MODEL_LAB:
        rgb = np.stack(cm.lab_to_rgb((a * 100.0, b * 255.0 - 128.0, c3 * 255.0 - 128.0)), -1) / 255.0
    else:
        rgb = np.stack([a, b, c3], -1)
    rgb = np.clip(rgb, 0.0, 1.0)
    if noise.restrict:
        # «Обмежити кольори»: без перенасичених кольорів (насиченість HSB не вище 80 %)
        mx = rgb.max(axis=1, keepdims=True)
        mn = rgb.min(axis=1, keepdims=True)
        limit = mx * 0.2
        lift = np.maximum(limit - mn, 0.0)
        span = np.maximum(mx - mn, 1e-9)
        rgb = mx - (mx - rgb) * np.where(lift > 0, (mx - limit) / span, 1.0)
    if not noise.transparency:
        alpha = np.ones(size)
    return rgb.astype(np.float32), np.clip(alpha, 0, 1).astype(np.float32)


def table(gradient: Gradient, foreground=(0, 0, 0), background=(255, 255, 255),
          size: int = TABLE_SIZE) -> tuple[np.ndarray, np.ndarray]:
    """Таблиця кольорів градієнта: RGB (size × 3, 0..1) і непрозорість (size, 0..1)."""
    if gradient.kind == NOISE:
        return noise_table(gradient.noise, size)
    return solid_table(gradient, foreground, background, size)


def lookup(rgb_table: np.ndarray, alpha_table: np.ndarray, t: np.ndarray,
           reverse: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Колір і непрозорість у положеннях t (будь-якої форми, 0..1)."""
    t = np.clip(t, 0.0, 1.0)
    if reverse:
        t = 1.0 - t
    idx = np.rint(t * (len(rgb_table) - 1)).astype(np.intp)
    return rgb_table[idx], alpha_table[idx]


# --- положення пікселів --------------------------------------------------------------

def positions(kind: str, start, end, x0: int, y0: int, width: int, height: int) -> np.ndarray:
    """Положення t (height × width) пікселів прямокутника для інструмента
    «Градієнт»: start — початок перетягування, end — кінець (координати документа).
    Беруться центри пікселів."""
    sx, sy = start
    dx, dy = end[0] - sx, end[1] - sy
    length = math.hypot(dx, dy)
    if length < 1e-6:
        length, dx, dy = 1e-6, 1e-6, 0.0
    xs = np.arange(x0, x0 + width, dtype=np.float32) + 0.5 - np.float32(sx)
    ys = np.arange(y0, y0 + height, dtype=np.float32) + 0.5 - np.float32(sy)
    px, py = xs[None, :], ys[:, None]
    ux, uy = np.float32(dx / length), np.float32(dy / length)
    along = (px * ux + py * uy) / np.float32(length)
    if kind == LINEAR:
        t = along
    elif kind == REFLECTED:
        t = np.abs(along)
    elif kind == RADIAL:
        t = np.sqrt(px * px + py * py) / np.float32(length)
    elif kind == DIAMOND:
        across = (-px * uy + py * ux) / np.float32(length)
        t = np.abs(along) + np.abs(across)
    elif kind == ANGLE:
        # за годинниковою стрілкою від напрямку перетягування (як в Imagine/PhotoCraft)
        a = math.atan2(-dy, dx)
        u = (a - np.arctan2(-py, px)) / (2 * math.pi)
        t = u - np.floor(u)
    else:
        raise ValueError(kind)
    return np.clip(np.broadcast_to(t, (height, width)), 0.0, 1.0).astype(np.float32)


def _units(angle: float, w: float, h: float) -> tuple[float, float]:
    """Довжини градієнта в рамці w × h під кутом: хорда рамки через центр
    (лінійний, дзеркальний) і «норма еліпса» (радіальний, кутовий, ромбоподібний)."""
    a = math.radians(angle)
    s, c = math.sin(a), math.cos(a)
    length = max(1.0, math.hypot(c * w, s * h))
    chord = max(1.0, min(w / max(abs(c), 1e-6), h / max(abs(s), 1e-6)))
    return chord, length


def _layout(kind: str, angle: float, scale: float, ox: float, oy: float,
            frame, overlay: bool) -> tuple[float, float, float, float]:
    """Лінійний і дзеркальний: кінці градієнта на сітці пікселів, як у Photoshop
    (PhotoCraft, gradient_layout). Повертає (кут, масштаб, зсув x, зсув y)."""
    if kind not in (LINEAR, REFLECTED):
        return angle, scale, ox, oy
    fx, fy, fw, fh = frame
    w, h = max(1, fw), max(1, fh)
    cx, cy = fx + w / 2 + ox * w, fy + h / 2 + oy * h

    def chord_of(a: float) -> float:
        s, c = math.sin(a), math.cos(a)
        return max(1.0, min(w / max(abs(c), 1e-6), h / max(abs(s), 1e-6)))

    a = math.radians(angle)
    scale = max(1e-3, scale)
    scaled = overlay and kind == LINEAR and scale != 1
    half = chord_of(a) * (1 if scaled else scale) / 2
    dx, dy = math.cos(a) * half, -math.sin(a) * half

    def snap(v: float) -> float:
        return math.floor(v + 1e-4)

    ex, ey = snap(cx + dx), snap(cy + dy)
    sx, sy, mx, my = cx, cy, cx, cy
    if kind != REFLECTED:
        sx, sy = snap(cx - dx), snap(cy - dy)
        mx, my = (sx + ex) / 2, (sy + ey) / 2
    if scaled:
        hx, hy = math.trunc((ex - mx) * scale), math.trunc((ey - my) * scale)
        sx, sy, ex, ey = mx - hx, my - hy, mx + hx, my + hy
    vx, vy = ex - sx, ey - sy
    length = math.hypot(vx, vy)
    if length < 0.5:
        return angle, scale, ox, oy
    a2 = math.atan2(-vy, vx)
    span = 2 * length if kind == REFLECTED else length
    return (math.degrees(a2), span / chord_of(a2),
            (mx - (fx + w / 2)) / w, (my - (fy + h / 2)) / h)


def frame_positions(kind: str, angle: float, scale: float, frame, x0: int, y0: int,
                    width: int, height: int, offset=(0.0, 0.0),
                    overlay: bool = False) -> np.ndarray:
    """Положення t для шару-заливки й «Накладання градієнта»: градієнт під кутом
    angle (градуси, проти годинникової стрілки), масштаб scale (1 = 100 %)
    у рамці frame (x, y, ш, в) — усього полотна або меж шару («Вирівняти по шару»).
    offset — зсув центру (частки рамки), як після перетягування в CS5."""
    fx, fy, fw, fh = frame
    overlay = overlay and max(1, fw) % 2 == 0 and max(1, fh) % 2 == 0
    angle, scale, ox, oy = _layout(kind, angle, scale, offset[0], offset[1], frame, overlay)
    w, h = float(max(1, fw)), float(max(1, fh))
    cx, cy = fx + w / 2 + ox * w, fy + h / 2 + oy * h
    a = math.radians(angle)
    s, c = math.sin(a), math.cos(a)
    at_corner = overlay and kind not in (LINEAR, REFLECTED)
    shift = 0.5 if at_corner else 0.0
    xs = np.arange(x0, x0 + width, dtype=np.float32) + np.float32(0.5 - cx - shift)
    ys = np.arange(y0, y0 + height, dtype=np.float32) + np.float32(0.5 - cy - shift)
    dx, dy = xs[None, :], ys[:, None]
    along = dx * np.float32(c) - dy * np.float32(s)
    across = dx * np.float32(s) + dy * np.float32(c)
    chord, length = _units(angle, w, h)
    chord *= max(1e-3, scale)
    length *= max(1e-3, scale)
    corner = np.float32(0.5 * (c - s))   # лінійний і дзеркальний читають лівий верхній кут пікселя
    if kind == LINEAR:
        t = (along - corner) / np.float32(chord) + np.float32(0.5)
    elif kind == REFLECTED:
        t = np.abs((along - corner) / np.float32(chord / 2))
    elif kind == RADIAL:
        t = np.sqrt(dx * dx + dy * dy) / np.float32(length / 2)
    elif kind == DIAMOND:
        t = (np.abs(along) + np.abs(across)) / np.float32(
            max(length / 2 - 1, 0.5) if overlay else length / 2)
    elif kind == ANGLE:
        u = (a - np.arctan2(-dy, dx)) / np.float32(2 * math.pi)
        t = u - np.floor(u)
    else:
        raise ValueError(kind)
    t = np.nan_to_num(t, nan=1.0)
    return np.clip(np.broadcast_to(t, (height, width)), 0.0, 1.0).astype(np.float32)


# --- дизеринг ------------------------------------------------------------------------

def dither_noise(x0: int, y0: int, width: int, height: int) -> np.ndarray:
    """Сталий шум −0.5…0.5 для кожного пікселя (від його положення), без
    видимого візерунка (dither_noise з PhotoCraft). Додається до значень 0..255
    перед округленням, щоб на плавних переходах не було смуг."""
    xs = (np.arange(x0, x0 + width, dtype=np.int64) & 0xFFFFFFFF).astype(np.uint32)
    ys = (np.arange(y0, y0 + height, dtype=np.int64) & 0xFFFFFFFF).astype(np.uint32)
    with np.errstate(over="ignore"):
        h = (xs[None, :] * np.uint32(0x9E3779B1)) ^ (ys[:, None] * np.uint32(0x85EBCA77))
        h ^= h >> np.uint32(15)
        h *= np.uint32(0x2C1B3C6D)
        h ^= h >> np.uint32(12)
    return (h & np.uint32(0xFFFF)).astype(np.float32) / np.float32(65536.0) - np.float32(0.5)


def render(gradient: Gradient, t: np.ndarray, x0: int, y0: int, reverse: bool = False,
           dither: bool = False, transparency: bool = True, foreground=(0, 0, 0),
           background=(255, 255, 255)) -> tuple[np.ndarray, np.ndarray]:
    """Колір (h × w × 3, 0..1) і непрозорість (h × w, 0..1) для положень t.
    x0, y0 — лівий верхній кут прямокутника (для сталого шуму дизерингу)."""
    rgb_t, alpha_t = table(gradient, foreground, background)
    rgb, alpha = lookup(rgb_t, alpha_t, t, reverse)
    if dither:
        h, w = t.shape
        rgb = np.clip(rgb + dither_noise(x0, y0, w, h)[..., None] / np.float32(255.0), 0.0, 1.0)
    if not transparency:
        alpha = np.ones_like(alpha)
    return rgb, alpha
