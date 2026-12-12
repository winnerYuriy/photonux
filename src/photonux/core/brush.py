"""Пензель, олівець і гумка: мазок по шару.

Як у CS5:
- «Непрозорість» обмежує, наскільки сильно мазок може покрити шар за один
  раз, скільки б разів пензель не проходив по тому самому місцю;
- «Натиск» (Flow) — скільки фарби додає кожен відбиток пензля: повільний
  мазок або повторний прохід у межах мазка накопичують фарбу до межі
  непрозорості.
Тому мазок зберігає «маску покриття» (0..1) і щоразу накладає колір на
початкові пікселі шару з прозорістю маска × непрозорість.

Відбитки ставляться вздовж руху миші з кроком 25% від розміру (як у CS5).
Наприкінці мазок перетворюється на PatchCommand — в історії зберігається
лише змінений прямокутник.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from photonux.core.commands import PatchCommand
from photonux.core.document import Document
from photonux.core.paint import apply_color

MAX_SIZE = 2500     # найбільший розмір пензля, пікселів (як у CS5)
SPACING = 0.25      # крок між відбитками — частка розміру

Rect = tuple[int, int, int, int]  # x, y, ширина, висота


@dataclass
class BrushSettings:
    """Параметри пензля з панелі параметрів.

    size     — діаметр у пікселях;
    hardness — жорсткість 0..1 (1 — чіткий край, 0 — дуже м'який);
    opacity  — непрозорість 0..1; flow — натиск 0..1;
    mode     — режим накладання (ключ із core.blend);
    pencil   — олівець: край без згладжування;
    block    — гумка в режимі «Блок»: квадрат без згладжування.
    """

    size: int = 13
    hardness: float = 1.0
    opacity: float = 1.0
    flow: float = 1.0
    mode: str = "normal"
    pencil: bool = False
    block: bool = False


def _dab_alpha(size: float, hardness: float, cx: float, cy: float,
               x0: int, y0: int, w: int, h: int, pencil: bool = False,
               block: bool = False) -> np.ndarray:
    """Покриття одного відбитка з центром (cx, cy) у прямокутнику (x0, y0, w, h)."""
    ys = np.arange(y0, y0 + h, dtype=np.float32) + 0.5 - cy
    xs = np.arange(x0, x0 + w, dtype=np.float32) + 0.5 - cx
    radius = size / 2
    if block:
        inside = (np.abs(ys)[:, None] <= radius) & (np.abs(xs)[None, :] <= radius)
        return inside.astype(np.float32)
    dist = np.sqrt(ys[:, None] ** 2 + xs[None, :] ** 2)
    if pencil:
        return (dist <= max(radius, 0.5)).astype(np.float32)
    if hardness >= 1.0 or radius <= 1.0:
        # Чіткий край, згладжений на один піксель
        return np.clip(radius - dist + 0.5, 0.0, 1.0)
    d = dist / radius
    t = np.clip((d - hardness) / (1.0 - hardness), 0.0, 1.0)
    return (1.0 - t * t * (3.0 - 2.0 * t)).astype(np.float32)  # плавний спад


def brush_tip(size: int, hardness: float, pencil: bool = False) -> np.ndarray:
    """Відбиток пензля size × size (для перевірок і курсора)."""
    return _dab_alpha(size, hardness, size / 2, size / 2, 0, 0, size, size, pencil)


class Stroke:
    """Один мазок від натискання до відпускання кнопки миші."""

    def __init__(self, doc: Document, layer_index: int, color: tuple[int, int, int],
                 settings: BrushSettings, erase: bool = False,
                 background_color: tuple[int, int, int] = (255, 255, 255),
                 selection=None) -> None:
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
        self.selection = selection
        self.original = self.layer.pixels.copy()
        h, w = self.layer.pixels.shape[:2]
        self.coverage = np.zeros((h, w), np.float32)
        self.bbox: list[int] | None = None   # x0, y0, x1, y1 зміненої ділянки
        self.last: tuple[float, float] | None = None
        self._leftover = 0.0

    @staticmethod
    def blocked_reason(doc: Document, layer_index: int) -> str | None:
        """Чому не можна малювати на шарі: "locked", "hidden" або None."""
        layer = doc.layers[layer_index]
        if layer.lock_all:
            return "locked"
        if not layer.visible:
            return "hidden"
        return None

    # --- відбитки ----------------------------------------------------------

    def _spacing(self) -> float:
        return max(1.0, self.settings.size * SPACING)

    def dab_to(self, x: float, y: float) -> Rect | None:
        """Продовжити мазок до точки (x, y). Повертає змінений прямокутник."""
        points = []
        if self.last is None:
            points.append((x, y))
        else:
            lx, ly = self.last
            dist = math.hypot(x - lx, y - ly)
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
            rect = self._dab(px, py)
            if rect is not None:
                changed = rect if changed is None else _union(changed, rect)
        return changed

    def _dab(self, cx: float, cy: float) -> Rect | None:
        s = self.settings
        h, w = self.coverage.shape
        r = s.size / 2 + 1
        x0, y0 = max(0, int(math.floor(cx - r))), max(0, int(math.floor(cy - r)))
        x1, y1 = min(w, int(math.ceil(cx + r))), min(h, int(math.ceil(cy + r)))
        if x1 <= x0 or y1 <= y0:
            return None
        if s.pencil or s.block:
            # Без згладжування центр «прилипає» до пікселя (непарний розмір — до центру
            # пікселя, парний — до кута), щоб 1-піксельний олівець малював піксель під курсором
            snap = 0.5 if s.size % 2 else 0.0
            cx, cy = math.floor(cx) + snap, math.floor(cy) + snap
        alpha = _dab_alpha(s.size, s.hardness, cx, cy, x0, y0, x1 - x0, y1 - y0,
                           s.pencil, s.block)
        if self.selection is not None:
            # Малюємо лише у виділенні (з урахуванням розтушовки)
            alpha = alpha * self.selection.crop(x0, y0, x1, y1)
        cov = self.coverage[y0:y1, x0:x1]
        cov += alpha * s.flow * (1.0 - cov)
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
        apply_color(self.original[y0:y1, x0:x1], self.layer.pixels[y0:y1, x0:x1],
                    self.coverage[y0:y1, x0:x1] * self.settings.opacity, self.color,
                    self.settings.mode, self.keep_alpha, self.erase)

    # --- завершення --------------------------------------------------------

    def changed_rect(self) -> Rect | None:
        if self.bbox is None:
            return None
        x0, y0, x1, y1 = self.bbox
        return x0, y0, x1 - x0, y1 - y0

    def finish(self, name: str) -> PatchCommand | None:
        """Крок історії для мазка (None — мазок нічого не змінив)."""
        if self.bbox is None:
            return None
        x0, y0, x1, y1 = self.bbox
        before = self.original[y0:y1, x0:x1].copy()
        after = self.layer.pixels[y0:y1, x0:x1].copy()
        self.original = None  # звільнити пам'ять
        self.coverage = None
        return PatchCommand(name, self.index, x0, y0, before, after)


def _union(a: Rect, b: Rect) -> Rect:
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1, y1 = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
    return x0, y0, x1 - x0, y1 - y0
