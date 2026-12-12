"""Полотно документа: показ, масштаб, прокрутка, «рука»."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QGraphicsItem, QGraphicsScene, QGraphicsView, QStyleOptionGraphicsItem, QWidget,
)

from photonux.core import zoom as zoom_steps
from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.render import TILE, TileRenderer, level_for_zoom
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
        self.setFlag(QGraphicsItem.ItemUsesExtendedStyleOption)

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
        painter.setRenderHint(QPainter.SmoothPixmapTransform, zoom < 1.0)
        for ty in range(int(rect.top() // span), int(math.ceil(rect.bottom() / span))):
            for tx in range(int(rect.left() // span), int(math.ceil(rect.right() / span))):
                pixels = self.renderer.tile(level, tx, ty)
                h, w = pixels.shape[:2]
                image = QImage(pixels.data, w, h, w * 4, QImage.Format_RGBA8888)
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

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.document_item = DocumentItem(document)
        self._scene.addItem(self.document_item)
        self._shown_size: tuple[int, int] | None = None
        self.refresh()

        self.setBackgroundBrush(QColor(theme.PASTEBOARD))
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFrameShape(QGraphicsView.NoFrame)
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
        self.viewport().update()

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
            self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self.resetTransform()
        self.scale(value, value)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.zoom = value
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
        self._hand_tool = tool_id == "hand"
        self._zoom_tool = tool_id == "zoom"
        self._update_drag_mode()

    def hand_active(self) -> bool:
        return self._hand_tool or self._space_held

    def _update_drag_mode(self) -> None:
        mode = QGraphicsView.ScrollHandDrag if self.hand_active() else QGraphicsView.NoDrag
        self.setDragMode(mode)
        self.viewport().setCursor(Qt.OpenHandCursor if self.hand_active() else Qt.ArrowCursor)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self._update_drag_mode()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._update_drag_mode()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._zoom_tool and not self.hand_active() and event.button() == Qt.LeftButton:
            if event.modifiers() & Qt.AltModifier:
                self.zoom_out(anchor_on_mouse=True)
            else:
                self.zoom_in(anchor_on_mouse=True)
            return
        super().mousePressEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        # Alt або Ctrl + коліщатко — масштаб, просто коліщатко — прокрутка
        if event.modifiers() & (Qt.AltModifier | Qt.ControlModifier):
            delta = event.angleDelta().y() or event.angleDelta().x()
            if delta > 0:
                self.zoom_in(anchor_on_mouse=True)
            elif delta < 0:
                self.zoom_out(anchor_on_mouse=True)
            return
        super().wheelEvent(event)
