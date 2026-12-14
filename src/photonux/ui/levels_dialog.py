"""Діалог «Рівні» (Ctrl+L), як у CS5.

Гістограма з трьома повзунками «Вхідних рівнів» (чорне, гамма, біле) і
смуга «Вихідних рівнів» з двома повзунками. Alt під час перетягування
чорного чи білого повзунка показує відсічення. Піпетки, «Авто»,
«Параметри…», набори (`.alv`).
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainter, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QApplication, QDoubleSpinBox, QHBoxLayout, QLabel, QSizePolicy, QSpinBox,
    QVBoxLayout, QWidget,
)

from photonux.core import adjust as aj
from photonux.core.render import Preview
from photonux.ui.adjust_dialog import AdjustDialog
from photonux.ui.curves_dialog import channel_combo

HANDLE = 6   # півширина трикутника повзунка


class LevelsBar(QWidget):
    """Смуга з трикутними повзунками (значення 0…255).

    handles — список (значення, колір заливки трикутника).
    """

    moved = Signal(int, float)      # номер повзунка, нове значення
    released = Signal()

    def __init__(self, handles, gradient: bool, parent=None) -> None:
        super().__init__(parent)
        self.handles = handles
        self.gradient = gradient
        self.histogram: np.ndarray | None = None
        self._drag: int | None = None
        self.setMinimumWidth(256 + 2 * HANDLE)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(28 if gradient else 150)

    def _x(self, value: float) -> float:
        return HANDLE + value / 255 * (self.width() - 2 * HANDLE)

    def _value(self, x: float) -> float:
        return float(np.clip((x - HANDLE) / (self.width() - 2 * HANDLE) * 255, 0, 255))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        x = event.position().x()
        best = min(range(len(self.handles)), key=lambda i: abs(self._x(self.handles[i][0]) - x))
        if abs(self._x(self.handles[best][0]) - x) <= HANDLE + 3:
            self._drag = best

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is not None:
            self.moved.emit(self._drag, self._value(event.position().x()))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None
        self.released.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height()
        bar_h = 14 if self.gradient else 12
        top = 0
        if not self.gradient:
            area = QRectF(HANDLE, 0, self.width() - 2 * HANDLE, h - bar_h - 2)
            p.fillRect(area, QColor(250, 250, 250))
            if self.histogram is not None and self.histogram.max() > 0:
                counts = self.histogram.astype(np.float64)
                peak = np.sort(counts)[-3] if counts.size > 3 else counts.max()
                p.setPen(QColor(20, 20, 20))
                for v in range(256):
                    x = self._x(v)
                    hh = min(1.0, counts[v] / peak) * area.height() if peak else 0
                    p.drawLine(QPointF(x, area.bottom()), QPointF(x, area.bottom() - hh))
            top = h - bar_h
        else:
            g = QLinearGradient(HANDLE, 0, self.width() - HANDLE, 0)
            g.setColorAt(0, QColor(0, 0, 0))
            g.setColorAt(1, QColor(255, 255, 255))
            p.fillRect(QRectF(HANDLE, 0, self.width() - 2 * HANDLE, 10), g)
            top = 12
        p.setPen(QColor(40, 40, 40))
        for value, color in self.handles:
            x = self._x(value)
            p.setBrush(color)
            p.drawPolygon(QPolygonF([QPointF(x, top), QPointF(x - HANDLE, top + 11),
                                     QPointF(x + HANDLE, top + 11)]))
        p.end()


class LevelsDialog(AdjustDialog):
    kind = "levels"
    extension = ".alv"
    name = aj.LEVELS_NAME
    presets = aj.LEVELS_PRESETS

    def __init__(self, window, canvas, settings: aj.Levels | None = None,
                 layer=None, parent=None) -> None:
        super().__init__(window, canvas, settings or aj.Levels(), self.tr("Levels"),
                         layer, parent)
        self.channel_key = "rgb"
        self.channel = channel_combo(self, self.gray)
        self.channel.activated.connect(self._channel_chosen)
        for i in range(self.channel.count()):
            QShortcut(QKeySequence(f"Alt+{i + 2}"), self,
                      activated=lambda i=i: self._set_channel(i))
        self.input_bar = LevelsBar([(0, QColor(0, 0, 0)), (128, QColor(128, 128, 128)),
                                    (255, QColor(255, 255, 255))], False, self)
        self.input_bar.setObjectName("input_levels")
        self.input_bar.moved.connect(self._input_moved)
        self.input_bar.released.connect(self._released)
        self.output_bar = LevelsBar([(0, QColor(0, 0, 0)), (255, QColor(255, 255, 255))],
                                    True, self)
        self.output_bar.moved.connect(self._output_moved)
        self.output_bar.released.connect(self._released)

        self.in_black = self._spin(0, 253, "in_black")
        self.gamma = QDoubleSpinBox(self)
        self.gamma.setObjectName("gamma")
        self.gamma.setRange(0.01, 9.99)
        self.gamma.setDecimals(2)
        self.gamma.setSingleStep(0.1)
        self.gamma.setKeyboardTracking(False)
        self.in_white = self._spin(2, 255, "in_white")
        self.out_black = self._spin(0, 255, "out_black")
        self.out_white = self._spin(0, 255, "out_white")
        for spin in (self.in_black, self.gamma, self.in_white, self.out_black, self.out_white):
            spin.valueChanged.connect(self._fields_edited)
        self._clipping: str | None = None

        in_fields = QHBoxLayout()
        in_fields.addWidget(self.in_black)
        in_fields.addStretch(1)
        in_fields.addWidget(self.gamma)
        in_fields.addStretch(1)
        in_fields.addWidget(self.in_white)
        out_fields = QHBoxLayout()
        out_fields.addWidget(self.out_black)
        out_fields.addStretch(1)
        out_fields.addWidget(self.out_white)

        left = QVBoxLayout()
        channel_row = QHBoxLayout()
        channel_row.addWidget(QLabel(self.tr("Channel:"), self))
        channel_row.addWidget(self.channel)
        channel_row.addStretch(1)
        left.addLayout(channel_row)
        left.addWidget(QLabel(self.tr("Input Levels:"), self))
        left.addWidget(self.input_bar)
        left.addLayout(in_fields)
        left.addSpacing(8)
        left.addWidget(QLabel(self.tr("Output Levels:"), self))
        left.addWidget(self.output_bar)
        left.addLayout(out_fields)
        left.addStretch(1)

        self.buttons.addSpacing(8)
        self.buttons.addLayout(self.eyedropper_row)
        self.buttons.addStretch(1)
        body = self.body_layout()
        body.addLayout(left, 1)
        body.addLayout(self.buttons)
        layout = QVBoxLayout(self)
        layout.addLayout(self.preset_row)
        layout.addLayout(body)

    def _spin(self, low: int, high: int, name: str) -> QSpinBox:
        spin = QSpinBox(self)
        spin.setObjectName(name)
        spin.setRange(low, high)
        spin.setKeyboardTracking(False)
        return spin

    @property
    def current(self) -> aj.LevelsChannel:
        return self.settings.channels[self.channel_key]

    # --- показ ------------------------------------------------------------------

    def show_settings(self) -> None:
        ch = self.current
        self._updating = True
        self.in_black.setValue(ch.in_black)
        self.gamma.setValue(ch.gamma)
        self.in_white.setValue(ch.in_white)
        self.out_black.setValue(ch.out_black)
        self.out_white.setValue(ch.out_white)
        self._updating = False
        self.input_bar.histogram = self.histograms[self.channel_key]
        self.input_bar.handles[0] = (ch.in_black, self.input_bar.handles[0][1])
        self.input_bar.handles[1] = (ch.mid_input(), self.input_bar.handles[1][1])
        self.input_bar.handles[2] = (ch.in_white, self.input_bar.handles[2][1])
        self.output_bar.handles[0] = (ch.out_black, self.output_bar.handles[0][1])
        self.output_bar.handles[1] = (ch.out_white, self.output_bar.handles[1][1])
        self.input_bar.update()
        self.output_bar.update()

    def _set_channel(self, index: int) -> None:
        if index < self.channel.count():
            self.channel.setCurrentIndex(index)
            self._channel_chosen(index)

    def _channel_chosen(self, index: int) -> None:
        self.channel_key = self.channel.itemData(index)
        self.show_settings()

    # --- правки ------------------------------------------------------------------

    def _changed(self) -> None:
        self.show_settings()
        self.settings_changed()

    def _fields_edited(self) -> None:
        if self._updating:
            return
        ch = self.current
        ch.in_black = min(self.in_black.value(), self.in_white.value() - 2)
        ch.in_white = max(self.in_white.value(), ch.in_black + 2)
        ch.gamma = self.gamma.value()
        ch.out_black = self.out_black.value()
        ch.out_white = self.out_white.value()
        self._changed()

    def _input_moved(self, handle: int, value: float) -> None:
        ch = self.current
        alt = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier)
        if handle == 0:
            ch.in_black = int(min(round(value), ch.in_white - 2))
            self._clipping = "black" if alt else None
        elif handle == 2:
            ch.in_white = int(max(round(value), ch.in_black + 2))
            self._clipping = "white" if alt else None
        else:
            span = ch.in_white - ch.in_black
            t = np.clip((value - ch.in_black) / span, 0.01, 0.99)
            ch.gamma = float(np.clip(math.log(t) / math.log(0.5), 0.01, 9.99))
        self._changed()

    def _output_moved(self, handle: int, value: float) -> None:
        ch = self.current
        if handle == 0:
            ch.out_black = int(round(value))
        else:
            ch.out_white = int(round(value))
        self._changed()

    def _released(self) -> None:
        if self._clipping is not None:
            self._clipping = None
            self.update_preview()

    # --- перегляд відсічення (Alt) ------------------------------------------------

    def make_preview(self) -> Preview:
        if self._clipping is None or self.gray:
            return super().make_preview()
        luts = self.luts()
        black = self._clipping == "black"

        def clipping(px):
            out = aj.apply_luts(px, luts)[..., :3]
            show = np.empty(px.shape, np.uint8)
            show[..., 3] = 255
            if black:   # біле тло, видно, що стало чорним
                show[..., :3] = np.where(out == 0, 0, 255)
            else:       # чорне тло, видно, що стало білим
                show[..., :3] = np.where(out == 255, 255, 0)
            return show
        return Preview(clipping, "layer", self.doc.selection)

    # --- «Авто», піпетки -----------------------------------------------------------

    def auto(self) -> None:
        self.set_settings(self.auto_levels())
        self._select_preset("custom")

    def apply_eyedropper(self, key: str, color) -> None:
        target = self.eyedropper_targets[key]
        if key == "black":
            aj.levels_set_black(self.settings, color, target)
        elif key == "white":
            aj.levels_set_white(self.settings, color, target)
        else:
            aj.levels_set_gray(self.settings, color)

    # --- набори ------------------------------------------------------------------

    def read_preset(self, path: str) -> aj.Levels:
        return aj.load_alv(path)

    def write_preset(self, path: str) -> None:
        aj.save_alv(self.settings, path)
