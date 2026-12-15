"""Полотно документа: показ, масштаб, прокрутка, «рука»."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QTransform,
)
from PySide6.QtWidgets import (
    QApplication, QGraphicsItem, QGraphicsScene, QGraphicsView, QStyleOptionGraphicsItem, QWidget,
)

from photonux.core import zoom as zoom_steps
from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.render import TILE, TileRenderer, level_for_zoom
from photonux.core.selection import outline_segments
from photonux.ui import app_preferences
from photonux.ui import theme

# Скільки «порожнього місця» навколо документа можна прокрутити (у частках розміру)
PASTEBOARD_MARGIN = 1.0


def _checker_brush(cell: int = 8) -> QBrush:
    """Шахове тло, яким позначаються прозорі ділянки."""
    pm = QPixmap(cell * 2, cell * 2)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    p.fillRect(0, 0, cell, cell, QColor("#cccccc"))
    p.fillRect(cell, cell, cell, cell, QColor("#cccccc"))
    p.end()
    return QBrush(pm)


class DocumentItem(QGraphicsItem):
    """Документ на полотні. Малює лише видимі плитки в потрібному масштабі
    (див. core.render), тож великі фото з шарами показуються без затримок."""

    def __init__(self, document: Document) -> None:
        super().__init__()
        self.document = document
        self.renderer = TileRenderer(document)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemUsesExtendedStyleOption)

    def boundingRect(self) -> QRectF:  # noqa: N802
        return QRectF(0, 0, self.document.width, self.document.height)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem,  # noqa: N802
              widget: QWidget | None = None) -> None:
        zoom = painter.worldTransform().m11()
        level = level_for_zoom(zoom)
        scale = 2 ** level
        span = TILE * scale  # скільки пікселів документа покриває одна плитка
        rect = option.exposedRect.intersected(self.boundingRect())
        if rect.isEmpty():
            return
        # Зменшене фото — згладжуємо, збільшене — показуємо чіткі пікселі
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, zoom < 1.0)
        coords = [(tx, ty)
                  for ty in range(int(rect.top() // span), int(math.ceil(rect.bottom() / span)))
                  for tx in range(int(rect.left() // span), int(math.ceil(rect.right() / span)))]
        for (tx, ty), pixels in zip(coords, self.renderer.tiles(level, coords)):
            h, w = pixels.shape[:2]
            image = QImage(pixels.data, w, h, w * 4, QImage.Format.Format_RGBA8888)
            painter.drawImage(QRectF(tx * span, ty * span, w * scale, h * scale), image)


class CanvasView(QGraphicsView):
    """Показує один документ і зберігає його історію.

    zoom — поточний масштаб (1.0 = 100%).
    """

    zoom_changed = Signal(float)

    def __init__(self, document: Document, history: History,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.history = history
        self.zoom = 1.0
        self._space_held = False
        self._hand_tool = False
        self._zoom_tool = False
        self._checker = _checker_brush()
        # Інструменти, що працюють мишею на полотні (див. ui/painting.py)
        self.controller = None
        self._tool_id = ""
        self._mouse_doc: QPointF | None = None   # де курсор (для кола пензля)
        self._pressed = False
        self.last_paint_point: tuple[float, float] | None = None
        self.mask_view_listeners: list = []   # хто стежить за показом маски
        self.setMouseTracking(True)
        # «Біжучий пунктир» виділення
        self._outline: QPainterPath | None = None
        self._outline_for = None
        self._ants_offset = 0
        self._outline_shift = (0, 0)   # зсув пунктиру під час перетягування «Переміщенням»
        self._ants_timer = QTimer(self)
        self._ants_timer.setInterval(120)
        self._ants_timer.timeout.connect(self._march)

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.document_item = DocumentItem(document)
        self._scene.addItem(self.document_item)
        self._shown_size: tuple[int, int] | None = None
        self.refresh()

        self.setBackgroundBrush(QColor(theme.PASTEBOARD))
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.centerOn(self.document_rect().center())

    def refresh(self) -> None:
        """Перемалювати документ (після зміни пікселів або розміру).

        Плитки самі перевіряють, чи змінилися шари, тож тут достатньо перемалювати."""
        size = self.document.size()
        if size != self._shown_size:
            self.document_item.prepareGeometryChange()
            self.document_item.renderer.clear()
            w, h = size
            mx, my = w * PASTEBOARD_MARGIN, h * PASTEBOARD_MARGIN
            self._scene.setSceneRect(-mx, -my, w + 2 * mx, h + 2 * my)
            self._shown_size = size
            self.centerOn(self.document_rect().center())
        self.selection_changed()
        self.viewport().update()

    # --- показ маски -------------------------------------------------------

    @property
    def mask_view(self) -> str | None:
        """None — зображення, "mask" — сама маска, "overlay" — червона плівка."""
        return self.document_item.renderer.mask_view

    def set_mask_view(self, mode: str | None) -> None:
        renderer = self.document_item.renderer
        if renderer.mask_view == mode:
            return
        renderer.mask_view = mode
        self.viewport().update()
        for callback in self.mask_view_listeners:
            callback()

    def update_doc_rect(self, rect: tuple[int, int, int, int]) -> None:
        """Перемалювати лише змінений прямокутник документа (x, y, ширина, висота)."""
        x, y, w, h = rect
        area = self.mapFromScene(QRectF(x, y, w, h)).boundingRect().adjusted(-2, -2, 2, 2)
        self.viewport().update(area)

    def document_rect(self) -> QRectF:
        w, h = self.document.size()
        return QRectF(0, 0, w, h)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        super().drawBackground(painter, rect)
        # Шахове тло під документом видно там, де він прозорий. Малюємо в координатах
        # документа (як і саме зображення), щоб краї збігалися до пікселя; клітинки
        # шахівниці лишаються однакового розміру на екрані за будь-якого масштабу.
        painter.save()
        brush = QBrush(self._checker)
        brush.setTransform(QTransform.fromScale(1 / self.zoom, 1 / self.zoom))
        painter.fillRect(self.document_rect(), brush)
        painter.restore()

    # --- масштаб ----------------------------------------------------------

    def set_zoom(self, value: float, anchor_on_mouse: bool = False) -> None:
        value = zoom_steps.clamp(value)
        if not anchor_on_mouse:
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.resetTransform()
        self.scale(value, value)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.zoom = value
        self._update_drag_mode()  # курсор-коло залежить від масштабу
        self.zoom_changed.emit(value)

    def zoom_in(self, anchor_on_mouse: bool = False) -> None:
        self.set_zoom(zoom_steps.zoom_in(self.zoom), anchor_on_mouse)

    def zoom_out(self, anchor_on_mouse: bool = False) -> None:
        self.set_zoom(zoom_steps.zoom_out(self.zoom), anchor_on_mouse)

    def fit_on_screen(self) -> None:
        """Масштаб, за якого весь документ вміщується у вікно."""
        view = self.viewport().size()
        w, h = self.document.size()
        value = min((view.width() - 2) / w, (view.height() - 2) / h)
        self.set_zoom(value)
        self.centerOn(self.document_rect().center())

    # --- рука та масштаб мишею -------------------------------------------

    def set_tool(self, tool_id: str) -> None:
        """Повідомити полотно, який інструмент обрано."""
        self._tool_id = tool_id
        self._hand_tool = tool_id == "hand"
        self._zoom_tool = tool_id == "zoom"
        self._update_drag_mode()

    def _painting_tool(self) -> bool:
        return (self.controller is not None and not self.hand_active()
                and self.controller.handles(self._tool_id))

    def hand_active(self) -> bool:
        return self._hand_tool or self._space_held

    def _update_drag_mode(self) -> None:
        mode = QGraphicsView.DragMode.ScrollHandDrag if self.hand_active() else QGraphicsView.DragMode.NoDrag
        self.setDragMode(mode)
        if self.hand_active():
            cursor = Qt.CursorShape.OpenHandCursor
        elif self._tool_id == "move":
            cursor = Qt.CursorShape.ArrowCursor if not self._painting_tool() else Qt.CursorShape.SizeAllCursor
        elif self._painting_tool():
            # Для пензля видно коло його розміру; для дрібного пензля і піпетки — хрестик
            cursor = Qt.CursorShape.BlankCursor if self._brush_screen_size() >= 6 else Qt.CursorShape.CrossCursor
        else:
            cursor = Qt.CursorShape.ArrowCursor
        self.viewport().setCursor(cursor)
        self.viewport().update()

    def _brush_screen_size(self) -> float:
        size = self.controller.brush_size() if self.controller is not None else None
        return 0.0 if size is None else size * self.zoom

    def brush_changed(self) -> None:
        """Розмір пензля змінився (клавіші [ ] чи панель параметрів)."""
        self._update_drag_mode()

    # --- виділення: «біжучий пунктир» -------------------------------------

    def selection_changed(self) -> None:
        """Виділення документа змінилося — перебудувати контур і запустити пунктир."""
        selection = self.document.selection
        if selection is self._outline_for:
            return
        self._outline_for = selection
        self._outline = None
        if selection is not None:
            path = QPainterPath()
            for x0, y0, x1, y1 in outline_segments(selection):
                path.moveTo(x0, y0)
                path.lineTo(x1, y1)
            self._outline = path
            if not self._ants_timer.isActive():
                self._ants_timer.start()
        else:
            self._ants_timer.stop()
        self.viewport().update()

    def selection_offset(self, dx: int, dy: int) -> None:
        """Показати пунктир зсунутим (виділення їде разом із пікселями)."""
        self._outline_shift = (dx, dy)
        self.viewport().update()

    def _march(self) -> None:
        self._ants_offset = (self._ants_offset + 1) % 8
        self.viewport().update()

    def _draw_ants(self, painter: QPainter) -> None:
        if self._outline is None:
            return
        white = QPen(QColor(255, 255, 255), 1)
        white.setCosmetic(True)
        black = QPen(QColor(0, 0, 0), 1, Qt.PenStyle.CustomDashLine)
        black.setDashPattern([4, 4])
        black.setDashOffset(self._ants_offset)
        black.setCosmetic(True)
        painter.save()
        painter.translate(*self._outline_shift)
        painter.setPen(white)
        painter.drawPath(self._outline)
        painter.setPen(black)
        painter.drawPath(self._outline)
        painter.restore()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        """Поверх документа: виділення, підказки інструментів, коло пензля."""
        painter.save()
        overlay = getattr(self, "preview_overlay", None)
        if overlay is not None:
            # «Перегляд виділення» вікна «Колірний діапазон»
            painter.drawImage(self.document_rect(), overlay)
        self._draw_ants(painter)
        if self.controller is not None and not self.hand_active():
            self.controller.draw_overlay(self, painter, QApplication.keyboardModifiers())
        painter.restore()
        if self._mouse_doc is None or not self._painting_tool():
            return
        size = self.controller.brush_size()
        if size is None or size * self.zoom < 6:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = size / 2
        for color, width in ((QColor(0, 0, 0, 160), 3.0), (QColor(255, 255, 255, 220), 1.0)):
            pen = QPen(color, width)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawEllipse(self._mouse_doc, radius, radius)
        painter.restore()

    def _cursor_area(self, point: QPointF | None) -> None:
        """Перемалювати місце, де було/є коло пензля."""
        if point is None or self.controller is None:
            return
        size = (self.controller.brush_size() or 0) + 4 / max(self.zoom, 1e-6)
        r = size / 2 + 2
        area = self.mapFromScene(QRectF(point.x() - r, point.y() - r, 2 * r, 2 * r))
        self.viewport().update(area.boundingRect().adjusted(-3, -3, 3, 3))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        arrow = event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down)
        if (self.controller is not None and (arrow or not event.isAutoRepeat())
                and self.controller.key(self, event.key(), event.modifiers())):
            return
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self._update_drag_mode()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._update_drag_mode()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._painting_tool() and event.button() == Qt.MouseButton.LeftButton:
            pos = self._scene_pos(event)
            self._pressed = True
            self.controller.press(self, pos.x(), pos.y(), event.modifiers())
            return
        if self._zoom_tool and not self.hand_active() and event.button() == Qt.MouseButton.LeftButton:
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                self.zoom_out(anchor_on_mouse=True)
            else:
                self.zoom_in(anchor_on_mouse=True)
            return
        super().mousePressEvent(event)

    def _scene_pos(self, event) -> QPointF:
        """Точка документа під курсором (центр екранного пікселя, без округлення)."""
        inverse, _ok = self.viewportTransform().inverted()
        return inverse.map(event.position() + QPointF(0.5, 0.5))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._painting_tool():
            pos = self._scene_pos(event)
            self._cursor_area(self._mouse_doc)
            self._mouse_doc = pos
            self._cursor_area(pos)
            if self.controller.needs_full_repaint():
                self.viewport().update()
            self.controller.move(self, pos.x(), pos.y(), event.modifiers(), self._pressed)
            return
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._painting_tool() and event.button() == Qt.MouseButton.LeftButton:
            pos = self._scene_pos(event)
            self.controller.double_click(self, pos.x(), pos.y())
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._pressed and event.button() == Qt.MouseButton.LeftButton:
            self._pressed = False
            pos = self._scene_pos(event)
            self.controller.release(self, pos.x(), pos.y(), event.modifiers())
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._cursor_area(self._mouse_doc)
        self._mouse_doc = None
        super().leaveEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        # Alt або Ctrl + коліщатко — масштаб, просто коліщатко — прокрутка
        # (або теж масштаб, якщо в «Установках» увімкнено «Масштаб коліщатком миші»)
        zoom_keys = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ControlModifier
        zoom = bool(event.modifiers() & zoom_keys)
        if zoom or app_preferences.stored().zoom_with_wheel:
            delta = event.angleDelta().y() or event.angleDelta().x()
            if delta > 0:
                self.zoom_in(anchor_on_mouse=True)
            elif delta < 0:
                self.zoom_out(anchor_on_mouse=True)
            return
        super().wheelEvent(event)
