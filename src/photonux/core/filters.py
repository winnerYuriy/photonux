"""Фільтри меню «Фільтр» (етап 9б): розмиття, різкість, шум.

Кожен фільтр — функція над масивом float32 «висота × ширина × канали»
(значення 0..255). Для шару RGBA розмиття працює з помноженими на
прозорість кольорами (як у CS5: прозорі пікселі не «забруднюють» краї),
решта фільтрів змінює лише колір, прозорість лишається.

Межі параметрів — як у вікнах CS5. Формули Adobe не описані, тому
«Розмиття», «Розмиття +», «Різкість», «Різкість +» і «Різкість країв»
відтворюють їхню дію наближено (див. «Відхилення від CS5» у PR).

Нових залежностей немає: згортки розділені (спершу рядки, потім стовпці),
великі радіуси — через три проходи «рамкового» розмиття або зменшену копію.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import os

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.adjust import _target_rect, blend_selected
from photonux.core.commands import PatchCommand
from photonux.core.document import Document
from photonux.core.mask import MaskPatchCommand, QuickMaskPatchCommand, current_mask

# --- назви (крок «Історії» і пункт меню без «...») -----------------------------

BLUR = "blur"
BLUR_MORE = "blur_more"
GAUSSIAN_BLUR = "gaussian_blur"
SHARPEN = "sharpen"
SHARPEN_MORE = "sharpen_more"
SHARPEN_EDGES = "sharpen_edges"
UNSHARP_MASK = "unsharp_mask"
DUST_AND_SCRATCHES = "dust_and_scratches"
MEDIAN = "median"
ADD_NOISE = "add_noise"

NAMES = {
    BLUR: QT_TRANSLATE_NOOP("Commands", "Blur"),
    BLUR_MORE: QT_TRANSLATE_NOOP("Commands", "Blur More"),
    GAUSSIAN_BLUR: QT_TRANSLATE_NOOP("Commands", "Gaussian Blur"),
    SHARPEN: QT_TRANSLATE_NOOP("Commands", "Sharpen"),
    SHARPEN_MORE: QT_TRANSLATE_NOOP("Commands", "Sharpen More"),
    SHARPEN_EDGES: QT_TRANSLATE_NOOP("Commands", "Sharpen Edges"),
    UNSHARP_MASK: QT_TRANSLATE_NOOP("Commands", "Unsharp Mask"),
    DUST_AND_SCRATCHES: QT_TRANSLATE_NOOP("Commands", "Dust & Scratches"),
    MEDIAN: QT_TRANSLATE_NOOP("Commands", "Median"),
    ADD_NOISE: QT_TRANSLATE_NOOP("Commands", "Add Noise"),
}

# Розподіл шуму («Додати шум»)
UNIFORM = "uniform"
GAUSSIAN = "gaussian"

# Межі параметрів у вікнах CS5
GAUSSIAN_RADIUS = (0.1, 250.0)
UNSHARP_AMOUNT = (1, 500)
UNSHARP_RADIUS = (0.1, 250.0)
THRESHOLD = (0, 255)
MEDIAN_RADIUS = (1, 100)
NOISE_AMOUNT = (0.1, 400.0)

# Медіана: до цього радіуса — усі пікселі вікна; далі — сітка 7 × 7 вибірок
# по вікну (інакше радіус 100 рахувався б хвилини)
MEDIAN_EXACT_RADIUS = 3
MEDIAN_SAMPLES = 7

_THREADS = max(1, min(8, os.cpu_count() or 1))

# Фільтр обробляє шар смугами рядків приблизно такого розміру (пікселів),
# щоб проміжні копії у float32 не займали в рази більше пам'яті, ніж сам шар
STRIPE_PIXELS = 2 * 1024 * 1024
MIN_STRIPE_ROWS = 64


# --- згортки ------------------------------------------------------------------------

def _pad(a: np.ndarray, axis: int, before: int, after: int) -> np.ndarray:
    widths = [(0, 0)] * a.ndim
    widths[axis] = (before, after)
    return np.pad(a, widths, mode="edge")   # за краєм — крайні пікселі, як у CS5


def _take(a: np.ndarray, axis: int, start: int, length: int) -> np.ndarray:
    index = [slice(None)] * a.ndim
    index[axis] = slice(start, start + length)
    return a[tuple(index)]


def convolve1d(a: np.ndarray, kernel, axis: int) -> np.ndarray:
    """Згортка вздовж однієї осі невеликим ядром (сума зсунутих копій)."""
    kernel = np.asarray(kernel, np.float32)
    k = len(kernel) // 2
    n = a.shape[axis]
    padded = _pad(a, axis, k, k)
    out = np.zeros(a.shape, np.float32)
    for i, weight in enumerate(kernel):
        out += weight * _take(padded, axis, i, n)
    return out


def box1d(a: np.ndarray, radius: int, axis: int) -> np.ndarray:
    """Середнє у вікні 2·radius+1 вздовж осі (через накопичені суми — швидко
    для будь-якого радіуса)."""
    if radius <= 0:
        return a
    n = a.shape[axis]
    padded = _pad(a, axis, radius + 1, radius)
    sums = np.cumsum(padded, axis=axis, dtype=np.float32)
    width = 2 * radius + 1
    return (_take(sums, axis, width, n) - _take(sums, axis, 0, n)) * np.float32(1 / width)


def _gauss_kernel(sigma: float) -> np.ndarray:
    k = max(1, int(np.ceil(3 * sigma)))
    t = np.arange(-k, k + 1, dtype=np.float64)
    kernel = np.exp(-t * t / (2 * sigma * sigma))
    return (kernel / kernel.sum()).astype(np.float32)


def _box_sizes(sigma: float, passes: int = 3) -> list[int]:
    """Ширини трьох «рамкових» розмиттів, що разом дають Гауса з цією sigma."""
    ideal = np.sqrt(12 * sigma * sigma / passes + 1)
    low = int(np.floor(ideal))
    if low % 2 == 0:
        low -= 1
    high = low + 2
    m = round((12 * sigma * sigma - passes * low * low - 4 * passes * low - 3 * passes)
              / (-4 * low - 4))
    return [low if i < m else high for i in range(passes)]


def _shrink(a: np.ndarray, f: int) -> np.ndarray:
    """Зменшити в f разів (середнє блоків f × f; край доповнюється крайніми пікселями)."""
    h, w = a.shape[:2]
    a = _pad(_pad(a, 0, 0, (-h) % f), 1, 0, (-w) % f)
    hh, ww = a.shape[0] // f, a.shape[1] // f
    return a.reshape(hh, f, ww, f, *a.shape[2:]).mean(axis=(1, 3), dtype=np.float32)


def _enlarge_axis(a: np.ndarray, f: int, n: int, axis: int) -> np.ndarray:
    """Збільшити в f разів уздовж осі (лінійна інтерполяція) до довжини n."""
    pos = (np.arange(n, dtype=np.float32) + 0.5) / f - 0.5
    pos = np.clip(pos, 0, a.shape[axis] - 1)
    i0 = np.floor(pos).astype(np.intp)
    i1 = np.minimum(i0 + 1, a.shape[axis] - 1)
    t = (pos - i0).astype(np.float32)
    shape = [1] * a.ndim
    shape[axis] = n
    t = t.reshape(shape)
    return np.take(a, i0, axis=axis) * (1 - t) + np.take(a, i1, axis=axis) * t


def gaussian(a: np.ndarray, sigma: float) -> np.ndarray:
    """Розмиття за Гаусом одного каналу (2-D float32). «Радіус» CS5 = sigma."""
    if sigma < 0.1:
        return a
    if sigma <= 3:
        kernel = _gauss_kernel(sigma)
        return convolve1d(convolve1d(a, kernel, 1), kernel, 0)
    if sigma <= 30 or min(a.shape[:2]) < 64:
        for size in _box_sizes(sigma):
            a = box1d(box1d(a, (size - 1) // 2, 1), (size - 1) // 2, 0)
        return a
    # Дуже великий радіус: на зменшеній копії (результат однаково дуже гладкий)
    f = int(sigma // 10)
    small = gaussian(_shrink(a, f), sigma / f)
    h, w = a.shape[:2]
    return _enlarge_axis(_enlarge_axis(small, f, h, 0), f, w, 1)


def gaussian_reach(sigma: float) -> int:
    """На скільки пікселів сягає gaussian(sigma): далі пікселі не впливають."""
    if sigma < 0.1:
        return 0
    if sigma <= 3:
        return int(np.ceil(3 * sigma))
    if sigma <= 30:
        return sum((size - 1) // 2 for size in _box_sizes(sigma))
    f = int(sigma // 10)
    # Зменшена копія: блок f × f, розмиття на ній і лінійне збільшення назад
    return f * (gaussian_reach(sigma / f) + 2)


def _per_channel(a: np.ndarray, func) -> np.ndarray:
    """func над кожним каналом окремо (у кількох потоках: NumPy відпускає GIL)."""
    channels = [a[..., c] for c in range(a.shape[2])]
    with ThreadPoolExecutor(_THREADS) as pool:
        results = list(pool.map(func, channels))
    return np.stack(results, axis=2)


# --- медіана --------------------------------------------------------------------------

def _offsets(radius: int) -> list[int]:
    if radius <= MEDIAN_EXACT_RADIUS:
        return list(range(-radius, radius + 1))
    return [int(v) for v in np.unique(np.rint(np.linspace(-radius, radius, MEDIAN_SAMPLES)))]


def median(a: np.ndarray, radius: int) -> np.ndarray:
    """Медіана у квадратному вікні радіуса radius (кожен канал окремо).

    Рахується смугами рядків у кількох потоках, щоб не тримати в пам'яті
    всі вибірки 24 Мп одразу."""
    radius = int(radius)
    if radius < 1:
        return a
    offsets = _offsets(radius)
    count = len(offsets) ** 2
    data = np.rint(np.clip(a, 0, 255)).astype(np.uint8)
    h, w, channels = data.shape
    padded = np.pad(data, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
    band = max(1, int(40_000_000 // max(1, w * channels * count)))
    out = np.empty_like(data)

    def run(y0: int) -> None:
        y1 = min(h, y0 + band)
        samples = np.empty((y1 - y0, w, channels, count), np.uint8)
        i = 0
        for dy in offsets:
            for dx in offsets:
                samples[..., i] = padded[radius + y0 + dy:radius + y1 + dy,
                                         radius + dx:radius + dx + w]
                i += 1
        mid = count // 2
        samples.partition(mid, axis=3)
        out[y0:y1] = samples[..., mid]

    with ThreadPoolExecutor(_THREADS) as pool:
        list(pool.map(run, range(0, h, band)))
    return out.astype(np.float32)


# --- самі фільтри ----------------------------------------------------------------------

def _blur(a, _p):
    k = np.array([1, 2, 1], np.float32) / 4
    return _per_channel(a, lambda c: convolve1d(convolve1d(c, k, 1), k, 0))


def _blur_more(a, _p):
    k = np.array([1, 4, 6, 4, 1], np.float32) / 16
    return _per_channel(a, lambda c: convolve1d(convolve1d(c, k, 1), k, 0))


def _gaussian_blur(a, p):
    return _per_channel(a, lambda c: gaussian(c, float(p["radius"])))


def unsharp(a: np.ndarray, amount: float, radius: float, threshold: int) -> np.ndarray:
    """«Контурна різкість»: x + сила·(x − розмите x) там, де різниця ≥ порогу."""
    blurred = _per_channel(a, lambda c: gaussian(c, radius))
    diff = a - blurred
    out = a + np.float32(amount) * diff
    if threshold > 0:
        out = np.where(np.abs(diff) >= threshold, out, a)
    return out


def _sharpen(a, _p):
    return unsharp(a, 0.5, 0.5, 0)


def _sharpen_more(a, _p):
    return unsharp(a, 1.5, 0.5, 0)


def _sharpen_edges(a, _p):
    # Як у CS5: підсилює лише чіткі переходи, гладкі ділянки не чіпає
    return unsharp(a, 1.0, 1.0, 8)


def _unsharp_mask(a, p):
    return unsharp(a, p["amount"] / 100, float(p["radius"]), int(p["threshold"]))


def _median(a, p):
    return median(a, int(p["radius"]))


def _dust_and_scratches(a, p):
    med = median(a, int(p["radius"]))
    threshold = int(p["threshold"])
    if threshold <= 0:
        return med
    return np.where(np.abs(a - med) > threshold, med, a)


def _add_noise(a, p):
    # Смуги беруть шум з одного генератора по черзі — як для всього шару одразу
    rng = p.get("_rng") or np.random.default_rng(int(p.get("seed", 0)))
    h, w, channels = a.shape
    shape = (h, w, 1) if p["monochromatic"] else (h, w, channels)
    # 100 % — шум до ±128 рівнів (наближення CS5); Гаус — дещо сильніший, як у CS5
    scale = np.float32(p["amount"] / 100 * 128)
    if p["distribution"] == GAUSSIAN:
        noise = rng.standard_normal(shape, dtype=np.float32) * (scale * np.float32(0.6))
    else:
        noise = (rng.random(shape, dtype=np.float32) * 2 - 1) * scale
    return a + noise


@dataclass
class FilterSpec:
    """Опис фільтра: функція, типові параметри, потреба в сусідніх пікселях."""
    run: object
    defaults: dict = field(default_factory=dict)
    blur: bool = False        # розмиття: працює з кольором, помноженим на прозорість
    dialog: bool = False      # має вікно параметрів («...» у меню)

    def margin(self, params: dict) -> int:
        """Скільки пікселів навколо ділянки потрібно фільтру."""
        radius = float(params.get("radius", 0))
        if self.run in (_median, _dust_and_scratches):
            return int(radius)
        if self.run in (_gaussian_blur, _unsharp_mask):
            return int(np.ceil(3 * radius)) + 2
        if self.run is _add_noise:
            return 0
        return 4

    def work_copies(self) -> int:
        """Скільки масивів float32 розміром зі смугу фільтр тримає водночас.

        Виміряно на всіх фільтрах, з прозорістю і без (INFO-3 аудиту): медіана
        складає зсунуті копії, тож їй потрібно більше за інших."""
        return 12 if self.run is _median else 6

    def _sigma(self, params: dict) -> float:
        """Радіус розмиття за Гаусом, яким користується фільтр (0 — без нього)."""
        if self.run in (_gaussian_blur, _unsharp_mask):
            return float(params.get("radius", 0))
        return {_sharpen: 0.5, _sharpen_more: 0.5, _sharpen_edges: 1.0}.get(self.run, 0.0)

    def reach(self, params: dict) -> int:
        """Скільки рядків над і під смугою точно впливають на її результат.

        На відміну від margin (запас довкола виділення), це точна межа:
        смуги з таким перекриттям дають те саме, що й увесь шар одразу."""
        if self.run in (_median, _dust_and_scratches):
            return int(params.get("radius", 0))
        if self.run is _add_noise:
            return 0
        if self.run in (_blur, _blur_more):
            return 2
        return gaussian_reach(self._sigma(params))

    def row_align(self, params: dict) -> int:
        """Кратність початку смуги: дуже велике розмиття рахується на копії,
        зменшеній у f разів, і блоки f × f мають збігатися з блоками шару."""
        sigma = self._sigma(params)
        return int(sigma // 10) if sigma > 30 else 1


FILTERS: dict[str, FilterSpec] = {
    BLUR: FilterSpec(_blur, blur=True),
    BLUR_MORE: FilterSpec(_blur_more, blur=True),
    GAUSSIAN_BLUR: FilterSpec(_gaussian_blur, {"radius": 1.0}, blur=True, dialog=True),
    SHARPEN: FilterSpec(_sharpen),
    SHARPEN_MORE: FilterSpec(_sharpen_more),
    SHARPEN_EDGES: FilterSpec(_sharpen_edges),
    UNSHARP_MASK: FilterSpec(_unsharp_mask, {"amount": 50, "radius": 1.0, "threshold": 0},
                             dialog=True),
    DUST_AND_SCRATCHES: FilterSpec(_dust_and_scratches, {"radius": 1, "threshold": 0},
                                   dialog=True),
    MEDIAN: FilterSpec(_median, {"radius": 1}, dialog=True),
    ADD_NOISE: FilterSpec(_add_noise, {"amount": 12.5, "distribution": UNIFORM,
                                       "monochromatic": False}, dialog=True),
}


def default_params(key: str) -> dict:
    return dict(FILTERS[key].defaults)


def apply_filter(key: str, data: np.ndarray, params: dict | None = None) -> np.ndarray:
    """Пікселі після фільтра: RGBA (h × w × 4) або сірі (маска, h × w), uint8.

    Шар обробляється смугами рядків з перекриттям, якого досягає фільтр
    (PERF-M6 аудиту): результат той самий, а пам'яті потрібно в рази менше."""
    spec = FILTERS[key]
    params = {**spec.defaults, **(params or {})}
    if spec.run is _add_noise:
        params["_rng"] = np.random.default_rng(int(params.get("seed", 0)))
    # Прозорість враховується, якщо вона є будь-де в шарі, — однаково для всіх смуг
    premultiply = (data.ndim == 3 and spec.blur and not (data[..., 3] == 255).all())
    h, w = data.shape[:2]
    reach = spec.reach(params)
    align = spec.row_align(params)
    rows = _stripe_rows(spec, params, w)
    out = np.empty_like(data)
    for y0 in range(0, h, rows):
        y1 = min(h, y0 + rows)
        a0 = max(0, y0 - reach)
        a0 -= a0 % align
        a1 = min(h, y1 + reach)
        result = _apply(spec, data[a0:a1], params, premultiply)
        out[y0:y1] = result[y0 - a0:y1 - a0]
    return out


def _stripe_rows(spec: FilterSpec, params: dict, width: int) -> int:
    """Скільки рядків шару фільтр обробляє за раз (без перекриття)."""
    rows = max(MIN_STRIPE_ROWS, -(-STRIPE_PIXELS // max(1, width)), 2 * spec.reach(params))
    align = spec.row_align(params)
    return -(-rows // align) * align


def _apply(spec: FilterSpec, data: np.ndarray, params: dict, premultiply: bool) -> np.ndarray:
    """Фільтр над усім масивом data одразу (uint8 → uint8)."""
    if data.ndim == 2:
        out = spec.run(data[..., None].astype(np.float32), params)[..., 0]
        return np.clip(np.rint(out), 0, 255).astype(np.uint8)
    rgb = data[..., :3].astype(np.float32)
    if premultiply:
        # Розмиття з урахуванням прозорості: колір × непрозорість, потім назад
        a = data[..., 3:].astype(np.float32)
        rgb *= a / 255
        premultiplied = np.concatenate([rgb, a], axis=2)
        del rgb, a
        res = spec.run(premultiplied, params)
        del premultiplied
        new_alpha = np.clip(res[..., 3:], 0, 255)
        rgb_out = np.where(new_alpha > 0, res[..., :3] * 255 / np.maximum(new_alpha, 1e-6), 0)
        out = np.empty(data.shape, np.uint8)
        out[..., :3] = np.clip(np.rint(rgb_out), 0, 255)
        out[..., 3] = np.rint(new_alpha[..., 0])
        return out
    out = data.copy()
    out[..., :3] = np.clip(np.rint(spec.run(rgb, params)), 0, 255)
    return out


# --- крок «Історії» ----------------------------------------------------------------------

class FilterCommand(PatchCommand):
    """Фільтр на шарі: пікселі прямокутника до і після (для «Ослабити» теж)."""


def filter_target(doc: Document) -> str:
    """Що змінює фільтр: "layer", "mask" або "quick"."""
    if current_mask(doc) is None:
        return "layer"
    return "quick" if getattr(doc, "quick_mask", None) is not None else "mask"


def target_pixels(doc: Document) -> np.ndarray:
    """Увесь масив, який змінює фільтр: пікселі шару або маска."""
    mask = current_mask(doc)
    return doc.layers[doc.active].pixels if mask is None else mask.mask


def _source_rect(doc: Document, spec: FilterSpec, params: dict,
                 rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Прямокутник, який читає фільтр: змінювана частина й поле навколо неї."""
    x, y, w, h = rect
    m = spec.margin(params)
    return max(0, x - m), max(0, y - m), min(doc.width, x + w + m), min(doc.height, y + h + m)


def memory_needed(doc: Document, key: str, params: dict | None = None) -> int:
    """Скільки байтів пам'яті візьме filter_command на піку.

    Результат на весь прочитаний прямокутник, пікселі «до» для «Історії»
    (і «після» з виділенням) та робочі масиви однієї смуги (див. apply_filter)."""
    spec = FILTERS[key]
    params = {**spec.defaults, **(params or {})}
    x, y, w, h = _target_rect(doc)
    if w <= 0 or h <= 0:
        return 0
    channels = 1 if target_pixels(doc).ndim == 2 else 4
    x0, y0, x1, y1 = _source_rect(doc, spec, params, (x, y, w, h))
    width, height = x1 - x0, y1 - y0
    rows = min(height, _stripe_rows(spec, params, width) + 2 * spec.reach(params))
    copies = 2 if doc.selection is not None else 1
    pixels = (width * height + copies * w * h) * channels
    # На масці робочих масивів на канал виходить удвічі більше (виміряно)
    stripe = rows * width * 4 * spec.work_copies() * (channels if channels > 1 else 2)
    return pixels + stripe


def filter_command(doc: Document, key: str, params: dict | None = None):
    """Крок «Історії» для фільтра на вибраному шарі чи масці (ще не виконаний).

    З виділенням — лише виділене (з розтушовкою); пікселі навколо виділення
    теж беруться до уваги, як у CS5. None — змінювати нічого."""
    spec = FILTERS[key]
    params = {**spec.defaults, **(params or {})}
    x, y, w, h = _target_rect(doc)
    if w <= 0 or h <= 0:
        return None
    source = target_pixels(doc)
    x0, y0, x1, y1 = _source_rect(doc, spec, params, (x, y, w, h))
    result = apply_filter(key, source[y0:y1, x0:x1], params)
    after = result[y - y0:y - y0 + h, x - x0:x - x0 + w]
    before = source[y:y + h, x:x + w].copy()
    if doc.selection is not None:
        alpha = doc.selection.crop(x, y, x + w, y + h)
        after = blend_selected(before, after, alpha)
    after = np.ascontiguousarray(after)
    name = NAMES[key]
    target = filter_target(doc)
    if target == "layer":
        return FilterCommand(name, doc.active, x, y, before, after)
    command_class = QuickMaskPatchCommand if target == "quick" else MaskPatchCommand
    return command_class(name, doc.active, x, y, before, after)
