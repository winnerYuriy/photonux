"""Сітка кривої діалогу «Криві», як у CS5.

Клік по кривій додає точку (до 14), точку тягнуть мишею, а щоб видалити —
витягують за межі сітки (або Delete). У режимі «Олівець» криву малюють
вільно. Позаду — гістограма, базова лінія (діагональ), криві інших каналів
і лінія перетину. Alt+клік по сітці перемикає 4×4 ↔ 10×10.
«Пігмент/фарба» показує осі навпаки (0 % — біле).
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from photonux.core.adjust import MAX_POINTS, Curves, curve_values

CHANNEL_COLORS = {"rgb": QColor(220, 220, 220), "r": QColor(230, 60, 60),
                  "g": QColor(60, 200, 60), "b": QColor(80, 120, 240)}
BAR = 12          # смуги градієнта під сіткою й ліворуч
PICK = 6          # на скільки пікселів екрана можна промахнутися по точці


class CurveGraph(QWidget):
    """Сітка 256×256 з кривою вибраного каналу."""

    changed = Signal()            # крива змінилася
    selection_changed = Signal()  # вибрано іншу точку (поля «Вхід» / «Вихід»)

    def __init__(self, curves: Curves, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.curves = curves
        self.channel = "rgb"
        self.pencil_mode = False
        self.selected: int | None = None
        self.histograms: dict | None = None
        self.pigment = False          # «Пігмент/фарба %» замість «Світло (0–255)»
        self.grid10 = False
        self.show_overlays = True
        self.show_histogram = True
        self.show_baseline = True
        self.show_intersection = True
        self.marker: int | None = None    # тон під курсором на зображенні (коло на кривій)
        self._drag: int | None = None
        self._drag_start = None
        self._pencil_last: tuple[int, float] | None = None
        self.setMinimumSize(256 + BAR + 12, 256 + BAR + 12)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

    # --- координати ---------------------------------------------------------------

    def _plot(self) -> QRectF:
        side = min(self.width() - BAR - 8, self.height() - BAR - 8)
        return QRectF(BAR + 6, 2, side, side)

    def _to_screen(self, x: float, y: float) -> QPointF:
        r = self._plot()
        if self.pigment:
            x, y = 255 - x, 255 - y
        return QPointF(r.left() + x / 255 * r.width(), r.bottom() - y / 255 * r.height())

    def _to_value(self, pos: QPointF) -> tuple[float, float]:
        r = self._plot()
        x = (pos.x() - r.left()) / r.width() * 255
        y = (r.bottom() - pos.y()) / r.height() * 255
        if self.pigment:
            x, y = 255 - x, 255 - y
        return x, y

    # --- точки ------------------------------------------------------------------

    @property
    def points(self) -> list[tuple[int, int]]:
        return self.curves.points[self.channel]

    def set_points(self, points) -> None:
        self.curves.points[self.channel] = sorted(points)
        self.curves.pencil[self.channel] = None

    def set_channel(self, channel: str) -> None:
        self.channel = channel
        self.selected = None
        self.selection_changed.emit()
        self.update()

    def selected_point(self) -> tuple[int, int] | None:
        if self.selected is None or self.curves.pencil[self.channel] is not None:
            return None
        return self.points[self.selected]

    def move_selected(self, x: int, y: int) -> None:
        """Нові «Вхід» і «Вихід» вибраної точки (поля під сіткою, стрілки)."""
        if self.selected is None:
            return
        pts = list(self.points)
        lo = pts[self.selected - 1][0] + 1 if self.selected > 0 else 0
        hi = pts[self.selected + 1][0] - 1 if self.selected < len(pts) - 1 else 255
        pts[self.selected] = (int(np.clip(x, lo, hi)), int(np.clip(y, 0, 255)))
        self.curves.points[self.channel] = pts
        self.changed.emit()
        self.selection_changed.emit()
        self.update()

    def add_point(self, x: int, y: int | None = None) -> bool:
        """Додати точку на вході x (вихід — на кривій або y). False — точок уже 14."""
        x = int(np.clip(x, 0, 255))
        if y is None:
            y = int(round(np.clip(curve_values(self.points)[x], 0, 255)))
        pts = list(self.points)
        for i, (px, _) in enumerate(pts):
            if px == x:
                self.selected = i
                self.selection_changed.emit()
                self.update()
                return True
        if len(pts) >= MAX_POINTS:
            return False
        pts.append((x, int(np.clip(y, 0, 255))))
        pts.sort()
        self.curves.points[self.channel] = pts
        self.selected = pts.index((x, int(np.clip(y, 0, 255))))
        self.changed.emit()
        self.selection_changed.emit()
        self.update()
        return True

    def delete_selected(self) -> None:
        if self.selected is None or len(self.points) <= 2:
            return
        pts = list(self.points)
        del pts[self.selected]
        self.curves.points[self.channel] = pts
        self.selected = None
        self.changed.emit()
        self.selection_changed.emit()
        self.update()

    def _point_at(self, pos: QPointF) -> int | None:
        for i, (x, y) in enumerate(self.points):
            p = self._to_screen(x, y)
            if abs(p.x() - pos.x()) <= PICK and abs(p.y() - pos.y()) <= PICK:
                return i
        return None

    # --- миша й клавіші --------------------------------------------------------

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        if event.modifiers() & Qt.KeyboardModifier.AltModifier and self._plot().contains(pos):
            self.grid10 = not self.grid10
            self.update()
            return
        x, y = self._to_value(pos)
        if self.pencil_mode:
            raw = self.curves.pencil[self.channel]
            if raw is None:
                raw = curve_values(self.points).copy()
                self.curves.pencil[self.channel] = raw
            self._pencil_last = None
            self._pencil(x, y)
            return
        hit = self._point_at(pos)
        if hit is None:
            if not self._plot().contains(pos) or not self.add_point(round(x)):
                return
            hit = self.selected
        self.selected = hit
        self._drag = hit
        self.selection_changed.emit()
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not event.buttons() & Qt.MouseButton.LeftButton:
            return
        x, y = self._to_value(event.position())
        if self.pencil_mode:
            self._pencil(x, y)
            return
        if self._drag is None:
            return
        r = self._plot().adjusted(-20, -20, 20, 20)
        if not r.contains(event.position()) and len(self.points) > 2:
            # Витягли за межі сітки — точку буде видалено, коли відпустять кнопку
            self._outside = True
            return
        self._outside = False
        self.move_selected(round(x), round(y))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag is not None and getattr(self, "_outside", False):
            self.delete_selected()
        self._drag = None
        self._outside = False
        self._pencil_last = None

    def _pencil(self, x: float, y: float) -> None:
        raw = self.curves.pencil[self.channel]
        xi = int(np.clip(round(x), 0, 255))
        y = float(np.clip(y, 0, 255))
        if self._pencil_last is not None:
            x0, y0 = self._pencil_last
            lo, hi = sorted((x0, xi))
            if hi > lo:
                raw[lo:hi + 1] = np.interp(np.arange(lo, hi + 1), [x0, xi] if x0 < xi
                                           else [xi, x0], [y0, y] if x0 < xi else [y, y0])
        raw[xi] = y
        self._pencil_last = (xi, y)
        self.changed.emit()
        self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        point = self.selected_point()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
        elif point is not None and key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            dx = {Qt.Key.Key_Left: -step, Qt.Key.Key_Right: step}.get(key, 0)
            dy = {Qt.Key.Key_Down: -step, Qt.Key.Key_Up: step}.get(key, 0)
            if self.pigment:
                dx, dy = -dx, -dy
            self.move_selected(point[0] + dx, point[1] + dy)
        elif key == Qt.Key.Key_Tab and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            n = len(self.points)
            self.selected = 0 if self.selected is None else (self.selected + 1) % n
            self.selection_changed.emit()
            self.update()
        elif key == Qt.Key.Key_D and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.selected = None
            self.selection_changed.emit()
            self.update()
        else:
            super().keyPressEvent(event)

    # --- малювання ---------------------------------------------------------------

    def _curve_path(self, channel: str) -> QPainterPath:
        raw = self.curves.pencil[channel]
        values = np.clip(raw if raw is not None else curve_values(self.curves.points[channel]),
                         0, 255)
        path = QPainterPath(self._to_screen(0, values[0]))
        for x in range(1, 256):
            path.lineTo(self._to_screen(x, values[x]))
        return path

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot()
        p.fillRect(r, QColor(255, 255, 255) if self.palette().window().color().value() > 128
                   else QColor(30, 30, 30))
        # Гістограма
        if self.show_histogram and self.histograms is not None:
            counts = self.histograms[self.channel].astype(np.float64)
            peak = np.sort(counts)[-3] if counts.size > 3 else counts.max()
            if peak > 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(110, 110, 110))
                path = QPainterPath(self._to_screen(0, 0))
                for x in range(256):
                    h = min(1.0, counts[x] / peak) * 255
                    path.lineTo(self._to_screen(x, h))
                path.lineTo(self._to_screen(255, 0))
                path.closeSubpath()
                p.drawPath(path)
        # Сітка
        p.setPen(QPen(QColor(128, 128, 128, 160), 1))
        n = 10 if self.grid10 else 4
        for i in range(1, n):
            v = 255 * i / n
            p.drawLine(self._to_screen(v, 0), self._to_screen(v, 255))
            p.drawLine(self._to_screen(0, v), self._to_screen(255, v))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)
        if self.show_baseline:
            p.setPen(QPen(QColor(150, 150, 150), 1))
            p.drawLine(self._to_screen(0, 0), self._to_screen(255, 255))
        # Криві інших каналів
        if self.show_overlays and self.channel == "rgb":
            for ch in ("r", "g", "b"):
                if self.curves.pencil[ch] is None and self.curves.points[ch] == [(0, 0),
                                                                                   (255, 255)]:
                    continue
                p.setPen(QPen(CHANNEL_COLORS[ch], 1))
                p.drawPath(self._curve_path(ch))
        # Сама крива
        color = QColor(0, 0, 0) if self.channel == "rgb" and \
            self.palette().window().color().value() > 128 else CHANNEL_COLORS[self.channel]
        p.setPen(QPen(color, 1.5))
        p.drawPath(self._curve_path(self.channel))
        # Точки
        if self.curves.pencil[self.channel] is None:
            for i, (x, y) in enumerate(self.points):
                c = self._to_screen(x, y)
                p.setPen(QPen(color, 1))
                p.setBrush(color if i == self.selected else Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(c.x() - 3, c.y() - 3, 6, 6))
            point = self.selected_point()
            if self.show_intersection and point is not None and self._drag is not None:
                c = self._to_screen(*point)
                p.setPen(QPen(QColor(128, 128, 128), 1, Qt.PenStyle.DashLine))
                p.drawLine(QPointF(r.left(), c.y()), QPointF(r.right(), c.y()))
                p.drawLine(QPointF(c.x(), r.top()), QPointF(c.x(), r.bottom()))
        # Коло — тон під курсором на зображенні
        if self.marker is not None:
            values = np.clip(curve_values(self.points), 0, 255)
            c = self._to_screen(self.marker, values[self.marker])
            p.setPen(QPen(color, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, 4, 4)
        # Смуги градієнта: під сіткою — вхід, ліворуч — вихід
        dark, light = QColor(0, 0, 0), QColor(255, 255, 255)
        if self.pigment:
            dark, light = light, dark
        bottom = QRectF(r.left(), r.bottom() + 4, r.width(), BAR - 2)
        g = QLinearGradient(bottom.topLeft(), bottom.topRight())
        g.setColorAt(0, dark)
        g.setColorAt(1, light)
        p.setPen(Qt.PenStyle.NoPen)
        p.fillRect(bottom, g)
        left = QRectF(r.left() - BAR - 2, r.top(), BAR - 2, r.height())
        g = QLinearGradient(left.bottomLeft(), left.topLeft())
        g.setColorAt(0, dark)
        g.setColorAt(1, light)
        p.fillRect(left, g)
        p.end()
