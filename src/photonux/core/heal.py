"""Група J, як у CS5: відновлювальний пензель, точковий відновлювальний пензель,
латка й червоні очі.

Відновлення («зшивання») — те, чим ці інструменти відрізняються від штампа:
фактура береться з джерела, а колір і яскравість — з місця, яке лагодимо.
Математично це рівняння Пуассона: усередині ділянки результат має ті самі
перепади (градієнти), що й джерело, а на межі ділянки збігається з тим, що
навколо. Розв'язок записуємо як f = джерело + h, де h — «мембрана»: гладка
поверхня, що на межі дорівнює (ціль − джерело). Мембрану рахує membrane()
на піраміді зменшених копій (спершу груба, потім уточнення), лише в межах
ділянки, тож мазок рахується швидко навіть на фото 24 Мп.

Формули CS5 не описані, тож результат не буде побайтово таким самим;
мета — латка без шва.
"""

from __future__ import annotations

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.brush import BrushSettings, Stroke
from photonux.core.clone import CloneSource, CloneStroke
from photonux.core.commands import PatchCommand
from photonux.core.document import Document
from photonux.core.paint import apply_color

HEALING_NAME = QT_TRANSLATE_NOOP("Commands", "Healing Brush")
SPOT_HEALING_NAME = QT_TRANSLATE_NOOP("Commands", "Spot Healing Brush")
PATCH_NAME = QT_TRANSLATE_NOOP("Commands", "Patch Tool")
RED_EYE_NAME = QT_TRANSLATE_NOOP("Commands", "Red Eye Removal")

# «Тип» точкового відновлювального пензля
PROXIMITY = "proximity"        # «Відповідність наближення»
TEXTURE = "texture"            # «Створення текстури»
CONTENT_AWARE = "content_aware"  # «З урахуванням вмісту» (етап 9в)

# «Латка»
PATCH_SOURCE = "source"
PATCH_DESTINATION = "destination"

# Режими накладання відновлення, як у CS5. «Заміна» у CS5 ще зберігає зерно й
# шум на краях мазка; тут вона діє як «Звичайний» (відхилення).
HEAL_MODES = ("normal", "replace", "multiply", "screen", "darken", "lighten", "color",
              "luminosity")

MARGIN = 3              # запас навколо ділянки: з нього беруться значення на межі
STEPS = 30              # уточнень на кожному рівні піраміди
OMEGA = np.float32(1.6) # надрелаксація


def _mode(mode: str) -> str:
    return "normal" if mode == "replace" else mode


# --- мембрана й зшивання ----------------------------------------------------------------

def _neighbours(u: np.ndarray) -> np.ndarray:
    """Середнє чотирьох сусідів кожного пікселя (за краєм масиву — сам край)."""
    p = np.pad(u, ((1, 1), (1, 1), (0, 0)), mode="edge")
    return (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) * np.float32(0.25)


def _relax(u: np.ndarray, known: np.ndarray, steps: int) -> None:
    """Уточнити невідомі пікселі: кожен ← середнє чотирьох сусідів (steps разів).

    Гаусс — Зейдель із надрелаксацією по «шаховій дошці»: спершу «білі»
    клітинки, потім «чорні». Рахуємо в масиві з рамкою в 1 піксель
    (рамка повторює край), щоб не копіювати його на кожному кроці.
    """
    unknown = ~known
    h, w = known.shape
    parity = (np.add.outer(np.arange(h), np.arange(w)) % 2).astype(bool)
    colors = [c[..., None] for c in (unknown & ~parity, unknown & parity) if c.any()]
    p = np.pad(u, ((1, 1), (1, 1), (0, 0)), mode="edge")
    inner = p[1:-1, 1:-1]
    avg = np.empty_like(inner)
    for _ in range(steps):
        for cells in colors:
            np.add(p[:-2, 1:-1], p[2:, 1:-1], out=avg)
            avg += p[1:-1, :-2]
            avg += p[1:-1, 2:]
            avg *= np.float32(0.25)
            avg -= inner
            avg *= OMEGA
            avg += inner
            np.copyto(inner, avg, where=cells)
            # рамка повторює край
            p[0], p[-1] = p[1], p[-2]
            p[:, 0], p[:, -1] = p[:, 1], p[:, -2]
    u[...] = inner


def _halve(a: np.ndarray) -> np.ndarray:
    """Сума кожного квадрата 2×2 (непарний край доповнюється нулями)."""
    h, w = a.shape[:2]
    pad = ((0, h % 2), (0, w % 2)) + ((0, 0),) * (a.ndim - 2)
    a = np.pad(a, pad)
    return a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2]


def _double(a: np.ndarray, h: int, w: int) -> np.ndarray:
    """Збільшити вдвічі з білінійною інтерполяцією (центри пікселів), розмір h × w."""
    ch, cw = a.shape[:2]
    ys = np.clip((np.arange(h) + 0.5) / 2 - 0.5, 0, ch - 1)
    xs = np.clip((np.arange(w) + 0.5) / 2 - 0.5, 0, cw - 1)
    y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    y1, x1 = np.minimum(y0 + 1, ch - 1), np.minimum(x0 + 1, cw - 1)
    ty, tx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    top = a[y0][:, x0] * (1 - tx) + a[y0][:, x1] * tx
    bottom = a[y1][:, x0] * (1 - tx) + a[y1][:, x1] * tx
    return (top * (1 - ty) + bottom * ty).astype(np.float32)


def membrane(values: np.ndarray, known: np.ndarray) -> np.ndarray:
    """Гладко заповнити невідомі пікселі значеннями з відомих (рівняння Лапласа).

    values — висота × ширина × канали (float32), known — де значення задані.
    Повертає новий масив: відомі пікселі без змін, невідомі — «мембрана»,
    натягнута на відомі (кожен невідомий піксель — середнє своїх сусідів).
    Спершу те саме рахується на вдвічі меншій копії, і її результат стає
    початковим наближенням: так вистачає STEPS уточнень на кожному рівні.
    """
    out = values.astype(np.float32, copy=True)
    unknown = ~known
    if not unknown.any():
        return out
    if not known.any():
        out[...] = 0
        return out
    h, w = known.shape
    if min(h, w) > 8:
        weight = _halve(known.astype(np.float32))
        coarse_known = weight > 0
        coarse = _halve(out * known[..., None]) / np.maximum(weight, 1)[..., None]
        coarse = membrane(coarse, coarse_known)
        out[unknown] = _double(coarse, h, w)[unknown]
    else:
        out[unknown] = out[known].mean(axis=0)
    _relax(out, known, STEPS)
    return out


def heal(target: np.ndarray, source: np.ndarray, region: np.ndarray) -> np.ndarray:
    """Зшити: фактура source, колір target на межі region (усі RGB 0…255, float).

    Поза region повертає target. Межа region має лежати всередині масиву
    (див. MARGIN), інакше значення на краю масиву беруться «як є».
    """
    target = target.astype(np.float32)
    source = source.astype(np.float32)
    known = ~region
    diff = membrane(target - source, known)
    out = np.where(region[..., None], source + diff, target)
    return np.clip(out, 0, 255)


# --- відновлювальний пензель ------------------------------------------------------------

class HealStroke(CloneStroke):
    """Мазок відновлювального пензля.

    Під час мазка — як штамп (видно, що береться з джерела), після
    відпускання кнопки ділянка мазка «зшивається» з оточенням.
    image — пікселі джерела (None — сам шар до мазка);
    target — пікселі, які лагодимо (None — сам шар; інакше зведені шари
    документа, як у CS5 з «Зразком» «Активний і нижче» чи «Усі шари»).
    """

    def __init__(self, doc: Document, layer_index: int, settings: BrushSettings,
                 source: CloneSource, start: tuple[float, float], aligned: bool = True,
                 image: np.ndarray | None = None, target: np.ndarray | None = None,
                 selection=None, seed: int | None = None) -> None:
        super().__init__(doc, layer_index, settings, source, start, aligned, image,
                         selection, seed)
        self.target = target

    def finish(self, name: str):
        self.flush()
        if self.bbox is not None:
            self._heal()
        return super().finish(name)

    def _heal(self) -> None:
        h, w = self.coverage.shape
        bx0, by0, bx1, by1 = self.bbox
        x0, y0 = max(0, bx0 - MARGIN), max(0, by0 - MARGIN)
        x1, y1 = min(w, bx1 + MARGIN), min(h, by1 + MARGIN)
        cov = self.coverage[y0:y1, x0:x1]
        region = cov > 0
        src = self._source_rect(x0, y0, x1, y1)
        base = self.original if self.target is None else self.target
        target = base[y0:y1, x0:x1, :3].astype(np.float32)
        # Там, де джерела немає (за краєм документа), лишаємо ціль
        src_alpha = src[..., 3].astype(np.float32) / 255.0
        source = np.where(src_alpha[..., None] > 0, src[..., :3].astype(np.float32), target)
        healed = heal(target, source, region)
        self.bbox = [x0, y0, x1, y1]
        alpha = cov * self.settings.opacity * np.where(src_alpha > 0, 1.0, 0.0)
        apply_color(self.original[y0:y1, x0:x1], self.layer.pixels[y0:y1, x0:x1],
                    alpha.astype(np.float32), healed / 255.0, _mode(self.settings.mode),
                    self.keep_alpha, False)
        self.layer.touch((x0, y0, x1 - x0, y1 - y0))


# --- точковий відновлювальний пензель ---------------------------------------------------

PREVIEW_OPACITY = 0.5    # під час мазка — темний напівпрозорий слід, як у CS5
PROXIMITY_RADII = (1.5, 2.0, 3.0)   # де шукати джерело: у стільки разів далі за розмір плями
PROXIMITY_ANGLES = 16


class SpotHealStroke(Stroke):
    """Мазок точкового відновлювального пензля: джерело не вибирається.

    Під час мазка видно темний слід. Після відпускання кнопки джерело
    шукається поруч: «Відповідність наближення» — ділянка навколо, що
    найкраще підходить до краю плями; «Створення текстури» — фактура,
    складена зі шматочків довкола; «З урахуванням вмісту» — пляма заповнюється
    фактурою з околиці (content_aware.py). Далі ділянка «зшивається» з оточенням.
    image — зведені шари («Зразок з усіх шарів»), None — сам шар.
    """

    def __init__(self, doc: Document, layer_index: int, settings: BrushSettings,
                 kind: str = PROXIMITY, image: np.ndarray | None = None,
                 selection=None, seed: int | None = None) -> None:
        settings = settings.copy()
        settings.color_dynamics = False
        super().__init__(doc, layer_index, (0, 0, 0), settings, selection=selection,
                         seed=seed)
        self.kind = kind
        self.image = image

    def _apply(self, x0: int, y0: int, x1: int, y1: int) -> None:
        alpha = self.coverage[y0:y1, x0:x1] * PREVIEW_OPACITY
        apply_color(self.original[y0:y1, x0:x1], self.layer.pixels[y0:y1, x0:x1],
                    alpha, self.color, "normal", self.keep_alpha, False)

    def finish(self, name: str):
        self.flush()
        if self.bbox is not None:
            self._heal()
        return super().finish(name)

    def _heal(self) -> None:
        h, w = self.coverage.shape
        bx0, by0, bx1, by1 = self.bbox
        x0, y0 = max(0, bx0 - MARGIN), max(0, by0 - MARGIN)
        x1, y1 = min(w, bx1 + MARGIN), min(h, by1 + MARGIN)
        cov = self.coverage[y0:y1, x0:x1]
        region = cov > 0
        image = self.original if self.image is None else self.image
        rgb = image[..., :3]
        target = rgb[y0:y1, x0:x1].astype(np.float32)
        if self.kind == TEXTURE:
            source = texture_source(rgb, (x0, y0, x1, y1), region, self.rng)
        elif self.kind == CONTENT_AWARE:
            source = content_aware_source(rgb, (x0, y0, x1, y1), region,
                                          int(self.rng.integers(0, 2**31)))
        else:
            source = proximity_source(rgb, (x0, y0, x1, y1), region)
        if source is None:
            source = target
        healed = heal(target, source, region)
        self.bbox = [x0, y0, x1, y1]
        apply_color(self.original[y0:y1, x0:x1], self.layer.pixels[y0:y1, x0:x1],
                    cov.astype(np.float32), healed / 255.0, _mode(self.settings.mode),
                    self.keep_alpha, False)
        self.layer.touch((x0, y0, x1 - x0, y1 - y0))


def _candidates(rect, size: tuple[int, int]):
    """Зсуви (dx, dy) навколо прямокутника, для яких джерело не виходить за документ."""
    x0, y0, x1, y1 = rect
    w, h = size
    span = max(x1 - x0, y1 - y0)
    out = []
    for k in PROXIMITY_RADII:
        for i in range(PROXIMITY_ANGLES):
            angle = 2 * np.pi * i / PROXIMITY_ANGLES
            dx = int(round(np.cos(angle) * span * k))
            dy = int(round(np.sin(angle) * span * k))
            if 0 <= x0 + dx and x1 + dx <= w and 0 <= y0 + dy and y1 + dy <= h:
                out.append((dx, dy))
    return out


def proximity_source(rgb: np.ndarray, rect, region: np.ndarray) -> np.ndarray | None:
    """«Відповідність наближення»: ділянка поруч, чий край найкраще підходить до краю плями.

    Порівнюємо дрібні деталі на краю (без загального кольору: колір однаково
    підганяє зшивання). None — поруч немає місця (пляма на весь документ).
    """
    x0, y0, x1, y1 = rect
    target = rgb[y0:y1, x0:x1].astype(np.float32)
    ring = ~region
    if not ring.any():
        ring = np.ones_like(region)
    best, best_score = None, None
    for dx, dy in _candidates(rect, (rgb.shape[1], rgb.shape[0])):
        cand = rgb[y0 + dy:y1 + dy, x0 + dx:x1 + dx].astype(np.float32)
        diff = (target - cand)[ring]
        diff -= diff.mean(axis=0)
        score = float((diff * diff).mean())
        if best_score is None or score < best_score:
            best, best_score = cand, score
    return best


def texture_source(rgb: np.ndarray, rect, region: np.ndarray, rng) -> np.ndarray | None:
    """«Створення текстури»: фактура, складена з квадратиків, узятих довкола плями."""
    x0, y0, x1, y1 = rect
    candidates = _candidates(rect, (rgb.shape[1], rgb.shape[0]))
    if not candidates:
        return None
    h, w = y1 - y0, x1 - x0
    block = max(4, max(h, w) // 4)
    out = np.empty((h, w, 3), np.float32)
    for by in range(0, h, block):
        for bx in range(0, w, block):
            dx, dy = candidates[int(rng.integers(len(candidates)))]
            bh, bw = min(block, h - by), min(block, w - bx)
            sy, sx = y0 + by + dy, x0 + bx + dx
            piece = rgb[sy:sy + bh, sx:sx + bw].astype(np.float32)
            # Колір кожного квадратика вирівнюємо до спільного — шви між ними м'якші
            out[by:by + bh, bx:bx + bw] = piece - piece.mean(axis=(0, 1))
    return out + rgb[y0:y1, x0:x1][~region].mean(axis=0) if (~region).any() else out + 128


def content_aware_source(rgb: np.ndarray, rect, region: np.ndarray, seed: int) -> np.ndarray:
    """«З урахуванням вмісту» (етап 9в): пляма заповнюється фактурою з околиці."""
    from photonux.core.content_aware import content_aware_window

    x0, y0, x1, y1 = rect
    hole = np.zeros(rgb.shape[:2], bool)
    hole[y0:y1, x0:x1] = region
    wx, wy, window = content_aware_window(rgb, hole, seed)
    return window[y0 - wy:y1 - wy, x0 - wx:x1 - wx].astype(np.float32)


# --- латка --------------------------------------------------------------------------------

def _box_blur(a: np.ndarray, radius: int) -> np.ndarray:
    """Середнє в квадраті (2·radius + 1)², краї повторюються."""
    p = np.pad(a, ((radius, radius), (radius, radius), (0, 0)), mode="edge").astype(np.float64)
    c = np.cumsum(np.cumsum(p, axis=0), axis=1)
    c = np.pad(c, ((1, 0), (1, 0), (0, 0)))
    k = 2 * radius + 1
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return (s / (k * k)).astype(np.float32)


def patch_command(doc: Document, index: int, mask: np.ndarray, dx: int, dy: int,
                  mode: str, transparent: bool, image: np.ndarray | None = None,
                  name: str = PATCH_NAME, origin: tuple[int, int] = (0, 0)
                  ) -> PatchCommand | None:
    """Крок історії «Латка» (документ не змінюється, доки команду не виконано).

    mask — виділення (0…1), його лівий верхній кут — origin у документі;
    (dx, dy) — куди виділення перетягнули.
    «Джерело»: виділене лагодимо пікселями з місця, куди перетягнули.
    «Призначення»: виділене переносимо туди, куди перетягнули, і зшиваємо там.
    «Прозора»: з латки береться лише фактура, а не її власний вигляд.
    """
    layer = doc.layers[index]
    H, W = layer.pixels.shape[:2]
    image = layer.pixels if image is None else image
    rgb = image[..., :3]
    ox, oy = origin
    if mode == PATCH_DESTINATION:
        ox, oy = ox + dx, oy + dy          # лагодимо там, куди перетягнули
        sx, sy = -dx, -dy                  # пікселі — з виділеного місця
    else:
        sx, sy = dx, dy
    ys, xs = np.nonzero(mask > 0)
    if ys.size == 0:
        return None
    x0, y0 = max(0, ox + int(xs.min()) - MARGIN), max(0, oy + int(ys.min()) - MARGIN)
    x1, y1 = min(W, ox + int(xs.max()) + 1 + MARGIN), min(H, oy + int(ys.max()) + 1 + MARGIN)
    if x1 <= x0 or y1 <= y0:
        return None
    # Маска в прямокутнику (x0, y0)–(x1, y1)
    weight = _crop(mask[..., None].astype(np.float32), x0 - ox, y0 - oy, x1 - x0, y1 - y0,
                   np.zeros((y1 - y0, x1 - x0, 1), np.float32))[..., 0]
    target = rgb[y0:y1, x0:x1].astype(np.float32)
    source = _crop(rgb, x0 + sx, y0 + sy, x1 - x0, y1 - y0, target)
    if transparent:
        source = target + (source - _box_blur(source, 4))
    region = weight > 0
    healed = heal(target, source, region)
    before = layer.pixels[y0:y1, x0:x1].copy()
    after = before.copy()
    keep_alpha = layer.is_background or layer.lock_transparency
    apply_color(before, after, weight, healed / 255.0, "normal", keep_alpha, False)
    if np.array_equal(before, after):
        return None
    return PatchCommand(name, index, x0, y0, before, after)


def _crop(rgb: np.ndarray, x: int, y: int, w: int, h: int, fallback: np.ndarray) -> np.ndarray:
    """Прямокутник w × h з rgb від (x, y) як float; за межами документа — fallback."""
    out = fallback.copy()
    H, W = rgb.shape[:2]
    cx0, cy0 = max(0, x), max(0, y)
    cx1, cy1 = min(W, x + w), min(H, y + h)
    if cx1 > cx0 and cy1 > cy0:
        out[cy0 - y:cy1 - y, cx0 - x:cx1 - x] = rgb[cy0:cy1, cx0:cx1]
    return out


# --- червоні очі --------------------------------------------------------------------------

def red_eye_command(doc: Document, index: int, x: float, y: float, pupil_size: int = 50,
                    darken: int = 50, name: str = RED_EYE_NAME) -> PatchCommand | None:
    """Крок історії «Червоні очі» для кліку в (x, y); None — червоного поруч немає.

    Шукаємо червону пляму (зіницю), до якої належить точка кліку або яка
    найближча до неї; «Розмір зіниці» (1…100 %) — наскільки червоним має бути
    піксель, щоб увійти в пляму; «Ступінь затемнення» (1…100 %) — наскільки
    темною стане зіниця. Червоний замінюється сірим з двох інших каналів.
    """
    layer = doc.layers[index]
    h, w = layer.pixels.shape[:2]
    cx, cy = int(x), int(y)
    radius = max(20, min(w, h) // 8)
    x0, y0 = max(0, cx - radius), max(0, cy - radius)
    x1, y1 = min(w, cx + radius + 1), min(h, cy + radius + 1)
    if x1 <= x0 or y1 <= y0:
        return None
    px = layer.pixels[y0:y1, x0:x1].astype(np.int32)
    r, g, b = px[..., 0], px[..., 1], px[..., 2]
    redness = r - np.maximum(g, b)
    threshold = 80 - 0.8 * pupil_size
    red = (redness > threshold) & (r > 60)
    if px.shape[2] == 4:
        red &= px[..., 3] > 0
    seed = _nearest(red, cx - x0, cy - y0, radius // 2)
    if seed is None:
        return None
    pupil = _grow(red, seed)
    # М'який край: сила залежить від того, наскільки піксель червоний
    weight = np.clip((redness - threshold) / max(threshold, 10.0), 0, 1) * pupil
    weight = _box_blur(weight[..., None].astype(np.float32), 1)[..., 0]
    weight = np.maximum(weight, pupil * 0.5)
    gray = (g + b) / 2.0 * (1 - darken / 100 * 0.7)
    before = layer.pixels[y0:y1, x0:x1].copy()
    after = before.copy()
    for c in range(3):
        channel = px[..., c] * (1 - weight) + gray * weight
        after[..., c] = np.clip(np.rint(channel), 0, 255)
    if np.array_equal(before, after):
        return None
    return PatchCommand(name, index, x0, y0, before, after)


def _nearest(mask: np.ndarray, x: int, y: int, limit: int) -> tuple[int, int] | None:
    """Найближчий до (x, y) піксель маски, не далі limit; None — немає."""
    ys, xs = np.nonzero(mask)
    if ys.size == 0:
        return None
    d = (xs - x) ** 2 + (ys - y) ** 2
    i = int(np.argmin(d))
    if d[i] > limit * limit:
        return None
    return int(ys[i]), int(xs[i])


def _grow(mask: np.ndarray, seed: tuple[int, int]) -> np.ndarray:
    """Зв'язна частина маски, що містить seed (розростання по чотирьох сусідах)."""
    region = np.zeros_like(mask)
    region[seed] = True
    while True:
        grown = region.copy()
        grown[1:] |= region[:-1]
        grown[:-1] |= region[1:]
        grown[:, 1:] |= region[:, :-1]
        grown[:, :-1] |= region[:, 1:]
        grown &= mask
        if np.array_equal(grown, region):
            return region
        region = grown


# --- візерунок як джерело (етап 12б) ---------------------------------------------------------

class PatternHealStroke(Stroke):
    """Відновлювальний пензель з джерелом «Візерунок» (як у CS5): під час мазка
    видно візерунок, після відпускання — зшивання з оточенням, як зі зразком.
    «Вирівн.» — візерунок від кута документа, інакше — від першого відбитка."""

    def __init__(self, doc: Document, layer_index: int, settings: BrushSettings, pattern,
                 start: tuple[float, float], aligned: bool = True, target=None,
                 selection=None, seed: int | None = None, gray: bool = False) -> None:
        from photonux.core import pattern as pt

        settings = settings.copy()
        settings.color_dynamics = False
        super().__init__(doc, layer_index, (0, 0, 0), settings, selection=selection, seed=seed)
        self.pattern = pattern
        self.target = target
        self.gray = gray
        self.origin = (0.0, 0.0) if aligned else (pt.stroke_origin(start[0], pattern.width),
                                                  pt.stroke_origin(start[1], pattern.height))

    def _source_rect(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        from photonux.core import pattern as pt

        out = pt.sample_u8(self.pattern, x0, y0, x1 - x0, y1 - y0, 1.0, self.origin)
        if self.gray:
            g = pt.mask_gray(out)
            out = out.copy()
            out[..., 0] = out[..., 1] = out[..., 2] = g
            out[..., 3] = np.where(out[..., 3] > 0, 255, 0)
        return out

    def _apply(self, x0: int, y0: int, x1: int, y1: int) -> None:
        alpha = self.coverage[y0:y1, x0:x1] * self.settings.opacity
        src = self._source_rect(x0, y0, x1, y1)
        alpha = alpha * (src[..., 3].astype(np.float32) / 255.0)
        apply_color(self.original[y0:y1, x0:x1], self.layer.pixels[y0:y1, x0:x1],
                    alpha, src[..., :3].astype(np.float32) / 255.0, _mode(self.settings.mode),
                    self.keep_alpha, False)

    def finish(self, name: str):
        self.flush()
        if self.bbox is not None:
            HealStroke._heal(self)
        return super().finish(name)


def pattern_patch_command(doc: Document, index: int, mask: np.ndarray, pattern,
                          transparent: bool = False, name: str = PATCH_NAME,
                          origin: tuple[int, int] = (0, 0)) -> PatchCommand | None:
    """«Латка → Використати візерунок»: виділене лагодимо візерунком (від кута
    документа), зшиваючи з оточенням; «Прозора» — лише фактура візерунка."""
    from photonux.core import pattern as pt

    layer = doc.layers[index]
    H, W = layer.pixels.shape[:2]
    ox, oy = origin
    ys, xs = np.nonzero(mask > 0)
    if ys.size == 0:
        return None
    x0, y0 = max(0, ox + int(xs.min()) - MARGIN), max(0, oy + int(ys.min()) - MARGIN)
    x1, y1 = min(W, ox + int(xs.max()) + 1 + MARGIN), min(H, oy + int(ys.max()) + 1 + MARGIN)
    if x1 <= x0 or y1 <= y0:
        return None
    weight = _crop(mask[..., None].astype(np.float32), x0 - ox, y0 - oy, x1 - x0, y1 - y0,
                   np.zeros((y1 - y0, x1 - x0, 1), np.float32))[..., 0]
    target = layer.pixels[y0:y1, x0:x1, :3].astype(np.float32)
    px = pt.sample_u8(pattern, x0, y0, x1 - x0, y1 - y0)
    source = np.where(px[..., 3:4] > 0, px[..., :3].astype(np.float32), target)
    if transparent:
        source = target + (source - _box_blur(source, 4))
    healed = heal(target, source, weight > 0)
    before = layer.pixels[y0:y1, x0:x1].copy()
    after = before.copy()
    keep_alpha = layer.is_background or layer.lock_transparency
    apply_color(before, after, weight, healed / 255.0, "normal", keep_alpha, False)
    if np.array_equal(before, after):
        return None
    return PatchCommand(name, index, x0, y0, before, after)
