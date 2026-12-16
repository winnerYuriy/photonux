"""Інструмент «Градієнт» (G), як у CS5.

Перетягування від початку до кінця заливає шар (або виділення) градієнтом
вибраного типу з «Режимом», «Непрозорістю», «Інверсією», «Дизерингом» і
«Прозорістю». Працює на шарі, на масці шару й у «Швидкій масці» (тоді
кольори градієнта стають сірими). Один крок «Історії» — «Градієнт»; після
нього працює «Ослабити…».
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from photonux.core import gradient as gr
from photonux.core.commands import PatchCommand
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.paint import apply_color

STEP_NAME = QT_TRANSLATE_NOOP("Commands", "Gradient")


@dataclass
class GradientToolSettings:
    """Панель параметрів інструмента (значення за замовчуванням — як у CS5)."""
    gradient: gr.Gradient = field(default_factory=gr.foreground_to_background)
    kind: str = gr.LINEAR
    mode: str = "normal"
    opacity: float = 1.0
    reverse: bool = False
    dither: bool = True
    transparency: bool = True


def gradient_patch(doc, layer_index: int, start, end, settings: GradientToolSettings,
                   foreground=(0, 0, 0), background=(255, 255, 255), gray: bool = False,
                   name: str = STEP_NAME) -> PatchCommand | None:
    """Крок «Історії» для перетягування від start до end (ще не виконаний).

    Заливається все виділення (або весь шар). gray — малюємо по масці:
    кольори градієнта переводяться в сірі."""
    layer = doc.layers[layer_index]
    selection = doc.selection
    if selection is None:
        x0, y0, w, h = 0, 0, doc.width, doc.height
        coverage = None
    else:
        x0, y0, w, h = selection.bounds()
        if w <= 0 or h <= 0:
            return None
        coverage = selection.crop(x0, y0, x0 + w, y0 + h)
    t = gr.positions(settings.kind, start, end, x0, y0, w, h)
    rgb, alpha = gr.render(settings.gradient, t, x0, y0, settings.reverse, False,
                           settings.transparency, foreground, background)
    if gray:
        luma = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
        rgb = np.repeat(luma[..., None], 3, axis=2)
    if settings.dither:
        rgb = np.clip(rgb + gr.dither_noise(x0, y0, w, h)[..., None] / np.float32(255.0), 0, 1)
    strength = alpha * np.float32(settings.opacity)
    if coverage is not None:
        strength = strength * coverage
    if not strength.any():
        return None
    before = layer.pixels[y0:y0 + h, x0:x0 + w].copy()
    after = np.empty_like(before)
    keep_alpha = layer.is_background or layer.lock_transparency
    apply_color(before, after, strength.astype(np.float32), rgb.astype(np.float32),
                settings.mode, keep_alpha)
    return PatchCommand(name, layer_index, int(x0), int(y0), before, after)
