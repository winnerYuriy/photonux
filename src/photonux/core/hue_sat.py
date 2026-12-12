"""«Відтінок/насиченість» (Ctrl+U), як у CS5.

«Редагувати»: «Усі» (Master) або один з шести діапазонів кольорів —
червоні, жовті, зелені, блакитні, сині, пурпурові. Для кожного —
«Колірний тон» (−180…180°), «Насиченість» і «Яскравість» (−100…100).
Діапазон задано чотирма кутами колірного кола: від першого до другого
дія наростає, між другим і третім повна, від третього до четвертого
спадає (повзунки на смузі кольорів у діалозі).

«Тонування»: усі пікселі отримують один колірний тон і насиченість,
світлота лишається своя.

Колір рахується в моделі HSL (колірний тон, насиченість, світлота).
Яскравість +100 дає біле, −100 — чорне, як у CS5.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QT_TRANSLATE_NOOP

HUE_SAT_NAME = QT_TRANSLATE_NOOP("Commands", "Hue/Saturation")

MASTER = -1
REDS, YELLOWS, GREENS, CYANS, BLUES, MAGENTAS = range(6)
RANGE_NAMES = [
    QT_TRANSLATE_NOOP("Adjust", "Master"),
    QT_TRANSLATE_NOOP("Adjust", "Reds"),
    QT_TRANSLATE_NOOP("Adjust", "Yellows"),
    QT_TRANSLATE_NOOP("Adjust", "Greens"),
    QT_TRANSLATE_NOOP("Adjust", "Cyans"),
    QT_TRANSLATE_NOOP("Adjust", "Blues"),
    QT_TRANSLATE_NOOP("Adjust", "Magentas"),
]
RANGE_WIDTH = 30     # ширина повної дії діапазону за замовчуванням, градуси
RAMP = 30            # ширина плавного переходу, градуси


@dataclass(frozen=True)
class HueRange:
    """Діапазон колірного кола: a → b наростає, b → c повністю, c → d спадає (градуси)."""

    a: float
    b: float
    c: float
    d: float

    def weights(self, hue: np.ndarray) -> np.ndarray:
        """Сила дії діапазону для колірних тонів hue (градуси 0…360)."""
        rel = (hue - self.a) % 360
        b = (self.b - self.a) % 360
        c = (self.c - self.a) % 360
        d = (self.d - self.a) % 360
        w = np.zeros_like(rel, dtype=np.float32)
        up = rel < b
        if b > 0:
            w[up] = rel[up] / b
        full = (rel >= b) & (rel <= c)
        w[full] = 1.0
        down = (rel > c) & (rel < d)
        if d > c:
            w[down] = (d - rel[down]) / (d - c)
        return w


def default_range(index: int) -> HueRange:
    """Діапазони CS5 за замовчуванням: центри 0°, 60°, 120°, 180°, 240°, 300°."""
    center = index * 60
    return HueRange((center - 45) % 360, (center - 15) % 360, (center + 15) % 360,
                    (center + 45) % 360)


def range_around(hue: float) -> HueRange:
    """Діапазон з центром у hue (піпетка в діалозі)."""
    half = RANGE_WIDTH / 2
    return HueRange((hue - half - RAMP) % 360, (hue - half) % 360, (hue + half) % 360,
                    (hue + half + RAMP) % 360)


def extend_range(r: HueRange, hue: float) -> HueRange:
    """«Додати до зразка»: розширити повну частину діапазону до hue."""
    width = (r.c - r.b) % 360
    rel = (hue - r.b) % 360
    if rel <= width:
        return r
    # Розширюємо в той бік, де ближче
    after = rel - width
    before = 360 - rel
    if after <= before:
        c = hue % 360
        return HueRange(r.a, r.b, c, (c + (r.d - r.c) % 360) % 360)
    b = hue % 360
    return HueRange((b - (r.b - r.a) % 360) % 360, b, r.c, r.d)


def shrink_range(r: HueRange, hue: float) -> HueRange:
    """«Відняти від зразка»: звузити повну частину діапазону, щоб hue в неї не входив."""
    width = (r.c - r.b) % 360
    rel = (hue - r.b) % 360
    if rel > width:
        return r
    if rel < width / 2:
        b = (hue + 1) % 360
        return HueRange((b - (r.b - r.a) % 360) % 360, b, r.c, r.d)
    c = (hue - 1) % 360
    return HueRange(r.a, r.b, c, (c + (r.d - r.c) % 360) % 360)


def range_index_for_hue(hue: float) -> int:
    """Який із шести діапазонів найближчий до колірного тону (для піпетки з «Усі»)."""
    return int(((hue + 30) % 360) // 60)


@dataclass
class HueAdjust:
    hue: int = 0
    saturation: int = 0
    lightness: int = 0
    range: HueRange | None = None

    def is_identity(self) -> bool:
        return self.hue == 0 and self.saturation == 0 and self.lightness == 0


@dataclass
class HueSaturation:
    master: HueAdjust = field(default_factory=HueAdjust)
    ranges: list = field(default_factory=lambda: [HueAdjust(range=default_range(i))
                                                  for i in range(6)])
    colorize: bool = False
    colorize_hue: int = 0
    colorize_saturation: int = 25
    colorize_lightness: int = 0

    def is_identity(self) -> bool:
        if self.colorize:
            return False
        return self.master.is_identity() and all(r.is_identity() for r in self.ranges)

    def copy(self) -> "HueSaturation":
        return HueSaturation(HueAdjust(**vars(self.master)),
                             [HueAdjust(**vars(r)) for r in self.ranges],
                             self.colorize, self.colorize_hue, self.colorize_saturation,
                             self.colorize_lightness)


# --- HSL -------------------------------------------------------------------------

def rgb_to_hsl(rgb: np.ndarray):
    """RGB (0…1, float32, … × 3) → колірний тон (градуси), насиченість, світлота (0…1)."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    light = (mx + mn) * 0.5
    delta = mx - mn
    gray = delta <= 1e-7
    safe = np.where(gray, 1.0, delta)
    denom = np.where(light <= 0.5, mx + mn, 2.0 - mx - mn)
    sat = np.where(gray, 0.0, delta / np.where(denom <= 1e-7, 1.0, denom))
    hue = np.where(mx == r, ((g - b) / safe) % 6,
                   np.where(mx == g, (b - r) / safe + 2, (r - g) / safe + 4)) * 60
    hue = np.where(gray, 0.0, hue)
    return hue.astype(np.float32), sat.astype(np.float32), light.astype(np.float32)


def hsl_to_rgb(hue: np.ndarray, sat: np.ndarray, light: np.ndarray) -> np.ndarray:
    """Назад у RGB (0…1): f(n) = L − a·max(−1, min(k − 3, 9 − k, 1)), k = (n + H/30) mod 12."""
    a = sat * np.minimum(light, 1 - light)
    h12 = (hue % 360) * np.float32(1 / 30)
    out = np.empty(hue.shape + (3,), np.float32)
    for i, n in enumerate((0, 8, 4)):
        k = (h12 + n) % 12
        t = np.minimum(np.minimum(k - 3, 9 - k), 1)
        np.maximum(t, -1, out=t)
        out[..., i] = light - a * t
    return out


def _lighten(rgb: np.ndarray, amount: np.ndarray) -> np.ndarray:
    """Яскравість: + до білого, − до чорного (amount −1…1)."""
    a = amount[..., None]
    return np.where(a > 0, rgb + (1 - rgb) * a, rgb * (1 + a))


CHUNK = 256   # рядків за раз: менше пам'яті на великих фото


def apply(pixels: np.ndarray, settings: HueSaturation) -> np.ndarray:
    """Нові пікселі (uint8 RGBA) після «Відтінок/насиченість».

    Велике фото рахується смугами в кількох потоках (NumPy при цьому
    працює паралельно на всіх ядрах процесора)."""
    if settings.is_identity():
        return pixels.copy()
    out = pixels.copy()

    def run(y: int) -> None:
        out[y:y + CHUNK, ..., :3] = _apply_rgb(pixels[y:y + CHUNK, ..., :3], settings)

    rows = range(0, pixels.shape[0], CHUNK)
    if len(rows) == 1:
        run(0)
    else:
        with ThreadPoolExecutor(max_workers=os.cpu_count() or 2) as pool:
            list(pool.map(run, rows))
    return out


def _apply_rgb(rgb8: np.ndarray, s: HueSaturation) -> np.ndarray:
    rgb = rgb8.astype(np.float32) * np.float32(1 / 255)
    hue, sat, light = rgb_to_hsl(rgb)
    if s.colorize:
        new = hsl_to_rgb(np.full_like(hue, s.colorize_hue), np.full_like(sat,
                         s.colorize_saturation / 100), light)
        if s.colorize_lightness:
            new = _lighten(new, np.full_like(hue, s.colorize_lightness / 100))
    else:
        dh = np.full_like(hue, s.master.hue)
        ds = np.full_like(hue, s.master.saturation / 100)
        dl = np.full_like(hue, s.master.lightness / 100)
        for r in s.ranges:
            if r.is_identity():
                continue
            w = r.range.weights(hue) * (sat > 0)   # сірі пікселі не належать жодному кольору
            dh += w * r.hue
            ds += w * (r.saturation / 100)
            dl += w * (r.lightness / 100)
        ds = np.clip(ds, -1, 1)
        dl = np.clip(dl, -1, 1)
        new_sat = np.clip(sat * (1 + ds), 0, 1)
        new = hsl_to_rgb(hue + dh, new_sat, light)
        if dl.any():
            new = _lighten(new, dl)
    return np.clip(np.rint(new * 255), 0, 255).astype(np.uint8)


# --- набори (власний формат Photonux: JSON) ------------------------------------------

def to_dict(settings: HueSaturation) -> dict:
    """Параметри як словник (для файлів наборів і коригувальних шарів)."""
    def adj(a: HueAdjust) -> dict:
        d = {"hue": a.hue, "saturation": a.saturation, "lightness": a.lightness}
        if a.range is not None:
            d["range"] = [a.range.a, a.range.b, a.range.c, a.range.d]
        return d
    return {"master": adj(settings.master), "ranges": [adj(r) for r in settings.ranges],
            "colorize": settings.colorize,
            "colorize_values": [settings.colorize_hue, settings.colorize_saturation,
                                settings.colorize_lightness]}


def from_dict(data: dict) -> HueSaturation:
    def adj(d: dict, index: int | None) -> HueAdjust:
        r = d.get("range")
        rng = HueRange(*r) if r else (default_range(index) if index is not None else None)
        return HueAdjust(int(d["hue"]), int(d["saturation"]), int(d["lightness"]), rng)
    s = HueSaturation(adj(data["master"], None),
                      [adj(d, i) for i, d in enumerate(data["ranges"][:6])])
    s.colorize = bool(data.get("colorize", False))
    s.colorize_hue, s.colorize_saturation, s.colorize_lightness = data["colorize_values"]
    return s


def save_preset(settings: HueSaturation, path) -> None:
    data = {"format": "photonux-hue-saturation", "version": 1, **to_dict(settings)}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def load_preset(path) -> HueSaturation:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("format") != "photonux-hue-saturation":
        raise ValueError("not a hue/saturation preset")
    return from_dict(data)


def _preset(master=(0, 0, 0), colorize=None, **ranges) -> HueSaturation:
    s = HueSaturation()
    s.master.hue, s.master.saturation, s.master.lightness = master
    if colorize is not None:
        s.colorize = True
        s.colorize_hue, s.colorize_saturation, s.colorize_lightness = colorize
    names = {"reds": REDS, "yellows": YELLOWS, "greens": GREENS, "blues": BLUES}
    for name, values in ranges.items():
        r = s.ranges[names[name]]
        r.hue, r.saturation, r.lightness = values
    return s


# Вбудовані набори — власні значення Photonux
PRESETS: list[tuple[str, HueSaturation]] = [
    (QT_TRANSLATE_NOOP("Adjust", "Increase Saturation"), _preset((0, 20, 0))),
    (QT_TRANSLATE_NOOP("Adjust", "Strong Saturation"), _preset((0, 45, 0))),
    (QT_TRANSLATE_NOOP("Adjust", "Sepia"), _preset(colorize=(32, 30, 0))),
    (QT_TRANSLATE_NOOP("Adjust", "Cyanotype"), _preset(colorize=(205, 30, 0))),
    (QT_TRANSLATE_NOOP("Adjust", "Old Photo"), _preset((0, -45, 5), yellows=(0, 15, 0))),
    (QT_TRANSLATE_NOOP("Adjust", "Boost Reds"), _preset(reds=(0, 25, 0))),
    (QT_TRANSLATE_NOOP("Adjust", "Boost Blue Sky"), _preset(blues=(0, 25, -5))),
    (QT_TRANSLATE_NOOP("Adjust", "Greener Foliage"), _preset(greens=(0, 20, 0),
                                                           yellows=(5, 10, 0))),
]
