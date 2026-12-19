"""Інструмент «Горизонтальний текст» (T) на полотні, як у CS5 (етап 14а).

- клік — точковий текст (рядок без меж), перетягування — абзацний у рамці;
  Alt+клік чи Alt+перетягування — вікно «Розмір абзацного тексту»;
- клік по наявному текстовому шару — правка його тексту;
- курсор, виділення мишею (подвійний клік — слово, потрійний — рядок,
  чотири — абзац, п'ять — увесь текст) і клавішами, Ctrl+A, буфер обміну;
- ✓ на панелі, Ctrl+Enter або Enter на цифровій клавіатурі — завершити,
  ⊘ або Esc — скасувати; вибір іншого інструмента теж завершує набір.

Поки триває набір, наявний шар оновлюється на місці (без «Історії»): так
одразу видно стиль шару. Новий текст до завершення малюється поверх полотна.
Завершення додає один крок «Історії»: «Текстовий шар» чи «Редагувати текст».
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QPolygonF, QRegion
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QVBoxLayout,
)

from photonux.core import groups as gr
from photonux.core import text as tx
from photonux.core import text_layer as tlayer
from photonux.core.selection import Selection, SelectCommand, combine
from photonux.core.text_layout import TextLayout

TYPE_TOOLS = ("type_horizontal", "type_vertical", "type_mask_horizontal", "type_mask_vertical")
MASK_TOOLS = ("type_mask_horizontal", "type_mask_vertical")
VERTICAL_TOOLS = ("type_vertical", "type_mask_vertical")
MASK_COLOR = (255, 0, 0, 128)    # покриття під час набору текст-маски, як «Швидка маска»
DRAG_MIN = 3            # пікселі екрана: менше — це клік (точковий текст), а не рамка
HANDLE = 7              # розмір ручки рамки на екрані
HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
MULTI_CLICK = 5         # п'ять кліків — увесь текст

# Клавіші форматування CS5: кегль, інтерліньяж і зсув базової лінії — на 2 пт
# (з Alt для кегля чи Ctrl для решти — на 10), кернінг і трекінг — на 20/1000 em (з Ctrl — 100)
STEP_POINTS = 2.0
BIG_POINTS = 10.0
STEP_KERN = 20
BIG_KERN = 100


class ParagraphSizeDialog(QDialog):
    """«Розмір абзацного тексту» (Alt+клік текстовим інструментом), у пунктах."""

    def __init__(self, width_pt: float, height_pt: float, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Paragraph Text Size"))
        form = QFormLayout()
        self.width_box = QDoubleSpinBox(self)
        self.height_box = QDoubleSpinBox(self)
        for box, value in ((self.width_box, width_pt), (self.height_box, height_pt)):
            box.setRange(1.0, 30000.0)
            box.setDecimals(2)
            box.setSuffix(self.tr(" pt"))
            box.setValue(value)
        form.addRow(self.tr("Width:"), self.width_box)
        form.addRow(self.tr("Height:"), self.height_box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self) -> tuple[float, float]:
        return self.width_box.value(), self.height_box.value()


@dataclass
class TypeState:
    """Що показують панель параметрів і палітри «Символ»/«Абзац».

    chars, paragraphs — різні стилі виділення (набір), шару (вибрано текстовий
    шар) або стиль для нового тексту; кілька різних — поле палітри порожнє.
    style — стиль для панелі параметрів (символ біля курсора); kind — вид
    тексту (None — ще немає тексту).
    """
    chars: list
    paragraphs: list
    antialias: str
    typing: bool
    kind: str | None
    style: tx.CharStyle
    orientation: str = tx.HORIZONTAL


class TypeHandler:
    """Набір і правка тексту на полотні."""

    def __init__(self, window) -> None:
        self.window = window
        self.canvas = None
        self.index: int | None = None          # шар, що редагується (None — новий текст)
        self.before: tx.TextContent | None = None
        self.draft: tx.TextContent | None = None
        self.cursor = 0
        self.anchor = 0                         # другий кінець виділення
        self.typing_style: tx.CharStyle | None = None   # стиль для набору без виділення
        self.highlight = True                   # Ctrl+H ховає підсвічування виділення
        self._layout: TextLayout | None = None
        self._undo: list = []
        self._press = None                      # (x, y, екранна точка) натискання
        self._drag = None                       # "create", "select" або назва ручки
        self._drag_box = None
        self._clicks = (0, 0.0, None)
        # Текст-маска: як поєднати з наявним виділенням ("new", "add", "subtract",
        # "intersect"); None — звичайний текст (текстовий шар)
        self.mask_op: str | None = None
        self._cover = None                      # (розкладка, картинка, origin) покриття текст-маски

    # --- стан ----------------------------------------------------------------

    def active(self) -> bool:
        return self.draft is not None

    @property
    def settings(self):
        return self.window.tool_settings

    def layout(self) -> TextLayout:
        if self._layout is None:
            self._layout = TextLayout(self.draft, self.canvas.document.resolution)
        return self._layout

    def selection(self) -> tuple[int, int]:
        return min(self.cursor, self.anchor), max(self.cursor, self.anchor)

    def _changed(self, live: bool = True) -> None:
        """Опис змінився: перерахувати розкладку й показ."""
        self._layout = None
        if self.index is not None and live:
            layer = self.canvas.document.layers[self.index]
            layer.text = self.draft
            tlayer.refresh(layer, self.canvas.document)
            self.canvas.refresh()
        else:
            self.canvas.viewport().update()
        self.window.type_state_changed()

    def _snapshot(self) -> None:
        """Стан для Ctrl+Z під час набору."""
        self._undo.append((self.draft.copy(), self.cursor, self.anchor))
        if len(self._undo) > 200:
            del self._undo[0]

    # --- початок і кінець --------------------------------------------------

    def _new_content(self, x: float, y: float, box=None) -> tx.TextContent:
        style = tx.CharStyle(**{**self.settings.type_style.__dict__,
                                "color": tuple(self.window.colors.foreground)}).checked()
        vertical = self.window.toolbox.current.id in VERTICAL_TOOLS
        content = tx.TextContent(
            kind=tx.PARAGRAPH if box else tx.POINT,
            orientation=tx.VERTICAL if vertical else tx.HORIZONTAL,
            box=box or (0.0, 0.0),
            antialias=self.settings.type_antialias,
            matrix=(1.0, 0.0, 0.0, 1.0, float(x), float(y)),
        )
        content.set_char_style(0, 0, **style.__dict__)
        content.paragraphs[0] = self.settings.type_paragraph
        return content

    def begin_new(self, canvas, x: float, y: float, box=None, mask_op: str | None = None) -> None:
        self.canvas = canvas
        self.mask_op = mask_op
        self.index = None
        self.before = None
        self.draft = self._new_content(x, y, box)
        self.cursor = self.anchor = 0
        self.typing_style = None
        self._undo = []
        self._layout = None
        self._started(canvas)

    def begin_edit(self, canvas, index: int, cursor: int | None = None,
                   select_all: bool = False) -> None:
        self.mask_op = None
        """Правка наявного текстового шару (клік по тексту чи подвійний клік по «T»)."""
        doc = canvas.document
        layer = doc.layers[index]
        self.canvas = canvas
        self.index = index
        self.before = layer.text.copy()
        self.draft = layer.text.copy()
        end = len(self.draft.text)
        self.cursor = end if cursor is None else cursor
        self.anchor = 0 if select_all else self.cursor
        if select_all:
            self.cursor = end
        self.typing_style = None
        self._undo = []
        self._layout = None
        self._started(canvas)

    def _started(self, canvas) -> None:
        canvas.setFocus(Qt.FocusReason.OtherFocusReason)
        canvas.history.add_before_change(self._before_history_change)
        self.window.update_actions()     # під час набору більшість меню сірі (як у CS5)
        self.window.type_state_changed()
        canvas.viewport().update()

    def _before_history_change(self) -> None:
        """Будь-яка інша зміна документа спершу завершує набір."""
        if self.active():
            self.commit()

    def _finish(self) -> None:
        canvas = self.canvas
        if canvas is not None:
            canvas.history.remove_before_change(self._before_history_change)
        self.draft = None
        self.before = None
        self.index = None
        self._layout = None
        self._cover = None
        self._drag = None
        self._undo = []
        self.window.update_actions()
        self.window.type_state_changed()
        if canvas is not None:
            canvas.viewport().update()

    def commit(self) -> None:
        """Завершити набір (✓, Ctrl+Enter, Enter на цифровій клавіатурі, інший інструмент)."""
        if not self.active():
            return
        canvas, draft, index, before = self.canvas, self.draft, self.index, self.before
        mask_op = self.mask_op
        self._finish()
        history = canvas.history
        if mask_op is not None:
            self._commit_mask(canvas, draft, mask_op)
            return
        if index is None:
            if draft.text:
                history.push(tlayer.NewTextLayerCommand(draft))
            return
        layer = canvas.document.layers[index]
        layer.text = before                    # «Історія» сама поставить новий опис
        if not draft.text:
            # Як у CS5: увесь текст видалено — шару більше немає
            tlayer.refresh(layer, canvas.document)
            from photonux.core.group_commands import DeleteItemsCommand
            canvas.document.active = index
            history.push(DeleteItemsCommand([index]))
        elif draft != before:
            history.push(tlayer.ModifyTextCommand(index, before, draft))
        else:
            tlayer.refresh(layer, canvas.document)
            canvas.refresh()

    @staticmethod
    def _commit_mask(canvas, draft: tx.TextContent, op: str) -> None:
        """Текст-маска: текст стає виділенням (новий шар не створюється), як у CS5."""
        if not draft.text:
            return
        doc = canvas.document
        x0, y0, x1, y1 = TextLayout(draft, doc.resolution).bounds()
        typed = None
        if x1 > x0 and y1 > y0:
            alpha = TextLayout(draft, doc.resolution).render_region(x0, y0, x1, y1)[..., 3]
            # Selection._finish обріже маску по полотну й до вмісту
            typed = Selection._finish(x0, y0, np.ascontiguousarray(alpha), doc.width, doc.height)
        if typed is None and op == "new":
            return
        result = combine(doc.selection, typed, op)
        canvas.history.push(SelectCommand(tr_command(tlayer.MASK_NAME), result))

    def _draw_cover(self, canvas, painter: QPainter) -> None:
        """Червоне покриття полотна під час набору текст-маски (як «Швидка маска»);
        там, де текст, покриття немає."""
        doc = canvas.document
        layout = self.layout()
        if self._cover is None or self._cover[0] is not layout:
            image, origin = None, None
            x0, y0, x1, y1 = layout.bounds()
            x0, y0 = max(x0, 0), max(y0, 0)
            x1, y1 = min(x1, doc.width), min(y1, doc.height)
            if self.draft.text and x1 > x0 and y1 > y0:
                alpha = layout.render_region(x0, y0, x1, y1)[..., 3].astype(np.uint16)
                rgba = np.empty((y1 - y0, x1 - x0, 4), np.uint8)
                rgba[..., :3] = MASK_COLOR[:3]
                rgba[..., 3] = (MASK_COLOR[3] * (255 - alpha) + 127) // 255
                image = QImage(rgba.data, x1 - x0, y1 - y0, (x1 - x0) * 4,
                               QImage.Format.Format_RGBA8888).copy()
                origin = (x0, y0)
            self._cover = (layout, image, origin)
        _, image, origin = self._cover
        region = QRegion(QRect(0, 0, doc.width, doc.height))
        if image is not None:
            region -= QRegion(QRect(origin[0], origin[1], image.width(), image.height()))
        painter.save()
        painter.setClipRegion(region)
        painter.fillRect(QRect(0, 0, doc.width, doc.height), QColor(*MASK_COLOR))
        painter.restore()
        if image is not None:
            painter.drawImage(QPointF(*origin), image)

    def cancel(self) -> None:
        """Скасувати набір (⊘, Esc): шар повертається таким, як був."""
        if not self.active():
            return
        canvas, index, before = self.canvas, self.index, self.before
        self._finish()
        if index is not None:
            layer = canvas.document.layers[index]
            layer.text = before
            tlayer.refresh(layer, canvas.document)
            canvas.refresh()

    # --- миша ----------------------------------------------------------------

    def text_layer_at(self, canvas, x: float, y: float) -> int | None:
        """Верхній видимий текстовий шар під точкою (клік — правка його тексту)."""
        doc = canvas.document
        for i in range(len(doc.layers) - 1, -1, -1):
            layer = doc.layers[i]
            if not layer.is_text or not gr.is_shown(doc.layers, i):
                continue
            if TextLayout(layer.text, doc.resolution).contains(x, y):
                return i
        return None

    def _click_count(self, canvas, x: float, y: float) -> int:
        count, last, point = self._clicks
        now = time.monotonic()
        interval = QGuiApplication.styleHints().mouseDoubleClickInterval() / 1000.0
        near = point is not None and abs(point[0] - x) * canvas.zoom < 4 \
            and abs(point[1] - y) * canvas.zoom < 4
        count = count + 1 if (near and now - last <= interval) else 1
        count = min(count, MULTI_CLICK)
        self._clicks = (count, now, (x, y))
        return count

    def press(self, canvas, x: float, y: float, modifiers) -> None:
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        if self.active() and canvas is not self.canvas:
            self.commit()
        if self.active():
            handle = self.box_hit(canvas, x, y)
            if handle is not None:
                self._drag = handle
                self._drag_box = tuple(self.draft.box)
                self._press = (x, y)
                return
            layout = self.layout()
            if layout.contains(x, y, pad=6.0 / max(canvas.zoom, 1e-6)):
                self._click_select(canvas, layout, x, y, shift)
                self._drag = "select"
                return
            self.commit()           # клік поза текстом завершує набір (як у CS5)
            return
        tool = self.window.toolbox.current.id
        if tool in MASK_TOOLS:
            # Текст-маска: Shift — додати до виділення, Alt — відняти, обидві — перетин
            op = ("intersect" if shift and alt else "add" if shift
                  else "subtract" if alt else "new")
            self._press = (x, y, False, op)
            self._drag = "create"
            self._drag_box = None
            return
        if not shift:
            index = self.text_layer_at(canvas, x, y)
            if index is not None:
                if canvas.document.active != index:
                    self.window.layers_panel.select_layer(index)
                layout = TextLayout(canvas.document.layers[index].text,
                                    canvas.document.resolution)
                self.begin_edit(canvas, index, layout.hit_test(x, y))
                self._clicks = (1, time.monotonic(), (x, y))
                self._drag = "select"
                return
        self._press = (x, y, alt, None)
        self._drag = "create"
        self._drag_box = None

    def _click_select(self, canvas, layout: TextLayout, x: float, y: float, shift: bool) -> None:
        pos = layout.hit_test(x, y)
        count = self._click_count(canvas, x, y)
        text = self.draft.text
        if count == 1:
            self.cursor = pos
            if not shift:
                self.anchor = pos
        elif count == 2:
            self.anchor, self.cursor = _word_bounds(text, pos)
        elif count == 3:
            self.anchor, self.cursor = layout.line_bounds(pos)
        elif count == 4:
            index = self.draft.paragraph_index(pos)
            self.anchor, self.cursor = self.draft.paragraph_ranges()[index]
        else:
            self.anchor, self.cursor = 0, len(text)
        canvas.viewport().update()
        self.window.type_state_changed()

    def move(self, canvas, x: float, y: float, modifiers, pressed: bool) -> None:
        if not pressed or self._drag is None:
            return
        if self._drag == "create":
            sx, sy, _alt, _op = self._press
            self._drag_box = (min(sx, x), min(sy, y), abs(x - sx), abs(y - sy))
            canvas.viewport().update()
            return
        if self._drag == "select" and self.active():
            self.cursor = self.layout().hit_test(x, y)
            canvas.viewport().update()
            return
        if self._drag in HANDLES and self.active():
            self._resize_box(x, y)

    def release(self, canvas, x: float, y: float, modifiers) -> None:
        drag, self._drag = self._drag, None
        if drag == "select":
            self.window.type_state_changed()
            return
        if drag in HANDLES:
            return
        if drag != "create" or self._press is None:
            return
        sx, sy, alt, op = self._press
        self._press = None
        big = (abs(x - sx) * canvas.zoom >= DRAG_MIN or abs(y - sy) * canvas.zoom >= DRAG_MIN)
        res = canvas.document.resolution
        if alt:
            # «Розмір абзацного тексту»: розміри в пунктах (як у CS5)
            w_px, h_px = (abs(x - sx), abs(y - sy)) if big else (100.0, 100.0)
            dialog = ParagraphSizeDialog(w_px * 72.0 / res, h_px * 72.0 / res, self.window)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            w_pt, h_pt = dialog.values()
            self.begin_new(canvas, min(sx, x), min(sy, y), (w_pt * res / 72.0, h_pt * res / 72.0))
        elif big:
            self.begin_new(canvas, min(sx, x), min(sy, y), (abs(x - sx), abs(y - sy)), op)
        else:
            self.begin_new(canvas, sx, sy, mask_op=op)
        self._drag_box = None

    def double_click(self, canvas, x: float, y: float) -> None:
        """Другий клік Qt присилає як подвійний (замість натискання): рахуємо його
        як ще один клік (слово), а третій і далі знову приходять у press."""
        if not self.active() or canvas is not self.canvas:
            return
        layout = self.layout()
        if layout.contains(x, y, pad=6.0 / max(canvas.zoom, 1e-6)):
            self._click_select(canvas, layout, x, y, False)

    # --- рамка абзацного тексту ----------------------------------------------

    def _box_corners(self) -> dict[str, tuple[float, float]]:
        w, h = self.draft.box
        local = {"nw": (0, 0), "n": (w / 2, 0), "ne": (w, 0), "e": (w, h / 2),
                 "se": (w, h), "s": (w / 2, h), "sw": (0, h), "w": (0, h / 2)}
        transform = self.layout().transform()
        return {k: (p.x(), p.y()) for k, p in
                ((k, transform.map(QPointF(*v))) for k, v in local.items())}

    def box_hit(self, canvas, x: float, y: float) -> str | None:
        if not self.active() or self.draft.kind != tx.PARAGRAPH:
            return None
        radius = HANDLE / max(canvas.zoom, 1e-6)
        for name, (hx, hy) in self._box_corners().items():
            if abs(hx - x) <= radius and abs(hy - y) <= radius:
                return name
        return None

    def _resize_box(self, x: float, y: float) -> None:
        local = self.layout().to_local(x, y)
        if local is None:
            return
        w, h = self._drag_box
        x0, y0, x1, y1 = 0.0, 0.0, w, h
        if "w" in self._drag:
            x0 = min(local.x(), x1 - 1)
        if "e" in self._drag:
            x1 = max(local.x(), x0 + 1)
        if "n" in self._drag:
            y0 = min(local.y(), y1 - 1)
        if "s" in self._drag:
            y1 = max(local.y(), y0 + 1)
        # Зсув лівого верхнього кута — у матриці (рамка може бути повернута)
        transform = self.layout().transform()
        corner = transform.map(QPointF(x0, y0))
        base = transform.map(QPointF(0, 0))
        xx, xy, yx, yy, tx_, ty_ = self.draft.matrix
        self.draft.matrix = (xx, xy, yx, yy, tx_ + corner.x() - base.x(),
                             ty_ + corner.y() - base.y())
        self.draft.box = (x1 - x0, y1 - y0)
        self._drag_box = self.draft.box
        self._changed()

    # --- клавіатура ----------------------------------------------------------

    def consumes(self, event) -> bool:
        """Клавіша, яку забирає набір (а не меню й однолітерні інструменти)."""
        if not self.active():
            return False
        if self._format_action(event) is not None:
            return True
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        if key in _EDIT_KEYS:
            return True
        if ctrl and key in (Qt.Key.Key_A, Qt.Key.Key_C, Qt.Key.Key_X, Qt.Key.Key_V,
                            Qt.Key.Key_Z, Qt.Key.Key_H):
            return True
        return bool(event.text()) and not ctrl

    def key_event(self, canvas, event) -> bool:
        """Клавіша під час набору. True — оброблено."""
        if not self.active():
            return False
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        keypad = bool(mods & Qt.KeyboardModifier.KeypadModifier)
        if key == Qt.Key.Key_Escape:
            self.cancel()
            return True
        action = self._format_action(event)
        if action is not None:
            action()
            canvas.viewport().update()
            self.window.type_state_changed()
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if ctrl or keypad or key == Qt.Key.Key_Enter:
                self.commit()
            else:
                self.insert("\n")
            return True
        if ctrl and key == Qt.Key.Key_A:
            self.anchor, self.cursor = 0, len(self.draft.text)
        elif ctrl and key == Qt.Key.Key_C:
            self.copy()
        elif ctrl and key == Qt.Key.Key_X:
            self.copy()
            self.delete_selection()
        elif ctrl and key == Qt.Key.Key_V:
            text = QGuiApplication.clipboard().text()
            if text:
                self.insert(text)
        elif ctrl and key == Qt.Key.Key_Z:
            self.undo()
        elif ctrl and key == Qt.Key.Key_H:
            self.highlight = not self.highlight
        elif key == Qt.Key.Key_Backspace:
            self._erase(-1, ctrl)
        elif key == Qt.Key.Key_Delete:
            self._erase(1, ctrl)
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            # У вертикальному тексті ↑/↓ — по символу, ←/→ — між стовпцями (як у CS5)
            along = (Qt.Key.Key_Up, Qt.Key.Key_Down) if self._vertical() else (
                Qt.Key.Key_Left, Qt.Key.Key_Right)
            forward = key in (Qt.Key.Key_Right, Qt.Key.Key_Down)
            if key in along:
                self._move_cursor(self._horizontal(forward, ctrl), shift)
            elif self._vertical():
                # Стовпці йдуть справа наліво: ← — наступний стовпець
                self._move_cursor(self.layout().vertical_move(
                    self.cursor, 1 if key == Qt.Key.Key_Left else -1), shift)
            else:
                self._move_cursor(self.layout().vertical_move(
                    self.cursor, 1 if key == Qt.Key.Key_Down else -1), shift)
        elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            if ctrl:
                target = 0 if key == Qt.Key.Key_Home else len(self.draft.text)
            else:
                start, end = self.layout().line_bounds(self.cursor)
                target = start if key == Qt.Key.Key_Home else end
            self._move_cursor(target, shift)
        elif key == Qt.Key.Key_Tab:
            self.insert("\t")
        elif event.text() and not ctrl and event.text().isprintable():
            self.insert(event.text())
        else:
            return key in _EDIT_KEYS
        canvas.viewport().update()
        self.window.type_state_changed()
        return True

    def _format_action(self, event):
        """Клавіші форматування CS5 під час набору (функція без аргументів або None)."""
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        k = Qt.Key
        if ctrl and shift:
            if key in (k.Key_Greater, k.Key_Period):
                return lambda: self.step_size(1, alt)
            if key in (k.Key_Less, k.Key_Comma):
                return lambda: self.step_size(-1, alt)
            if key in (k.Key_Plus, k.Key_Equal):
                position = tx.POSITION_SUB if alt else tx.POSITION_SUPER
                return lambda: self.toggle_position(position)
            if key == k.Key_X:
                return lambda: self.apply_char(**{"v_scale" if alt else "h_scale": 100.0})
            if alt and key == k.Key_A:
                return lambda: self.apply_char(leading=None)
            if alt:
                return None
            aligns = {k.Key_L: tx.ALIGN_LEFT, k.Key_C: tx.ALIGN_CENTER, k.Key_R: tx.ALIGN_RIGHT,
                      k.Key_J: tx.JUSTIFY_LEFT, k.Key_F: tx.JUSTIFY_ALL}
            if key in aligns:
                return lambda: self.apply_paragraph(alignment=aligns[key])
            toggles = {k.Key_B: "faux_bold", k.Key_I: "faux_italic", k.Key_K: "all_caps",
                       k.Key_H: "small_caps", k.Key_U: "underline",
                       k.Key_Slash: "strikethrough", k.Key_Question: "strikethrough"}
            if key in toggles:
                return lambda: self.toggle_char(toggles[key])
            if key == k.Key_Q:
                return lambda: self.apply_char(tracking=0)
            return None
        if not alt:
            return None
        vertical = self._vertical()
        if vertical and key in (k.Key_Up, k.Key_Down) and not shift:
            # Вертикальний текст: Alt+↑/↓ — кернінг і трекінг, Alt+←/→ — інтерліньяж
            step = (BIG_KERN if ctrl else STEP_KERN) * (1 if key == k.Key_Down else -1)
            return lambda: self.step_kerning(step)
        if vertical and key in (k.Key_Left, k.Key_Right) and not shift:
            amount = BIG_POINTS if ctrl else STEP_POINTS
            delta = amount if key == k.Key_Left else -amount
            return lambda: self.step_leading(delta)
        if key in (k.Key_Left, k.Key_Right) and not shift:
            step = (BIG_KERN if ctrl else STEP_KERN) * (1 if key == k.Key_Right else -1)
            return lambda: self.step_kerning(step)
        if key in (k.Key_Up, k.Key_Down):
            amount = BIG_POINTS if ctrl else STEP_POINTS
            if shift:   # зсув базової лінії: угору — більше
                delta = amount if key == k.Key_Up else -amount
                return lambda: self.adjust_chars(
                    lambda st: {"baseline_shift": st.baseline_shift + delta})
            # Інтерліньяж: Alt+↓ — більше (рядки розходяться), Alt+↑ — менше
            delta = amount if key == k.Key_Down else -amount
            return lambda: self.step_leading(delta)
        return None

    def _vertical(self) -> bool:
        return self.draft is not None and self.draft.orientation == tx.VERTICAL

    def set_orientation(self, orientation: str) -> None:
        """Перемикач орієнтації під час набору: змінює текст, що набирається."""
        if self.draft.orientation == orientation:
            return
        self._snapshot()
        self.draft.orientation = orientation
        self._changed()

    def _selection_or_typing(self) -> list:
        start, end = self.selection()
        if start == end:
            return [self.typing_style or self.draft.style_at(start)]
        return self.draft.styles_in(start, end)

    def adjust_chars(self, change) -> None:
        """Відносна зміна стилю (change(стиль) → зміни) для кожного символу виділення
        окремо (кегль +2 пт у тексті з різними кеглями), без виділення — стилю набору."""
        start, end = self.selection()
        if start == end:
            base = self.typing_style or self.draft.style_at(start)
            self.typing_style = tx.CharStyle(**{**base.__dict__, **change(base)}).checked()
            if not self.draft.text:
                self.draft.set_char_style(0, 0, **change(base))
                self._changed()
            return
        self._snapshot()
        styles = self.draft.char_styles()
        a = start
        while a < end:
            b = a + 1
            while b < end and styles[b] == styles[a]:
                b += 1
            self.draft.set_char_style(a, b, **change(styles[a]))
            a = b
        self._changed()

    def step_size(self, direction: int, big: bool) -> None:
        delta = (BIG_POINTS if big else STEP_POINTS) * direction
        self.adjust_chars(lambda st: {"size": st.size + delta})

    def step_leading(self, delta: float) -> None:
        auto = self.current_paragraph().auto_leading
        self.adjust_chars(lambda st: {
            "leading": (st.size * auto if st.leading is None else st.leading) + delta})

    def step_kerning(self, step: int) -> None:
        """Alt+←/→: з виділенням — трекінг, без нього — кернінг пари біля курсора."""
        start, end = self.selection()
        if start != end:
            self.adjust_chars(lambda st: {"tracking": st.tracking + step})
            return
        if start == 0:
            return
        style = self.draft.style_at(start)
        base = style.kerning if isinstance(style.kerning, int) else 0
        self._snapshot()
        self.draft.set_char_style(start - 1, start, kerning=base + step)
        self._changed()

    def toggle_char(self, name: str) -> None:
        """Кнопки й клавіші «Напівжирний», «Усі прописні»…: вмикає, якщо хоч у
        одного символу виділення вимкнено, інакше вимикає (як у CS5)."""
        value = not all(getattr(st, name) for st in self._selection_or_typing())
        self.apply_char(**{name: value})

    def toggle_position(self, position: str) -> None:
        current = all(st.position == position for st in self._selection_or_typing())
        self.apply_char(position=tx.POSITION_NORMAL if current else position)

    def selection_styles(self) -> list:
        """Стилі символів, які показують палітри (кілька — поле порожнє)."""
        return self._selection_or_typing()

    def selection_paragraphs(self) -> list:
        start, end = self.selection()
        first, last = self.draft.paragraph_index(start), self.draft.paragraph_index(end)
        return self.draft.paragraphs[first:last + 1]

    def _horizontal(self, right: bool, word: bool) -> int:
        text, pos = self.draft.text, self.cursor
        start, end = self.selection()
        if start != end and not word and not (QGuiApplication.keyboardModifiers()
                                              & Qt.KeyboardModifier.ShiftModifier):
            return end if right else start
        if not word:
            return min(pos + 1, len(text)) if right else max(pos - 1, 0)
        return _next_word(text, pos) if right else _previous_word(text, pos)

    def _move_cursor(self, pos: int, extend: bool) -> None:
        self.cursor = pos
        if not extend:
            self.anchor = pos
        self.typing_style = None

    # --- правка ----------------------------------------------------------------

    def insert(self, text: str) -> None:
        self._snapshot()
        start, end = self.selection()
        style = self.typing_style or (self.draft.style_at(start + 1) if end > start
                                      else self.draft.style_at(start))
        self.draft.replace_text(start, end, text, style)
        self.cursor = self.anchor = start + len(text.replace("\r\n", "\n"))
        self._changed()

    def delete_selection(self) -> None:
        start, end = self.selection()
        if start == end:
            return
        self._snapshot()
        self.draft.delete(start, end)
        self.cursor = self.anchor = start
        self._changed()

    def _erase(self, direction: int, word: bool) -> None:
        start, end = self.selection()
        if start != end:
            self.delete_selection()
            return
        text, pos = self.draft.text, self.cursor
        if direction < 0:
            other = _previous_word(text, pos) if word else max(pos - 1, 0)
        else:
            other = _next_word(text, pos) if word else min(pos + 1, len(text))
        if other == pos:
            return
        self._snapshot()
        a, b = sorted((pos, other))
        self.draft.delete(a, b)
        self.cursor = self.anchor = a
        self._changed()

    def copy(self) -> None:
        start, end = self.selection()
        if end > start:
            QGuiApplication.clipboard().setText(self.draft.text[start:end])

    def undo(self) -> None:
        if not self._undo:
            return
        self.draft, self.cursor, self.anchor = self._undo.pop()
        self._changed()

    def apply_char(self, **changes) -> None:
        """Зміна полів «Символу» / панелі параметрів під час набору: виділеним
        символам, а без виділення — стилю, яким друкуватиметься далі (як у CS5)."""
        start, end = self.selection()
        if start == end:
            base = self.typing_style or self.draft.style_at(start)
            self.typing_style = tx.CharStyle(**{**base.__dict__, **changes}).checked()
            if not self.draft.text:
                self.draft.set_char_style(0, 0, **changes)
                self._changed()
            return
        self._snapshot()
        self.draft.set_char_style(start, end, **changes)
        self._changed()

    def apply_paragraph(self, **changes) -> None:
        """Зміна полів «Абзацу» — для абзаців, яких торкається виділення чи курсор."""
        self._snapshot()
        start, end = self.selection()
        self.draft.set_paragraph_style(start, end, **changes)
        self._changed()

    def apply_antialias(self, value: str) -> None:
        self._snapshot()
        self.draft.antialias = value
        self._changed()

    def current_style(self) -> tx.CharStyle:
        """Стиль для показу на панелі параметрів (символ ліворуч від курсора)."""
        if self.typing_style is not None:
            return self.typing_style
        start, end = self.selection()
        return self.draft.style_at(start + 1 if end > start else start)

    def current_paragraph(self) -> tx.ParagraphStyle:
        return self.draft.paragraphs[self.draft.paragraph_index(self.cursor)]

    # --- показ -------------------------------------------------------------

    def draw_overlay(self, canvas, painter: QPainter) -> None:
        if self._drag == "create" and self._drag_box is not None and canvas is not None:
            x, y, w, h = self._drag_box
            painter.save()
            pen = QPen(QColor(0, 0, 0), 1, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawRect(QRectF(x, y, w, h))
            painter.restore()
        if not self.active() or canvas is not self.canvas:
            return
        layout = self.layout()
        painter.save()
        if self.mask_op is not None:
            self._draw_cover(canvas, painter)
        elif self.index is None:
            layout.paint(painter)       # новий текст: ще не шар
        if self.draft.kind == tx.PARAGRAPH:
            corners = self._box_corners()
            polygon = QPolygonF([QPointF(*corners[k]) for k in ("nw", "ne", "se", "sw")])
            for color, style in ((QColor(255, 255, 255), Qt.PenStyle.SolidLine),
                                 (QColor(0, 0, 0), Qt.PenStyle.DashLine)):
                pen = QPen(color, 1, style)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawPolygon(polygon)
            size = HANDLE / max(canvas.zoom, 1e-6)
            painter.setBrush(QColor(255, 255, 255))
            pen = QPen(QColor(0, 0, 0), 1)
            pen.setCosmetic(True)
            painter.setPen(pen)
            for hx, hy in corners.values():
                painter.drawRect(QRectF(hx - size / 2, hy - size / 2, size, size))
            if layout.overflow:
                # «+» у правому нижньому куті: текст не вміщується в рамку
                hx, hy = corners["se"]
                painter.drawLine(QPointF(hx - size / 3, hy), QPointF(hx + size / 3, hy))
                painter.drawLine(QPointF(hx, hy - size / 3), QPointF(hx, hy + size / 3))
        start, end = self.selection()
        if self.highlight and end > start:
            # Виділені символи — в інверсії, як у CS5
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255))
            for polygon in layout.selection_polygons(start, end):
                painter.drawPolygon(QPolygonF([QPointF(*p) for p in polygon]))
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        if start == end:
            (x0, y0), (x1, y1) = layout.caret(self.cursor)
            pen = QPen(QColor(0, 0, 0), 1)
            pen.setCosmetic(True)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
            pen.setColor(QColor(255, 255, 255))
            painter.setPen(pen)
            painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))
        painter.restore()


def tr_command(name: str) -> str:
    from PySide6.QtCore import QCoreApplication
    return QCoreApplication.translate("Commands", name)


_EDIT_KEYS = {Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Backspace,
              Qt.Key.Key_Delete, Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up,
              Qt.Key.Key_Down, Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_Tab}


def _is_word(ch: str) -> bool:
    return ch.isalnum() or ch in "_'’"


def _word_bounds(text: str, pos: int) -> tuple[int, int]:
    """Межі слова під курсором (подвійний клік)."""
    if not text:
        return 0, 0
    pos = max(0, min(pos, len(text) - 1))
    if not _is_word(text[pos]) and pos > 0 and _is_word(text[pos - 1]):
        pos -= 1
    if not _is_word(text[pos]):
        return pos, pos + 1
    start = pos
    while start > 0 and _is_word(text[start - 1]):
        start -= 1
    end = pos
    while end < len(text) and _is_word(text[end]):
        end += 1
    return start, end


def _next_word(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and not _is_word(text[pos]):
        pos += 1
    while pos < n and _is_word(text[pos]):
        pos += 1
    return pos


def _previous_word(text: str, pos: int) -> int:
    while pos > 0 and not _is_word(text[pos - 1]):
        pos -= 1
    while pos > 0 and _is_word(text[pos - 1]):
        pos -= 1
    return pos
