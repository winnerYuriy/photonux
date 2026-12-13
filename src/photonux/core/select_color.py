"""Виділення за кольором: «Чарівна паличка» (W), «Розширити», «Подібні відтінки»
і «Колірний діапазон…» (меню «Виділення»).

Правила взято з Imagine (Antidote1911/imagine, src/core/fill.cpp, selectmodify.cpp,
colorrange.cpp; MIT), а там — з PhotoCraft (storytold/photocraft; MIT), де їх
виміряно на новіших версіях. Тут їх переписано на NumPy; ліцензії — THIRD_PARTY.md.

Усі функції приймають зображення RGBA uint8 (пряма альфа) розміром з документ
і повертають маску 0..255 (uint8) того самого розміру.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from photonux.core.color_models import rgb_to_lab
from photonux.core.fill import connected_from


# --- чарівна паличка --------------------------------------------------------

@dataclass
class WandSettings:
    """Параметри чарівної палички, як у CS5 за замовчуванням."""
    tolerance: int = 32          # 0–255
    anti_alias: bool = True
    contiguous: bool = True
    sample_all: bool = False     # «Зразок з усіх шарів»


def wand_distance(image: np.ndarray, color) -> np.ndarray:
    """Відстань кожного пікселя до кольору зразка (0..255).

    Найбільша різниця серед R, G, B і альфи; два повністю прозорі пікселі однакові.
    """
    target = np.asarray(color, np.int16)
    diff = np.abs(image.astype(np.int16) - target)
    far = diff.max(axis=2)
    if target[3] == 0:
        far[image[..., 3] == 0] = 0
    return far


def _with_fringe(region: np.ndarray, far: np.ndarray) -> np.ndarray:
    """Згладжування: сусіди ділянки (зліва, справа, згори, знизу) беруться частково,
    тим більше, чим ближчий їхній колір."""
    out = np.where(region, 255, 0).astype(np.uint8)
    near = np.zeros_like(region)
    near[1:] |= region[:-1]
    near[:-1] |= region[1:]
    near[:, 1:] |= region[:, :-1]
    near[:, :-1] |= region[:, 1:]
    fringe = near & ~region
    out[fringe] = (255 - np.minimum(far[fringe], 255)).astype(np.uint8)
    return out


def wand_mask(image: np.ndarray, x: int, y: int, settings: WandSettings,
              within: np.ndarray | None = None) -> np.ndarray:
    """Маска чарівної палички для кліку в (x, y).

    within — для «Відняти» й «Перетин» із суміжними пікселями: ділянка йде лише
    по пікселях, виділених щонайменше на 50 % (маска 0..255 на весь документ).
    """
    h, w = image.shape[:2]
    empty = np.zeros((h, w), np.uint8)
    if not (0 <= x < w and 0 <= y < h):
        return empty
    far = wand_distance(image, image[y, x])
    similar = far <= settings.tolerance
    if settings.contiguous:
        if within is not None:
            passable = within >= 128
            if not passable[y, x]:
                return empty
            similar &= passable
        seeds = np.zeros_like(similar)
        seeds[y, x] = True
        region = connected_from(similar, seeds)
    else:
        region = similar
    if settings.anti_alias:
        return _with_fringe(region, far)
    return np.where(region, 255, 0).astype(np.uint8)


# --- «Розширити» і «Подібні відтінки» ---------------------------------------

def _color_cube(colors: np.ndarray, tolerance: int) -> np.ndarray:
    """Куб 256³: True для кольорів, що відрізняються від якогось із colors
    не більше ніж на допуск у кожному з каналів R, G, B."""
    cube = np.zeros((256, 256, 256), np.bool_)
    cube[colors[:, 0], colors[:, 1], colors[:, 2]] = True
    if tolerance <= 0:
        return cube
    for axis in range(3):
        cube = _dilate_axis(cube, axis, tolerance)
    return cube


def _dilate_axis(cube: np.ndarray, axis: int, radius: int) -> np.ndarray:
    """Розширення вздовж однієї осі: True, якщо в межах ±radius є True."""
    counts = np.cumsum(cube, axis=axis, dtype=np.int32)
    counts = np.moveaxis(counts, axis, 0)
    n = counts.shape[0]
    hi = np.minimum(np.arange(n) + radius, n - 1)
    lo = np.arange(n) - radius - 1
    upper = counts[hi]
    lower = np.where((lo >= 0)[:, None, None], counts[np.maximum(lo, 0)], 0)
    return np.moveaxis(upper - lower > 0, 0, axis)


def _matches_selected(image: np.ndarray, selected: np.ndarray, tolerance: int) -> np.ndarray:
    """Пікселі, колір яких близький (у межах допуску) до кольору якогось виділеного пікселя."""
    colors = image[selected]
    if colors.size == 0:
        return np.zeros(selected.shape, np.bool_)
    colors = np.unique(colors.reshape(-1, 4), axis=0)
    cube = _color_cube(colors, tolerance)
    match = cube[image[..., 0], image[..., 1], image[..., 2]]
    # Альфа: у межах допуску від найменшої й найбільшої альфи виділених кольорів
    alpha = image[..., 3].astype(np.int16)
    match &= (alpha >= int(colors[:, 3].min()) - tolerance) & \
             (alpha <= int(colors[:, 3].max()) + tolerance)
    return match


def grow_mask(image: np.ndarray, selection_mask: np.ndarray, tolerance: int,
              contiguous: bool) -> np.ndarray:
    """«Розширити» (contiguous=True) і «Подібні відтінки» (False).

    Кольори пікселів, виділених щонайменше на 50 %, з допуском чарівної палички;
    «Розширити» додає лише ділянки, що прилягають до виділення.
    """
    selected = selection_mask >= 128
    match = _matches_selected(image, selected, tolerance)
    if contiguous:
        region = connected_from(selected | match, selected)
    else:
        region = selected | match
    return np.where(region, 255, 0).astype(np.uint8)


# --- «Колірний діапазон…» ---------------------------------------------------

SAMPLED = "sampled"
REDS, YELLOWS, GREENS, CYANS, BLUES, MAGENTAS = (
    "reds", "yellows", "greens", "cyans", "blues", "magentas")
HIGHLIGHTS, MIDTONES, SHADOWS = "highlights", "midtones", "shadows"
OUT_OF_GAMUT = "out_of_gamut"   # у Photonux немає перегляду CMYK — пункт сірий
SELECT_KINDS = (SAMPLED, REDS, YELLOWS, GREENS, CYANS, BLUES, MAGENTAS,
                HIGHLIGHTS, MIDTONES, SHADOWS, OUT_OF_GAMUT)
_HUES = {REDS: 0, YELLOWS: 60, GREENS: 120, CYANS: 180, BLUES: 240, MAGENTAS: 300}
# Межі тонів за яскравістю Rec. 601 (0..255) і ширина спаду. У CS5 «Розкид» для
# тонів неактивний, тож спад сталий; його ще треба звірити з CS5.
_TONES = {HIGHLIGHTS: (190, 255), MIDTONES: (105, 150), SHADOWS: (0, 65)}
TONE_FALLOFF = 0.2 * 255


@dataclass
class ColorRange:
    """Стан вікна «Колірний діапазон».

    lo, hi — «коробка» Lab, що охоплює взяті зразки (None — зразків ще немає);
    points — де брали зразки (для «Локалізованих колірних кластерів»).
    """
    select: str = SAMPLED
    fuzziness: int = 40              # «Розкид», 0–200
    localized: bool = False
    range_percent: int = 100         # «Діапазон», % від більшої сторони
    invert: bool = False
    lo: np.ndarray | None = None
    hi: np.ndarray | None = None
    points: list = field(default_factory=list)

    def sample(self, rgb, at=None) -> None:
        """Піпетка: почати набір зразків заново з цього кольору."""
        lab = _lab(rgb)
        self.lo, self.hi = lab.copy(), lab.copy()
        self.points = [at] if at is not None else []

    def add(self, rgb, at=None) -> None:
        """«Додати до зразка» (+, або Shift)."""
        if self.lo is None:
            self.sample(rgb, at)
            return
        lab = _lab(rgb)
        self.lo, self.hi = np.minimum(self.lo, lab), np.maximum(self.hi, lab)
        if at is not None:
            self.points.append(at)

    def subtract(self, rgb) -> None:
        """«Відняти від зразка» (−, або Alt): звузити коробку з того боку, де колір."""
        if self.lo is None:
            return
        lab = _lab(rgb)
        lo, hi = self.lo.copy(), self.hi.copy()
        fz = max(float(self.fuzziness), 0.0)
        for k in range(3):
            m = lab[k]
            if lo[k] < m < hi[k]:
                # усередині: найближчий край переходить на цей колір
                if m - lo[k] < hi[k] - m:
                    lo[k] = m
                else:
                    hi[k] = m
                continue
            width = fz / 2.55 if k == 0 else fz * 256 / 255 / 3
            q = width / 5
            if q <= 0:
                continue
            d = lo[k] - m if m <= lo[k] else m - hi[k]
            n = np.floor(d / q) + 1
            if n > 5:
                continue
            if m <= lo[k]:
                lo[k] = min(m + n * q, hi[k])
            else:
                hi[k] = max(m - n * q, lo[k])
        self.lo, self.hi = lo, hi


def _lab(rgb) -> np.ndarray:
    return np.array(rgb_to_lab(tuple(float(c) for c in rgb[:3])), np.float64)


def _quantize_lab(lab: np.ndarray) -> np.ndarray:
    """Сітка Lab 8 біт: L з кроком 1/2.55, a і b — цілі."""
    out = np.round(lab).astype(np.float32)
    out[..., 0] = np.round(lab[..., 0] * 2.55) / 2.55
    return out


def _sampled(rgb: np.ndarray, state: ColorRange, xs, ys, size: int) -> np.ndarray:
    lab = np.stack(rgb_to_lab((rgb[..., 0], rgb[..., 1], rgb[..., 2])), -1)
    lab = _quantize_lab(lab)
    lo = _quantize_lab(np.asarray(state.lo)[None])[0]
    hi = _quantize_lab(np.asarray(state.hi)[None])[0]
    dl = np.maximum(np.maximum(lo[0] - lab[..., 0], lab[..., 0] - hi[0]), 0) * 2.55

    def ab(v, lo_, hi_):
        return np.where(v > hi_, v - hi_ + 0.5,
                        np.where(v < lo_, np.maximum(lo_ - v - 0.5, 0), 0))

    da = 3 * ab(lab[..., 1], lo[1], hi[1])
    db = 3 * ab(lab[..., 2], lo[2], hi[2])
    d = np.maximum(np.maximum(dl, da), db)
    if state.fuzziness <= 0:
        k = (d < 0.5).astype(np.float32)
    else:
        t = d / (state.fuzziness * 256 / 255)
        v = np.where(t <= 0.5, 1 - 2 * t * t, np.where(t < 1, 2 * (1 - t) ** 2, 0.0))
        k = np.clip(np.floor(v * 256), 0, 255) / 255
    if state.localized and state.points:
        radius = max(state.range_percent / 100 * size, 1.0)
        near = np.zeros(k.shape, np.float32)
        for px, py in state.points:
            dist = np.hypot(xs - px, ys - py)
            near = np.maximum(near, np.clip(1 - dist / radius, 0, 1))
        k = k * near
    return k.astype(np.float32)


def _hue_range(rgb: np.ndarray, center: float) -> np.ndarray:
    """Близькість відтінку (0 далі ніж за 60°) × насиченість × (2 − найбільший канал)."""
    mx, mn = rgb.max(axis=-1), rgb.min(axis=-1)
    d = mx - mn
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    safe = np.where(d > 0, d, 1)
    h = np.where(mx == r, np.mod((g - b) / safe + 6, 6),
                 np.where(mx == g, (b - r) / safe + 2, (r - g) / safe + 4))
    dh = np.mod(h * 60 - center + 720, 360)
    dh = np.minimum(dh, 360 - dh)
    k = np.clip(1 - dh / 60, 0, 1) * d * (2 - mx)
    return np.where(d > 0, np.clip(k, 0, 1), 0).astype(np.float32)


def _tone_range(rgb: np.ndarray, kind: str) -> np.ndarray:
    lo, hi = _TONES[kind]
    lum = np.clip(rgb @ np.array([0.299, 0.587, 0.114], np.float32), 0, 1) * 255
    out = np.where(lum < lo, lo - lum, np.where(lum > hi, lum - hi, 0))
    return np.clip(1 - out / TONE_FALLOFF, 0, 1).astype(np.float32)


def color_range_mask(image: np.ndarray, state: ColorRange) -> np.ndarray:
    """Маска «Колірного діапазону» (0..255). Прозорі пікселі не виділяються."""
    h, w = image.shape[:2]
    rgb = image[..., :3].astype(np.float32) / 255
    if state.select == SAMPLED:
        if state.lo is None:
            k = np.zeros((h, w), np.float32)
        else:
            ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
            k = _sampled(image[..., :3].astype(np.float32), state, xs, ys, max(w, h))
    elif state.select in _HUES:
        k = _hue_range(rgb, _HUES[state.select])
    elif state.select in _TONES:
        k = _tone_range(rgb, state.select)
    else:
        k = np.zeros((h, w), np.float32)
    k = np.where(image[..., 3] > 0, k, 0)
    if state.invert:
        k = 1 - k
    return np.rint(np.clip(k, 0, 1) * 255).astype(np.uint8)
