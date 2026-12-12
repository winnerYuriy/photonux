"""Інструменти, що працюють мишею на полотні: пензель, олівець, гумка,
заливка, піпетка. Полотно передає сюди натискання, рух і відпускання миші
в координатах документа; тут — уся поведінка, як у CS5.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, Qt, QTimer

from photonux.core.brush import Stroke
from photonux.core.fill import fill
from photonux.core.sample import sample_color
from photonux.ui.selecting import SELECTION_TOOLS, SelectionHandler

# Назви кроків історії (контекст "Commands")
STEP_NAMES = {
    "brush": QT_TRANSLATE_NOOP("Commands", "Brush Tool"),
    "pencil": QT_TRANSLATE_NOOP("Commands", "Pencil"),
    "eraser": QT_TRANSLATE_NOOP("Commands", "Eraser"),
    "paint_bucket": QT_TRANSLATE_NOOP("Commands", "Paint Bucket"),
}

LOCKED_MESSAGE = QT_TRANSLATE_NOOP("Painting", "Could not use the %1 because the layer is locked.")
HIDDEN_MESSAGE = QT_TRANSLATE_NOOP("Painting",
                                   "Could not use the %1 because the target layer is hidden.")

BRUSH_TOOLS = ("brush", "pencil", "eraser")
AIRBRUSH_INTERVAL = 40   # мс між відбитками «Аерографа», коли миша стоїть
PAINT_TOOLS = BRUSH_TOOLS + ("paint_bucket",)


class ToolController:
    """Обробляє мишу на полотні для вибраного інструмента.

    window — головне вікно: кольори, параметри, повідомлення про помилки.
    """

    def __init__(self, window) -> None:
        self.window = window
        self.stroke: Stroke | None = None
        self.stroke_tool: str | None = None
        self.sampling = False   # тягнемо піпетку (або Alt з пензлем)
        self.selecting = SelectionHandler(window)
        # «Аерограф»: поки кнопка натиснута, фарба накопичується й без руху миші
        self.airbrush_timer = QTimer()
        self.airbrush_timer.setInterval(AIRBRUSH_INTERVAL)
        self.airbrush_timer.timeout.connect(self._airbrush_tick)
        self._stroke_canvas = None

    @property
    def tool_id(self) -> str:
        return self.window.toolbox.current.id

    def handles(self, tool_id: str | None = None) -> bool:
        return (tool_id or self.tool_id) in PAINT_TOOLS + ("eyedropper",) + SELECTION_TOOLS

    def brush_size(self) -> int | None:
        """Діаметр пензля для курсора-кола (None — інструмент без пензля)."""
        if self.tool_id in BRUSH_TOOLS:
            return self.window.tool_settings.brush_for(self.tool_id).size
        return None

    # --- події миші ----------------------------------------------------

    def press(self, canvas, x: float, y: float, modifiers) -> None:
        tool = self.tool_id
        if tool in SELECTION_TOOLS:
            self.selecting.press(canvas, tool, x, y, modifiers)
            return
        alt = bool(modifiers & Qt.AltModifier)
        if tool == "eyedropper" or (alt and tool in PAINT_TOOLS):
            # Alt з пензлем чи заливкою — тимчасова піпетка (як у CS5).
            # Піпеткою Alt+клік бере фоновий колір.
            self.sampling = True
            self._sample(canvas, x, y, background=(alt and tool == "eyedropper"))
            return
        if tool == "paint_bucket":
            self._fill(canvas, x, y)
            return
        if tool in BRUSH_TOOLS:
            self._start_stroke(canvas, x, y, bool(modifiers & Qt.ShiftModifier))

    def move(self, canvas, x: float, y: float, modifiers, pressed: bool = True) -> None:
        tool = self.tool_id
        if tool in SELECTION_TOOLS:
            self.selecting.move(canvas, tool, x, y, modifiers, pressed)
            return
        if not pressed:
            return
        if self.sampling:
            tool = self.tool_id
            self._sample(canvas, x, y,
                         background=bool(modifiers & Qt.AltModifier) and tool == "eyedropper")
        elif self.stroke is not None:
            rect = self.stroke.dab_to(x, y)
            if rect is not None:
                canvas.update_doc_rect(rect)

    def release(self, canvas, x: float, y: float, modifiers=Qt.NoModifier) -> None:
        if self.tool_id in SELECTION_TOOLS:
            self.selecting.release(canvas, self.tool_id, x, y, modifiers)
            return
        self.sampling = False
        self.airbrush_timer.stop()
        if self.stroke is None:
            return
        stroke, self.stroke = self.stroke, None
        canvas.last_paint_point = (x, y)
        rect = stroke.flush()     # кінець згладженого мазка
        if rect is not None:
            canvas.update_doc_rect(rect)
        command = stroke.finish(STEP_NAMES[self.stroke_tool])
        if command is not None:
            canvas.history.push(command)

    def double_click(self, canvas, x: float, y: float) -> None:
        if self.tool_id in SELECTION_TOOLS:
            self.selecting.double_click(canvas, self.tool_id)

    def key(self, canvas, key: int, modifiers) -> bool:
        """Клавіша на полотні (Enter, Esc, Backspace…). True — оброблено."""
        if self.tool_id in SELECTION_TOOLS:
            return self.selecting.key(canvas, self.tool_id, key)
        return False

    def draw_overlay(self, canvas, painter, modifiers) -> None:
        if self.tool_id in SELECTION_TOOLS:
            self.selecting.draw_overlay(canvas, painter, self.tool_id, modifiers)

    def tool_changed(self) -> None:
        """Інший інструмент — незавершена побудова скасовується."""
        self.selecting.reset()

    # --- дії -------------------------------------------------------------

    def _can_paint(self, canvas) -> bool:
        doc = canvas.document
        reason = Stroke.blocked_reason(doc, doc.active)
        if reason is None:
            return True
        tool = self.window.tool_title(self.tool_id)
        message = LOCKED_MESSAGE if reason == "locked" else HIDDEN_MESSAGE
        text = QCoreApplication.translate("Painting", message)
        self.window.show_error(text.replace("%1", tool))
        return False

    def _start_stroke(self, canvas, x: float, y: float, shift: bool) -> None:
        if not self._can_paint(canvas):
            return
        doc = canvas.document
        tool = self.tool_id
        colors = self.window.colors
        color = colors.foreground
        if tool == "pencil" and self.window.tool_settings.pencil_auto_erase:
            # «Автостирання»: якщо починаємо на основному кольорі — малюємо фоновим
            ix, iy = int(math.floor(x)), int(math.floor(y))
            if 0 <= ix < doc.width and 0 <= iy < doc.height:
                if tuple(doc.layers[doc.active].pixels[iy, ix, :3]) == tuple(color):
                    color = colors.background
        self.stroke = Stroke(doc, doc.active, color,
                             self.window.tool_settings.brush_for(tool),
                             erase=(tool == "eraser"), background_color=colors.background,
                             selection=doc.selection)
        self.stroke_tool = tool
        last = getattr(canvas, "last_paint_point", None)
        if shift and last is not None:
            # Shift+клік: пряма лінія від попередньої точки
            self.stroke.dab_to(*last)
        rect = self.stroke.dab_to(x, y)
        if shift and last is not None:
            rect = self.stroke.changed_rect()
        if rect is not None:
            canvas.update_doc_rect(rect)
        if self.stroke.settings.airbrush and tool != "pencil":
            self._stroke_canvas = canvas
            self.airbrush_timer.start()

    def _airbrush_tick(self) -> None:
        if self.stroke is None:
            self.airbrush_timer.stop()
            return
        rect = self.stroke.airbrush_tick()
        if rect is not None and self._stroke_canvas is not None:
            self._stroke_canvas.update_doc_rect(rect)

    def _fill(self, canvas, x: float, y: float) -> None:
        if not self._can_paint(canvas):
            return
        doc = canvas.document
        from photonux.ui.main_window import busy_cursor
        with busy_cursor():
            command = fill(doc, doc.active, int(math.floor(x)), int(math.floor(y)),
                           self.window.colors.foreground, self.window.tool_settings.fill,
                           STEP_NAMES["paint_bucket"], selection=doc.selection)
        if command is not None:
            canvas.history.push(command)

    def _sample(self, canvas, x: float, y: float, background: bool) -> None:
        s = self.window.tool_settings
        color = sample_color(canvas.document, int(math.floor(x)), int(math.floor(y)),
                             s.sample_size, s.sample_all_layers)
        if color is None:
            return
        if background:
            self.window.colors.set_background(color)
        else:
            self.window.colors.set_foreground(color)
