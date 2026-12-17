"""Шари-заливки (етап 12а): «Шар → Новий шар-заливка → Колір / Градієнт», як у CS5.

Шар-заливка не має власних пікселів, які можна малювати: його вміст — опис
(колір або градієнт з параметрами), а з пікселями працює маска (біла, або з
виділення). Для зведення вміст рахується на все полотно й зберігається в
layer.pixels; після зміни параметрів чи розміру полотна рахується знову.
Візерунок (етап 12б) повторюється від кута документа, зсунутий на «фазу».
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import numpy as np

from photonux.core import gradient as gr
from photonux.core import pattern as pt
from photonux.core.commands import Command
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.layer import Layer
from photonux.core.mask import selection_mask

SOLID = "solid"
GRADIENT = "gradient"
PATTERN = "pattern"

KIND_NAMES = {
    SOLID: QT_TRANSLATE_NOOP("FillLayers", "Color Fill"),
    GRADIENT: QT_TRANSLATE_NOOP("FillLayers", "Gradient Fill"),
    PATTERN: QT_TRANSLATE_NOOP("FillLayers", "Pattern Fill"),
}
NEW_NAMES = {
    SOLID: QT_TRANSLATE_NOOP("Commands", "New Fill Layer"),
    GRADIENT: QT_TRANSLATE_NOOP("Commands", "New Fill Layer"),
    PATTERN: QT_TRANSLATE_NOOP("Commands", "New Fill Layer"),
}
MODIFY_NAMES = {
    SOLID: QT_TRANSLATE_NOOP("Commands", "Modify Color Fill Layer"),
    GRADIENT: QT_TRANSLATE_NOOP("Commands", "Modify Gradient Fill Layer"),
    PATTERN: QT_TRANSLATE_NOOP("Commands", "Modify Pattern Fill Layer"),
}

_stamps = itertools.count(1)


@dataclass
class FillContent:
    """Що заливає шар. Для градієнта — як у вікні «Заливка градієнтом» CS5:
    градієнт, стиль, кут, масштаб, «Інверсія», «Дизеринг», «Вирівняти по шару»
    і зсув центру (перетягування мишею по зображенню, частки полотна).

    Для візерунка — як у вікні «Заливка візерунком» CS5: візерунок, масштаб
    (pattern_scale, 1.0 = 100 %), «Зв'язати з шаром» (link) і зсув плитки
    (phase, пікселі; «Прив'язати до початку» його скидає)."""
    kind: str = SOLID
    color: tuple = (0, 0, 0)
    gradient: gr.Gradient = field(default_factory=gr.foreground_to_background)
    style: str = gr.LINEAR
    angle: float = 90.0
    scale: float = 1.0
    reverse: bool = False
    dither: bool = False
    align: bool = True
    offset: tuple = (0.0, 0.0)
    pattern: pt.Pattern | None = None
    pattern_scale: float = 1.0
    link: bool = True
    phase: tuple = (0.0, 0.0)
    stamp: int = field(default_factory=lambda: next(_stamps), compare=False, repr=False)

    def copy(self) -> "FillContent":
        return FillContent(self.kind, tuple(self.color), self.gradient.copy(), self.style,
                           self.angle, self.scale, self.reverse, self.dither, self.align,
                           tuple(self.offset),
                           None if self.pattern is None else self.pattern.copy(),
                           self.pattern_scale, self.link, tuple(self.phase))

    def render(self, width: int, height: int) -> np.ndarray:
        """Вміст шару на все полотно (uint8 RGBA, непрозорий там, де непрозорий градієнт)."""
        out = np.empty((height, width, 4), np.uint8)
        if self.kind == SOLID:
            out[..., :3] = self.color
            out[..., 3] = 255
            return out
        if self.kind == PATTERN:
            pattern = self.pattern if self.pattern is not None else pt.default_pattern()
            return pt.render(pattern, width, height, self.pattern_scale, tuple(self.phase))
        # Рахуємо смугами, щоб не тримати кілька float-масивів на все полотно
        rgb_t, a_t = gr.table(self.gradient)
        band = max(1, 4_000_000 // max(1, width))
        for y0 in range(0, height, band):
            h = min(band, height - y0)
            t = gr.frame_positions(self.style, self.angle, self.scale, (0, 0, width, height),
                                   0, y0, width, h, self.offset)
            rgb, alpha = gr.lookup(rgb_t, a_t, t, self.reverse)
            values = rgb * np.float32(255.0)
            if self.dither:
                values = values + gr.dither_noise(0, y0, width, h)[..., None]
            out[y0:y0 + h, :, :3] = np.clip(np.rint(values), 0, 255)
            out[y0:y0 + h, :, 3] = np.clip(np.rint(alpha * 255.0), 0, 255)
        return out

    def to_dict(self) -> dict:
        out = {"kind": self.kind, "color": list(self.color),
               "gradient": self.gradient.to_dict(), "style": self.style,
               "angle": self.angle, "scale": self.scale, "reverse": self.reverse,
               "dither": self.dither, "align": self.align, "offset": list(self.offset)}
        if self.kind == PATTERN:
            pattern = self.pattern if self.pattern is not None else pt.default_pattern()
            out.update(pattern=pattern.to_dict(), pattern_scale=self.pattern_scale,
                       link=self.link, phase=list(self.phase))
        return out

    @classmethod
    def from_dict(cls, data: dict) -> "FillContent":
        return cls(str(data.get("kind", SOLID)), tuple(int(v) for v in data.get("color", (0, 0, 0))),
                   gr.Gradient.from_dict(data.get("gradient", {})),
                   str(data.get("style", gr.LINEAR)), float(data.get("angle", 90.0)),
                   float(data.get("scale", 1.0)), bool(data.get("reverse")),
                   bool(data.get("dither")), bool(data.get("align", True)),
                   tuple(float(v) for v in data.get("offset", (0.0, 0.0))),
                   pt.Pattern.from_dict(data["pattern"]) if data.get("pattern") else None,
                   float(data.get("pattern_scale", 1.0)), bool(data.get("link", True)),
                   tuple(float(v) for v in data.get("phase", (0.0, 0.0))))


def refresh(layer: Layer, width: int, height: int) -> None:
    """Перерахувати вміст шару-заливки (новий масив: копії в «Історії» не змінюються)."""
    layer.pixels = layer.fill.render(width, height)
    layer.touch()


def is_fill(layer) -> bool:
    return getattr(layer, "fill", None) is not None


def default_name(doc, kind: str) -> str:
    """Ім'я нового шару, як у CS5: «Заливка градієнтом 1»…"""
    from PySide6.QtCore import QCoreApplication
    title = QCoreApplication.translate("FillLayers", KIND_NAMES[kind])
    number = 1 + sum(1 for layer in doc.layers if is_fill(layer) and layer.fill.kind == kind)
    return f"{title} {number}"


def make_layer(doc, content: FillContent, name: str | None = None, mask=None,
               opacity: float = 1.0, blend_mode: str = "normal") -> Layer:
    """Новий шар-заливка з білою маскою (або маскою з виділення)."""
    layer = Layer(name or default_name(doc, content.kind),
                  content.render(doc.width, doc.height), opacity=opacity, blend_mode=blend_mode)
    layer.fill = content.copy()
    if mask is None:
        layer.mask, layer.mask_default = np.full((doc.height, doc.width), 255, np.uint8), 255
    else:
        layer.mask, layer.mask_default = mask, 0
    layer.edit_mask = True
    return layer


class NewFillLayerCommand(Command):
    """Шар-заливка над вибраним. Якщо є виділення, маска береться з нього,
    а виділення знімається (як у CS5)."""

    def __init__(self, content: FillContent, name: str | None = None, opacity: float = 1.0,
                 blend_mode: str = "normal") -> None:
        self.content = content.copy()
        self.name = NEW_NAMES[content.kind]
        self.layer_name = name
        self.opacity = opacity
        self.blend_mode = blend_mode
        self.layer: Layer | None = None

    def do(self, doc) -> None:
        self.old_active = doc.active
        self.old_selection = doc.selection
        if self.layer is None:
            mask = None
            if doc.selection is not None:
                mask = selection_mask(doc.selection, doc.width, doc.height)
            self.layer = make_layer(doc, self.content, self.layer_name, mask, self.opacity,
                                    self.blend_mode)
        from photonux.core.groups import place_new_layer

        self.old_picked = list(doc.picked)
        place_new_layer(doc, self.layer)
        doc.selection = None

    def undo(self, doc) -> None:
        del doc.layers[doc.active]
        doc.active = self.old_active
        doc.picked = self.old_picked
        doc.selection = self.old_selection

    def memory_bytes(self) -> int:
        return 0 if self.layer is None else int(self.layer.pixels.nbytes)


class ModifyFillCommand(Command):
    """Зміна параметрів шару-заливки (подвійний клік по мініатюрі)."""

    def __init__(self, index: int, before: FillContent, after: FillContent) -> None:
        self.index = index
        self.before = before.copy()
        self.after = after.copy()
        self.name = MODIFY_NAMES[after.kind]

    def _set(self, doc, content: FillContent) -> None:
        layer = doc.layers[self.index]
        layer.fill = content.copy()
        refresh(layer, doc.width, doc.height)

    def do(self, doc) -> None:
        self._set(doc, self.after)

    def undo(self, doc) -> None:
        self._set(doc, self.before)
