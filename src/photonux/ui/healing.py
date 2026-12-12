"""Група J на полотні: точковий відновлювальний пензель, відновлювальний
пензель, латка й червоні очі (поведінку див. core.heal).

- Відновлювальний пензель бере джерело Alt+кліком, як штамп, і ділить
  з ним палітру «Джерело клонування».
- Латка: без виділення (або поза ним) тягнемо — обводимо ділянку, як
  ласо; тягнемо зсередини виділення — латка: «Джерело» лагодить виділене
  пікселями з того місця, куди відпустили, «Призначення» переносить виділене туди.
- Червоні очі: клік по зіниці.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QCoreApplication

from photonux.core import heal as hl
from photonux.core.mask import MaskStroke, current_mask

PATCH_TOOL = "patch"


class HealingHandler:
    """Усе, що група J робить на полотні."""

    def __init__(self, window, cloning, selecting) -> None:
        self.window = window
        self.cloning = cloning
        self.selecting = selecting
        self._patch_start: tuple[float, float] | None = None
        self._patch_shift = (0, 0)
        self._lassoing = False

    @property
    def settings(self):
        return self.window.tool_settings

    # --- мазки -------------------------------------------------------------

    def new_healing_stroke(self, canvas, x: float, y: float):
        """Мазок відновлювального пензля або None (джерело не задано)."""
        return self.cloning.new_stroke(canvas, x, y, tool="healing_brush")

    def new_spot_stroke(self, canvas):
        s = self.settings
        doc = canvas.document
        brush = s.brush_for("spot_healing")
        if current_mask(doc) is not None:
            return MaskStroke(doc, doc.active, (0, 0, 0), brush, make_stroke=lambda proxy:
                              hl.SpotHealStroke(proxy, 0, brush, s.spot_type,
                                                selection=doc.selection))
        image = None
        if s.spot_sample_all:
            image = np.array(doc.composite(), copy=True)
        return hl.SpotHealStroke(doc, doc.active, brush, s.spot_type, image,
                                 selection=doc.selection)

    # --- червоні очі ---------------------------------------------------------

    def red_eye(self, canvas, x: float, y: float) -> None:
        doc = canvas.document
        s = self.settings
        name = QCoreApplication.translate("Commands", hl.RED_EYE_NAME)
        command = hl.red_eye_command(doc, doc.active, x, y, s.red_eye_pupil,
                                     s.red_eye_darken, name)
        if command is not None:
            canvas.history.push(command)

    # --- латка ---------------------------------------------------------------

    def patch_press(self, canvas, x: float, y: float, modifiers) -> None:
        doc = canvas.document
        sel = doc.selection
        if sel is not None and sel.contains(x, y) and current_mask(doc) is None:
            self._patch_start = (x, y)
            self._patch_shift = (0, 0)
            return
        self._lassoing = True
        self.selecting.press(canvas, "lasso", x, y, modifiers)

    def patch_move(self, canvas, x: float, y: float, modifiers, pressed: bool) -> None:
        if self._lassoing:
            self.selecting.move(canvas, "lasso", x, y, modifiers, pressed)
            return
        if self._patch_start is None or not pressed:
            return
        sx, sy = self._patch_start
        self._patch_shift = (round(x - sx), round(y - sy))
        canvas.selection_offset(*self._patch_shift)

    def patch_release(self, canvas, x: float, y: float, modifiers) -> None:
        if self._lassoing:
            self._lassoing = False
            self.selecting.release(canvas, "lasso", x, y, modifiers)
            return
        if self._patch_start is None:
            return
        self._patch_start = None
        canvas.selection_offset(0, 0)
        dx, dy = self._patch_shift
        if dx == 0 and dy == 0:
            return
        doc = canvas.document
        s = self.settings
        mask = doc.selection.full_mask(doc.width, doc.height).astype(np.float32) / 255.0
        name = QCoreApplication.translate("Commands", hl.PATCH_NAME)
        from photonux.ui.main_window import busy_cursor
        with busy_cursor():
            command = hl.patch_command(doc, doc.active, mask, dx, dy, s.patch_mode,
                                       s.patch_transparent, name=name)
        if command is not None:
            canvas.history.push(command)
        else:
            canvas.viewport().update()

    def patch_busy(self) -> bool:
        return self._patch_start is not None or self._lassoing

