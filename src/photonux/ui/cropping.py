"""Інструмент «Рамка» (C) на полотні, як у CS5.

- перетягування малює рамку; її можна витягнути й за межі полотна;
- ручки на кутах і сторонах змінюють розмір (Shift на куті — зберегти
  пропорції), перетягування всередині пересуває рамку;
- поза рамкою — темний «екран» (Shield) кольору й непрозорості з панелі;
- Enter або подвійний клік усередині — обрізати, Esc — скасувати;
- якщо на панелі задано ширину й висоту, рамка тримає їхні пропорції.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen

from photonux.core.crop import CropCommand, normalize

HANDLE = 7          # розмір ручки на екрані, пікселів
HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")


def handle_points(rect) -> dict[str, tuple[float, float]]:
    x, y, w, h = rect
    return {"nw": (x, y), "n": (x + w / 2, y), "ne": (x + w, y), "e": (x + w, y + h / 2),
            "se": (x + w, y + h), "s": (x + w / 2, y + h), "sw": (x, y + h),
            "w": (x, y + h / 2)}


def resize_rect(rect, handle: str, x: float, y: float, keep_ratio: float | None = None):
    """Новий прямокутник, коли ручку handle тягнуть у точку (x, y)."""
    x0, y0, w, h = rect
    x1, y1 = x0 + w, y0 + h
    if "w" in handle:
        x0 = x
    if "e" in handle:
        x1 = x
    if "n" in handle:
        y0 = y
    if "s" in handle:
        y1 = y
    if keep_ratio and len(handle) == 2:
        # Кут із Shift (або задані ширина й висота): пропорції лишаються
        nw, nh = abs(x1 - x0), abs(y1 - y0)
        if nw / max(nh, 1e-6) > keep_ratio:
            nh = nw / keep_ratio
        else:
            nw = nh * keep_ratio
        if "w" in handle:
            x0 = x1 - nw
        else:
            x1 = x0 + nw
        if "n" in handle:
            y0 = y1 - nh
        else:
            y1 = y0 + nh
    return min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)


class CropHandler:
    def __init__(self, window) -> None:
        self.window = window
        self.rect = None              # (x, y, w, h) у пікселях документа
        self._drag = None             # "new", "move" або назва ручки
        self._start = None
        self._start_rect = None

    @property
    def settings(self):
        return self.window.tool_settings

    def active(self) -> bool:
        return self.rect is not None

    def _ratio(self) -> float | None:
        s = self.settings
        if s.crop_width and s.crop_height:
            return s.crop_width / s.crop_height
        return None

    def _hit(self, canvas, x: float, y: float) -> str | None:
        """Що під курсором: ручка, "inside" чи None."""
        if self.rect is None:
            return None
        tolerance = (HANDLE / 2 + 1) / max(canvas.transform().m11(), 1e-6)
        for name, (hx, hy) in handle_points(self.rect).items():
            if abs(hx - x) <= tolerance and abs(hy - y) <= tolerance:
                return name
        rx, ry, rw, rh = self.rect
        if rx <= x <= rx + rw and ry <= y <= ry + rh:
            return "inside"
        return None

    def hit(self, canvas, x: float, y: float):
        """Що під курсором (для форми курсора)."""
        return self._hit(canvas, x, y)

    # --- миша ------------------------------------------------------------

    def press(self, canvas, x: float, y: float, modifiers) -> None:
        hit = self._hit(canvas, x, y)
        self._start = (x, y)
        self._start_rect = self.rect
        if hit == "inside":
            self._drag = "move"
        elif hit is not None:
            self._drag = hit
        else:
            self._drag = "new"
            self.rect = None
        canvas.viewport().update()

    def move(self, canvas, x: float, y: float, modifiers, pressed: bool) -> None:
        if not pressed or self._drag is None:
            return
        sx, sy = self._start
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if self._drag == "new":
            ratio = self._ratio() or (1.0 if shift else None)
            rect = normalize((sx, sy), (x, y), ratio)
            self.rect = rect if rect[2] >= 1 and rect[3] >= 1 else None
        elif self._drag == "move":
            rx, ry, rw, rh = self._start_rect
            self.rect = (rx + x - sx, ry + y - sy, rw, rh)
        else:
            rx, ry, rw, rh = self._start_rect
            ratio = self._ratio() or (rw / max(rh, 1e-6) if shift else None)
            rect = resize_rect(self._start_rect, self._drag, x, y, ratio)
            if rect[2] >= 1 and rect[3] >= 1:
                self.rect = rect
        canvas.viewport().update()

    def release(self, canvas, x: float, y: float, modifiers) -> None:
        self._drag = None
        self.window.options_bar.refresh()
        self.window.update_actions()   # поки є рамка, більшість пунктів меню сірі
        canvas.viewport().update()

    def double_click(self, canvas, x: float, y: float) -> None:
        if self._hit(canvas, x, y) == "inside":
            self.commit(canvas)

    def key(self, canvas, key: int) -> bool:
        if self.rect is None:
            return False
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit(canvas)
            return True
        if key == Qt.Key.Key_Escape:
            self.cancel(canvas)
            return True
        return False

    # --- дії -----------------------------------------------------------------

    def commit(self, canvas) -> None:
        """Обрізати за рамкою (Enter, кнопка ✓ на панелі)."""
        if self.rect is None:
            return
        x, y, w, h = (int(round(v)) for v in self.rect)
        self.rect = None
        if w < 1 or h < 1:
            self.window.update_actions()
            return
        s = self.settings
        size = (s.crop_width, s.crop_height) if s.crop_width and s.crop_height else None
        canvas.history.push(CropCommand((x, y, w, h), self.window.colors.background, size,
                                        s.crop_resolution or None))
        self.window.options_bar.refresh()
        self.window.update_actions()   # поки є рамка, більшість пунктів меню сірі

    def cancel(self, canvas=None) -> None:
        self.rect = None
        self._drag = None
        self.window.options_bar.refresh()
        self.window.update_actions()   # поки є рамка, більшість пунктів меню сірі
        if canvas is not None:
            canvas.viewport().update()

    # --- що малювати --------------------------------------------------------

    def draw_overlay(self, canvas, painter) -> None:
        if self.rect is None:
            return
        x, y, w, h = self.rect
        crop = QRectF(x, y, w, h)
        s = self.settings
        if s.crop_shield:
            doc = canvas.document
            outside = QPainterPath()
            outside.addRect(QRectF(0, 0, doc.width, doc.height).united(crop))
            inner = QPainterPath()
            inner.addRect(crop)
            color = QColor(*s.crop_shield_color)
            color.setAlphaF(s.crop_shield_opacity)
            painter.fillPath(outside.subtracted(inner), color)
        pen = QPen(QColor(255, 255, 255), 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(crop)
        size = HANDLE / max(canvas.transform().m11(), 1e-6)
        dark = QPen(QColor(0, 0, 0), 1)
        dark.setCosmetic(True)
        painter.setPen(dark)
        painter.setBrush(QColor(255, 255, 255))
        for hx, hy in handle_points(self.rect).values():
            painter.drawRect(QRectF(QPointF(hx - size / 2, hy - size / 2),
                                    QPointF(hx + size / 2, hy + size / 2)))
