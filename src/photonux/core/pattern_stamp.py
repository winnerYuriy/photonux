"""«Візерунковий штамп» (S, етап 12б), як у CS5.

Той самий пензель (core.brush.Stroke): розмір, жорсткість, динаміка, режим,
непрозорість, натиск, аерограф — лише колір кожного пікселя береться з
візерунка, а прозорість візерунка зменшує силу фарби.

- «Вирівн.» увімкнено: візерунок лежить від кута документа, тож мазки
  продовжують один одного без швів;
- «Вирівн.» вимкнено: кожен мазок починає візерунок заново від першого відбитка
  (pattern.stroke_origin, правило з Imagine / PhotoCraft);
- «Імпресіоніст»: кожен відбиток — одним кольором, пікселем візерунка ліворуч
  угорі від центру відбитка (як в Imagine).
"""

from __future__ import annotations

import math

import numpy as np

from photonux.core import pattern as pt
from photonux.core.brush import BrushSettings, Stroke
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.paint import apply_color

PATTERN_STAMP_NAME = QT_TRANSLATE_NOOP("Commands", "Pattern Stamp")


class PatternStroke(Stroke):
    """Мазок «Візерункового штампа»."""

    def __init__(self, doc, layer_index: int, settings: BrushSettings, pattern: pt.Pattern,
                 start: tuple[float, float], aligned: bool = True,
                 impressionist: bool = False, selection=None, seed: int | None = None,
                 gray: bool = False) -> None:
        settings = settings.copy()
        settings.color_dynamics = False   # колір дає візерунок
        super().__init__(doc, layer_index, (0, 0, 0), settings, selection=selection, seed=seed)
        self.pattern = pattern
        self.gray = gray
        self.impressionist = impressionist
        if aligned:
            self.origin = (0.0, 0.0)
        else:
            self.origin = (pt.stroke_origin(start[0], pattern.width),
                           pt.stroke_origin(start[1], pattern.height))
        self._center = (0.0, 0.0)
        if impressionist:
            h, w = self.layer.pixels.shape[:2]
            self.paint = np.zeros((h, w, 3), np.float16)

    def _dab(self, cx: float, cy: float, n: int = 0):
        self._center = (cx, cy)
        return super()._dab(cx, cy, n)

    def _dab_color(self) -> np.ndarray:
        """«Імпресіоніст»: піксель візерунка ліворуч угорі від центру відбитка."""
        cx, cy = self._center
        x = int(math.floor(math.floor(cx) - 0.5 - self.origin[0]))
        y = int(math.floor(math.floor(cy) - 0.5 - self.origin[1]))
        px = self.pattern.pixels[y % self.pattern.height, x % self.pattern.width]
        color = px[:3].astype(np.float32) / 255
        if self.gray:
            g = float(pt.mask_gray(px[None, None, :])[0, 0]) / 255
            color = np.array([g, g, g], np.float32)
        return color

    def _apply(self, x0: int, y0: int, x1: int, y1: int) -> None:
        alpha = self.coverage[y0:y1, x0:x1] * self.settings.opacity
        if self.wet is not None:
            d = np.clip(self.wet[y0:y1, x0:x1], 0.0, 1.0)
            alpha = alpha * (0.5 + 0.5 * d * d)
        if self.paint is not None:
            color = self.paint[y0:y1, x0:x1].astype(np.float32)
        else:
            px = pt.sample(self.pattern, x0, y0, x1 - x0, y1 - y0, 1.0, self.origin)
            if self.gray:
                g = pt.mask_gray(np.clip(np.rint(px * 255), 0, 255).astype(np.uint8))
                color = np.repeat((g.astype(np.float32) / 255)[..., None], 3, axis=2)
                alpha = alpha * (px[..., 3] > 0)
            else:
                color = px[..., :3]
                alpha = alpha * px[..., 3]
        apply_color(self.original[y0:y1, x0:x1], self.layer.pixels[y0:y1, x0:x1],
                    alpha, color, self.settings.mode, self.keep_alpha, False)
