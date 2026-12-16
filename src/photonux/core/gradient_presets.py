"""Набір градієнтів (етап 12а): вибір градієнта на панелі параметрів, у
«Редакторі градієнтів», шарах-заливках, «Карті градієнта» і стилях шару.

Набір за замовчуванням — власний: три загальні градієнти («Основний →
фоновий», «Основний → прозорий», «Чорний, білий») і кілька своїх. Наборів
Adobe («Мідь», «Хром», «Спектр»…) немає. Набір зберігається в налаштуваннях
програми, як «Стилі».
"""

from __future__ import annotations

import json

from PySide6.QtCore import QCoreApplication

from photonux.core import gradient as gr
from photonux.core.i18n import QT_TRANSLATE_NOOP

GRADIENT_NAME = QT_TRANSLATE_NOOP("Gradients", "Custom")

FG = gr.FOREGROUND
BG = gr.BACKGROUND


def _g(name: str, colors, opacities=((0.0, 1.0), (1.0, 1.0))) -> gr.Gradient:
    """colors — (розташування, колір або FG/BG); opacities — (розташування, непрозорість)."""
    stops = []
    for location, color in colors:
        if color in (FG, BG):
            stops.append(gr.ColorStop(location, (0, 0, 0) if color == FG else (255, 255, 255), color))
        else:
            stops.append(gr.ColorStop(location, tuple(color)))
    return gr.Gradient(name, colors=stops,
                       opacities=[gr.OpacityStop(loc, op) for loc, op in opacities])


_DEFAULTS = [
    (QT_TRANSLATE_NOOP("Gradients", "Foreground to Background"),
     [(0.0, FG), (1.0, BG)], None),
    (QT_TRANSLATE_NOOP("Gradients", "Foreground to Transparent"),
     [(0.0, FG), (1.0, FG)], [(0.0, 1.0), (1.0, 0.0)]),
    (QT_TRANSLATE_NOOP("Gradients", "Black, White"),
     [(0.0, (0, 0, 0)), (1.0, (255, 255, 255))], None),
    (QT_TRANSLATE_NOOP("Gradients", "Sepia"),
     [(0.0, (43, 26, 14)), (0.5, (150, 108, 70)), (1.0, (245, 232, 205))], None),
    (QT_TRANSLATE_NOOP("Gradients", "Cool Tone"),
     [(0.0, (16, 30, 66)), (0.55, (70, 128, 182)), (1.0, (222, 238, 250))], None),
    (QT_TRANSLATE_NOOP("Gradients", "Warm Tone"),
     [(0.0, (70, 20, 10)), (0.5, (214, 112, 46)), (1.0, (255, 232, 170))], None),
    (QT_TRANSLATE_NOOP("Gradients", "Vignette"),
     [(0.0, (0, 0, 0)), (1.0, (0, 0, 0))], [(0.0, 0.0), (0.45, 0.0), (1.0, 0.85)]),
    (QT_TRANSLATE_NOOP("Gradients", "Sunset"),
     [(0.0, (46, 18, 84)), (0.35, (196, 56, 90)), (0.7, (250, 146, 60)), (1.0, (255, 226, 120))],
     None),
    (QT_TRANSLATE_NOOP("Gradients", "Sky"),
     [(0.0, (40, 92, 170)), (0.6, (130, 180, 228)), (1.0, (236, 244, 250))], None),
    (QT_TRANSLATE_NOOP("Gradients", "Soft Light Spot"),
     [(0.0, (255, 255, 255)), (1.0, (255, 255, 255))], [(0.0, 0.8), (1.0, 0.0)]),
]


def default_gradients() -> list[gr.Gradient]:
    out = []
    for name, colors, opacities in _DEFAULTS:
        title = QCoreApplication.translate("Gradients", name)
        out.append(_g(title, colors, opacities) if opacities else _g(title, colors))
    return out


class GradientLibrary:
    """Набір градієнтів з повідомленням слухачів про зміни."""

    def __init__(self, gradients: list[gr.Gradient] | None = None) -> None:
        self.gradients = list(gradients) if gradients is not None else default_gradients()
        self._listeners = []

    def add_listener(self, callback) -> None:
        self._listeners.append(callback)

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()

    def default_name(self) -> str:
        return QCoreApplication.translate("Gradients", GRADIENT_NAME)

    def add(self, gradient: gr.Gradient) -> None:
        self.gradients.append(gradient.copy())
        self._notify()

    def remove(self, index: int) -> None:
        del self.gradients[index]
        self._notify()

    def rename(self, index: int, name: str) -> None:
        self.gradients[index].name = name
        self._notify()

    def extend(self, gradients) -> None:
        """«Завантажити градієнти…»: додати з файлу в кінець набору."""
        self.gradients.extend(g.copy() for g in gradients)
        self._notify()

    def replace(self, gradients) -> None:
        """«Замінити градієнти…»: набір — лише градієнти з файлу."""
        self.gradients = [g.copy() for g in gradients]
        self._notify()

    def reset(self) -> None:
        """«Відновити градієнти»: набір за замовчуванням."""
        self.gradients = default_gradients()
        self._notify()

    def to_json(self) -> str:
        return json.dumps([g.to_dict() for g in self.gradients], ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "GradientLibrary":
        return cls([gr.Gradient.from_dict(item) for item in json.loads(text)])
