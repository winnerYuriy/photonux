"""Інструменти виділення на полотні: прямокутне й овальне виділення (M),
ласо й багатокутне ласо (L). Поведінка й клавіші — як у CS5:

- Shift на початку — додати до виділення, Alt — відняти, Shift+Alt — перетин;
- Shift під час перетягування — квадрат/коло, Alt — від центру
  (діє, якщо клавішу натиснули вже після початку);
- клік без перетягування знімає виділення;
- перетягування всередині виділення в режимі «Нове» пересуває саме виділення;
- багатокутне ласо: клік — точка, подвійний клік або Enter — замкнути,
  Esc — скасувати, Backspace — прибрати останню точку, Shift — кут 45°.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.select_color import wand_mask
from photonux.core.selection import SelectCommand, Selection, combine, marquee_rect, snap_45

SELECTION_TOOLS = ("rect_marquee", "elliptical_marquee", "lasso", "polygonal_lasso")

STEP_NAMES = {
    "rect_marquee": QT_TRANSLATE_NOOP("Commands", "Rectangular Marquee"),
    "elliptical_marquee": QT_TRANSLATE_NOOP("Commands", "Elliptical Marquee"),
    "lasso": QT_TRANSLATE_NOOP("Commands", "Lasso"),
    "polygonal_lasso": QT_TRANSLATE_NOOP("Commands", "Polygonal Lasso"),
    "magic_wand": QT_TRANSLATE_NOOP("Commands", "Magic Wand"),
    "deselect": QT_TRANSLATE_NOOP("Commands", "Deselect"),
    "move_selection": QT_TRANSLATE_NOOP("Commands", "Move Selection"),
}

DRAG_THRESHOLD = 2.0  # екранні пікселі: менше — це клік


def op_from_modifiers(modifiers, default: str) -> str:
    shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
    alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
    if shift and alt:
        return "intersect"
    if shift:
        return "add"
    if alt:
        return "subtract"
    return default


class SelectionHandler:
    def __init__(self, window) -> None:
        self.window = window
        self.reset()

    def reset(self) -> None:
        self.start: tuple[float, float] | None = None
        self.end: tuple[float, float] | None = None
        self.op = "new"
        self.points: list[tuple[float, float]] = []   # ласо
        self.hover: tuple[float, float] | None = None  # багатокутне ласо: де курсор
        self.moving: Selection | None = None          # пересування виділення
        self.dragged = False
        # Shift/Alt, утримані з початку, означають спосіб поєднання — для квадрата
        # чи центру їх треба відпустити й натиснути знову
        self._held_at_start: set[str] = set()

    @property
    def settings(self):
        return self.window.tool_settings

    # --- миша ------------------------------------------------------------

    def press(self, canvas, tool: str, x: float, y: float, modifiers) -> None:
        doc = canvas.document
        if tool == "polygonal_lasso":
            if not self.points:
                self.op = op_from_modifiers(modifiers, self.settings.selection_op)
                self.points = [(x, y)]
            else:
                point = snap_45(self.points[-1], (x, y)) if modifiers & Qt.KeyboardModifier.ShiftModifier \
                    else (x, y)
                first = self.points[0]
                close = math.hypot(point[0] - first[0], point[1] - first[1]) * canvas.zoom < 6
                if close and len(self.points) >= 3:
                    self.finish_polygon(canvas)
                    return
                self.points.append(point)
            canvas.viewport().update()
            return
        self.op = op_from_modifiers(modifiers, self.settings.selection_op)
        self.start = self.end = (x, y)
        self.dragged = False
        self._held_at_start = {name for name, flag in (("shift", Qt.KeyboardModifier.ShiftModifier),
                                                       ("alt", Qt.KeyboardModifier.AltModifier))
                               if modifiers & flag}
        if (self.op == "new" and doc.selection is not None and tool != "lasso"
                and doc.selection.contains(x, y)):
            self.moving = doc.selection
        if tool == "lasso":
            self.points = [(x, y)]

    def move(self, canvas, tool: str, x: float, y: float, modifiers, pressed: bool) -> None:
        if tool == "polygonal_lasso":
            self.hover = snap_45(self.points[-1], (x, y)) \
                if self.points and modifiers & Qt.KeyboardModifier.ShiftModifier else (x, y)
            canvas.viewport().update()
            return
        if not pressed or self.start is None:
            return
        for name, flag in (("shift", Qt.KeyboardModifier.ShiftModifier), ("alt", Qt.KeyboardModifier.AltModifier)):
            if not modifiers & flag:
                self._held_at_start.discard(name)
        self.end = (x, y)
        sx, sy = self.start
        if math.hypot(x - sx, y - sy) * canvas.zoom >= DRAG_THRESHOLD:
            self.dragged = True
        if tool == "lasso":
            self.points.append((x, y))
        if self.moving is not None:
            doc = canvas.document
            moved = self.moving.offset(round(x - sx), round(y - sy), doc.width, doc.height)
            doc.selection = moved
            canvas.selection_changed()
        canvas.viewport().update()

    def _flags(self, modifiers) -> tuple[bool, bool]:
        constrain = bool(modifiers & Qt.KeyboardModifier.ShiftModifier) and "shift" not in self._held_at_start
        center = bool(modifiers & Qt.KeyboardModifier.AltModifier) and "alt" not in self._held_at_start
        return constrain, center

    def current_rect(self, modifiers):
        constrain, center = self._flags(modifiers)
        s = self.settings
        return marquee_rect(self.start, self.end, constrain, center, s.marquee_style,
                            s.style_width, s.style_height)

    def release(self, canvas, tool: str, x: float, y: float, modifiers) -> None:
        if tool == "polygonal_lasso" or self.start is None:
            return
        doc = canvas.document
        self.end = (x, y)
        if self.moving is not None:
            moved, before = doc.selection, self.moving
            doc.selection = before
            if self.dragged and moved is not before:
                canvas.history.push(SelectCommand(STEP_NAMES["move_selection"], moved))
            self.reset()
            canvas.selection_changed()
            return
        s = self.settings
        fixed = s.marquee_style == "fixed_size" and tool != "lasso"
        if not self.dragged and not fixed:
            # Клік без перетягування в режимі «Нове» знімає виділення
            if self.op == "new" and doc.selection is not None:
                canvas.history.push(SelectCommand(STEP_NAMES["deselect"], None))
            self.reset()
            canvas.selection_changed()
            return
        if tool == "lasso":
            shape = Selection.polygon(self.points, doc.width, doc.height, s.anti_alias, s.feather)
        else:
            rx, ry, rw, rh = self.current_rect(modifiers)
            if tool == "rect_marquee":
                shape = Selection.rect(rx, ry, rw, rh, doc.width, doc.height, s.feather)
            else:
                shape = Selection.ellipse(rx, ry, rw, rh, doc.width, doc.height,
                                          s.anti_alias, s.feather)
        self._apply(canvas, tool, shape)

    def _apply(self, canvas, tool: str, shape: Selection | None) -> None:
        doc = canvas.document
        result = combine(doc.selection, shape, self.op)
        if result is not doc.selection:
            canvas.history.push(SelectCommand(STEP_NAMES[tool], result))
        self.reset()
        canvas.selection_changed()

    def wand(self, canvas, x: float, y: float, modifiers) -> None:
        """Клік чарівною паличкою (Shift — додати, Alt — відняти, Shift+Alt — перетин)."""
        doc = canvas.document
        ix, iy = int(math.floor(x)), int(math.floor(y))
        if not (0 <= ix < doc.width and 0 <= iy < doc.height):
            return
        self.op = op_from_modifiers(modifiers, self.settings.selection_op)
        wand = self.settings.wand
        layer = doc.layers[doc.active]
        # Як у CS5: пікселі вибраного шару, або зведене зображення («Зразок з усіх
        # шарів», група чи шар без пікселів)
        if wand.sample_all or layer.is_group or not layer.has_pixels:
            image = doc.composite()
        else:
            image = layer.pixels
        within = None
        if self.op in ("subtract", "intersect") and doc.selection is not None:
            within = doc.selection.full_mask(doc.width, doc.height)
        mask = wand_mask(image, ix, iy, wand, within)
        shape = Selection._finish(0, 0, mask, doc.width, doc.height)
        if shape is None and self.op in ("add", "subtract"):
            self.reset()
            return
        self._apply(canvas, "magic_wand", shape)

    def finish_polygon(self, canvas) -> None:
        doc = canvas.document
        s = self.settings
        shape = Selection.polygon(self.points, doc.width, doc.height, s.anti_alias, s.feather)
        self._apply(canvas, "polygonal_lasso", shape)

    def double_click(self, canvas, tool: str) -> None:
        if tool == "polygonal_lasso" and len(self.points) >= 3:
            self.finish_polygon(canvas)

    def key(self, canvas, tool: str, key: int) -> bool:
        if tool != "polygonal_lasso" or not self.points:
            return False
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if len(self.points) >= 3:
                self.finish_polygon(canvas)
            else:
                self.reset()
        elif key == Qt.Key.Key_Escape:
            self.reset()
        elif key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.points.pop()
        else:
            return False
        canvas.viewport().update()
        return True

    def busy(self) -> bool:
        """Чи триває побудова (багатокутне ласо)."""
        return bool(self.points) and self.start is None

    # --- що малювати поверх полотна -----------------------------------------

    def draw_overlay(self, canvas, painter, tool: str, modifiers) -> None:
        pen = QPen(QColor(0, 0, 0), 1, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        white = QPen(QColor(255, 255, 255), 1)
        white.setCosmetic(True)
        path = None
        if tool in ("rect_marquee", "elliptical_marquee") and self.start and self.dragged \
                and self.moving is None:
            rect = QRectF(*self.current_rect(modifiers))
            path = QPainterPath()
            if tool == "rect_marquee":
                path.addRect(rect)
            else:
                path.addEllipse(rect)
        elif tool in ("lasso", "polygonal_lasso") and self.points:
            path = QPainterPath(QPointF(*self.points[0]))
            for p in self.points[1:]:
                path.lineTo(QPointF(*p))
            if tool == "polygonal_lasso" and self.hover is not None:
                path.lineTo(QPointF(*self.hover))
        if path is not None:
            painter.setPen(white)
            painter.drawPath(path)
            painter.setPen(pen)
            painter.drawPath(path)
