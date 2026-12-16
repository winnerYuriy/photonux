"""Лінійки, сітка й напрямні на полотні (меню «Перегляд», як у CS5).

- лінійки вгорі й ліворуч (Ctrl+R) з одиницями з «Налаштувань → Одиниці й лінійки»;
  нуль — лівий верхній кут документа, на лінійках видно, де курсор;
- напрямну тягнуть із лінійки на полотно (з верхньої — горизонтальну, з лівої —
  вертикальну) і переміщують інструментом «Переміщення»; за межі документа —
  видаляється;
- сітка й напрямні малюються кольором і стилем із «Налаштувань → Напрямні,
  сітка й фрагменти»;
- «Прив'язка»: рамки виділення й кадрування притягуються до напрямних, сітки
  й країв документа.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from photonux.core import guides as gd
from photonux.core import preferences as pf
from photonux.ui import app_preferences, theme

RULER_SIZE = 18
# Інструменти, чиї рамки прив'язуються до напрямних, сітки й країв (як у CS5)
SNAP_TOOLS = ("rect_marquee", "elliptical_marquee", "crop")
# Найменша відстань між лініями сітки на екрані, щоб її ще малювати
MIN_GRID_GAP = 4


class Ruler(QWidget):
    """Лінійка над полотном (horizontal=True) або ліворуч від нього."""

    def __init__(self, overlay: GuidesOverlay, horizontal: bool) -> None:
        super().__init__(overlay.canvas)
        self.overlay = overlay
        self.horizontal = horizontal
        self.setObjectName("ruler_top" if horizontal else "ruler_left")
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)

    # --- малювання --------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802
        canvas = self.overlay.canvas
        doc = canvas.document
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.WINDOW))
        text_color = QColor(theme.TEXT)
        tick = QColor(text_color)
        tick.setAlpha(170)
        p.setPen(QPen(tick, 1))
        length = doc.width if self.horizontal else doc.height
        unit = self.overlay.prefs.ruler_units
        unit_px = gd.unit_pixels(unit, doc.resolution, length)
        step, parts = gd.ruler_steps(unit_px, canvas.zoom)
        origin = self._to_widget(0.0)
        size = self.width() if self.horizontal else self.height()
        # Видимий проміжок в одиницях
        first = (0 - origin) / (unit_px * canvas.zoom)
        last = (size - origin) / (unit_px * canvas.zoom)
        start = int(first // step) - 1
        end = int(last // step) + 1
        font = QFont(self.font())
        font.setPixelSize(9)
        p.setFont(font)
        thick = RULER_SIZE
        for i in range(start, end + 1):
            for part in range(parts):
                value = (i + part / parts) * step
                pos = origin + value * unit_px * canvas.zoom
                if pos < -1 or pos > size + 1:
                    continue
                tick_len = thick - 1 if part == 0 else (thick // 2 if parts % 2 == 0
                                                        and part == parts // 2 else thick // 4)
                self._tick(p, pos, tick_len)
                if part == 0:
                    self._label(p, pos, _format(value))
        # Де зараз курсор
        mouse = canvas._hover_doc
        if mouse is not None:
            pos = self._to_widget(mouse.x() if self.horizontal else mouse.y())
            pen = QPen(text_color, 1, Qt.PenStyle.DotLine)
            p.setPen(pen)
            self._tick(p, pos, thick)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        if self.horizontal:
            p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        else:
            p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.end()

    def _tick(self, p: QPainter, pos: float, length: int) -> None:
        if self.horizontal:
            p.drawLine(QPointF(pos, self.height() - length), QPointF(pos, self.height()))
        else:
            p.drawLine(QPointF(self.width() - length, pos), QPointF(self.width(), pos))

    def _label(self, p: QPainter, pos: float, text: str) -> None:
        if self.horizontal:
            p.drawText(QRectF(pos + 2, 0, 60, 11), Qt.AlignmentFlag.AlignLeft, text)
        else:
            # Підпис на вертикальній лінійці — по одній цифрі в рядок, як у CS5
            for k, ch in enumerate(text):
                p.drawText(QRectF(1, pos + 1 + k * 9, 9, 10), Qt.AlignmentFlag.AlignLeft, ch)

    def _to_widget(self, doc_value: float) -> float:
        """Координата документа → координата на лінійці."""
        canvas = self.overlay.canvas
        point = canvas.mapFromScene(QPointF(doc_value, doc_value))
        offset = canvas.viewport().geometry()
        return (point.x() + offset.x() - self.x()) if self.horizontal else (
            point.y() + offset.y() - self.y())

    # --- напрямна з лінійки -------------------------------------------------

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.overlay.start_new_guide(gd.HORIZONTAL if self.horizontal else gd.VERTICAL)
            self.overlay.drag_to(self.mapToGlobal(event.position()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.overlay.dragging is not None:
            self.overlay.drag_to(self.mapToGlobal(event.position()))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self.overlay.dragging is not None:
            self.overlay.finish_drag(self.mapToGlobal(event.position()))


def _format(value: float) -> str:
    if abs(value - round(value)) < 1e-6:
        return str(int(round(value)))
    return f"{value:g}".replace(".", ",")


class GuidesOverlay:
    """Усе про лінійки, сітку й напрямні одного полотна."""

    def __init__(self, canvas) -> None:
        self.canvas = canvas
        self.prefs = pf.Preferences()
        self.view = pf.ViewOptions()
        # Перетягування напрямної: (орієнтація, номер існуючої чи None, положення чи None)
        self.dragging: tuple[str, int | None, float | None] | None = None
        self.top = Ruler(self, True)
        self.left = Ruler(self, False)
        self.corner = QWidget(canvas)
        self.corner.setObjectName("ruler_corner")
        self.corner.setAutoFillBackground(True)
        self.reload()

    # --- налаштування -----------------------------------------------------

    def reload(self) -> None:
        """Перечитати налаштування й «Перегляд» (після «Налаштувань» чи меню)."""
        self.prefs = app_preferences.stored()
        self.view = app_preferences.view_options()
        self.layout()
        self.canvas.viewport().update()

    def layout(self) -> None:
        canvas = self.canvas
        show = self.view.rulers
        margin = RULER_SIZE if show else 0
        canvas.setViewportMargins(margin, margin, 0, 0)
        for widget in (self.top, self.left, self.corner):
            widget.setVisible(show)
        if show:
            rect = canvas.contentsRect()
            self.corner.setGeometry(rect.x(), rect.y(), RULER_SIZE, RULER_SIZE)
            self.top.setGeometry(rect.x() + RULER_SIZE, rect.y(),
                                 rect.width() - RULER_SIZE, RULER_SIZE)
            self.left.setGeometry(rect.x(), rect.y() + RULER_SIZE,
                                  RULER_SIZE, rect.height() - RULER_SIZE)
        self.update_rulers()

    def update_rulers(self) -> None:
        if self.view.rulers:
            self.top.update()
            self.left.update()

    # --- малювання --------------------------------------------------------

    def draw(self, painter: QPainter) -> None:
        """Сітка й напрямні поверх документа (у координатах документа)."""
        if self.view.grid:
            self._draw_grid(painter)
        if self.view.guides or self.dragging is not None:
            self._draw_guides(painter)

    def grid_spacing(self, axis_length: float) -> float:
        doc = self.canvas.document
        return gd.to_pixels(self.prefs.grid_every, self.prefs.grid_units, doc.resolution,
                            axis_length)

    def _draw_grid(self, painter: QPainter) -> None:
        doc = self.canvas.document
        zoom = self.canvas.zoom
        color = QColor(self.prefs.grid_color)
        style = {"lines": Qt.PenStyle.SolidLine, "dashed": Qt.PenStyle.DashLine,
                 "dots": Qt.PenStyle.DotLine}[self.prefs.grid_style]
        faint = QColor(color)
        faint.setAlpha(110)
        painter.save()
        for horizontal in (False, True):
            length = doc.height if horizontal else doc.width
            other = doc.width if horizontal else doc.height
            spacing = self.grid_spacing(length)
            sub = spacing / max(self.prefs.grid_subdivisions, 1)
            if sub * zoom >= MIN_GRID_GAP and self.prefs.grid_subdivisions > 1:
                pen = QPen(faint, 1, Qt.PenStyle.DotLine)
                pen.setCosmetic(True)
                painter.setPen(pen)
                for k, pos in enumerate(gd.grid_lines(length, sub)):
                    if k % self.prefs.grid_subdivisions:
                        self._line(painter, horizontal, pos, other)
            if spacing * zoom >= MIN_GRID_GAP:
                pen = QPen(color, 1, style)
                pen.setCosmetic(True)
                painter.setPen(pen)
                for pos in gd.grid_lines(length, spacing):
                    self._line(painter, horizontal, pos, other)
        painter.restore()

    def _draw_guides(self, painter: QPainter) -> None:
        doc = self.canvas.document
        pen = QPen(QColor(self.prefs.guide_color), 1,
                   Qt.PenStyle.DashLine if self.prefs.guide_style == "dashed"
                   else Qt.PenStyle.SolidLine)
        pen.setCosmetic(True)
        painter.save()
        painter.setPen(pen)
        moving = self.dragging[1] if self.dragging is not None else None
        if self.view.guides:
            for index, guide in enumerate(doc.guides):
                if index != moving:
                    self._guide_line(painter, guide)
        if self.dragging is not None and self.dragging[2] is not None:
            self._guide_line(painter, gd.Guide(self.dragging[0], self.dragging[2]))
        painter.restore()

    def _guide_line(self, painter: QPainter, guide: gd.Guide) -> None:
        """Напрямна — через усе видиме полотно, як у CS5."""
        visible = self.canvas.mapToScene(self.canvas.viewport().rect()).boundingRect()
        if guide.orientation == gd.HORIZONTAL:
            painter.drawLine(QPointF(visible.left(), guide.position),
                             QPointF(visible.right(), guide.position))
        else:
            painter.drawLine(QPointF(guide.position, visible.top()),
                             QPointF(guide.position, visible.bottom()))

    @staticmethod
    def _line(painter: QPainter, horizontal: bool, pos: float, other: float) -> None:
        if horizontal:
            painter.drawLine(QPointF(0, pos), QPointF(other, pos))
        else:
            painter.drawLine(QPointF(pos, 0), QPointF(pos, other))

    # --- прив'язка ----------------------------------------------------------

    def tolerance(self) -> float:
        return gd.SNAP_DISTANCE / max(self.canvas.zoom, 1e-6)

    def snap_point(self, x: float, y: float) -> tuple[float, float]:
        """Точку рамки виділення чи кадрування притягнути до напрямних, сітки й країв."""
        view = self.view
        if not view.snap:
            return x, y
        doc = self.canvas.document
        tol = self.tolerance()
        xs: list[float] = []
        ys: list[float] = []
        if view.snap_bounds:
            xs += [0.0, float(doc.width)]
            ys += [0.0, float(doc.height)]
        if view.snap_guides and view.guides:
            xs += [g.position for g in doc.guides if g.orientation == gd.VERTICAL]
            ys += [g.position for g in doc.guides if g.orientation == gd.HORIZONTAL]
        if view.snap_grid and view.grid:
            xs += gd.grid_neighbours(x, self.grid_spacing(doc.width))
            ys += gd.grid_neighbours(y, self.grid_spacing(doc.height))
        sx = gd.snap(x, xs, tol)
        sy = gd.snap(y, ys, tol)
        return (x if sx is None else sx, y if sy is None else sy)

    def snaps_tool(self, tool_id: str) -> bool:
        return self.view.snap and tool_id in SNAP_TOOLS

    # --- перетягування напрямних -----------------------------------------------

    def can_move_guides(self) -> bool:
        return self.view.guides and not self.view.lock_guides

    def guide_under(self, point: QPointF) -> int | None:
        if not self.can_move_guides():
            return None
        return gd.guide_at(self.canvas.document, point.x(), point.y(),
                           3 / max(self.canvas.zoom, 1e-6))

    def start_new_guide(self, orientation: str) -> None:
        self.dragging = (orientation, None, None)

    def start_move(self, index: int) -> None:
        guide = self.canvas.document.guides[index]
        self.dragging = (guide.orientation, index, guide.position)

    def _position(self, global_pos, orientation: str) -> tuple[float, bool]:
        """Положення напрямної під курсором і чи курсор над полотном."""
        canvas = self.canvas
        local = canvas.viewport().mapFromGlobal(global_pos.toPoint())
        over = canvas.viewport().rect().contains(local)
        scene = canvas.mapToScene(local)
        value = scene.y() if orientation == gd.HORIZONTAL else scene.x()
        if self.view.snap and self.view.snap_grid and self.view.grid:
            doc = canvas.document
            spacing = self.grid_spacing(doc.height if orientation == gd.HORIZONTAL
                                        else doc.width)
            snapped = gd.snap(value, gd.grid_neighbours(value, spacing), self.tolerance())
            value = value if snapped is None else snapped
        return float(round(value)), over

    def drag_to(self, global_pos) -> None:
        if self.dragging is None:
            return
        orientation, index, _old = self.dragging
        position, over = self._position(global_pos, orientation)
        self.dragging = (orientation, index, position if over else None)
        self.canvas.viewport().update()
        self.update_rulers()

    def finish_drag(self, global_pos) -> None:
        if self.dragging is None:
            return
        orientation, index, _old = self.dragging
        position, over = self._position(global_pos, orientation)
        self.dragging = None
        doc = self.canvas.document
        if index is None:
            if over and gd.inside(doc, gd.Guide(orientation, position)):
                self.canvas.history.push(gd.add_guide(doc, gd.Guide(orientation, position)))
        elif not over or doc.guides[index].position != position:
            # Відпущено над лінійкою чи за межами документа — напрямну видалено
            self.canvas.history.push(gd.move_guide(doc, index, position if over else -1.0))
        self.canvas.viewport().update()
