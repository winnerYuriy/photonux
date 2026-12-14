"""Корекції «Криві» (Ctrl+M) і «Рівні» (Ctrl+L), як у CS5.

Обидві корекції зводяться до таблиці відповідності (LUT): для кожного
каналу R, G, B — 256 нових значень. Спершу діє крива (рівні) окремого
каналу, потім спільна крива «RGB». Прозорість пікселів не змінюється.

Тут же: гістограма, «Авто» з параметрами автокорекції, піпетки чорної,
сірої й білої точки, застосування до шару (з виділенням) чи маски і
файли наборів у форматі CS5 (`.acv` — криві, `.alv` — рівні).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field, replace

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import Command
from photonux.core.document import Document
from photonux.core.mask import MaskPatchCommand, QuickMaskPatchCommand, current_mask

CURVES_NAME = QT_TRANSLATE_NOOP("Commands", "Curves")
LEVELS_NAME = QT_TRANSLATE_NOOP("Commands", "Levels")

CHANNELS = ("rgb", "r", "g", "b")
MAX_POINTS = 14          # як у CS5: найбільше точок на кривій
IDENTITY = np.arange(256, dtype=np.uint8)


# --- криві ----------------------------------------------------------------------

def _spline(xs: np.ndarray, ys: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Природний кубічний сплайн через точки (xs зростають) у точках t."""
    n = len(xs)
    if n == 2:
        return ys[0] + (ys[1] - ys[0]) * (t - xs[0]) / (xs[1] - xs[0])
    h = np.diff(xs)
    # Друга похідна в точках: тридіагональна система, на кінцях — нуль
    a = np.zeros((n, n))
    rhs = np.zeros(n)
    a[0, 0] = a[-1, -1] = 1.0
    for i in range(1, n - 1):
        a[i, i - 1] = h[i - 1]
        a[i, i] = 2 * (h[i - 1] + h[i])
        a[i, i + 1] = h[i]
        rhs[i] = 6 * ((ys[i + 1] - ys[i]) / h[i] - (ys[i] - ys[i - 1]) / h[i - 1])
    m = np.linalg.solve(a, rhs)
    k = np.clip(np.searchsorted(xs, t, side="right") - 1, 0, n - 2)
    x0, x1, y0, y1 = xs[k], xs[k + 1], ys[k], ys[k + 1]
    hk = x1 - x0
    u, v = (x1 - t) / hk, (t - x0) / hk
    return (u * y0 + v * y1
            + ((u ** 3 - u) * m[k] + (v ** 3 - v) * m[k + 1]) * hk * hk / 6)


def curve_values(points) -> np.ndarray:
    """Значення кривої для входу 0…255 (float, ще не обрізані до 0…255)."""
    pts = sorted((int(x), float(y)) for x, y in points)
    xs = np.array([p[0] for p in pts], np.float64)
    ys = np.array([p[1] for p in pts], np.float64)
    t = np.arange(256, dtype=np.float64)
    if len(pts) == 1:
        return np.full(256, ys[0])
    out = _spline(xs, ys, np.clip(t, xs[0], xs[-1]))
    return out


def curve_lut(points) -> np.ndarray:
    """LUT кривої: до першої точки й після останньої — пряма горизонтальна лінія."""
    return np.clip(np.rint(curve_values(points)), 0, 255).astype(np.uint8)


def smooth_pencil(values: np.ndarray) -> np.ndarray:
    """Кнопка «Згладити» для кривої, намальованої «Олівцем»."""
    kernel = np.ones(9) / 9
    padded = np.pad(np.asarray(values, np.float64), 4, mode="edge")
    return np.convolve(padded, kernel, mode="valid")


def _combine(channel_luts, composite: np.ndarray) -> np.ndarray:
    """Спершу канал, потім спільна крива «RGB»: out[c] = rgb[канал[c]]."""
    return np.stack([composite[lut] for lut in channel_luts]).astype(np.uint8)


def _default_points() -> dict[str, list[tuple[int, int]]]:
    return {c: [(0, 0), (255, 255)] for c in CHANNELS}


@dataclass
class Curves:
    """Параметри «Кривих»: точки кожного каналу або крива «Олівця» (256 значень)."""

    points: dict = field(default_factory=_default_points)
    pencil: dict = field(default_factory=lambda: {c: None for c in CHANNELS})

    def lut(self, channel: str) -> np.ndarray:
        raw = self.pencil.get(channel)
        if raw is not None:
            return np.clip(np.rint(raw), 0, 255).astype(np.uint8)
        return curve_lut(self.points[channel])

    def luts(self) -> np.ndarray:
        """LUT для R, G, B (3 × 256)."""
        return _combine([self.lut(c) for c in ("r", "g", "b")], self.lut("rgb"))

    def is_identity(self) -> bool:
        return all((lut == IDENTITY).all() for lut in self.luts())

    def copy(self) -> "Curves":
        return Curves({c: list(p) for c, p in self.points.items()},
                      {c: (None if v is None else np.array(v)) for c, v in self.pencil.items()})


# --- рівні ------------------------------------------------------------------------

@dataclass
class LevelsChannel:
    """«Вхідні рівні» (чорне, біле, гамма) і «Вихідні рівні» одного каналу."""

    in_black: int = 0
    in_white: int = 255
    gamma: float = 1.0
    out_black: int = 0
    out_white: int = 255

    def lut(self) -> np.ndarray:
        x = np.arange(256, dtype=np.float64)
        span = max(1, self.in_white - self.in_black)
        v = np.clip((x - self.in_black) / span, 0.0, 1.0) ** (1.0 / self.gamma)
        out = self.out_black + v * (self.out_white - self.out_black)
        return np.clip(np.rint(out), 0, 255).astype(np.uint8)

    def mid_input(self) -> float:
        """Де стоїть середній (сірий) повзунок вхідних рівнів."""
        return self.in_black + (self.in_white - self.in_black) * 0.5 ** self.gamma


@dataclass
class Levels:
    channels: dict = field(default_factory=lambda: {c: LevelsChannel() for c in CHANNELS})

    def luts(self) -> np.ndarray:
        return _combine([self.channels[c].lut() for c in ("r", "g", "b")],
                        self.channels["rgb"].lut())

    def is_identity(self) -> bool:
        return all((lut == IDENTITY).all() for lut in self.luts())

    def copy(self) -> "Levels":
        return Levels({c: replace(v) for c, v in self.channels.items()})


def levels_to_curves(levels: Levels) -> Curves:
    """Ті самі зміни у вигляді точок кривих (для «Авто» в «Кривих»)."""
    curves = Curves()
    for c, ch in levels.channels.items():
        lut = ch.lut()
        pts = [(ch.in_black, ch.out_black), (ch.in_white, ch.out_white)]
        if abs(ch.gamma - 1.0) > 1e-6 and ch.in_white - ch.in_black > 2:
            mid = (ch.in_black + ch.in_white) // 2
            pts.insert(1, (mid, int(lut[mid])))
        # Кінці кривої: до чорної точки — як чорна, після білої — як біла
        curves.points[c] = sorted(set(pts))
    return curves


# --- гістограма ---------------------------------------------------------------------

def histogram(pixels: np.ndarray, selection=None) -> dict[str, np.ndarray]:
    """Скільки пікселів має кожне значення 0…255 у каналах R, G, B;
    «rgb» — сума трьох каналів. Прозорі пікселі й невиділене не рахуються."""
    out = {}
    if selection is None and np.little_endian and pixels[..., 3].min() > 0:
        # Швидко: усі пікселі непрозорі — рахуємо пари байтів (R, G) і (B, A)
        pairs = np.ascontiguousarray(pixels).view(np.uint16)
        rg = np.bincount(pairs[..., 0].ravel(), minlength=65536).reshape(256, 256)
        ba = np.bincount(pairs[..., 1].ravel(), minlength=65536).reshape(256, 256)
        out["r"] = rg.sum(axis=0).astype(np.int64)
        out["g"] = rg.sum(axis=1).astype(np.int64)
        out["b"] = ba.sum(axis=0).astype(np.int64)
        out["rgb"] = out["r"] + out["g"] + out["b"]
        return out
    keep = pixels[..., 3] > 0
    if selection is not None:
        h, w = pixels.shape[:2]
        keep &= selection.crop(0, 0, w, h) >= 0.5
    for i, c in enumerate(("r", "g", "b")):
        values = pixels[..., i][keep]
        out[c] = np.bincount(values, minlength=256).astype(np.int64)
    out["rgb"] = out["r"] + out["g"] + out["b"]
    return out


# --- «Авто» -----------------------------------------------------------------------

AUTO_MONOCHROMATIC = "monochromatic"   # «Підсилити монохромний контраст»
AUTO_PER_CHANNEL = "per_channel"       # «Підсилити контраст за каналами»
AUTO_DARK_LIGHT = "dark_light"         # «Знайти темні й світлі кольори»


@dataclass
class AutoOptions:
    """«Параметри автоматичної корекції кольору», як у CS5."""

    algorithm: str = AUTO_PER_CHANNEL
    snap_neutral: bool = False          # «Привести нейтральні середні тони»
    clip_shadows: float = 0.1           # «Відсікання» тіней, %
    clip_highlights: float = 0.1        # «Відсікання» світлих, %
    shadows: tuple = (0, 0, 0)          # цільові кольори
    midtones: tuple = (128, 128, 128)
    highlights: tuple = (255, 255, 255)


def _clip_points(counts: np.ndarray, low: float, high: float) -> tuple[int, int]:
    """Чорна й біла точки: відкинути low % найтемніших і high % найсвітліших."""
    total = counts.sum()
    if total == 0:
        return 0, 255
    cum = np.cumsum(counts)
    black = int(np.searchsorted(cum, total * low / 100.0, side="right"))
    rev = np.cumsum(counts[::-1])
    white = 255 - int(np.searchsorted(rev, total * high / 100.0, side="right"))
    if white <= black:
        return 0, 255
    return black, white


def auto_levels(hist: dict, options: AutoOptions, pixels: np.ndarray | None = None,
                selection=None) -> Levels:
    """Рівні, які дає кнопка «Авто» з вибраним алгоритмом."""
    lv = Levels()
    sh, hi = options.shadows, options.highlights
    if options.algorithm == AUTO_MONOCHROMATIC:
        black, white = _clip_points(hist["rgb"], options.clip_shadows, options.clip_highlights)
        lv.channels["rgb"] = LevelsChannel(black, white)
        for i, c in enumerate(("r", "g", "b")):
            lv.channels[c] = LevelsChannel(0, 255, 1.0, sh[i], hi[i])
    elif options.algorithm == AUTO_DARK_LIGHT and pixels is not None:
        dark, light = _dark_light(pixels, selection, options)
        for i, c in enumerate(("r", "g", "b")):
            if light[i] > dark[i]:
                lv.channels[c] = LevelsChannel(dark[i], light[i], 1.0, sh[i], hi[i])
    else:
        for i, c in enumerate(("r", "g", "b")):
            black, white = _clip_points(hist[c], options.clip_shadows, options.clip_highlights)
            lv.channels[c] = LevelsChannel(black, white, 1.0, sh[i], hi[i])
    if options.snap_neutral and pixels is not None:
        gray = _neutral_midtone(pixels, selection, lv)
        if gray is not None:
            _snap_gamma(lv, gray, options.midtones)
    return lv


def _sample_pixels(pixels: np.ndarray, selection) -> np.ndarray:
    """Пікселі (N × 3, float) для «Авто»: на великих фото — кожен n-й, без прозорих."""
    step = max(1, int(np.sqrt(pixels.shape[0] * pixels.shape[1] / 1_000_000)))
    part = pixels[::step, ::step]
    keep = part[..., 3] > 0
    if selection is not None:
        h, w = pixels.shape[:2]
        keep &= selection.crop(0, 0, w, h)[::step, ::step] >= 0.5
    return part[..., :3][keep].astype(np.float64)


def _dark_light(pixels, selection, options) -> tuple[list[int], list[int]]:
    """Середній колір найтемніших і найсвітліших пікселів (за яскравістю)."""
    rgb = _sample_pixels(pixels, selection)
    if len(rgb) == 0:
        return [0, 0, 0], [255, 255, 255]
    lum = rgb @ np.array([0.30, 0.59, 0.11])
    order = np.argsort(lum)
    n_dark = max(1, int(len(rgb) * max(options.clip_shadows, 0.01) / 100))
    n_light = max(1, int(len(rgb) * max(options.clip_highlights, 0.01) / 100))
    dark = rgb[order[:n_dark]].mean(axis=0)
    light = rgb[order[-n_light:]].mean(axis=0)
    return [int(round(v)) for v in dark], [int(round(v)) for v in light]


def _neutral_midtone(pixels, selection, lv: Levels):
    """Середній колір майже сірих середніх тонів після рівнів (None — таких немає)."""
    rgb = _sample_pixels(pixels, selection)
    if len(rgb) == 0:
        return None
    luts = lv.luts()
    mapped = np.stack([luts[i][rgb[:, i].astype(np.uint8)] for i in range(3)], axis=1)
    mapped = mapped.astype(np.float64)
    lum = mapped.mean(axis=1)
    spread = mapped.max(axis=1) - mapped.min(axis=1)
    near = (spread < 40) & (lum > 64) & (lum < 192)
    if not near.any():
        return None
    return mapped[near].mean(axis=0)


def _snap_gamma(lv: Levels, gray, target) -> None:
    """Підібрати гамму кожного каналу так, щоб колір gray став target."""
    for i, c in enumerate(("r", "g", "b")):
        ch = lv.channels[c]
        # gray уже після рівнів каналу: шукаємо, яким він був до гамми
        span = max(1, ch.out_white - ch.out_black)
        v = np.clip((gray[i] - ch.out_black) / span, 1e-3, 1 - 1e-3)
        t = np.clip((target[i] - ch.out_black) / span, 1e-3, 1 - 1e-3)
        base = v ** ch.gamma
        ch.gamma = float(np.clip(np.log(base) / np.log(t), 0.01, 9.99))


# --- піпетки ------------------------------------------------------------------

def levels_set_black(lv: Levels, sample, target=(0, 0, 0)) -> None:
    """Піпетка чорної точки: колір sample стає target (по каналах)."""
    for i, c in enumerate(("r", "g", "b")):
        ch = lv.channels[c]
        ch.in_black = int(min(sample[i], ch.in_white - 2))
        ch.out_black = int(target[i])


def levels_set_white(lv: Levels, sample, target=(255, 255, 255)) -> None:
    for i, c in enumerate(("r", "g", "b")):
        ch = lv.channels[c]
        ch.in_white = int(max(sample[i], ch.in_black + 2))
        ch.out_white = int(target[i])


def _gray_target(sample) -> int:
    """Сіра піпетка робить колір нейтральним, зберігаючи його яскравість."""
    return int(round(sum(sample) / 3))


def levels_set_gray(lv: Levels, sample) -> None:
    target = _gray_target(sample)
    for i, c in enumerate(("r", "g", "b")):
        ch = lv.channels[c]
        span = max(1, ch.in_white - ch.in_black)
        v = np.clip((sample[i] - ch.in_black) / span, 1e-3, 1 - 1e-3)
        out_span = max(1, ch.out_white - ch.out_black)
        t = np.clip((target - ch.out_black) / out_span, 1e-3, 1 - 1e-3)
        ch.gamma = float(np.clip(np.log(v) / np.log(t), 0.01, 9.99))


def _replace_point(points, x: int, y: int, keep) -> list[tuple[int, int]]:
    """Точка (x, y) на кривій; точки, для яких keep(px) хибне, прибираються."""
    out = [(px, py) for px, py in points if keep(px) and px != x]
    out.append((int(x), int(y)))
    return sorted(out)


def curves_set_black(curves: Curves, sample, target=(0, 0, 0)) -> None:
    for i, c in enumerate(("r", "g", "b")):
        s = int(sample[i])
        curves.pencil[c] = None
        curves.points[c] = _replace_point(curves.points[c], s, target[i], lambda px, s=s: px > s)


def curves_set_white(curves: Curves, sample, target=(255, 255, 255)) -> None:
    for i, c in enumerate(("r", "g", "b")):
        s = int(sample[i])
        curves.pencil[c] = None
        curves.points[c] = _replace_point(curves.points[c], s, target[i], lambda px, s=s: px < s)


def curves_set_gray(curves: Curves, sample) -> None:
    target = _gray_target(sample)
    for i, c in enumerate(("r", "g", "b")):
        s = int(sample[i])
        curves.pencil[c] = None
        pts = curves.points[c]
        lo, hi = pts[0][0], pts[-1][0]
        if lo < s < hi:
            curves.points[c] = _replace_point(pts, s, target, lambda px: True)


# --- застосування ---------------------------------------------------------------

def _pair_luts(luts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Таблиці для пар байтів (R, G) і (B, A): так фото обробляється вдвічі швидше,
    ніж канал за каналом (65536 значень на пару, прозорість не змінюється)."""
    key = luts.tobytes()
    cached = _PAIR_CACHE.get(key)
    if cached is None:
        a = np.arange(65536, dtype=np.uint32)
        lo, hi = a & 255, a >> 8
        # Пікселі в пам'яті: R, G, B, A — у числі uint16 молодший байт іде першим
        rg = luts[0][lo].astype(np.uint16) | (luts[1][hi].astype(np.uint16) << 8)
        ba = luts[2][lo].astype(np.uint16) | (hi.astype(np.uint16) << 8)
        cached = (rg, ba)
        _PAIR_CACHE.clear()
        _PAIR_CACHE[key] = cached
    return cached


_PAIR_CACHE: dict = {}


def apply_luts(pixels: np.ndarray, luts: np.ndarray) -> np.ndarray:
    """Нові пікселі: кожен канал R, G, B через свою LUT; прозорість та сама."""
    luts = np.asarray(luts, np.uint8)
    if not np.little_endian:
        out = pixels.copy()
        for i in range(3):
            np.take(luts[i], pixels[..., i], out=out[..., i])
        return out
    rg, ba = _pair_luts(luts)
    pairs = np.ascontiguousarray(pixels).view(np.uint16)
    out = np.empty_like(pairs)
    np.take(rg, pairs[..., 0], out=out[..., 0])
    np.take(ba, pairs[..., 1], out=out[..., 1])
    return out.view(np.uint8)


def blend_selected(before: np.ndarray, after: np.ndarray, alpha: np.ndarray | None) -> np.ndarray:
    """Змішати «до» і «після» за силою виділення (alpha 0…1 або None — усе)."""
    if alpha is None:
        return after
    a = alpha[..., None] if before.ndim == 3 else alpha
    mixed = before + (after.astype(np.float32) - before) * a
    return np.clip(np.rint(mixed), 0, 255).astype(np.uint8)


class PixelCommand(Command):
    """Корекція пікселів шару: func(пікселі) → нові пікселі. Зберігає лише пікселі «до»:
    «після» щоразу обчислюється наново (так крок займає вдвічі менше пам'яті)."""

    def __init__(self, name: str, layer: int, rect, before: np.ndarray,
                 selection: np.ndarray | None, func) -> None:
        self.name = name
        self.layer = layer
        self.rect = rect
        self.before = before
        self.selection = selection   # uint8 сила виділення або None
        self.func = func

    def _put(self, doc: Document, data: np.ndarray) -> None:
        x, y, w, h = self.rect
        layer = doc.layers[self.layer]
        layer.pixels[y:y + h, x:x + w] = data
        layer.touch(self.rect)

    def do(self, doc: Document) -> None:
        alpha = None if self.selection is None else self.selection * np.float32(1 / 255)
        self._put(doc, blend_selected(self.before, self.func(self.before), alpha))

    def undo(self, doc: Document) -> None:
        self._put(doc, self.before)

    def memory_bytes(self) -> int:
        extra = 0 if self.selection is None else self.selection.nbytes
        return self.before.nbytes + extra


def _target_rect(doc: Document):
    if doc.selection is None:
        return 0, 0, doc.width, doc.height
    return doc.selection.bounds()


def adjust_command(doc: Document, luts: np.ndarray, name: str) -> Command | None:
    """Крок історії: корекція через LUT вибраного шару (або маски, коли її вибрано).

    З виділенням — лише виділене (з розтушовкою). None — нічого не змінюється.
    """
    if all((lut == IDENTITY).all() for lut in luts):
        return None
    luts = np.array(luts, np.uint8)
    return pixel_command(doc, lambda px: apply_luts(px, luts), name, gray=lambda m: luts[0][m])


def pixel_command(doc: Document, func, name: str, gray=None) -> Command | None:
    """Крок історії: func(пікселі RGBA) → нові пікселі для вибраного шару.

    gray(маска) — те саме для маски (відтінки сірого); якщо не задано, маска
    обробляється як сірі пікселі RGBA через func.
    """
    x, y, w, h = _target_rect(doc)
    if w <= 0 or h <= 0:
        return None
    alpha = None if doc.selection is None else doc.selection.crop(x, y, x + w, y + h)
    target = current_mask(doc)
    if target is not None:
        before = target.mask[y:y + h, x:x + w].copy()
        if gray is None:
            def gray(m):
                return func(np.dstack([m, m, m, np.full_like(m, 255)]))[..., 0]
        after = blend_selected(before, gray(before), alpha)
        quick = getattr(doc, "quick_mask", None) is not None
        command_class = QuickMaskPatchCommand if quick else MaskPatchCommand
        return command_class(name, doc.active, x, y, before, after)
    layer = doc.layers[doc.active]
    before = layer.pixels[y:y + h, x:x + w].copy()
    sel = None if alpha is None else np.rint(alpha * 255).astype(np.uint8)
    return PixelCommand(name, doc.active, (x, y, w, h), before, sel, func)


# --- «Яскравість/контраст», «Інверсія», «Знебарвити», «Авто…» -----------------

BRIGHTNESS_CONTRAST_NAME = QT_TRANSLATE_NOOP("Commands", "Brightness/Contrast")
INVERT_NAME = QT_TRANSLATE_NOOP("Commands", "Invert")
DESATURATE_NAME = QT_TRANSLATE_NOOP("Commands", "Desaturate")
AUTO_TONE = QT_TRANSLATE_NOOP("Commands", "Auto Tone")
AUTO_CONTRAST = QT_TRANSLATE_NOOP("Commands", "Auto Contrast")
AUTO_COLOR = QT_TRANSLATE_NOOP("Commands", "Auto Color")


def brightness_contrast_lut(brightness: int, contrast: int, legacy: bool) -> np.ndarray:
    """LUT «Яскравість/контраст» (яскравість −150…150, контраст −50…100).

    Формули й коефіцієнти перенесено з psd-tools (MIT, © Kota Yamaguchi),
    де їх підібрано за результатами програми-еталона; див. THIRD_PARTY.md.

    Звичайний режим зберігає чорне й біле: контраст — природний кубічний
    сплайн через (0, 0), (63, 63 − 25c), (191, 191 + 25c), (255, 255),
    яскравість — крива b·t·(1 − t)·h(t), повернута на 45°.
    «Як у старих версіях»: пряма через рівень 127 — яскравість зсуває її,
    контраст > 0 робить крутішою в 100 / (100 − c) раз (100 — поріг),
    контраст < 0 — пологішою в (100 + c) / 100 раз.
    """
    t = np.linspace(0.0, 1.0, 256)
    if legacy:
        lut = _legacy_brightness_contrast(brightness, contrast, t)
    else:
        lut = _brightness_contrast(brightness, contrast, t)
    return np.clip(np.rint(lut * 255), 0, 255).astype(np.uint8)


LEGACY_PIVOT = 127 / 255
CONTRAST_X = np.array([0.0, 63.0, 191.0, 255.0]) / 255
CONTRAST_DELTA = 25 / 255
# Многочлен кривої яскравості: пари (множник, степінь)
BRIGHTNESS_TERMS = ((1.65, 0.35), (-1.0, 10.0), (1.96, 0.4), (1.0, 4.0), (1.0, 1.25))


def _legacy_brightness_contrast(brightness: int, contrast: int, t: np.ndarray) -> np.ndarray:
    shift = brightness / 255
    if contrast > 0:
        slope = 100 / max(100 - contrast, 1e-9)
        return (t + shift - LEGACY_PIVOT) * slope + LEGACY_PIVOT
    slope = (100 + contrast) / 100
    return (t - LEGACY_PIVOT) * slope + LEGACY_PIVOT + shift


def _brightness_curve(b: float, t: np.ndarray) -> np.ndarray:
    """Зсув кривої яскравості (b = яскравість / 150, −1…1)."""
    (a1, r1), (a2, r2), (a3, r3), (a4, r4), (a5, r5) = BRIGHTNESS_TERMS
    h = 0.5 * (abs(b) * (a1 * t ** r1 + a2 * t ** r2)
               + (1 - abs(b)) * (a3 * t ** r3 + a4 * t ** r4) + a5 * t ** r5)
    return b * t * (1 - t) * h


def _brightness_contrast(brightness: int, contrast: int, t: np.ndarray) -> np.ndarray:
    c = contrast / 100
    ys = np.array([0.0, CONTRAST_X[1] - c * CONTRAST_DELTA,
                   CONTRAST_X[2] + c * CONTRAST_DELTA, 1.0])
    contrast_curve = _spline(CONTRAST_X, ys, t)
    shift = _brightness_curve(brightness / 150, t)
    # Крива яскравості, повернута на 45°: точка (t − зсув, контраст + зсув)
    return np.clip(np.interp(t, t - shift, contrast_curve + shift), 0, 1)


@dataclass
class BrightnessContrast:
    """Параметри діалогу «Яскравість/контраст»."""

    brightness: int = 0
    contrast: int = 0
    legacy: bool = False       # «Як у старих версіях»

    def luts(self) -> np.ndarray:
        lut = brightness_contrast_lut(self.brightness, self.contrast, self.legacy)
        return np.stack([lut, lut, lut])

    def copy(self) -> "BrightnessContrast":
        return replace(self)


def invert_luts() -> np.ndarray:
    lut = (255 - np.arange(256)).astype(np.uint8)
    return np.stack([lut, lut, lut])


def desaturate(pixels: np.ndarray) -> np.ndarray:
    """«Знебарвити» (Shift+Ctrl+U): сірий = (найбільший + найменший канал) / 2, як у CS5."""
    r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
    high = np.maximum(np.maximum(r, g), b).astype(np.uint16)
    high += np.minimum(np.minimum(r, g), b)
    high += 1
    gray = (high >> 1).astype(np.uint8)
    out = pixels.copy()
    out[..., 0] = gray
    out[..., 1] = gray
    out[..., 2] = gray
    return out


AUTO_ALGORITHMS = {AUTO_TONE: AutoOptions(algorithm=AUTO_PER_CHANNEL),
                   AUTO_CONTRAST: AutoOptions(algorithm=AUTO_MONOCHROMATIC),
                   AUTO_COLOR: AutoOptions(algorithm=AUTO_DARK_LIGHT, snap_neutral=True)}


def auto_command(doc: Document, kind: str) -> Command | None:
    """«Автотон», «Автоконтраст» або «Автоколір» для вибраного шару (маски)."""
    target = current_mask(doc)
    if target is not None:
        m = target.mask
        pixels = np.dstack([m, m, m, np.full_like(m, 255)])
    else:
        pixels = doc.layers[doc.active].pixels
    options = AUTO_ALGORITHMS[kind]
    if target is not None:
        options = AutoOptions(algorithm=AUTO_MONOCHROMATIC)
    hist = histogram(pixels, doc.selection)
    levels = auto_levels(hist, options, pixels, doc.selection)
    return adjust_command(doc, levels.luts(), kind)


# --- набори (файли CS5) ----------------------------------------------------------

def save_acv(curves: Curves, path) -> None:
    """Зберегти «Криві» у форматі `.acv` (версія 1: «RGB», R, G, B).

    Крива «Олівця» записується як 256 точок."""
    data = struct.pack(">hh", 1, 4)
    for c in CHANNELS:
        raw = curves.pencil.get(c)
        if raw is not None:
            pts = [(x, int(v)) for x, v in enumerate(curves.lut(c))]
        else:
            pts = curves.points[c]
        data += struct.pack(">h", len(pts))
        for x, y in pts:
            data += struct.pack(">hh", int(y), int(x))   # у файлі — (вихід, вхід)
    with open(path, "wb") as f:
        f.write(data)


def load_acv(path) -> Curves:
    """Відкрити `.acv` (набір «Кривих» CS5). Зайві криві (інші канали) пропускаються."""
    with open(path, "rb") as f:
        data = f.read()
    version, count = struct.unpack_from(">hh", data, 0)
    if version not in (1, 4):
        raise ValueError("unsupported .acv version")
    pos = 4
    curves = Curves()
    for i in range(count):
        (n,) = struct.unpack_from(">h", data, pos)
        pos += 2
        pts = []
        for _ in range(n):
            y, x = struct.unpack_from(">hh", data, pos)
            pos += 4
            pts.append((int(x), int(y)))
        if i < len(CHANNELS) and len(pts) >= 2:
            pts = sorted(dict(pts).items())
            if len(pts) > MAX_POINTS:
                curves.pencil[CHANNELS[i]] = np.interp(
                    np.arange(256), [p[0] for p in pts], [p[1] for p in pts])
            else:
                curves.points[CHANNELS[i]] = pts
    return curves


ALV_RECORDS = 29   # у файлі `.alv` CS5 — 29 записів (перші чотири: RGB, R, G, B)


def save_alv(levels: Levels, path) -> None:
    data = struct.pack(">h", 2)
    for i in range(ALV_RECORDS):
        ch = levels.channels[CHANNELS[i]] if i < len(CHANNELS) else LevelsChannel()
        data += struct.pack(">hhhhh", ch.in_black, ch.in_white, ch.out_black, ch.out_white,
                            int(round(ch.gamma * 100)))
    with open(path, "wb") as f:
        f.write(data)


def load_alv(path) -> Levels:
    with open(path, "rb") as f:
        data = f.read()
    (version,) = struct.unpack_from(">h", data, 0)
    if version != 2:
        raise ValueError("unsupported .alv version")
    levels = Levels()
    for i, c in enumerate(CHANNELS):
        in_b, in_w, out_b, out_w, gamma = struct.unpack_from(">hhhhh", data, 2 + i * 10)
        levels.channels[c] = LevelsChannel(in_b, in_w, gamma / 100.0, out_b, out_w)
    return levels


# --- вбудовані набори (власні значення Photonux) ----------------------------------

def _curves(rgb=None, **channels) -> Curves:
    c = Curves()
    if rgb is not None:
        c.points["rgb"] = rgb
    for name, pts in channels.items():
        c.points[name] = pts
    return c


CURVES_PRESETS: list[tuple[str, Curves]] = [
    (QT_TRANSLATE_NOOP("Adjust", "Increase Contrast (RGB)"),
     _curves([(0, 0), (64, 54), (192, 202), (255, 255)])),
    (QT_TRANSLATE_NOOP("Adjust", "Strong Contrast (RGB)"),
     _curves([(0, 0), (64, 44), (192, 212), (255, 255)])),
    (QT_TRANSLATE_NOOP("Adjust", "Lighter (RGB)"),
     _curves([(0, 0), (128, 150), (255, 255)])),
    (QT_TRANSLATE_NOOP("Adjust", "Darker (RGB)"),
     _curves([(0, 0), (128, 106), (255, 255)])),
    (QT_TRANSLATE_NOOP("Adjust", "Negative (RGB)"),
     _curves([(0, 255), (255, 0)])),
    (QT_TRANSLATE_NOOP("Adjust", "Warmer"),
     _curves(r=[(0, 0), (128, 140), (255, 255)], b=[(0, 0), (128, 116), (255, 255)])),
    (QT_TRANSLATE_NOOP("Adjust", "Cooler"),
     _curves(r=[(0, 0), (128, 116), (255, 255)], b=[(0, 0), (128, 140), (255, 255)])),
]

def _levels(**channels) -> Levels:
    lv = Levels()
    for name, ch in channels.items():
        lv.channels[name] = ch
    return lv


LEVELS_PRESETS: list[tuple[str, Levels]] = [
    (QT_TRANSLATE_NOOP("Adjust", "Increase Contrast"), _levels(rgb=LevelsChannel(15, 240))),
    (QT_TRANSLATE_NOOP("Adjust", "Lighten Shadows"), _levels(rgb=LevelsChannel(0, 255, 1.3))),
    (QT_TRANSLATE_NOOP("Adjust", "Darken Midtones"), _levels(rgb=LevelsChannel(0, 255, 0.8))),
    (QT_TRANSLATE_NOOP("Adjust", "Lighter"), _levels(rgb=LevelsChannel(0, 230))),
    (QT_TRANSLATE_NOOP("Adjust", "Darker"), _levels(rgb=LevelsChannel(25, 255))),
]
