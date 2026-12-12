"""Шар зображення."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Layer:
    """Один шар.

    pixels     — масив висота × ширина × 4 (R, G, B, A), 8 біт на канал;
    opacity    — непрозорість від 0.0 до 1.0;
    blend_mode — режим накладання (поки працює лише "normal", інші — етап 3).
    """

    name: str
    pixels: np.ndarray
    visible: bool = True
    opacity: float = 1.0
    blend_mode: str = "normal"

    @property
    def width(self) -> int:
        return self.pixels.shape[1]

    @property
    def height(self) -> int:
        return self.pixels.shape[0]

    def copy(self) -> "Layer":
        return Layer(self.name, self.pixels.copy(), self.visible, self.opacity, self.blend_mode)
