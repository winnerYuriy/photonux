"""Діалог «Карта градієнта», як у CS5: «Градієнт для відтінків сірого»
(зразок із вибором і «Редактором градієнтів»), «Параметри градієнта»:
«Дизеринг», «Інверсія»; праворуч «Так», «Скасувати», «Перегляд».
Той самий діалог вбудовується в палітру «Коригування»."""

from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import QCheckBox, QGroupBox, QVBoxLayout

from photonux.core import adjust as aj
from photonux.core import gradient as gr
from photonux.core import gradient_map as gm
from photonux.core.render import Preview
from photonux.ui.adjust_dialog import AdjustDialog
from photonux.ui.gradient_widgets import GradientPicker


def resolved(gradient: gr.Gradient, colors) -> gr.Gradient:
    """Точки «основний» / «фоновий» → звичайні кольори (як CS5 при застосуванні)."""
    fg, bg = colors() if callable(colors) else colors
    out = gradient.copy()
    for stop in out.colors:
        if stop.kind != gr.USER:
            stop.color = tuple(fg if stop.kind == gr.FOREGROUND else bg)
            stop.kind = gr.USER
    return out


class GradientMapDialog(AdjustDialog):
    kind = "gradient_map"
    name = gm.NAME

    def __init__(self, window, canvas, settings: gm.GradientMap | None = None,
                 layer=None, parent=None) -> None:
        if settings is None:
            settings = gm.GradientMap(resolved(gr.foreground_to_background(),
                                               window.current_colors))
        super().__init__(window, canvas, settings, self.tr("Gradient Map"), layer, parent)
        self.hide_extras()
        used = QGroupBox(self.tr("Gradient Used for Grayscale Mapping"), self)
        self.picker = GradientPicker(window.gradient_library, window.current_colors,
                                     window.ask_color, used, width=220, height=22)
        self.picker.changed.connect(self._gradient_changed)
        QVBoxLayout(used).addWidget(self.picker)
        options = QGroupBox(self.tr("Gradient Options"), self)
        self.dither = QCheckBox(self.tr("Dither"), options)
        self.dither.setObjectName("dither")
        self.reverse = QCheckBox(self.tr("Reverse"), options)
        self.reverse.setObjectName("reverse")
        self.dither.toggled.connect(lambda on: self._set("dither", on))
        self.reverse.toggled.connect(lambda on: self._set("reverse", on))
        box = QVBoxLayout(options)
        box.addWidget(self.dither)
        box.addWidget(self.reverse)
        left = QVBoxLayout()
        left.addWidget(used)
        left.addWidget(options)
        left.addStretch(1)
        self.buttons.addStretch(1)
        body = self.body_layout()
        body.addLayout(left, 1)
        body.addLayout(self.buttons)
        self.setLayout(body)

    def show_settings(self) -> None:
        self.picker.blockSignals(True)
        self.picker.reverse = self.settings.reverse
        self.picker.set_gradient(self.settings.gradient)
        self.picker.blockSignals(False)
        for check, value in ((self.dither, self.settings.dither),
                             (self.reverse, self.settings.reverse)):
            check.blockSignals(True)
            check.setChecked(value)
            check.blockSignals(False)

    def _gradient_changed(self) -> None:
        self.settings.gradient = resolved(self.picker.gradient(), self.window_.current_colors)
        self.settings_changed()

    def _set(self, attr: str, value: bool) -> None:
        setattr(self.settings, attr, value)
        if attr == "reverse":
            self.picker.reverse = value
            self.picker.refresh()
        self.settings_changed()

    def luts(self):
        raise NotImplementedError("«Карта градієнта» не зводиться до LUT")

    def make_preview(self) -> Preview:
        settings = self.settings.copy()
        if self.gray:
            def func(m):
                return settings.apply(np.dstack([m, m, m, np.full_like(m, 255)]))[..., 0]
            return Preview(func, self.target, self.doc.selection)
        return Preview(lambda px: settings.apply(px), "layer", self.doc.selection)

    def command(self):
        settings = self.settings.copy()
        return aj.pixel_command(self.doc, lambda px: settings.apply(px), self.name)

    def auto(self) -> None:
        pass
