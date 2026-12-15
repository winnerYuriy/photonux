"""Палітра «Колір», як у CS5: основний і фоновий колір, повзунки R, G, B
з кольоровими доріжками і смуга спектра внизу."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget

from photonux.core.color_models import hsb_to_rgb
from photonux.core.colors import ColorPair


class GradientSlider(QWidget):
    """Повзунок однієї складової: доріжка показує, яким стане колір."""

    moved = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(120)
        self.setFixedHeight(18)
        self.value = 0
        self.start = QColor()
        self.end = QColor()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        bar = QRect(4, 2, self.width() - 8, 9)
        gradient = QLinearGradient(bar.left(), 0, bar.right(), 0)
        gradient.setColorAt(0, self.start)
        gradient.setColorAt(1, self.end)
        p.fillRect(bar, gradient)
        p.setPen(QColor("#111111"))
        p.drawRect(bar.adjusted(0, 0, -1, -1))
        x = bar.left() + self.value / 255 * (bar.width() - 1)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#000000")))
        p.setBrush(QColor("#d4d4d4"))
        p.drawPolygon(QPolygonF([QPointF(x, 11), QPointF(x - 4, 17), QPointF(x + 4, 17)]))

    def _pick(self, event) -> None:
        width = self.width() - 8
        value = round((event.position().x() - 4) / max(1, width - 1) * 255)
        self.moved.emit(max(0, min(255, value)))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pick(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event)


class SpectrumBar(QWidget):
    """Смуга спектра: відтінки зліва направо, згори — світліші, знизу — темніші."""

    picked = Signal(tuple)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(36)
        self.setMinimumWidth(160)
        self._image: QImage | None = None

    def _make_image(self) -> QImage:
        w, h = max(1, self.width()), max(1, self.height())
        hue = np.broadcast_to(np.linspace(0, 360, w)[None, :], (h, w))
        t = np.linspace(0, 1, h)[:, None]
        # угорі — до білого, посередині — чисті кольори, унизу — до чорного
        sat = np.broadcast_to(np.minimum(1, t / 0.4) * 100, (h, w))
        bri = np.broadcast_to(np.minimum(1, (1 - t) / 0.4) * 100, (h, w))
        r, g, b = (np.clip(np.rint(c), 0, 255).astype(np.uint8)
                   for c in hsb_to_rgb((hue, sat, bri)))
        arr = np.ascontiguousarray(np.stack([r, g, b, np.full_like(r, 255)], -1))
        return QImage(arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._image is None or self._image.size() != self.size():
            self._image = self._make_image()
        QPainter(self).drawImage(0, 0, self._image)

    def color_at(self, x: int, y: int) -> tuple[int, int, int]:
        if self._image is None or self._image.size() != self.size():
            self._image = self._make_image()
        x = max(0, min(self.width() - 1, x))
        y = max(0, min(self.height() - 1, y))
        c = self._image.pixelColor(x, y)
        return c.red(), c.green(), c.blue()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        self.picked.emit(self.color_at(pos.x(), pos.y()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.mousePressEvent(event)


class ColorSquares(QWidget):
    """Основний і фоновий колір; рамка — у того, який зараз редагується."""

    clicked = Signal(bool)  # True — основний

    FG = QRect(2, 2, 26, 26)
    BG = QRect(14, 14, 26, 26)

    def __init__(self, colors: ColorPair, parent=None) -> None:
        super().__init__(parent)
        self.colors = colors
        self.editing_foreground = True
        self.setFixedSize(44, 44)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        order = [(self.BG, self.colors.background, False), (self.FG, self.colors.foreground, True)]
        if not self.editing_foreground:
            order.reverse()
        for rect, color, is_fg in order:
            p.fillRect(rect, QColor(*color))
            active = is_fg == self.editing_foreground
            p.setPen(QPen(QColor("#ffffff" if active else "#111111"), 1))
            p.drawRect(rect.adjusted(0, 0, -1, -1))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if self.editing_foreground:
            hit_fg = self.FG.contains(pos)
        else:
            hit_fg = self.FG.contains(pos) and not self.BG.contains(pos)
        if hit_fg or self.BG.contains(pos):
            self.clicked.emit(hit_fg)


class ColorPanel(QWidget):
    """Палітра «Колір». pick_requested — повторний клік по квадрату (відкрити діалог)."""

    pick_requested = Signal(bool)

    def __init__(self, colors: ColorPair, parent=None) -> None:
        super().__init__(parent)
        self.colors = colors
        self.squares = ColorSquares(colors, self)
        self.squares.clicked.connect(self._square_clicked)
        self.sliders: list[GradientSlider] = []
        self.spins: list[QSpinBox] = []
        grid = QGridLayout()
        grid.setVerticalSpacing(2)
        for row, name in enumerate("RGB"):
            grid.addWidget(QLabel(name, self), row, 0)
            slider = GradientSlider(self)
            slider.moved.connect(lambda v, i=row: self._set_channel(i, v))
            spin = QSpinBox(self)
            spin.setRange(0, 255)
            spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            spin.setFixedWidth(40)
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(lambda v, i=row: self._set_channel(i, v))
            grid.addWidget(slider, row, 1)
            grid.addWidget(spin, row, 2)
            self.sliders.append(slider)
            self.spins.append(spin)
        top = QHBoxLayout()
        top.addWidget(self.squares, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(grid, 1)
        self.spectrum = SpectrumBar(self)
        self.spectrum.picked.connect(self._set_color)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(top)
        layout.addWidget(self.spectrum)
        layout.addStretch(1)
        colors.add_listener(self.refresh)
        self.refresh()

    def current(self) -> tuple[int, int, int]:
        return self.colors.foreground if self.squares.editing_foreground else self.colors.background

    def _set_color(self, color) -> None:
        if self.squares.editing_foreground:
            self.colors.set_foreground(color)
        else:
            self.colors.set_background(color)

    def _set_channel(self, index: int, value: int) -> None:
        color = list(self.current())
        if color[index] != value:
            color[index] = value
            self._set_color(tuple(color))

    def _square_clicked(self, foreground: bool) -> None:
        if foreground == self.squares.editing_foreground:
            self.pick_requested.emit(foreground)  # повторний клік — діалог вибору
        else:
            self.squares.editing_foreground = foreground
            self.refresh()

    def refresh(self) -> None:
        color = self.current()
        for i, (slider, spin) in enumerate(zip(self.sliders, self.spins, strict=True)):
            start, end = list(color), list(color)
            start[i], end[i] = 0, 255
            slider.start, slider.end = QColor(*start), QColor(*end)
            slider.value = color[i]
            slider.update()
            spin.blockSignals(True)
            spin.setValue(color[i])
            spin.blockSignals(False)
        self.squares.update()
