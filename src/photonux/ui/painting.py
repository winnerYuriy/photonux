"""Інструменти, що працюють мишею на полотні: пензель, олівець, гумка,
заливка, піпетка. Полотно передає сюди натискання, рух і відпускання миші
в координатах документа; тут — уся поведінка, як у CS5.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QCoreApplication, Qt, QTimer

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core import retouch as rt
from photonux.core.brush import Stroke
from photonux.core.fill import fill
from photonux.core.mask import MaskStroke, current_mask, gray_color, patch_for, proxy_for
from photonux.core.mask_tools import items_move_blocked, new_items_mover
from photonux.core.move import auto_select_layer
from photonux.core.selection import SelectCommand, snap_45
from photonux.core.sample import sample_color
from photonux.ui.cloning import CLONE_TOOLS, CloneHandler
from photonux.ui.cropping import CropHandler
from photonux.ui.gradienting import GradientHandler
from photonux.ui.healing import HealingHandler
from photonux.ui.selecting import SELECTION_TOOLS, SelectionHandler
from photonux.ui.transforming import TransformHandler
from photonux.ui.type_tool import TYPE_TOOLS, TypeHandler

# Назви кроків історії (контекст "Commands")
STEP_NAMES = {
    "brush": QT_TRANSLATE_NOOP("Commands", "Brush Tool"),
    "pencil": QT_TRANSLATE_NOOP("Commands", "Pencil"),
    "eraser": QT_TRANSLATE_NOOP("Commands", "Eraser"),
    "clone_stamp": QT_TRANSLATE_NOOP("Commands", "Clone Stamp"),
    "pattern_stamp": QT_TRANSLATE_NOOP("Commands", "Pattern Stamp"),
    "spot_healing": QT_TRANSLATE_NOOP("Commands", "Spot Healing Brush"),
    "healing_brush": QT_TRANSLATE_NOOP("Commands", "Healing Brush"),
    "paint_bucket": QT_TRANSLATE_NOOP("Commands", "Paint Bucket"),
    **rt.STEP_NAMES,
}

LOCKED_MESSAGE = QT_TRANSLATE_NOOP("Painting", "Could not use the %1 because the layer is locked.")
HIDDEN_MESSAGE = QT_TRANSLATE_NOOP("Painting",
                                   "Could not use the %1 because the target layer is hidden.")
NOT_EDITABLE_MESSAGE = QT_TRANSLATE_NOOP(
    "Painting", "Could not use the %1 because the content of the layer is not directly editable.")

BRUSH_TOOLS = ("brush", "pencil", "clone_stamp", "pattern_stamp", "eraser", "spot_healing",
               "healing_brush") + rt.TOOLS
# Група J без пензля: латка й червоні очі
CLICK_TOOLS = ("patch", "red_eye", "magic_wand")
# З якими інструментами Ctrl тимчасово вмикає «Переміщення» (як у CS5)
TEMP_MOVE_TOOLS = ("brush", "pencil", "clone_stamp", "pattern_stamp", "eraser", "paint_bucket",
                   "gradient",
                   "eyedropper",
                   "rect_marquee", "elliptical_marquee", "lasso", "polygonal_lasso",
                   "spot_healing", "healing_brush", "patch", "red_eye",
                   "magic_wand", "type_horizontal", "type_vertical",
                   "type_mask_horizontal", "type_mask_vertical") + rt.TOOLS
ARROWS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
MOVE_SELECTION = QT_TRANSLATE_NOOP("Commands", "Move Selection")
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
        self.cropping = CropHandler(window)
        self.transforming = TransformHandler(window)
        self.cloning = CloneHandler(window)
        self.healing = HealingHandler(window, self.cloning, self.selecting)
        self.gradient = GradientHandler(window)
        self.typing = TypeHandler(window)
        self.mover = None          # тягнемо інструментом «Переміщення»
        self._move_start: tuple[float, float] | None = None
        # «Аерограф»: поки кнопка натиснута, фарба накопичується й без руху миші
        self.airbrush_timer = QTimer()
        self.airbrush_timer.setInterval(AIRBRUSH_INTERVAL)
        self.airbrush_timer.timeout.connect(self._airbrush_tick)
        self._stroke_canvas = None

    @property
    def tool_id(self) -> str:
        return self.window.toolbox.current.id

    def handles(self, tool_id: str | None = None) -> bool:
        if self.transforming.active():
            return True
        return (tool_id or self.tool_id) in (PAINT_TOOLS + ("eyedropper", "move", "crop", "gradient")
                                             + SELECTION_TOOLS + CLICK_TOOLS + TYPE_TOOLS)

    def brush_size(self) -> int | None:
        """Діаметр пензля для курсора-кола (None — інструмент без пензля)."""
        if self.tool_id in BRUSH_TOOLS:
            return self.window.tool_settings.brush_for(self.tool_id).size
        return None

    # --- події миші ----------------------------------------------------

    def press(self, canvas, x: float, y: float, modifiers) -> None:
        if self.transforming.active():
            self.transforming.press(canvas, x, y, modifiers)
            return
        tool = self.tool_id
        ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        if tool == "move" or (ctrl and tool in TEMP_MOVE_TOOLS):
            # Ctrl з іншими інструментами тимчасово вмикає «Переміщення», як у CS5;
            # з самим «Переміщенням» Ctrl перемикає «Автовибір»
            self._start_move(canvas, x, y, auto_toggle=(tool == "move" and ctrl))
            return
        if tool == "crop":
            self.cropping.press(canvas, x, y, modifiers)
            return
        if tool in TYPE_TOOLS:
            self.typing.press(canvas, x, y, modifiers)
            return
        if tool in SELECTION_TOOLS:
            self.selecting.press(canvas, tool, x, y, modifiers)
            return
        if tool == "magic_wand":
            self.selecting.wand(canvas, x, y, modifiers)
            return
        if tool == "patch":
            if self._can_heal(canvas):
                self.healing.patch_press(canvas, x, y, modifiers)
            return
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        if tool in CLONE_TOOLS and alt:
            # Alt+клік штампом і відновлювальним пензлем — точка джерела (а не піпетка)
            self.cloning.set_source(canvas, x, y)
            return
        if tool == "red_eye":
            if self._can_paint(canvas):
                self.healing.red_eye(canvas, x, y)
            return
        if tool == "eyedropper" or (alt and (tool in PAINT_TOOLS or tool == "gradient")
                                    and tool not in rt.TOOLS):
            # Alt з пензлем чи заливкою — тимчасова піпетка (як у CS5).
            # Піпеткою Alt+клік бере фоновий колір.
            self.sampling = True
            self._sample(canvas, x, y, background=(alt and tool == "eyedropper"))
            return
        if tool == "paint_bucket":
            self._fill(canvas, x, y)
            return
        if tool == "gradient":
            if self._can_paint(canvas):
                self.gradient.press(canvas, x, y)
            return
        if tool in rt.TOOLS:
            # Alt: освітлювач ↔ затемнювач, розмиття ↔ різкість, палець — «Малювання пальцем»
            self._start_retouch(canvas, x, y, bool(modifiers & Qt.KeyboardModifier.ShiftModifier), alt)
            return
        if tool in BRUSH_TOOLS:
            self._start_stroke(canvas, x, y, bool(modifiers & Qt.KeyboardModifier.ShiftModifier))

    def move(self, canvas, x: float, y: float, modifiers, pressed: bool = True) -> None:
        if self.transforming.active():
            self.transforming.move(canvas, x, y, modifiers, pressed)
            return
        tool = self.tool_id
        if self.mover is not None:
            if pressed:
                self._drag_move(canvas, x, y, bool(modifiers & Qt.KeyboardModifier.ShiftModifier))
            return
        if tool == "crop":
            self.cropping.move(canvas, x, y, modifiers, pressed)
            return
        if tool in TYPE_TOOLS:
            self.typing.move(canvas, x, y, modifiers, pressed)
            return
        if tool in SELECTION_TOOLS:
            self.selecting.move(canvas, tool, x, y, modifiers, pressed)
            return
        if tool == "patch":
            self.healing.patch_move(canvas, x, y, modifiers, pressed)
            return
        if not pressed:
            return
        if self.gradient.active():
            self.gradient.move(canvas, x, y, bool(modifiers & Qt.KeyboardModifier.ShiftModifier))
            return
        if self.sampling:
            tool = self.tool_id
            self._sample(canvas, x, y,
                         background=bool(modifiers & Qt.KeyboardModifier.AltModifier) and tool == "eyedropper")
        elif self.stroke is not None:
            rect = self.stroke.dab_to(x, y)
            if rect is not None:
                canvas.update_doc_rect(rect)

    def release(self, canvas, x: float, y: float, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        if self.transforming.active():
            self.transforming.release(canvas, x, y, modifiers)
            return
        if self.mover is not None:
            self._finish_move(canvas)
            return
        if self._move_start is not None:   # пересування не почалось (шар закріплено)
            self._move_start = None
            return
        if self.tool_id == "crop":
            self.cropping.release(canvas, x, y, modifiers)
            return
        if self.tool_id in TYPE_TOOLS:
            self.typing.release(canvas, x, y, modifiers)
            return
        if self.tool_id in SELECTION_TOOLS:
            self.selecting.release(canvas, self.tool_id, x, y, modifiers)
            return
        if self.tool_id == "patch":
            self.healing.patch_release(canvas, x, y, modifiers)
            return
        if self.gradient.active():
            self.gradient.release(canvas, x, y, bool(modifiers & Qt.KeyboardModifier.ShiftModifier))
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
        heal = self.stroke_tool in ("spot_healing", "healing_brush")
        if heal:
            # Відновлення рахується після відпускання кнопки
            from photonux.ui.background import busy_cursor
            with busy_cursor():
                command = stroke.finish(STEP_NAMES[self.stroke_tool])
        else:
            command = stroke.finish(STEP_NAMES[self.stroke_tool])
        if heal and stroke.changed_rect() is not None:
            canvas.update_doc_rect(stroke.changed_rect())
        if command is not None:
            canvas.history.push(command)

    def double_click(self, canvas, x: float, y: float) -> None:
        if self.transforming.active():
            self.transforming.double_click(canvas, x, y)
            return
        if self.tool_id == "crop":
            self.cropping.double_click(canvas, x, y)
        if self.tool_id in TYPE_TOOLS:
            self.typing.double_click(canvas, x, y)
        if self.tool_id in SELECTION_TOOLS:
            self.selecting.double_click(canvas, self.tool_id)

    def key_event(self, canvas, event) -> bool:
        """Клавіша з текстом (набір тексту). True — оброблено, далі не передавати."""
        if self.typing.active():
            return self.typing.key_event(canvas, event)
        return False

    def consumes_shortcut(self, event) -> bool:
        """Під час набору тексту клавіші йдуть у текст, а не в меню (як у CS5)."""
        return self.typing.consumes(event)

    def key(self, canvas, key: int, modifiers) -> bool:
        """Клавіша на полотні (Enter, Esc, Backspace, стрілки…). True — оброблено."""
        if self.transforming.active():
            return self.transforming.key(canvas, key)
        if key in ARROWS and self.mover is None and not self.selecting.busy():
            dx, dy = ARROWS[key]
            step = 10 if modifiers & Qt.KeyboardModifier.ShiftModifier else 1
            if self.tool_id == "move" or (modifiers & Qt.KeyboardModifier.ControlModifier
                                          and self.tool_id in TEMP_MOVE_TOOLS):
                self.nudge(canvas, dx * step, dy * step)
                return True
            if self.tool_id in SELECTION_TOOLS and canvas.document.selection is not None:
                # Стрілки з інструментом виділення зсувають лише межу виділення
                doc = canvas.document
                moved = doc.selection.offset(dx * step, dy * step, doc.width, doc.height)
                canvas.history.push(SelectCommand(MOVE_SELECTION, moved))
                return True
        if self.tool_id == "crop":
            return self.cropping.key(canvas, key)
        if self.tool_id in SELECTION_TOOLS:
            return self.selecting.key(canvas, self.tool_id, key)
        return False

    # --- «Переміщення» -----------------------------------------------------

    def _new_mover(self, canvas):
        doc = canvas.document
        # Вибрано кілька шарів чи групу — рухаються всі разом (як у CS5)
        indices = doc.selected_indices()
        reason = items_move_blocked(doc, indices, doc.selection)
        if reason is not None:
            self.window.show_error(self.window.layer_blocked_text(reason))
            return None
        return new_items_mover(doc, indices, doc.selection, self.window.colors.background)

    def _start_move(self, canvas, x: float, y: float, auto_toggle: bool) -> None:
        # Ctrl+перетягування під час набору: спершу завершуємо набір (відхилення:
        # у CS5 набір триває й після переміщення)
        self.typing.commit()
        doc = canvas.document
        self._move_start = (x, y)
        auto = self.window.tool_settings.auto_select_layer != auto_toggle
        if auto and doc.selection is None:
            index = auto_select_layer(doc, int(math.floor(x)), int(math.floor(y)),
                                      self.window.tool_settings.auto_select_target)
            if index is not None and index != doc.active:
                self.window.layers_panel.select_layer(index)
        self.mover = self._new_mover(canvas)

    def _drag_move(self, canvas, x: float, y: float, shift: bool) -> None:
        sx, sy = self._move_start
        if shift:
            # Shift — лише по горизонталі, вертикалі чи під 45°
            x, y = snap_45((sx, sy), (x, y))
        rect = self.mover.move_to(round(x - sx), round(y - sy))
        canvas.update_doc_rect(rect)
        canvas.selection_offset(self.mover.dx, self.mover.dy)

    def _finish_move(self, canvas) -> None:
        mover, self.mover = self.mover, None
        self._move_start = None
        canvas.selection_offset(0, 0)
        command = mover.finish()
        if command is not None:
            canvas.history.push(command)
        else:
            canvas.refresh()

    def nudge(self, canvas, dx: int, dy: int) -> None:
        """Стрілки з «Переміщенням»: зсув на 1 піксель (Shift — на 10)."""
        mover = self._new_mover(canvas)
        if mover is None:
            return
        mover.move_to(dx, dy)
        command = mover.finish()
        if command is not None:
            canvas.history.push(command)

    def draw_overlay(self, canvas, painter, modifiers) -> None:
        if self.transforming.active():
            self.transforming.draw_overlay(canvas, painter)
            return
        if self.tool_id == "crop":
            self.cropping.draw_overlay(canvas, painter)
        if self.tool_id in TYPE_TOOLS or self.typing.active():
            self.typing.draw_overlay(canvas, painter)
        if self.tool_id in SELECTION_TOOLS:
            self.selecting.draw_overlay(canvas, painter, self.tool_id, modifiers)
        if self.tool_id in CLONE_TOOLS:
            self.cloning.draw_overlay(canvas, painter, self.stroke, self.tool_id)
        if self.tool_id == "patch":
            self.selecting.draw_overlay(canvas, painter, "lasso", modifiers)
            self.healing.draw_patch_overlay(canvas, painter)
        self.gradient.draw_overlay(canvas, painter)

    def needs_full_repaint(self) -> bool:
        """Рух миші змінює не лише коло пензля (накладання й хрестик штампа)."""
        return self.tool_id in CLONE_TOOLS and self.cloning.source.is_set

    def tool_changed(self) -> None:
        """Інший інструмент — незавершена побудова скасовується, трансформування
        застосовується (відхилення: CS5 питає)."""
        self.transforming.commit()
        self.typing.commit()      # як у CS5: інший інструмент завершує набір
        self.selecting.reset()
        self.gradient.cancel()
        if self.cropping.active():
            self.cropping.cancel()   # відхилення: CS5 питає, чи обрізати

    # --- дії -------------------------------------------------------------

    def _can_paint(self, canvas) -> bool:
        doc = canvas.document
        if doc.quick_mask is not None:
            return True  # «Швидка маска» — окремий канал, замки шару на неї не діють
        reason = Stroke.blocked_reason(doc, doc.active)
        if reason is None:
            return True
        if reason == "not_editable" and doc.layers[doc.active].is_text:
            # Як у CS5: запропонувати раструвати текст і малювати далі
            return self.window.ask_rasterize_type()
        tool = self.window.tool_title(self.tool_id)
        message = {"locked": LOCKED_MESSAGE, "not_editable": NOT_EDITABLE_MESSAGE}.get(
            reason, HIDDEN_MESSAGE)
        text = QCoreApplication.translate("Painting", message)
        self.window.show_error(text.replace("%1", tool))
        return False

    def _can_heal(self, canvas) -> bool:
        """Латка змінює пікселі шару, тож діють ті самі замки, що й для пензля."""
        return self._can_paint(canvas)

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
                layer = doc.layers[doc.active]
                target_mask = current_mask(doc)
                if target_mask is not None:
                    under = (int(target_mask.mask[iy, ix]),) * 3
                    target = gray_color(color)
                else:
                    under, target = tuple(layer.pixels[iy, ix, :3]), tuple(color)
                if under == target:
                    color = colors.background
        if tool in CLONE_TOOLS:
            last = getattr(canvas, "last_paint_point", None)
            start = last if (shift and last is not None) else (x, y)
            self.stroke = self.cloning.new_stroke(canvas, *start, tool=tool)
            if self.stroke is None:
                return
            self._continue_stroke(canvas, tool, x, y, shift)
            return
        if tool == "spot_healing":
            self.stroke = self.healing.new_spot_stroke(canvas)
            self._continue_stroke(canvas, tool, x, y, shift)
            return
        if tool == "pattern_stamp":
            self.stroke = self._pattern_stroke(canvas, x, y)
            self._continue_stroke(canvas, tool, x, y, shift)
            return
        # По масці малюємо тим самим пензлем, але відтінками сірого
        stroke_class = MaskStroke if current_mask(doc) is not None else Stroke
        self.stroke = stroke_class(doc, doc.active, color,
                                   self.window.tool_settings.brush_for(tool),
                                   erase=(tool == "eraser"), background_color=colors.background,
                                   selection=doc.selection)
        self._continue_stroke(canvas, tool, x, y, shift)

    def _pattern_stroke(self, canvas, x: float, y: float):
        """Мазок «Візерункового штампа» (по масці — відтінками сірого)."""
        from photonux.core.pattern_stamp import PatternStroke
        from photonux.ui.pattern_widgets import shared_library

        doc = canvas.document
        s = self.window.tool_settings
        pattern = s.pattern_stamp_pattern
        if pattern is None:
            patterns = shared_library().patterns
            from photonux.core.pattern import default_pattern
            pattern = patterns[0] if patterns else default_pattern()
        brush = s.brush_for("pattern_stamp")
        options = dict(aligned=s.pattern_stamp_aligned,
                       impressionist=s.pattern_stamp_impressionist, selection=doc.selection)
        if current_mask(doc) is not None:
            return MaskStroke(doc, doc.active, (0, 0, 0), brush, selection=doc.selection,
                              make_stroke=lambda proxy: PatternStroke(
                                  proxy, 0, brush, pattern, (x, y), gray=True, **options))
        return PatternStroke(doc, doc.active, brush, pattern, (x, y), **options)

    def _start_retouch(self, canvas, x: float, y: float, shift: bool, alt: bool) -> None:
        """Освітлювач, затемнювач, губка, розмиття, різкість, палець (етап 13а)."""
        if not self._can_paint(canvas):
            return
        from dataclasses import replace
        doc = canvas.document
        tool = self.tool_id
        settings = self.window.tool_settings
        options = replace(settings.retouch_options(tool),
                          foreground=tuple(self.window.colors.foreground))
        kind = tool
        if alt:
            if tool == rt.SMUDGE:
                options.finger_painting = not options.finger_painting
            else:
                kind = rt.alt_partner(tool)
        brush = settings.brush_for(tool)
        if current_mask(doc) is not None:
            # По масці — у відтінках сірого, через «замісник» (як пензель)
            self.stroke = MaskStroke(
                doc, doc.active, (0, 0, 0), brush, selection=doc.selection,
                make_stroke=lambda proxy: rt.RetouchStroke(
                    proxy, 0, brush, kind, replace(options, sample_all=False),
                    selection=doc.selection, gray=True))
        else:
            self.stroke = rt.RetouchStroke(doc, doc.active, brush, kind, options,
                                           selection=doc.selection)
        self._continue_stroke(canvas, kind, x, y, shift)

    def _continue_stroke(self, canvas, tool: str, x: float, y: float, shift: bool) -> None:
        """Перші відбитки нового мазка (Shift+клік — лінія від попередньої точки)."""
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
        from photonux.ui.background import busy_cursor
        on_mask = current_mask(doc) is not None
        target = proxy_for(doc) if on_mask else doc
        settings = self.window.tool_settings.fill
        pattern = None
        if settings.source == "pattern":
            from photonux.ui.pattern_widgets import shared_library
            pattern = settings.pattern
            if pattern is None and shared_library().patterns:
                pattern = shared_library().patterns[0]
        with busy_cursor():
            command = fill(target, 0 if on_mask else doc.active,
                           int(math.floor(x)), int(math.floor(y)),
                           gray_color(self.window.colors.foreground) if on_mask
                           else self.window.colors.foreground,
                           settings, STEP_NAMES["paint_bucket"], selection=doc.selection,
                           pattern=pattern, gray=on_mask)
            if on_mask:
                command = patch_for(doc, command)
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
