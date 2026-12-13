"""Заливка «З урахуванням вмісту» (етап 9в): дірка заповнюється фактурою з решти фото.

Ідея — PatchMatch (Barnes, Shechtman, Finkelstein, Goldman, 2009) і заповнення
«голосуванням» квадратиків (Wexler, Shechtman, Irani, 2007). Код написано для
Photonux на NumPy, без сторонніх бібліотек:

1. Будуємо піраміду зменшених копій; на найменшій дірку спершу гладко
   заповнюємо (membrane з heal.py).
2. На кожному рівні для кожного квадратика, що зачіпає дірку, шукаємо
   найсхожіший квадратик серед відомих пікселів: випадкові спроби,
   «поширення» знахідок від сусідів, пошук довкола найкращої знахідки.
3. Кожен піксель дірки = середнє кольорів, які йому «пропонують» знайдені
   квадратики (голосування). Кроки 2–3 повторюємо кілька разів.
4. Знахідки переносимо на наступний (більший) рівень.
5. Наприкінці шов вирівнюємо зшиванням (рівняння Пуассона, як у 9а).

Фактура береться з ділянки навколо дірки (у кілька її розмірів); якщо
«чистих» пікселів там замало, ділянка автоматично розширюється.
"""

from __future__ import annotations

import numpy as np

from photonux.core.heal import heal, membrane

PATCH = 7                  # сторона квадратика (непарна)
R = PATCH // 2
COARSEST = 24              # найменший рівень піраміди: дірка ≈ стільки пікселів
EM_STEPS = (6, 4, 3, 2, 2, 1)     # уточнень на рівні: від найменшого до найбільшого
PM_STEPS = 3               # проходів PatchMatch за одне уточнення
SOURCE_SCALE = 1.5         # ділянка джерела: розмір дірки × це число з кожного боку
MIN_SOURCE_RATIO = 3       # «чистих» пікселів має бути хоча б у стільки разів більше
SPARSE_FROM = 40_000       # з такої кількості цілей квадратик порівнюється за 9 точками
REFINE_RADIUS = 8          # на більших рівнях пошук лише поруч зі знахідкою з меншого


# --- піраміда ----------------------------------------------------------------------------

def _halve(image: np.ndarray, known: np.ndarray):
    """Удвічі менша копія: середнє відомих пікселів блоку 2×2."""
    h, w = known.shape
    hh, ww = (h + 1) // 2, (w + 1) // 2
    img = np.pad(image * known[..., None], ((0, hh * 2 - h), (0, ww * 2 - w), (0, 0)))
    k = np.pad(known.astype(np.float32), ((0, hh * 2 - h), (0, ww * 2 - w)))
    sums = img.reshape(hh, 2, ww, 2, -1).sum(axis=(1, 3))
    count = k.reshape(hh, 2, ww, 2).sum(axis=(1, 3))
    small = sums / np.maximum(count, 1)[..., None]
    # Блок, де є хоч один піксель дірки, — теж дірка: так дірка не «звужується»
    return small.astype(np.float32), count == 4


def _levels(image: np.ndarray, known: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    levels = [(image, known)]
    while True:
        img, kn = levels[-1]
        ys, xs = np.nonzero(~kn)
        hole = max(np.ptp(ys) + 1, np.ptp(xs) + 1) if len(ys) else 0
        if hole <= COARSEST or min(kn.shape) < 4 * PATCH:
            break
        levels.append(_halve(img, kn))
    return levels[::-1]


# --- PatchMatch ---------------------------------------------------------------------------

def _erode(mask: np.ndarray, r: int) -> np.ndarray:
    """Пікселі, у яких увесь квадрат (2r+1)² лежить у mask."""
    padded = np.pad(mask, r, constant_values=False)
    out = np.ones_like(mask)
    h, w = mask.shape
    for dy in range(2 * r + 1):
        for dx in range(2 * r + 1):
            out &= padded[dy:dy + h, dx:dx + w]
    return out


def _dilate(mask: np.ndarray, r: int) -> np.ndarray:
    return ~_erode(~mask, r)


class _Level:
    """Один рівень піраміди: зображення, дірка, допустимі джерела, знахідки (NNF)."""

    def __init__(self, image: np.ndarray, known: np.ndarray, rng) -> None:
        self.rng = rng
        self.h, self.w = known.shape
        self.known = known
        self.image = np.pad(image, ((R, R), (R, R), (0, 0)), mode="edge")
        self.stride = self.w + 2 * R
        self.flat = self.image.reshape(-1, self.image.shape[2])   # той самий масив, плоско
        # Центри квадратиків, що зачіпають дірку («цілі»), і центри «чистих» джерел
        targets = _dilate(~known, R)
        self.ty, self.tx = np.nonzero(targets)
        source = _erode(known, R)
        self.sy, self.sx = np.nonzero(source)
        self.source = source
        self.ny = np.zeros(len(self.ty), np.int32)
        self.nx = np.zeros(len(self.ty), np.int32)
        self.dist = np.full(len(self.ty), np.inf, np.float32)
        self.index = np.full((self.h, self.w), -1, np.int64)
        self.index[self.ty, self.tx] = np.arange(len(self.ty))
        self.hy, self.hx = np.nonzero(~known)
        # Точки квадратика для порівняння: усі 49 або (для великих рівнів) 9 рідших
        step = 3 if len(self.ty) > SPARSE_FROM else 1
        taps = [(dy, dx) for dy in range(-R, R + 1, step) for dx in range(-R, R + 1, step)]
        self.taps = np.array([dy * self.stride + dx for dy, dx in taps], np.int64)
        self.t_lin = (self.ty + R).astype(np.int64) * self.stride + self.tx + R

    @property
    def usable(self) -> bool:
        return len(self.sy) > 0 and len(self.ty) > 0

    def random_init(self, which=None) -> None:
        which = np.arange(len(self.ty)) if which is None else which
        pick = self.rng.integers(0, len(self.sy), len(which))
        self.ny[which] = self.sy[pick]
        self.nx[which] = self.sx[pick]

    def _distance(self, idx: np.ndarray, cy: np.ndarray, cx: np.ndarray) -> np.ndarray:
        """Сума квадратів різниць між квадратиком цілі idx і квадратиком (cy, cx)."""
        t = self.t_lin[idx]
        s = (cy.astype(np.int64) + R) * self.stride + cx + R
        flat = self.flat
        total = np.zeros(len(idx), np.float32)
        for off in self.taps:
            d = np.take(flat, t + off, axis=0) - np.take(flat, s + off, axis=0)
            total += np.einsum("ij,ij->i", d, d)
        return total

    def _try(self, idx: np.ndarray, cy: np.ndarray, cx: np.ndarray) -> None:
        """Прийняти кандидатів (cy, cx), якщо вони «чисті» й кращі за поточні."""
        inside = (cy >= 0) & (cy < self.h) & (cx >= 0) & (cx < self.w)
        idx, cy, cx = idx[inside], cy[inside], cx[inside]
        ok = self.source[cy, cx]
        idx, cy, cx = idx[ok], cy[ok], cx[ok]
        if not len(idx):
            return
        d = self._distance(idx, cy, cx)
        better = d < self.dist[idx]
        idx = idx[better]
        self.ny[idx], self.nx[idx], self.dist[idx] = cy[better], cx[better], d[better]

    def refresh(self) -> None:
        everyone = np.arange(len(self.ty))
        self.dist = self._distance(everyone, self.ny, self.nx)

    def patchmatch(self, steps: int, radius0: int | None = None) -> None:
        everyone = np.arange(len(self.ty))
        radius0 = max(self.h, self.w) if radius0 is None else radius0
        for step in range(steps):
            # Поширення: сусід знайшов добре джерело — пробуємо сусіднє з ним
            sign = 1 if step % 2 == 0 else -1
            for dy, dx in ((0, sign), (sign, 0)):
                ny, nx = self.ty - dy, self.tx - dx
                inside = (ny >= 0) & (ny < self.h) & (nx >= 0) & (nx < self.w)
                neighbour = np.full(len(self.ty), -1, np.int64)
                neighbour[inside] = self.index[ny[inside], nx[inside]]
                has = neighbour >= 0
                idx = everyone[has]
                self._try(idx, self.ny[neighbour[has]] + dy, self.nx[neighbour[has]] + dx)
            # Пошук довкола найкращого: радіус щоразу вдвічі менший
            radius = radius0
            while radius >= 1:
                oy = self.rng.integers(-radius, radius + 1, len(everyone))
                ox = self.rng.integers(-radius, radius + 1, len(everyone))
                self._try(everyone, self.ny + oy, self.nx + ox)
                radius //= 2

    def vote(self) -> None:
        """Пікселі дірки = середнє «пропозицій» усіх квадратиків, що їх накривають."""
        hy, hx = self.hy, self.hx
        channels = self.image.shape[2]
        # Вага пропозиції: схожіший квадратик важить більше (менше «замилювання»)
        scale = np.percentile(self.dist, 75) if len(self.dist) else 1.0
        weights = np.exp(-self.dist / max(float(scale), 1e-3)).astype(np.float32)
        # Нижня межа: інакше дуже непохожі квадратики дають вагу 0, і піксель чорніє
        np.maximum(weights, np.float32(1e-4), out=weights)
        total = np.zeros((len(hy), channels), np.float32)
        count = np.zeros(len(hy), np.float32)
        for dy in range(-R, R + 1):
            for dx in range(-R, R + 1):
                cy, cx = hy - dy, hx - dx      # центр квадратика, що накриває піксель
                inside = (cy >= 0) & (cy < self.h) & (cx >= 0) & (cx < self.w)
                t = np.full(len(hy), -1, np.int64)
                t[inside] = self.index[cy[inside], cx[inside]]
                has = t >= 0
                sy = self.ny[t[has]] + dy + R
                sx = self.nx[t[has]] + dx + R
                wt = weights[t[has]]
                total[has] += self.image[sy, sx] * wt[:, None]
                count[has] += wt
        fill = total / np.maximum(count, 1e-12)[:, None]
        self.image[hy + R, hx + R] = fill

    def result(self) -> np.ndarray:
        return self.image[R:R + self.h, R:R + self.w]

    def upsample_from(self, coarse: "_Level") -> None:
        """Знахідки з удвічі меншого рівня: координати × 2 (+ зсув усередині блоку)."""
        cy, cx = self.ty // 2, self.tx // 2
        inside = (cy < coarse.h) & (cx < coarse.w)
        t = np.full(len(self.ty), -1, np.int64)
        t[inside] = coarse.index[cy[inside], cx[inside]]
        self.random_init()
        has = t >= 0
        idx = np.nonzero(has)[0]
        py = coarse.ny[t[has]] * 2 + (self.ty[has] % 2)
        px = coarse.nx[t[has]] * 2 + (self.tx[has] % 2)
        py = np.clip(py, 0, self.h - 1)
        px = np.clip(px, 0, self.w - 1)
        ok = self.source[py, px]
        self.ny[idx[ok]], self.nx[idx[ok]] = py[ok], px[ok]


def fill_hole(image: np.ndarray, hole: np.ndarray, seed: int = 0) -> np.ndarray:
    """Заповнити hole (bool) у image (висота × ширина × канали, 0..255) фактурою
    з решти image. Повертає float32 того ж розміру; поза hole — без змін."""
    rng = np.random.default_rng(seed)
    image = image.astype(np.float32)
    known = ~hole
    if not hole.any():
        return image
    if not known.any():
        return image
    levels = _levels(image, known)
    previous = None
    estimate = None
    for number, (img, kn) in enumerate(levels):
        img = img.copy()
        if estimate is None:
            img = membrane(img, kn)            # найменший рівень: гладке наближення
        else:
            h, w = kn.shape
            up = np.repeat(np.repeat(estimate, 2, axis=0), 2, axis=1)[:h, :w]
            img[~kn] = up[~kn]
        level = _Level(img, kn, rng)
        if not level.usable:
            estimate = level.result() if estimate is None else img
            previous = None
            continue
        if previous is None:
            level.random_init()
        else:
            level.upsample_from(previous)
            level.refresh()
            level.vote()
        # На найменшому рівні шукаємо по всьому; далі — уточнюємо поруч
        radius = None if previous is None else REFINE_RADIUS
        for _ in range(EM_STEPS[min(number, len(EM_STEPS) - 1)]):
            level.refresh()
            level.patchmatch(PM_STEPS, radius)
            level.vote()
        estimate = level.result().copy()
        previous = level
    out = image.copy()
    out[hole] = estimate[hole]
    # Шов: колір на межі — точно як навколо (зшивання з 9а), лише довкола дірки
    ys, xs = np.nonzero(hole)
    y0, x0 = max(0, ys.min() - 3), max(0, xs.min() - 3)
    y1, x1 = ys.max() + 4, xs.max() + 4
    region = hole[y0:y1, x0:x1]
    out[y0:y1, x0:x1] = heal(image[y0:y1, x0:x1], out[y0:y1, x0:x1], region)
    return out


def source_window(hole: np.ndarray, scale: float = SOURCE_SCALE) -> tuple[int, int, int, int]:
    """Ділянка, з якої брати фактуру: рамка дірки, розширена в scale разів її розміру.

    Якщо «чистих» пікселів у ній замало, ділянка розширюється, аж до всього фото."""
    h, w = hole.shape
    ys, xs = np.nonzero(hole)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    size = max(y1 - y0, x1 - x0)
    holes = int(hole.sum())
    while True:
        m = int(size * scale) + 2 * PATCH
        box = (max(0, x0 - m), max(0, y0 - m), min(w, x1 + m), min(h, y1 + m))
        bx0, by0, bx1, by1 = box
        clean = (by1 - by0) * (bx1 - bx0) - holes
        full = box == (0, 0, w, h)
        if full or clean >= MIN_SOURCE_RATIO * holes:
            return bx0, by0, bx1 - bx0, by1 - by0
        scale *= 2


def content_aware_window(pixels: np.ndarray, hole: np.ndarray, seed: int = 0):
    """Заливка «З урахуванням вмісту» лише в ділянці навколо дірки.

    pixels — RGBA (h × w × 4) або сірі (h × w); hole — що заповнити (bool).
    Повертає (x, y, нові пікселі ділянки uint8): решту фото не копіюємо."""
    gray = pixels.ndim == 2
    data = pixels[..., None] if gray else pixels
    x, y, w, h = source_window(hole)
    crop = data[y:y + h, x:x + w]
    filled = fill_hole(crop, hole[y:y + h, x:x + w], seed)
    out = np.clip(np.rint(filled), 0, 255).astype(np.uint8)
    return x, y, (out[..., 0] if gray else out)


def content_aware(pixels: np.ndarray, hole: np.ndarray, seed: int = 0) -> np.ndarray:
    """Пікселі після заливки «З урахуванням вмісту» (uint8, як pixels)."""
    out = pixels.copy()
    if not hole.any():
        return out
    x, y, window = content_aware_window(pixels, hole, seed)
    h, w = window.shape[:2]
    out[y:y + h, x:x + w] = window
    return out
