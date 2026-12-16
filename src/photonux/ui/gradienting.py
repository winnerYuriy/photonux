"""Інструмент «Градієнт» на полотні: перетягування з лінією, Shift — кут
кратний 45°, після відпускання — один крок «Історії» (як у CS5)."""

from __future__ import annotations

import math

from PySide6.QtCore import QCoreApplication, QPointF
from PySide6.QtGui import QColor, QPen

from photonux.core.gradient_tool import STEP_NAME, gradient_patch
from photonux.core.mask import current_mask, patch_for, proxy_for
from photonux.core.selection import snap_45


class GradientHandler:
    """Тягнемо градієнт: start — точка натискання, end — поточна точка."""

    def __init__(self, window) -> None:
        self.window = window
        self.start: tuple[float, float] | None = None
        self.end: tuple[float, float] | None = None

    def active(self) -> bool:
        return self.start is not None

    def press(self, canvas, x: float, y: float) -> None:
        self.start = self.end = (x, y)
        canvas.viewport().update()

    def move(self, canvas, x: float, y: float, shift: bool) -> None:
        if self.start is None:
            return
        self.end = snap_45(self.start, (x, y)) if shift else (x, y)
        canvas.viewport().update()

    def cancel(self, canvas=None) -> None:
        self.start = self.end = None
        if canvas is not None:
            canvas.viewport().update()

    def release(self, canvas, x: float, y: float, shift: bool) -> None:
        if self.start is None:
            return
        start = self.start
        end = snap_45(start, (x, y)) if shift else (x, y)
        self.cancel(canvas)
        if math.hypot(end[0] - start[0], end[1] - start[1]) < 1:
            return    # клік без перетягування нічого не робить, як у CS5
        doc = canvas.document
        colors = self.window.colors
        on_mask = current_mask(doc) is not None
        target = proxy_for(doc) if on_mask else doc
        from photonux.ui.background import busy_cursor
        with busy_cursor():
            patch = gradient_patch(target, 0 if on_mask else doc.active, start, end,
                                   self.window.tool_settings.gradient, colors.foreground,
                                   colors.background, gray=on_mask,
                                   name=QCoreApplication.translate("Commands", STEP_NAME))
            if on_mask and patch is not None:
                patch = patch_for(doc, patch)
        if patch is not None:
            canvas.history.push(patch)

    def draw_overlay(self, canvas, painter) -> None:
        """Лінія від початку до кінця перетягування (чорна з білим, як у CS5)."""
        if self.start is None or self.end is None:
            return
        a, b = QPointF(*self.start), QPointF(*self.end)
        for color, width in ((QColor(255, 255, 255), 3), (QColor(0, 0, 0), 1)):
            pen = QPen(color, width)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawLine(a, b)
