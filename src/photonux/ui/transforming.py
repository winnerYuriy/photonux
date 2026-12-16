"""«Вільне трансформування» (Ctrl+T) на полотні, як у CS5.

- ручки на кутах і сторонах — масштаб (Shift на куті — пропорційно,
  Alt — від центру); усередині рамки — пересунути; поза рамкою — повернути
  (Shift — кроком 15°);
- Enter або подвійний клік усередині — застосувати, Esc — скасувати;
- поки триває, на панелі параметрів поля X, Y, Ш, В, кут і кнопки ✓ та ✗.

Відхилення: попередній перегляд малюється поверх усіх шарів (у CS5 — на
своєму місці в стосі шарів); підсумок рахується після Enter.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPen, QPolygonF, QTransform

from photonux.core.mask_tools import items_transform_blocked, new_items_transformer

HANDLE = 7


class TransformHandler:
    def __init__(self, window) -> None:
        self.window = window
        self.transformer = None
        self.canvas = None
        self.image: QImage | None = None
        self._drag = None
        self._press = None
        self._start_box = None

    def active(self) -> bool:
        return self.transformer is not None

    @property
    def box(self):
        return self.transformer.box if self.transformer is not None else None

    def start(self, canvas) -> bool:
        if self.active():
            return True
        doc = canvas.document
        # Вибрано кілька шарів чи групу — одна рамка для всіх (як у CS5)
        indices = doc.selected_indices()
        reason = items_transform_blocked(doc, indices, doc.selection)
        if reason is not None:
            self.window.show_error(self.window.layer_blocked_text(reason))
            return False
        self.transformer = new_items_transformer(doc, indices, doc.selection,
                                                 self.window.colors.background)
        self.canvas = canvas
        f = np.ascontiguousarray(self.transformer.floating)
        h, w = f.shape[:2]
        self.image = QImage(f.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
        canvas.refresh()
        self.changed()
        return True

    def changed(self) -> None:
        self.window.options_bar.show_transform(self.active(), self.box)
        self.window.update_actions()   # поки триває, більшість пунктів меню сірі
        if self.canvas is not None:
            self.canvas.viewport().update()

    def hit(self, canvas, x: float, y: float):
        """Що під курсором (для форми курсора)."""
        return self._hit(canvas, x, y)

    # --- миша ------------------------------------------------------------

    def _hit(self, canvas, x: float, y: float) -> str:
        tolerance = (HANDLE / 2 + 1) / max(canvas.transform().m11(), 1e-6)
        for name, (hx, hy) in self.box.handles().items():
            if abs(hx - x) <= tolerance and abs(hy - y) <= tolerance:
                return name
        lx, ly = self.box.to_local(x, y)
        hx, hy = self.box.half()
        if abs(lx) <= abs(hx) and abs(ly) <= abs(hy):
            return "inside"
        return "outside"

    def press(self, canvas, x: float, y: float, modifiers) -> None:
        self._drag = self._hit(canvas, x, y)
        self._press = (x, y)
        self._start_box = self.box.copy()

    def move(self, canvas, x: float, y: float, modifiers, pressed: bool) -> None:
        if not pressed or self._drag is None:
            return
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        start = self._start_box
        if self._drag == "inside":
            self.box.cx = start.cx + x - self._press[0]
            self.box.cy = start.cy + y - self._press[1]
        elif self._drag == "outside":
            self.box.rotate_to(start, self._press, x, y, snap=shift)
        else:
            self.box.drag_handle(start, self._drag, x, y, keep_ratio=shift, from_center=alt)
        self.changed()

    def release(self, canvas, x: float, y: float, modifiers) -> None:
        self._drag = None

    def double_click(self, canvas, x: float, y: float) -> None:
        if self._hit(canvas, x, y) == "inside":
            self.commit()

    def key(self, canvas, key: int) -> bool:
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit()
            return True
        if key == Qt.Key.Key_Escape:
            self.cancel()
            return True
        return False

    # --- завершення ------------------------------------------------------

    def commit(self) -> None:
        if not self.active():
            return
        transformer, canvas = self.transformer, self.canvas
        self.transformer = None
        from photonux.ui.background import busy_cursor
        with busy_cursor():
            command = transformer.finish()
        if command is not None:
            canvas.history.push(command)
        else:
            canvas.refresh()
        self.canvas = None
        self.changed()

    def cancel(self) -> None:
        if not self.active():
            return
        self.transformer.cancel()
        self.transformer = None
        canvas, self.canvas = self.canvas, None
        canvas.refresh()
        self.changed()

    # --- що малювати --------------------------------------------------------

    def draw_overlay(self, canvas, painter) -> None:
        if not self.active() or canvas is not self.canvas:
            return
        m = self.box.matrix()
        painter.save()
        painter.setTransform(QTransform(m[0, 0], m[1, 0], m[0, 1], m[1, 1], m[0, 2], m[1, 2]),
                             True)
        painter.setRenderHint(painter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(QPointF(*self.transformer.origin), self.image)
        painter.restore()
        corners = [self.box.handles()[k] for k in ("nw", "ne", "se", "sw")]
        pen = QPen(QColor(0, 0, 0), 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(QPolygonF([QPointF(*p) for p in corners]))
        size = HANDLE / max(canvas.transform().m11(), 1e-6)
        painter.setBrush(QColor(255, 255, 255))
        for hx, hy in self.box.handles().values():
            painter.drawRect(QRectF(hx - size / 2, hy - size / 2, size, size))
        # Опорна точка в центрі
        painter.drawEllipse(QPointF(self.box.cx, self.box.cy), size / 2, size / 2)
