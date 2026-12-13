"""Пензель, олівець і гумка: мазок по шару.

Як у CS5:
- «Непрозорість» обмежує, наскільки сильно мазок може покрити шар за один
  раз, скільки б разів пензель не проходив по тому самому місцю;
- «Натиск» (Flow) — скільки фарби додає кожен відбиток пензля: повільний
  мазок або повторний прохід у межах мазка накопичують фарбу до межі
  непрозорості.
Тому мазок зберігає «маску покриття» (0..1) і щоразу накладає колір на
початкові пікселі шару з прозорістю маска × непрозорість.

Відбитки ставляться вздовж руху миші з кроком «Інтервал» (25% розміру за
замовчуванням, як у CS5). Параметри палітри «Пензель» (форма відбитка,
динаміка форми, розсіювання, динаміка кольору, інша динаміка, шум, вологі
краї, аерограф, згладжування) — у BrushSettings.
Наприкінці мазок перетворюється на PatchCommand — в історії зберігається
лише змінений прямокутник.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, fields

import numpy as np

from photonux.core.color_models import hsb_to_rgb, rgb_to_hsb
from photonux.core.commands import PatchCommand
from photonux.core.document import Document
from photonux.core.paint import apply_color

MAX_SIZE = 2500     # найбільший розмір пензля, пікселів (як у CS5)
SPACING = 0.25      # крок між відбитками за замовчуванням — частка розміру

Rect = tuple[int, int, int, int]  # x, y, ширина, висота

# «Керування» в палітрі «Пензель». Натиск і нахил пера — для планшета, поки немає.
CONTROLS = ("off", "fade")
ANGLE_CONTROLS = ("off", "initial_direction", "direction")


@dataclass
class Dynamic:
    """Коливання з «Керуванням»: jitter 0..1, control "off"/"fade" (для кута —
    "off", "initial_direction", "direction"),
    steps — кроки згасання, minimum 0..1 — мінімальний діаметр чи форма."""

    jitter: float = 0.0
    control: str = "off"
    steps: int = 25
    minimum: float = 0.0


@dataclass
class BrushSettings:
    """Параметри пензля з панелі параметрів і палітри «Пензель».

    size     — діаметр у пікселях;
    hardness — жорсткість 0..1 (1 — чіткий край, 0 — дуже м'який);
    opacity  — непрозорість 0..1; flow — натиск 0..1;
    mode     — режим накладання (ключ із core.blend);
    pencil   — олівець: край без згладжування;
    block    — гумка в режимі «Блок»: квадрат без згладжування.
    Решта — палітра «Пензель»: angle (градуси), roundness (форма 0..1),
    spacing (інтервал, частка розміру), розділи динаміки та прапорці.
    """

    size: int = 13
    hardness: float = 1.0
    opacity: float = 1.0
    flow: float = 1.0
    mode: str = "normal"
    pencil: bool = False
    block: bool = False
    # Форма відбитка
    angle: float = 0.0
    roundness: float = 1.0
    spacing: float = SPACING
    spacing_on: bool = True
    flip_x: bool = False
    flip_y: bool = False
    # Динаміка форми
    shape_dynamics: bool = False
    size_dynamic: Dynamic = field(default_factory=Dynamic)
    angle_dynamic: Dynamic = field(default_factory=Dynamic)
    roundness_dynamic: Dynamic = field(default_factory=Dynamic)
    # Розсіювання
    scattering: bool = False
    scatter: float = 0.0          # 0..10 (до 1000% розміру)
    both_axes: bool = False
    count: int = 1
    count_jitter: float = 0.0
    # Динаміка кольору
    color_dynamics: bool = False
    fg_bg_jitter: float = 0.0
    hue_jitter: float = 0.0
    saturation_jitter: float = 0.0
    brightness_jitter: float = 0.0
    purity: float = 0.0           # -1..1
    # Інша динаміка
    other_dynamics: bool = False
    opacity_dynamic: Dynamic = field(default_factory=Dynamic)
    flow_dynamic: Dynamic = field(default_factory=Dynamic)
    # Прапорці
    noise: bool = False
    wet_edges: bool = False
    airbrush: bool = False
    smoothing: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "BrushSettings":
        """Відновити з словника; невідомі ключі пропускаються, відсутні — за замовчуванням."""
        known = {f.name: f for f in fields(cls)}
        values = {}
        for key, value in data.items():
            if key not in known:
                continue
            if key.endswith("_dynamic") and isinstance(value, dict):
                value = Dynamic(**{k: v for k, v in value.items()
                                   if k in Dynamic.__dataclass_fields__})
            values[key] = value
        return cls(**values)

    def copy(self) -> "BrushSettings":
        return BrushSettings.from_dict(self.to_dict())

    def copy_from(self, other: "BrushSettings") -> None:
        """Взяти всі параметри з іншого (вибір набору пензля), крім режиму й непрозорості,
        натиску та олівця — їх набір не змінює, як у CS5."""
        keep = {"mode": self.mode, "opacity": self.opacity, "flow": self.flow,
                "pencil": self.pencil, "block": self.block}
        source = other.copy()
        for f in fields(self):
            setattr(self, f.name, getattr(source, f.name))
        for key, value in keep.items():
            setattr(self, key, value)


def _dab_shape(size: float, hardness: float, cx: float, cy: float,
               x0: int, y0: int, w: int, h: int, pencil: bool = False,
               block: bool = False, angle: float = 0.0, roundness: float = 1.0):
    """Покриття одного відбитка з центром (cx, cy) у прямокутнику (x0, y0, w, h)
    і відносна відстань від центру (0 — центр, 1 — край)."""
    ys = np.arange(y0, y0 + h, dtype=np.float32) + 0.5 - cy
    xs = np.arange(x0, x0 + w, dtype=np.float32) + 0.5 - cx
    radius = size / 2
    if block:
        inside = (np.abs(ys)[:, None] <= radius) & (np.abs(xs)[None, :] <= radius)
        return inside.astype(np.float32), None
    if roundness >= 1.0:
        dist = np.sqrt(ys[:, None] ** 2 + xs[None, :] ** 2)
    else:
        # Еліпс: вісь під кутом angle (проти годинникової стрілки, як у CS5),
        # поперечна вісь стиснута до roundness
        a = math.radians(angle)
        u = xs[None, :] * math.cos(a) - ys[:, None] * math.sin(a)
        v = xs[None, :] * math.sin(a) + ys[:, None] * math.cos(a)
        dist = np.sqrt(u ** 2 + (v / max(roundness, 0.01)) ** 2)
    rel = dist / max(radius, 1e-6)
    if pencil:
        return (dist <= max(radius, 0.5)).astype(np.float32), rel
    if hardness >= 1.0 or radius <= 1.0:
        # Чіткий край, згладжений на один піксель
        return np.clip(radius - dist + 0.5, 0.0, 1.0).astype(np.float32), rel
    t = np.clip((rel - hardness) / (1.0 - hardness), 0.0, 1.0)
    return (1.0 - t * t * (3.0 - 2.0 * t)).astype(np.float32), rel  # плавний спад


def _dab_alpha(size: float, hardness: float, cx: float, cy: float,
               x0: int, y0: int, w: int, h: int, pencil: bool = False,
               block: bool = False, angle: float = 0.0, roundness: float = 1.0) -> np.ndarray:
    return _dab_shape(size, hardness, cx, cy, x0, y0, w, h, pencil, block, angle,
                      roundness)[0]


def brush_tip(size: int, hardness: float, pencil: bool = False, angle: float = 0.0,
              roundness: float = 1.0) -> np.ndarray:
    """Відбиток пензля size × size (для перевірок, курсора й мініатюр)."""
    return _dab_alpha(size, hardness, size / 2, size / 2, 0, 0, size, size, pencil,
                      angle=angle, roundness=roundness)


def effective_angle(s: BrushSettings) -> float:
    """Кут з урахуванням «Відбити по X / по Y» (для еліпса відбиття = дзеркальний кут)."""
    return -s.angle if s.flip_x != s.flip_y else s.angle


def _fade(dyn: Dynamic, n: int) -> float:
    if dyn.control == "fade":
        return max(0.0, 1.0 - n / max(1, dyn.steps))
    return 1.0


class Stroke:
    """Один мазок від натискання до відпускання кнопки миші."""

    def __init__(self, doc: Document, layer_index: int, color: tuple[int, int, int],
                 settings: BrushSettings, erase: bool = False,
                 background_color: tuple[int, int, int] = (255, 255, 255),
                 selection=None, seed: int | None = None) -> None:
        self.doc = doc
        self.index = layer_index
        self.layer = doc.layers[layer_index]
        self.settings = settings
        # Гумка на «Фоні» чи шарі з закріпленою прозорістю малює фоновим кольором
        keep_alpha = self.layer.is_background or self.layer.lock_transparency
        self.erase = erase and not keep_alpha
        if erase and keep_alpha:
            color = background_color
        self.keep_alpha = keep_alpha
        self.color = np.array(color, np.float32) / 255.0
        self.background = np.array(background_color, np.float32) / 255.0
        self.selection = selection
        self.original = self.layer.pixels.copy()
        h, w = self.layer.pixels.shape[:2]
        self.coverage = np.zeros((h, w), np.float32)
        # Колір кожного пікселя мазка — лише з «Динамікою кольору»
        self.paint: np.ndarray | None = None
        if settings.color_dynamics and not self.erase:
            # Нулі виділяються миттєво; перший відбиток у пікселі однаково
            # повністю задає його колір (вага = 1, бо покриття ще 0)
            self.paint = np.zeros((h, w, 3), np.float16)
        # «Вологі краї»: найменша відносна відстань до центру відбитка
        self.wet: np.ndarray | None = None
        if settings.wet_edges and not (settings.pencil or settings.block):
            self.wet = np.ones((h, w), np.float32)
        self.rng = np.random.default_rng(seed)
        self.bbox: list[int] | None = None   # x0, y0, x1, y1 зміненої ділянки
        self.last: tuple[float, float] | None = None
        self._leftover = 0.0
        self._count = 0                      # кількість відбитків (для «Згасання»)
        self._direction = 0.0                # напрям руху, градуси
        self._initial_direction: float | None = None
        self._raw: list[tuple[float, float]] = []   # точки миші для «Згладжування»

    @staticmethod
    def blocked_reason(doc: Document, layer_index: int) -> str | None:
        """Чому не можна малювати на шарі: "locked", "hidden", "not_editable" або None."""
        from photonux.core import groups as gr

        layer = doc.layers[layer_index]
        if gr.is_locked(doc.layers, layer_index):
            return "locked"
        if not gr.is_shown(doc.layers, layer_index):
            return "hidden"
        if not layer.has_pixels and not (layer.mask is not None and layer.edit_mask):
            return "not_editable"   # коригувальний шар без маски: малювати нікуди
        return None

    # --- відбитки ----------------------------------------------------------

    def _spacing(self) -> float:
        return max(1.0, self.settings.size * self.settings.spacing)

    def dab_to(self, x: float, y: float) -> Rect | None:
        """Продовжити мазок до точки (x, y). Повертає змінений прямокутник."""
        if not self.settings.smoothing:
            return self._line_to(x, y)
        # «Згладжування»: квадратична крива через середини між точками миші
        self._raw.append((x, y))
        if len(self._raw) == 1:
            return self._line_to(x, y)
        if len(self._raw) == 2:
            return None
        p0, p1, p2 = self._raw[-3:]
        m0 = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
        m1 = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
        if len(self._raw) == 3:
            changed = self._line_to(*m0)
        else:
            changed = None
        steps = max(2, int(math.hypot(p2[0] - p0[0], p2[1] - p0[1]) / 2))
        for i in range(1, steps + 1):
            t = i / steps
            bx = (1 - t) ** 2 * m0[0] + 2 * (1 - t) * t * p1[0] + t * t * m1[0]
            by = (1 - t) ** 2 * m0[1] + 2 * (1 - t) * t * p1[1] + t * t * m1[1]
            changed = _union_opt(changed, self._line_to(bx, by))
        return changed

    def flush(self) -> Rect | None:
        """Довести згладжений мазок до останньої точки миші (перед finish)."""
        if self.settings.smoothing and len(self._raw) >= 2:
            raw, self._raw = self._raw, []
            return self._line_to(*raw[-1])
        return None

    def airbrush_tick(self) -> Rect | None:
        """«Аерограф»: поки кнопка натиснута, фарба накопичується на місці."""
        if self.last is None:
            return None
        return self._dab_at(*self.last)

    def _line_to(self, x: float, y: float) -> Rect | None:
        points = []
        if self.last is None:
            points.append((x, y))
        else:
            lx, ly = self.last
            dist = math.hypot(x - lx, y - ly)
            if dist > 0:
                self._direction = math.degrees(math.atan2(-(y - ly), x - lx))
                if self._initial_direction is None:
                    self._initial_direction = self._direction
            if not self.settings.spacing_on:
                # Без «Інтервалу» відбиток — лише в точках миші (залежить від швидкості)
                if dist > 0:
                    points.append((x, y))
            else:
                step = self._spacing()
                pos = step - self._leftover
                if dist == 0 and self._leftover == 0:
                    points.append((x, y))  # повторне натискання на тому самому місці
                while pos <= dist:
                    t = pos / dist
                    points.append((lx + (x - lx) * t, ly + (y - ly) * t))
                    pos += step
                self._leftover = dist - (pos - step) if dist else 0.0
        self.last = (x, y)
        changed = None
        for px, py in points:
            changed = _union_opt(changed, self._dab_at(px, py))
        return changed

    def _dab_at(self, cx: float, cy: float) -> Rect | None:
        """Один крок мазка: відбиток (або кілька — з «Розсіюванням») з динамікою."""
        s = self.settings
        n = self._count
        self._count += 1
        copies = 1
        if s.scattering:
            copies = max(1, s.count - int(round(s.count_jitter * self.rng.random() * s.count)))
        changed = None
        for _ in range(copies):
            x, y = cx, cy
            if s.scattering and s.scatter > 0:
                # Розсіювання поперек напрямку руху (і вздовж — «Обидві осі»)
                a = math.radians(self._direction)
                spread = s.scatter * s.size
                off = (self.rng.random() * 2 - 1) * spread
                x += -math.sin(a) * off
                y += -math.cos(a) * off
                if s.both_axes:
                    off = (self.rng.random() * 2 - 1) * spread
                    x += math.cos(a) * off
                    y -= math.sin(a) * off
            changed = _union_opt(changed, self._dab(x, y, n))
        return changed

    def _dab_params(self, n: int):
        """Розмір, кут, форма, сила і колір відбитка номер n."""
        s = self.settings
        size, angle, roundness = float(s.size), effective_angle(s), s.roundness
        strength = s.flow
        if s.shape_dynamics:
            d = s.size_dynamic
            k = _fade(d, n) * (1.0 - d.jitter * self.rng.random())
            if d.jitter > 0 or d.control != "off":
                k = max(d.minimum, k)
            size *= k
            d = s.angle_dynamic
            if d.control == "initial_direction" and self._initial_direction is not None:
                angle += self._initial_direction
            elif d.control == "direction":
                angle += self._direction
            angle += (self.rng.random() * 2 - 1) * d.jitter * 180.0
            d = s.roundness_dynamic
            k = _fade(d, n) * (1.0 - d.jitter * self.rng.random())
            if d.jitter > 0 or d.control != "off":
                k = max(d.minimum, k)
            roundness *= k
        if s.other_dynamics:
            d = s.flow_dynamic
            strength *= _fade(d, n) * (1.0 - d.jitter * self.rng.random())
            d = s.opacity_dynamic
            strength *= _fade(d, n) * (1.0 - d.jitter * self.rng.random())
        color = None
        if self.paint is not None:
            color = self._dab_color()
        return size, angle, max(0.01, roundness), strength, color

    def _dab_color(self) -> np.ndarray:
        """«Динаміка кольору»: колір одного відбитка."""
        s = self.settings
        rgb = self.color.astype(np.float64)
        if s.fg_bg_jitter > 0:
            t = self.rng.random() * s.fg_bg_jitter
            rgb = rgb + (self.background - rgb) * t
        h, sat, v = rgb_to_hsb(tuple(rgb * 255.0))
        h += (self.rng.random() * 2 - 1) * s.hue_jitter * 180.0
        sat += (self.rng.random() * 2 - 1) * s.saturation_jitter * 100.0
        v += (self.rng.random() * 2 - 1) * s.brightness_jitter * 100.0
        if s.purity > 0:
            sat += s.purity * (100.0 - sat)
        elif s.purity < 0:
            sat *= 1.0 + s.purity
        sat, v = min(100.0, max(0.0, sat)), min(100.0, max(0.0, v))
        return np.array(hsb_to_rgb((h, sat, v)), np.float32) / 255.0

    def _dab(self, cx: float, cy: float, n: int = 0) -> Rect | None:
        s = self.settings
        size, angle, roundness, strength, color = self._dab_params(n)
        if size < 0.5 or strength <= 0:
            return None
        h, w = self.coverage.shape
        r = size / 2 + 1
        x0, y0 = max(0, int(math.floor(cx - r))), max(0, int(math.floor(cy - r)))
        x1, y1 = min(w, int(math.ceil(cx + r))), min(h, int(math.ceil(cy + r)))
        if x1 <= x0 or y1 <= y0:
            return None
        if s.pencil or s.block:
            # Без згладжування центр «прилипає» до пікселя (непарний розмір — до центру
            # пікселя, парний — до кута), щоб 1-піксельний олівець малював піксель під курсором
            snap = 0.5 if int(round(size)) % 2 else 0.0
            cx, cy = math.floor(cx) + snap, math.floor(cy) + snap
        alpha, rel = _dab_shape(size, s.hardness, cx, cy, x0, y0, x1 - x0, y1 - y0,
                                s.pencil, s.block, angle, roundness)
        if s.noise and not (s.pencil or s.block):
            # «Шум»: зерно на м'яких краях відбитка
            soft = alpha < 1.0
            grain = self.rng.random(alpha.shape, dtype=np.float32) * 2.0
            alpha = np.where(soft, np.clip(alpha * grain, 0.0, 1.0), alpha)
        if self.selection is not None:
            # Малюємо лише у виділенні (з урахуванням розтушовки)
            alpha = alpha * self.selection.crop(x0, y0, x1, y1)
        cov = self.coverage[y0:y1, x0:x1]
        add = alpha * strength * (1.0 - cov)
        if color is not None:
            # Новий колір змішується з тим, що вже є в мазку, пропорційно доданій фарбі
            paint = self.paint[y0:y1, x0:x1]
            weight = np.where(cov + add > 0, add / np.maximum(cov + add, 1e-6), 0.0)
            paint += ((color - paint.astype(np.float32)) * weight[..., None]).astype(np.float16)
        cov += add
        if self.wet is not None and rel is not None:
            wet = self.wet[y0:y1, x0:x1]
            np.minimum(wet, np.where(alpha > 0, rel, 1.0), out=wet)
        self._apply(x0, y0, x1, y1)
        if self.bbox is None:
            self.bbox = [x0, y0, x1, y1]
        else:
            b = self.bbox
            self.bbox = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
        self.layer.touch((x0, y0, x1 - x0, y1 - y0))
        return x0, y0, x1 - x0, y1 - y0

    def _apply(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """Перерахувати пікселі шару в прямокутнику з початкових і маски покриття."""
        alpha = self.coverage[y0:y1, x0:x1] * self.settings.opacity
        if self.wet is not None:
            # «Вологі краї»: усередині мазка фарби вдвічі менше, до країв — більше
            d = np.clip(self.wet[y0:y1, x0:x1], 0.0, 1.0)
            alpha = alpha * (0.5 + 0.5 * d * d)
        color = self.color if self.paint is None else \
            self.paint[y0:y1, x0:x1].astype(np.float32)
        apply_color(self.original[y0:y1, x0:x1], self.layer.pixels[y0:y1, x0:x1],
                    alpha, color, self.settings.mode, self.keep_alpha, self.erase)

    # --- завершення --------------------------------------------------------

    def changed_rect(self) -> Rect | None:
        if self.bbox is None:
            return None
        x0, y0, x1, y1 = self.bbox
        return x0, y0, x1 - x0, y1 - y0

    def finish(self, name: str) -> PatchCommand | None:
        """Крок історії для мазка (None — мазок нічого не змінив)."""
        self.flush()
        if self.bbox is None:
            return None
        x0, y0, x1, y1 = self.bbox
        before = self.original[y0:y1, x0:x1].copy()
        after = self.layer.pixels[y0:y1, x0:x1].copy()
        self.original = None  # звільнити пам'ять
        self.coverage = None
        self.paint = None
        self.wet = None
        return PatchCommand(name, self.index, x0, y0, before, after)


def _union(a: Rect, b: Rect) -> Rect:
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1, y1 = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
    return x0, y0, x1 - x0, y1 - y0


def _union_opt(a: Rect | None, b: Rect | None) -> Rect | None:
    if a is None:
        return b
    if b is None:
        return a
    return _union(a, b)
