"""Полотно документа: показ, масштаб, прокрутка, «рука»."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView, QWidget

from photonux.core import zoom as zoom_steps
from photonux.core.document import Document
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


class CanvasView(QGraphicsView):
    """Показує один документ.

    zoom — поточний масштаб (1.0 = 100%).
    """

    zoom_changed = Signal(float)

    def __init__(self, document: Document, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.zoom = 1.0
        self._space_held = False
        self._hand_tool = False
        self._zoom_tool = False

        w, h = document.size()
        mx, my = w * PASTEBOARD_MARGIN, h * PASTEBOARD_MARGIN
        self._scene = QGraphicsScene(-mx, -my, w + 2 * mx, h + 2 * my, self)
        self.setScene(self._scene)

        # Поки пікселів немає — біле полотно (етап 2 замінить на справжнє зображення)
        self._checker = _checker_brush()
        self._scene.addRect(self.document_rect(), Qt.NoPen, QBrush(QColor("#ffffff")))

        self.setBackgroundBrush(QColor(theme.PASTEBOARD))
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.centerOn(self.document_rect().center())

    def document_rect(self) -> QRectF:
        w, h = self.document.size()
        return QRectF(0, 0, w, h)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        super().drawBackground(painter, rect)
        # Шахове тло під документом видно там, де він прозорий
        painter.save()
        painter.setWorldMatrixEnabled(False)
        doc = self.mapFromScene(self.document_rect()).boundingRect()
        painter.fillRect(doc, self._checker)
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
