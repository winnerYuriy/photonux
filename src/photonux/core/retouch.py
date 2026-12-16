"""Інструменти тонування й фокусу (етап 13а), як у CS5: освітлювач,
затемнювач, губка (група O) і розмиття, різкість, палець.

Мазок ставить відбитки так само, як пензель (розмір, жорсткість, інтервал,
динаміка й виділення — з BrushSettings), але кожен відбиток не фарбує, а
змінює пікселі під собою:

- освітлювач і затемнювач: кожен піксель змінюється від свого кольору
  перед мазком, з силою, яку набрав мазок у цьому місці. Повторний прохід
  у межах одного мазка не «пропалює» далі (як непрозорість у пензля);
- губка: кожен відбиток трохи насичує або знебарвлює те, що вже є;
- розмиття й різкість: кожен відбиток наближає піксель до його розмиття
  3 × 3 або підсилює відмінність від сусідів;
- палець: колір, «набраний» пальцем, кладеться на наступне місце й
  змішується з тим, що там є.

Формули перенесено з Imagine (src/core/retouch.cpp, коміт cd05fa3, MIT),
який узяв їх із PhotoCraft (crates/algo/src/retouch.rs, MIT); там їх
виміряно на сучасному Photoshop. Звірка з CS5 — psd-test/retouch-check/.
Ліцензії — у THIRD_PARTY.md.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from collections import OrderedDict
from dataclasses import dataclass
from functools import partial

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.blend import blend_rgb
from photonux.core.brush import BrushSettings, Stroke, _dab_shape
from photonux.core.document import Document

# Інструменти
DODGE = "dodge"
BURN = "burn"
SPONGE = "sponge"
BLUR = "blur"
SHARPEN = "sharpen"
SMUDGE = "smudge"
TOOLS = (DODGE, BURN, SPONGE, BLUR, SHARPEN, SMUDGE)
TONING_TOOLS = (DODGE, BURN, SPONGE)       # група O
FOCUS_TOOLS = (BLUR, SHARPEN, SMUDGE)      # група розмиття

# «Діапазон» освітлювача й затемнювача
SHADOWS = "shadows"
MIDTONES = "midtones"
HIGHLIGHTS = "highlights"

# «Режим» губки
DESATURATE = "desaturate"
SATURATE = "saturate"

# Режими накладання розмиття, різкості й пальця, як у CS5
FOCUS_MODES = ("normal", "darken", "lighten", "hue", "saturation", "color", "luminosity")

STEP_NAMES = {
    DODGE: QT_TRANSLATE_NOOP("Commands", "Dodge Tool"),
    BURN: QT_TRANSLATE_NOOP("Commands", "Burn Tool"),
    SPONGE: QT_TRANSLATE_NOOP("Commands", "Sponge Tool"),
    BLUR: QT_TRANSLATE_NOOP("Commands", "Blur Tool"),
    SHARPEN: QT_TRANSLATE_NOOP("Commands", "Sharpen Tool"),
    SMUDGE: QT_TRANSLATE_NOOP("Commands", "Smudge Tool"),
}

_ALT_PARTNERS = {DODGE: BURN, BURN: DODGE, BLUR: SHARPEN, SHARPEN: BLUR}

# «Захист деталей» різкості: розмиття-орієнтир, найбільший крок і інтервал відбитків
PROTECT_SIGMA = 2.5
PROTECT_LIMIT = 6.0 / 255.0
PROTECT_SPACING = 0.25


def alt_partner(kind: str) -> str:
    """Яким інструментом малює Alt: освітлювач ↔ затемнювач, розмиття ↔ різкість."""
    return _ALT_PARTNERS.get(kind, kind)


@dataclass
class RetouchOptions:
    """Параметри з панелі параметрів (крім самого пензля).

    exposure — «Експонування» 0..1 (освітлювач, затемнювач);
    strength — «Інтенсивність» 0..1 (розмиття, різкість, палець);
    у губки сила — «Натиск» пензля (BrushSettings.flow).
    """

    tone_range: str = MIDTONES
    exposure: float = 0.5
    protect_tones: bool = True
    sponge_mode: str = DESATURATE
    # «Природна насиченість» (з CS4) і «Захист деталей» (з CS5) у CS5 увімкнені
    vibrance: bool = True
    strength: float = 0.5
    protect_detail: bool = True
    finger_painting: bool = False
    sample_all: bool = False
    foreground: tuple[int, int, int] = (0, 0, 0)


# --- формули освітлювача й затемнювача ---------------------------------------

def _clamp(a: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Те саме, що np.clip, але без його обгортки, яка на малих масивах коштує більше
    за саме обчислення (тисячі викликів на мазок)."""
    return np.minimum(np.maximum(a, lo), hi)


def _luma(rgb: np.ndarray) -> np.ndarray:
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


# Найменший і найбільший канал: np.minimum по трьох каналах у кілька разів швидший
# за rgb.min(axis=-1), який NumPy рахує як згортку по короткій осі з трьох значень
def _channel_min(rgb: np.ndarray) -> np.ndarray:
    return np.minimum(np.minimum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


def _channel_max(rgb: np.ndarray) -> np.ndarray:
    return np.maximum(np.maximum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


def tone_curve(v: np.ndarray, exposure: float, tone_range: str, burn: bool) -> np.ndarray:
    """Нове значення каналу (0..1) після освітлювача / затемнювача з «Експонуванням»."""
    v = np.maximum(v, 0.0)
    e = min(max(exposure, 0.0), 1.0)
    m = np.minimum(v, 1.0)
    if tone_range == MIDTONES:
        weight = _clamp(4 * v * (1 - v), 0.0, 1.0)
        power = 1 + e if burn else 1 / (1 + e)
        return v + weight * (m ** power - v)
    if tone_range == SHADOWS:
        return v - e * (1 - m) ** 2 * v if burn else v + e * (1 - m) ** 3
    return v - e * m * m * v if burn else v + e * m * m * (1 - m)


def _compress_gamut(rgb: np.ndarray, lum: np.ndarray) -> np.ndarray:
    """Повернути колір у 0..1, зберігши яскравість (наближаючи до сірого), а не обрізати канали."""
    lum = _clamp(lum, 0.0, 1.0)[..., None]
    lo = _channel_min(rgb)[..., None]
    hi = _channel_max(rgb)[..., None]
    t = np.ones_like(lum)
    with np.errstate(divide="ignore", invalid="ignore"):
        up = np.where((hi > 1) & (hi - lum > 1e-9), (1 - lum) / (hi - lum), 1.0)
        down = np.where((lo < 0) & (lum - lo > 1e-9), lum / (lum - lo), 1.0)
    t = np.minimum(t, np.minimum(up, down))
    return lum + (rgb - lum) * t


def dodge_burn(rgb: np.ndarray, exposure: float, tone_range: str, burn: bool,
               protect_tones: bool) -> np.ndarray:
    """Колір (… × 3, 0..1) після повного ефекту освітлювача чи затемнювача.

    «Захист тонів»: змінюється лише яскравість, відтінок лишається, а колір,
    що вийшов за межі, повертається до сірого замість обрізання каналів."""
    if exposure <= 0:
        return rgb.copy()
    if not protect_tones:
        return tone_curve(rgb, exposure, tone_range, burn)
    lum = _luma(rgb)
    new = tone_curve(lum, exposure, tone_range, burn)
    with np.errstate(divide="ignore", invalid="ignore"):
        scaled = rgb * (new / lum)[..., None]
    out = np.where((lum > 1e-6)[..., None], scaled, new[..., None])
    return _compress_gamut(out, new)


def single_channel_midtones(v: np.ndarray, burn: bool) -> np.ndarray:
    """Середні тони на масці (один канал), «Експонування» 50 % і «Захист тонів»:
    відповідь, виміряна на Photoshop (з Imagine)."""
    inside = (v > 0) & (v < 1)
    if burn:
        out = v - 0.236 * v * np.power(_clamp(1 - v, 0.0, 1.0), 1.15)
    else:
        out = v + 0.094 * np.power(_clamp(v, 0.0, 1.0), 0.2) * (1 - v)
    return np.where(inside, out, v)


# --- формули губки ----------------------------------------------------------------

def _sponge_affine_scale(change: np.ndarray, steps: float) -> np.ndarray:
    gain = 1 + change
    with np.errstate(divide="ignore", invalid="ignore"):
        exact = (np.power(gain, steps) - 1) / change
    second = (steps - 1) * (steps - 2) / 6
    series = steps * (1 + change * (0.5 * (steps - 1) + change * second))
    return np.where(np.abs(change) < 0.001, series, exact)


def sponge_rgb(rgb: np.ndarray, coverage: np.ndarray, spacing: float, saturate: bool,
               vibrance: bool) -> np.ndarray:
    """Колір (N × 3) після одного відбитка губки; coverage (N) — сила відбитка
    (форма пензля × «Натиск» × виділення).

    Відповідь залежить від інтервалу: виміряний відбиток Photoshop покриває
    чверть діаметра вздовж мазка, тож за інших інтервалів сила одного
    відбитка перераховується так, щоб мазок у цілому діяв однаково."""
    rgb = np.asarray(rgb, np.float32)
    out = rgb.copy()
    lo = _channel_min(rgb)
    hi = _channel_max(rgb)
    chroma = hi - lo
    active = (coverage > 0) & (chroma > 1e-7)
    if not active.any():
        return out
    c = rgb[active]
    lo, hi, chroma = lo[active], hi[active], chroma[active]
    flow = np.minimum(coverage[active], 1.0).astype(np.float32)
    steps = 4 * min(max(spacing, 0.01), 1.0)
    grey = _luma(c)
    if not vibrance:
        gain = np.power(1 + 0.4 * flow if saturate else 1 - 0.2 * flow, steps)
        if saturate:
            shadow, highlight = grey - lo, hi - grey
            with np.errstate(divide="ignore", invalid="ignore"):
                gain = np.where(gain * shadow > grey, grey / shadow, gain)
                gain = np.where(gain * highlight > 1 - grey, (1 - grey) / highlight, gain)
        out[active] = grey[:, None] + (c - grey[:, None]) * gain[:, None]
        return out
    r, g, b = c[:, 0], c[:, 1], c[:, 2]
    mid = np.maximum(np.minimum(r, g), np.minimum(np.maximum(r, g), b))
    shadow = np.minimum(np.minimum(np.maximum(lo - 0.125, 0.0) / 12 + (mid - lo) * 0.025,
                                   chroma / 6), lo)
    if saturate:
        highlight = np.minimum(0.4 * (1 - hi), 0.5 * (hi - grey))
        low = np.maximum(lo - flow * shadow, 0.0)
        high = hi + flow * highlight
    else:
        weight = np.maximum(0.5 * lo / hi, 0.2)
        highlight = np.minimum(0.06 * hi + 0.03 * lo, weight * (hi - grey))
        low = lo + flow * shadow
        high = hi - flow * highlight
    if steps != 1.0:
        change = ((high - hi) - (low - lo)) / chroma
        scale = _sponge_affine_scale(change, steps)
        low = np.maximum(lo + (low - lo) * scale, 0.0)
        high = np.minimum(hi + (high - hi) * scale, 1.0)
    gain = np.maximum(high - low, 0.0) / chroma
    out[active] = low[:, None] + (c - lo[:, None]) * gain[:, None]
    return out


# Губка на масці, «Насичення» з натиском 50 %: зсув кожного сірого (рівні 0..255),
# виміряний на Photoshop (з Imagine)
_GREY_SHIFT = np.array([[0, 0], [32, -6], [66, -7], [96, -5], [105, -4], [128, 0],
                        [159, 5], [180, 6], [193, 6], [197, 6], [224, 5], [255, 0]],
                       np.float32)


def sponge_gray(v: np.ndarray, coverage: np.ndarray, saturate: bool) -> np.ndarray:
    """Губка на масці (один канал 0..1), з «Природною насиченістю»."""
    k = _clamp(coverage, 0.0, 1.0)
    mid = 128.0 / 255.0
    if not saturate:
        out = mid + (v - mid) * (1 - 0.2 * k)
    else:
        delta = np.interp(v * 255.0, _GREY_SHIFT[:, 0], _GREY_SHIFT[:, 1])
        out = _clamp(v + delta / 255.0 * (k / 0.5), 0.0, 1.0)
    return np.where(k > 0, out, v).astype(np.float32)


# --- допоміжне для відбитків -----------------------------------------------------

# Байт → 0..1 через таблицу: ті самі значення, що px.astype(float32) / 255, за один прохід
_STRAIGHT = np.arange(256, dtype=np.float32) / np.float32(255.0)


def _to_straight(px: np.ndarray) -> np.ndarray:
    return _STRAIGHT[px]


def _to_bytes(px: np.ndarray) -> np.ndarray:
    return _clamp(np.rint(px * 255.0), 0, 255).astype(np.uint8)


def _mix_premultiplied(dst: np.ndarray, src: np.ndarray, k: np.ndarray) -> np.ndarray:
    """dst + (src − dst)·k у перемноженому на прозорість вигляді (кольори — прямі)."""
    k = k[..., None]
    da, sa = dst[..., 3:4], src[..., 3:4]
    oa = da * (1 - k) + sa * k
    with np.errstate(divide="ignore", invalid="ignore"):
        rgb = (dst[..., :3] * da * (1 - k) + src[..., :3] * sa * k) / oa
    plain = dst[..., :3] * (1 - k) + src[..., :3] * k
    out = np.empty_like(dst)
    out[..., :3] = np.where(oa > 0, rgb, plain)
    out[..., 3:4] = oa
    return out


def _unpremultiply(sum_rgb: np.ndarray, sum_a: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        rgb = sum_rgb / sum_a[..., None]
    return np.where((sum_a > 1e-6)[..., None], rgb, fallback)


def _gauss_kernel(sigma: float) -> np.ndarray:
    radius = int(math.ceil(sigma * 3))
    xs = np.arange(-radius, radius + 1, dtype=np.float32)
    kernel = np.exp(-(xs * xs) / (2 * sigma * sigma))
    return kernel / kernel.sum()


def _convolve_rows(a: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Згортка по рядках з повтором країв (a: висота × ширина × канали)."""
    r = len(kernel) // 2
    padded = np.pad(a, ((0, 0), (r, r), (0, 0)), mode="edge")
    out = np.zeros_like(a)
    w = a.shape[1]
    for i, weight in enumerate(kernel):
        out += weight * padded[:, i:i + w]
    return out


def _blur_separable(a: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    rows = _convolve_rows(a, kernel)
    return np.swapaxes(_convolve_rows(np.swapaxes(rows, 0, 1), kernel), 0, 1)


# --- спільне ядро освітлювача, затемнювача й губки -----------------------------
# Формули поштучні, тож великий відбиток ділиться на смуги рядків і рахується в
# кількох потоках: NumPy під час обчислень відпускає GIL, а результат той самий.
# Як у PhotoPictura (pictura-paint/src/tone.rs), смуга — щонайменше кілька десятків рядків

# З якої площі прямокутника відбиток ділиться між потоками (менший рахується
# одразу: передача в потік коштує більше, ніж він сам). 131 072 — пензель ≈ 360 px;
# на 4 ядрах менші відбитки в кількох потоках виходили навіть повільніші
PARALLEL_MIN_PIXELS = 131072
PARALLEL_MIN_ROWS = 64
_WORKERS = max(1, min(8, os.cpu_count() or 1))
_pool: ThreadPoolExecutor | None = None

# Повний ефект освітлювача й затемнювача рахується плитками 128 × 128: кожна плитка,
# якої торкнувся мазок, — один раз за мазок. Плитки — окремі масиви, а не один
# на все полотно: великий масив ядро віддає сторінками по 2 МБ, і мазок через
# увесь знімок 8K займав би всі 800 МБ, а не лише свої плитки
TILE = 128
# Скільки пам'яті найбільше займають плитки одного мазка (довгий мазок через увесь
# знімок 8K інакше тримав би сотні МБ). Найдавніше використані плитки викидаються, а
# якщо мазок до них повернеться — рахуються знову, з тим самим результатом
TILE_CACHE_BYTES = 64 * 1024 ** 2


def _executor() -> ThreadPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(_WORKERS, thread_name_prefix="photonux-retouch")
    return _pool


def _run_parallel(jobs: Sequence[Callable[[], None]]) -> None:
    if len(jobs) == 1:
        jobs[0]()
        return
    for f in [_executor().submit(job) for job in jobs]:
        f.result()


def _run_bands(rows: int, cols: int, work: Callable[[int, int], None]) -> None:
    """Викликати work(a, b) для смуг рядків 0..rows; великий відбиток — у кількох потоках."""
    parts = 1
    if rows * cols >= PARALLEL_MIN_PIXELS:
        parts = max(1, min(_WORKERS, rows // PARALLEL_MIN_ROWS))
    if parts == 1:
        work(0, rows)
        return
    bounds = np.linspace(0, rows, parts + 1).astype(int)
    _run_parallel([partial(work, int(a), int(b))
                   for a, b in zip(bounds[:-1], bounds[1:], strict=True)])


# --- мазок ---------------------------------------------------------------------

class RetouchStroke(Stroke):
    """Мазок одного з шести інструментів (kind — DODGE, BURN, … SMUDGE).

    gray=True — мазок по масці («замісник» у відтінках сірого): освітлювач і
    губка тоді беруть виміряну відповідь для одного каналу.
    """

    def __init__(self, doc: Document, layer_index: int, settings: BrushSettings, kind: str,
                 options: RetouchOptions, selection=None, seed: int | None = None,
                 gray: bool = False) -> None:
        settings = settings.copy()
        # Ці інструменти не фарбують: динаміки кольору й «вологих країв» у них немає
        settings.color_dynamics = False
        settings.wet_edges = False
        if kind in (DODGE, BURN):
            settings.flow = 1.0   # сила — «Експонування», а не натиск
        settings.opacity = 1.0
        super().__init__(doc, layer_index, (0, 0, 0), settings, selection=selection, seed=seed)
        self.kind = kind
        self.options = options
        self.gray = gray
        self.first_dab = True
        self.last_dab: tuple[float, float] | None = None
        # «Зразок з усіх шарів»: робоче зображення — зведення документа, а результат
        # лягає на вибраний шар (як у CS5 на порожньому шарі над фото)
        self.work: np.ndarray | None = None
        if options.sample_all and kind in FOCUS_TOOLS and not gray:
            self.work = np.array(doc.composite(), copy=True)
        self.carry: np.ndarray | None = None   # палець: набрана фарба (перемножена)
        # Освітлювач і затемнювач: повний ефект для кожного пікселя (від пікселів перед
        # мазком) рахується один раз і далі лише змішується з дедалі більшим покриттям
        # (колір перед мазком 0..1, різниця «повний ефект − колір») для кожної плитки
        self._tiles: OrderedDict[tuple[int, int], tuple[np.ndarray, np.ndarray]] | None = None
        self._tiles_bytes = 0
        self._gray_midtones = False
        if kind in (DODGE, BURN):
            self._tiles = OrderedDict()
            self._gray_midtones = (gray and options.tone_range == MIDTONES
                                   and options.protect_tones
                                   and abs(options.exposure - 0.5) < 1e-4)

    # Пікселі, які відбиток читає і в які пише
    def _target(self) -> np.ndarray:
        return self.work if self.work is not None else self.layer.pixels

    def _dab(self, cx: float, cy: float, n: int = 0):
        s = self.settings
        size, angle, roundness, strength, _ = self._dab_params(n)
        if size < 0.5 or strength <= 0:
            return None
        h, w = self.coverage.shape
        r = size / 2 + 1
        x0, y0 = max(0, int(math.floor(cx - r))), max(0, int(math.floor(cy - r)))
        x1, y1 = min(w, int(math.ceil(cx + r))), min(h, int(math.ceil(cy + r)))
        if x1 <= x0 or y1 <= y0:
            return None
        alpha, _ = _dab_shape(size, s.hardness, cx, cy, x0, y0, x1 - x0, y1 - y0,
                              False, False, angle, roundness)
        if s.noise:
            soft = alpha < 1.0
            grain = self.rng.random(alpha.shape, dtype=np.float32) * 2.0
            alpha = np.where(soft, np.clip(alpha * grain, 0.0, 1.0), alpha)
        if self.selection is not None:
            alpha = alpha * self.selection.crop(x0, y0, x1, y1)
        if not (alpha > 0).any():
            return None
        moved = 0.0 if self.last_dab is None else math.hypot(cx - self.last_dab[0],
                                                             cy - self.last_dab[1])
        self.last_dab = (cx, cy)
        if self.kind in (DODGE, BURN):
            self._dodge_burn_dab(x0, y0, x1, y1, alpha)
        elif self.kind == SPONGE:
            self._sponge_dab(x0, y0, x1, y1, alpha * strength)
        else:
            self._dab_pixels(x0, y0, x1, y1, alpha * strength, cx, cy, size, moved)
        self.first_dab = False
        if self.bbox is None:
            self.bbox = [x0, y0, x1, y1]
        else:
            b = self.bbox
            self.bbox = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
        self.layer.touch((x0, y0, x1 - x0, y1 - y0))
        return x0, y0, x1 - x0, y1 - y0

    # --- освітлювач і затемнювач: від пікселів перед мазком ------------------------

    def _full_effect(self, rgb: np.ndarray) -> np.ndarray:
        """Повний ефект освітлювача чи затемнювача для кольорів N × 3 (0..1)."""
        o = self.options
        burn = self.kind == BURN
        if self._gray_midtones:
            return single_channel_midtones(rgb[..., :1], burn).repeat(3, axis=-1)
        return dodge_burn(rgb, o.exposure, o.tone_range, burn, o.protect_tones)

    def _cached(self, x0: int, y0: int, x1: int, y1: int) -> tuple[np.ndarray, np.ndarray]:
        """Колір перед мазком і різниця до повного ефекту в прямокутнику (з плиток;
        яких бракує — рахуються зараз)."""
        tiles = self._tiles if self._tiles is not None else OrderedDict()
        h, w = self.original.shape[:2]
        ty0, ty1 = y0 // TILE, (y1 - 1) // TILE + 1
        tx0, tx1 = x0 // TILE, (x1 - 1) // TILE + 1
        keys = [(ty, tx) for ty in range(ty0, ty1) for tx in range(tx0, tx1)]
        missing = [key for key in keys if key not in tiles]

        def make(key: tuple[int, int]) -> None:
            ya, xa = key[0] * TILE, key[1] * TILE
            rgb = _to_straight(self.original[ya:min(h, ya + TILE), xa:min(w, xa + TILE), :3])
            tiles[key] = (rgb, self._full_effect(rgb) - rgb)

        if len(missing) * TILE * TILE >= PARALLEL_MIN_PIXELS:
            _run_parallel([partial(make, key) for key in missing])
        else:
            for key in missing:
                make(key)
        for key in missing:
            self._tiles_bytes += tiles[key][0].nbytes + tiles[key][1].nbytes
        for key in keys:
            tiles.move_to_end(key)
        # Найдавніші плитки — геть, поки не влізе (плитки цього відбитка лишаються)
        while self._tiles_bytes > TILE_CACHE_BYTES and len(tiles) > len(keys):
            _, (old_start, old_diff) = tiles.popitem(last=False)
            self._tiles_bytes -= old_start.nbytes + old_diff.nbytes
        if len(keys) == 1:   # прямокутник в одній плитці — без копіювання
            start, diff = tiles[keys[0]]
            ya, xa = ty0 * TILE, tx0 * TILE
            return start[y0 - ya:y1 - ya, x0 - xa:x1 - xa], diff[y0 - ya:y1 - ya, x0 - xa:x1 - xa]
        start = np.empty((y1 - y0, x1 - x0, 3), np.float32)
        diff = np.empty_like(start)
        for ty, tx in keys:
            ya, xa = ty * TILE, tx * TILE
            ys, ye = max(y0, ya), min(y1, ya + TILE)
            xs, xe = max(x0, xa), min(x1, xa + TILE)
            tile_start, tile_diff = tiles[(ty, tx)]
            start[ys - y0:ye - y0, xs - x0:xe - x0] = tile_start[ys - ya:ye - ya, xs - xa:xe - xa]
            diff[ys - y0:ye - y0, xs - x0:xe - x0] = tile_diff[ys - ya:ye - ya, xs - xa:xe - xa]
        return start, diff

    def _dodge_burn_dab(self, x0: int, y0: int, x1: int, y1: int, alpha: np.ndarray) -> None:
        """Відбиток освітлювача чи затемнювача: покриття мазка росте, а пікселі —
        це суміш початкових і їхнього (вже порахованого) повного ефекту."""
        start, diff = self._cached(x0, y0, x1, y1)
        cov_box = self.coverage[y0:y1, x0:x1]

        def work(a: int, b: int) -> None:
            cov = cov_box[a:b]
            cov += alpha[a:b] * (1.0 - cov)
            # rgb + (повний − rgb)·покриття → байти, як _to_bytes, але без зайвих копій
            mix = diff[a:b] * cov[..., None]
            mix += start[a:b]
            mix *= 255.0
            np.rint(mix, out=mix)
            np.minimum(np.maximum(mix, 0, out=mix), 255, out=mix)
            self.layer.pixels[y0 + a:y0 + b, x0:x1, :3] = mix

        _run_bands(y1 - y0, x1 - x0, work)

    # --- губка: від поточних пікселів ------------------------------------------------

    def _sponge_dab(self, x0: int, y0: int, x1: int, y1: int, cov: np.ndarray) -> None:
        box = self.layer.pixels[y0:y1, x0:x1]

        def work(a: int, b: int) -> None:
            # Губка не змінює прозорість: лише колір під пензлем
            part, k = box[a:b, :, :3], cov[a:b]
            out = self._sponge(_to_straight(part).reshape(-1, 3), k.reshape(-1))
            np.copyto(part, _to_bytes(out).reshape(part.shape), where=(k > 0)[..., None])

        _run_bands(y1 - y0, x1 - x0, work)

    def _dab_pixels(self, x0, y0, x1, y1, cov, cx, cy, size, moved) -> None:
        target = self._target()
        before = target[y0:y1, x0:x1].copy()
        cur = _to_straight(before)
        k = cov * self.options.strength
        if self.kind == BLUR:
            out = self._blur(target, x0, y0, x1, y1, cur, k)
        elif self.kind == SHARPEN:
            out = self._sharpen(target, x0, y0, x1, y1, cur, k, size, moved)
        else:
            out = self._smudge(target, x0, y0, x1, y1, cur, cov, cx, cy, size)
        out = self._apply_mode(out, x0, y0, x1, y1)
        touched = cov > 0
        if self.keep_alpha:
            out[..., 3] = cur[..., 3]
        result = np.where(touched[..., None], _to_bytes(out), before)
        target[y0:y1, x0:x1] = result
        if self.work is not None:
            # Результат на вибраний шар: зведені пікселі там, де пройшов пензель
            layer = self.layer.pixels[y0:y1, x0:x1]
            layer[touched] = result[touched]
            if self.keep_alpha:
                layer[touched, 3] = self.original[y0:y1, x0:x1][touched, 3]

    def _sponge(self, cur: np.ndarray, cov: np.ndarray) -> np.ndarray:
        """Губка для кольорів N × 3 (0..1) з покриттям cov (N)."""
        s, o = self.settings, self.options
        saturate = o.sponge_mode == SATURATE
        if self.gray and abs(s.flow - 0.5) < 1e-4:
            # Перший відбиток — повністю, наступні — своєю часткою одного проходу
            kk = cov if self.first_dab else 1 - np.power(1 - _clamp(cov, 0, 1),
                                                         min(max(s.spacing, 0.01), 1.0))
            g = sponge_gray(cur[..., 0], kk, saturate)
            return np.repeat(g[:, None], 3, axis=1)
        return sponge_rgb(cur, cov, s.spacing, saturate, o.vibrance)

    def _area(self, target: np.ndarray, x0, y0, x1, y1, halo: int) -> np.ndarray:
        """Пікселі відбитка з полем halo навколо (за межами полотна — повтор краю)."""
        h, w = target.shape[:2]
        ax0, ay0 = max(0, x0 - halo), max(0, y0 - halo)
        ax1, ay1 = min(w, x1 + halo), min(h, y1 + halo)
        area = _to_straight(target[ay0:ay1, ax0:ax1])
        pad = ((halo - (y0 - ay0), halo - (ay1 - y1)), (halo - (x0 - ax0), halo - (ax1 - x1)),
               (0, 0))
        return np.pad(area, pad, mode="edge")

    def _blur(self, target, x0, y0, x1, y1, cur, k) -> np.ndarray:
        """Біноміальне розмиття 3 × 3 (¼ ½ ¼) у перемноженому вигляді."""
        area = self._area(target, x0, y0, x1, y1, 1)
        pre = np.concatenate([area[..., :3] * area[..., 3:4], area[..., 3:4]], axis=-1)
        weights = np.array([0.25, 0.5, 0.25], np.float32)
        h, w = cur.shape[:2]
        acc = np.zeros((h, w, 4), np.float32)
        for dy in range(3):
            for dx in range(3):
                acc += weights[dy] * weights[dx] * pre[dy:dy + h, dx:dx + w]
        blurred = np.empty_like(cur)
        blurred[..., :3] = _unpremultiply(acc[..., :3], acc[..., 3], cur[..., :3])
        blurred[..., 3] = acc[..., 3]
        return _mix_premultiplied(cur, blurred, k)

    def _sharpen(self, target, x0, y0, x1, y1, cur, k, size, moved) -> np.ndarray:
        h, w = cur.shape[:2]
        if not self.options.protect_detail:
            # v + ½·(v − середнє 8 сусідів), з прозорістю, потім обрізання
            area = self._area(target, x0, y0, x1, y1, 1)
            pre_rgb = area[..., :3] * area[..., 3:4]
            sum_rgb = np.zeros((h, w, 3), np.float32)
            sum_a = np.zeros((h, w), np.float32)
            for dy in range(3):
                for dx in range(3):
                    if dy == 1 and dx == 1:
                        continue
                    sum_rgb += pre_rgb[dy:dy + h, dx:dx + w]
                    sum_a += area[dy:dy + h, dx:dx + w, 3]
            mean = _unpremultiply(sum_rgb, sum_a, cur[..., :3])
            sharp = np.empty_like(cur)
            sharp[..., :3] = np.where((sum_a > 1e-6)[..., None],
                                      cur[..., :3] + 0.5 * (cur[..., :3] - mean), cur[..., :3])
            sharp[..., 3] = cur[..., 3] + 0.5 * (cur[..., 3] - sum_a / 8)
            return np.clip(cur + (sharp - cur) * k[..., None], 0.0, 1.0)
        # «Захист деталей»: відмінність від розмиття (сигма 2,5) м'яко обмежена 6 рівнями;
        # уздовж мазка кожна точка отримує стільки ж, як від 4 відбитків, за будь-якого інтервалу
        r = max(size / 2, 0.5)
        share = 1.0 if self.first_dab else min(max(moved / (2 * r * PROTECT_SPACING), 0.0), 1.0)
        kernel = _gauss_kernel(PROTECT_SIGMA)
        halo = len(kernel) // 2
        area = self._area(target, x0, y0, x1, y1, halo)
        pre = np.concatenate([area[..., :3] * area[..., 3:4], area[..., 3:4]], axis=-1)
        blurred_all = _blur_separable(pre, kernel)[halo:halo + h, halo:halo + w]
        blurred = _unpremultiply(blurred_all[..., :3], blurred_all[..., 3], cur[..., :3])
        d = cur[..., :3] - blurred
        d = d * PROTECT_LIMIT / (PROTECT_LIMIT + np.abs(d))
        out = cur.copy()
        out[..., :3] = np.clip(cur[..., :3] + d * (k * share)[..., None], 0.0, 1.0)
        return out

    def _smudge(self, target, x0, y0, x1, y1, cur, cov, cx, cy, size) -> np.ndarray:
        """Палець: набрана фарба кладеться з «Інтенсивністю», потім набирається знову."""
        o = self.options
        radius = int(math.ceil(size / 2)) + 2
        side = 2 * radius + 1
        ccx, ccy = int(math.floor(cx)), int(math.floor(cy))
        th, tw = target.shape[:2]
        ys = np.clip(np.arange(ccy - radius, ccy + radius + 1), 0, th - 1)
        xs = np.clip(np.arange(ccx - radius, ccx + radius + 1), 0, tw - 1)
        if self.carry is None:
            if o.finger_painting:
                color = np.array(o.foreground, np.float32) / 255.0
                self.carry = np.empty((side, side, 4), np.float32)
                self.carry[..., :3] = color
                self.carry[..., 3] = 1.0
            else:
                p = _to_straight(target[np.ix_(ys, xs)])
                self.carry = np.concatenate([p[..., :3] * p[..., 3:4], p[..., 3:4]], axis=-1)
        # Ділянка відбитка в координатах набраної фарби
        qy0, qx0 = y0 - ccy + radius, x0 - ccx + radius
        h, w = cur.shape[:2]
        carry = np.zeros((h, w, 4), np.float32)
        inside = np.zeros((h, w), bool)
        sy0, sx0 = max(0, qy0), max(0, qx0)
        sy1, sx1 = min(side, qy0 + h), min(side, qx0 + w)
        if sy1 > sy0 and sx1 > sx0:
            carry[sy0 - qy0:sy1 - qy0, sx0 - qx0:sx1 - qx0] = self.carry[sy0:sy1, sx0:sx1]
            inside[sy0 - qy0:sy1 - qy0, sx0 - qx0:sx1 - qx0] = True
        src = np.empty_like(cur)
        src[..., :3] = _unpremultiply(carry[..., :3], carry[..., 3], np.zeros_like(cur[..., :3]))
        src[..., 3] = carry[..., 3]
        k = np.where(inside, cov * o.strength, 0.0).astype(np.float32)
        out = _mix_premultiplied(cur, src, k)
        # Набрати фарбу: набране зберігає «Інтенсивність» себе, решта — з-під пальця
        region = _to_straight(target[np.ix_(ys, xs)])
        # Під відбитком — щойно покладене (на краю полотна — повтор краю, як вище)
        oy0, ox0 = ccy - radius, ccx - radius
        py0, px0 = max(y0, oy0), max(x0, ox0)
        py1, px1 = min(y1, oy0 + side), min(x1, ox0 + side)
        if py1 > py0 and px1 > px0:
            region[py0 - oy0:py1 - oy0, px0 - ox0:px1 - ox0] = \
                out[py0 - y0:py1 - y0, px0 - x0:px1 - x0]
        keep = o.strength
        picked = np.concatenate([region[..., :3] * region[..., 3:4], region[..., 3:4]], axis=-1)
        self.carry = self.carry * keep + picked * (1 - keep)
        return out

    def _apply_mode(self, out: np.ndarray, x0, y0, x1, y1) -> np.ndarray:
        """Режим з панелі параметрів: результат накладається на пікселі перед мазком."""
        mode = self.settings.mode
        if mode == "normal":
            return out
        source = self.work if self.work is not None else self.original
        backdrop = _to_straight(source[y0:y1, x0:x1]) if self.work is None else \
            _to_straight(self._work_start[y0:y1, x0:x1])
        mixed = blend_rgb(mode, backdrop[..., :3], np.clip(out[..., :3], 0.0, 1.0))
        result = out.copy()
        result[..., :3] = out[..., :3] + (mixed - out[..., :3]) * backdrop[..., 3:4]
        return result

    def finish(self, name: str):
        command = super().finish(name)
        self._tiles = None    # звільнити пам'ять
        return command

    @property
    def _work_start(self) -> np.ndarray:
        """Зведення на початку мазка (для режиму з «Зразком з усіх шарів»)."""
        if not hasattr(self, "_start_merged"):
            self._start_merged = np.array(self.doc.composite(), copy=True)
        return self._start_merged
