"""«Карта градієнта» (етап 12а), як у CS5: корекція й коригувальний шар.

Яскравість пікселя (0,3 R + 0,59 G + 0,11 B) вибирає колір з градієнта:
темне — лівий край, світле — правий. Прозорість градієнта не діє.
«Дизеринг» додає шум ±0,5 рівня (матриця Баєра 4 × 4 від лівого верхнього
кута шматка — шматки зведення завжди починаються з кратних 4 пікселів),
«Інверсія» перевертає градієнт. Правила взято з Imagine (src/core/adjust.cpp,
MIT; див. THIRD_PARTY.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from photonux.core import gradient as gr
from photonux.core.i18n import QT_TRANSLATE_NOOP

NAME = QT_TRANSLATE_NOOP("Commands", "Gradient Map")

_BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]],
                   np.float32) + 0.5) / 16 - 0.5


def _black_white() -> gr.Gradient:
    return gr.two_color("", (0, 0, 0), (255, 255, 255))


@dataclass
class GradientMap:
    gradient: gr.Gradient = field(default_factory=_black_white)
    dither: bool = False
    reverse: bool = False

    def copy(self) -> "GradientMap":
        return GradientMap(self.gradient.copy(), self.dither, self.reverse)

    def is_identity(self) -> bool:
        return False

    def table(self) -> np.ndarray:
        """256 кольорів (float32 0..1) для яскравостей 0..255."""
        rgb_t, a_t = gr.table(self.gradient, size=gr.TABLE_SIZE)
        rgb, _ = gr.lookup(rgb_t, a_t, np.linspace(0, 1, 256), self.reverse)
        return rgb.astype(np.float32)

    def apply(self, rgba: np.ndarray) -> np.ndarray:
        """Пікселі RGBA (uint8) → RGBA з кольорами градієнта; прозорість та сама."""
        table = self.table() * 255.0
        rgb = rgba[..., :3].astype(np.float32)
        lum = np.clip(np.rint(rgb[..., 0] * 0.3 + rgb[..., 1] * 0.59 + rgb[..., 2] * 0.11),
                      0, 255).astype(np.intp)
        out = np.empty_like(rgba)
        mapped = table[lum]
        if self.dither:
            h, w = lum.shape
            noise = np.tile(_BAYER, (h // 4 + 1, w // 4 + 1))[:h, :w]
            mapped = mapped + noise[..., None]
        out[..., :3] = np.clip(np.rint(mapped), 0, 255)
        out[..., 3] = rgba[..., 3]
        return out

    def to_dict(self) -> dict:
        return {"gradient": self.gradient.to_dict(), "dither": self.dither,
                "reverse": self.reverse}

    @classmethod
    def from_dict(cls, data: dict) -> "GradientMap":
        return cls(gr.Gradient.from_dict(data.get("gradient", {})), bool(data.get("dither")),
                   bool(data.get("reverse")))
