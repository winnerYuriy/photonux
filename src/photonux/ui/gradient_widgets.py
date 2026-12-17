"""Градієнти в інтерфейсі (етап 12а), як у CS5:

- зразок градієнта з кнопкою вибору з набору (панель параметрів «Градієнта»,
  шар-заливка, «Карта градієнта», стилі шару): клік по зразку відкриває
  «Редактор градієнтів», стрілка — сітку набору з меню;
- сітка набору з меню (новий, перейменувати, видалити, вигляд, «Відновити»,
  «Завантажити», «Зберегти», «Замінити»; «Керування наборами…» сіре);
- «Редактор градієнтів»: набори, ім'я, «Новий», тип «Суцільний» / «Шум»,
  смуга з контрольними точками й середніми точками, поля точок, параметри шуму.
"""

from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView, QListWidget,
    QListWidgetItem, QMenu, QMessageBox, QPushButton, QSpinBox, QStackedWidget, QToolButton,
    QVBoxLayout, QWidget, QWidgetAction,
)

from photonux.core import gradient as gr
from photonux.core.gradient_presets import GradientLibrary
from photonux.core.i18n import QT_TRANSLATE_NOOP

CHECK = 6           # клітинка шахівниці під прозорими місцями


# --- картинки ---------------------------------------------------------------------------

def gradient_image(gradient: gr.Gradient, width: int, height: int, colors=None,
                   reverse: bool = False) -> QImage:
    """Смуга градієнта зліва направо на шахівниці (QImage RGB32)."""
    fg, bg = colors() if callable(colors) else (colors or ((0, 0, 0), (255, 255, 255)))
    width, height = max(1, width), max(1, height)
    rgb_t, a_t = gr.table(gradient, fg, bg, size=max(2, width))
    t = np.linspace(0, 1, width)
    rgb, alpha = gr.lookup(rgb_t, a_t, t, reverse)
    yy, xx = np.mgrid[0:height, 0:width]
    checker = np.where(((xx // CHECK) + (yy // CHECK)) % 2 == 0, 1.0, 0.8)[..., None]
    out = rgb[None, :, :] * alpha[None, :, None] + checker * (1 - alpha[None, :, None])
    data = np.empty((height, width, 4), np.uint8)
    data[..., :3] = np.clip(np.rint(out[..., ::-1] * 255), 0, 255)
    data[..., 3] = 255
    image = QImage(data.data, width, height, width * 4, QImage.Format.Format_RGB32)
    return image.copy()


def gradient_pixmap(gradient: gr.Gradient, width: int, height: int, colors=None,
                    reverse: bool = False) -> QPixmap:
    return QPixmap.fromImage(gradient_image(gradient, width, height, colors, reverse))


def type_icon(kind: str, size: int = 20) -> QIcon:
    """Значок типу градієнта (чорно-білий градієнт цього типу, як кнопки CS5)."""
    g = gr.two_color("", (0, 0, 0), (255, 255, 255))
    c = size / 2
    start, end = {gr.LINEAR: ((2, c), (size - 2, c)), gr.RADIAL: ((c, c), (size - 2, c)),
                  gr.ANGLE: ((c, c), (size - 2, c)), gr.REFLECTED: ((c, c), (size - 2, c)),
                  gr.DIAMOND: ((c, c), (size - 2, c))}[kind]
    t = gr.positions(kind, start, end, 0, 0, size, size)
    rgb, _ = gr.render(g, t, 0, 0)
    data = np.empty((size, size, 4), np.uint8)
    data[..., :3] = np.clip(np.rint(rgb[..., ::-1] * 255), 0, 255)
    data[..., 3] = 255
    data[0, :] = data[-1, :] = data[:, 0] = data[:, -1] = (90, 90, 90, 255)
    image = QImage(data.data, size, size, size * 4, QImage.Format.Format_RGB32).copy()
    return QIcon(QPixmap.fromImage(image))


TYPE_TITLES = {
    gr.LINEAR: QT_TRANSLATE_NOOP("Gradients", "Linear Gradient"),
    gr.RADIAL: QT_TRANSLATE_NOOP("Gradients", "Radial Gradient"),
    gr.ANGLE: QT_TRANSLATE_NOOP("Gradients", "Angle Gradient"),
    gr.REFLECTED: QT_TRANSLATE_NOOP("Gradients", "Reflected Gradient"),
    gr.DIAMOND: QT_TRANSLATE_NOOP("Gradients", "Diamond Gradient"),
}
# Стилі у вікні «Заливка градієнтом» і в ефектах «Стилю шару» (коротші назви, як у CS5)
STYLE_TITLES = {
    gr.LINEAR: QT_TRANSLATE_NOOP("Gradients", "Linear"),
    gr.RADIAL: QT_TRANSLATE_NOOP("Gradients", "Radial"),
    gr.ANGLE: QT_TRANSLATE_NOOP("Gradients", "Angle"),
    gr.REFLECTED: QT_TRANSLATE_NOOP("Gradients", "Reflected"),
    gr.DIAMOND: QT_TRANSLATE_NOOP("Gradients", "Diamond"),
}


# --- сітка набору --------------------------------------------------------------------------

VIEW_TEXT = "text"
VIEW_SMALL = "small"
VIEW_LARGE = "large"
VIEW_SMALL_LIST = "small_list"
VIEW_LARGE_LIST = "large_list"


class GradientPresetsList(QListWidget):
    """Мініатюри набору градієнтів з меню, як у CS5."""

    chosen = Signal(object)        # Gradient (копія)

    def __init__(self, library: GradientLibrary, colors=None, current=None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.library = library
        self.colors = colors
        self.current = current       # () -> Gradient, для «Новий градієнт…»
        self.view = VIEW_SMALL
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.itemClicked.connect(self._clicked)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        library.add_listener(self.fill)
        self.fill()

    def fill(self) -> None:
        self.clear()
        icon_view = self.view in (VIEW_SMALL, VIEW_LARGE)
        self.setViewMode(QListView.ViewMode.IconMode if icon_view else QListView.ViewMode.ListMode)
        size = {VIEW_SMALL: 32, VIEW_LARGE: 64, VIEW_SMALL_LIST: 16, VIEW_LARGE_LIST: 32}.get(
            self.view, 0)
        self.setIconSize(QSize(size, size))
        if icon_view:
            self.setGridSize(QSize(size + 4, size + 4))
        else:
            self.setGridSize(QSize())
        for gradient in self.library.gradients:
            text = "" if icon_view else gradient.name
            item = QListWidgetItem(text)
            if size:
                item.setIcon(QIcon(gradient_pixmap(gradient, size, size, self.colors)))
            item.setToolTip(gradient.name)
            self.addItem(item)

    def _clicked(self, item) -> None:
        row = self.row(item)
        if 0 <= row < len(self.library.gradients):
            self.chosen.emit(self.library.gradients[row].copy())

    def menu(self, parent=None) -> QMenu:
        """Меню панелі (кнопка ▸ і правий клік)."""
        menu = QMenu(parent or self)
        menu.addAction(self.tr("New Gradient..."), self.new_gradient)
        menu.addSeparator()
        rename = menu.addAction(self.tr("Rename Gradient..."), self.rename_current)
        delete = menu.addAction(self.tr("Delete Gradient"), self.delete_current)
        has = self.currentRow() >= 0
        rename.setEnabled(has)
        delete.setEnabled(has)
        menu.addSeparator()
        for key, title in ((VIEW_TEXT, self.tr("Text Only")),
                           (VIEW_SMALL, self.tr("Small Thumbnail")),
                           (VIEW_LARGE, self.tr("Large Thumbnail")),
                           (VIEW_SMALL_LIST, self.tr("Small List")),
                           (VIEW_LARGE_LIST, self.tr("Large List"))):
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(self.view == key)
            action.triggered.connect(lambda _c=False, k=key: self.set_view(k))
        menu.addSeparator()
        manager = menu.addAction(self.tr("Preset Manager..."))
        manager.setEnabled(False)
        menu.addSeparator()
        menu.addAction(self.tr("Reset Gradients..."), self.reset_gradients)
        menu.addAction(self.tr("Load Gradients..."), self.load)
        menu.addAction(self.tr("Save Gradients..."), self.save)
        menu.addAction(self.tr("Replace Gradients..."), self.replace)
        return menu

    def _context_menu(self, pos) -> None:
        item = self.itemAt(pos)
        if item is not None:
            self.setCurrentItem(item)
        self.menu().exec(self.mapToGlobal(pos))

    def set_view(self, view: str) -> None:
        self.view = view
        self.fill()

    def new_gradient(self) -> None:
        gradient = self.current() if callable(self.current) else gr.foreground_to_background()
        name, ok = QInputDialog.getText(self, self.tr("Gradient Name"), self.tr("Name:"),
                                        text=gradient.name or self.library.default_name())
        if ok:
            gradient = gradient.copy()
            gradient.name = name.strip() or self.library.default_name()
            self.library.add(gradient)

    def rename_current(self) -> None:
        row = self.currentRow()
        if row < 0:
            return
        name, ok = QInputDialog.getText(self, self.tr("Gradient Name"), self.tr("Name:"),
                                        text=self.library.gradients[row].name)
        if ok and name.strip():
            self.library.rename(row, name.strip())

    def delete_current(self) -> None:
        row = self.currentRow()
        if row >= 0:
            self.library.remove(row)

    def reset_gradients(self) -> None:
        answer = QMessageBox.question(self, "Photonux",
                                      self.tr("Replace current gradients with the default gradients?"))
        if answer == QMessageBox.StandardButton.Yes:
            self.library.reset()

    def _file_filter(self) -> str:
        return self.tr("Gradients (*.grd)")

    def load(self, replace: bool = False) -> None:
        from photonux.io import grd
        path, _ = QFileDialog.getOpenFileName(self, self.tr("Load"), "", self._file_filter())
        if not path:
            return
        try:
            gradients = grd.load(Path(path))
        except (OSError, grd.GrdError):
            QMessageBox.warning(self, "Photonux", self.tr(
                "Could not load the gradients because the file is not compatible with this "
                "version of Photonux."))
            return
        if replace:
            self.library.replace(gradients)
        else:
            self.library.extend(gradients)

    def replace(self) -> None:
        self.load(replace=True)

    def save(self) -> None:
        from photonux.io import grd
        path, _ = QFileDialog.getSaveFileName(self, self.tr("Save"), "", self._file_filter())
        if not path:
            return
        if not path.lower().endswith(grd.EXTENSION):
            path += grd.EXTENSION
        try:
            grd.save(Path(path), self.library.gradients)
        except OSError as error:
            QMessageBox.warning(self, "Photonux", str(error))


# --- зразок з кнопкою вибору -----------------------------------------------------------------

class GradientPicker(QWidget):
    """Зразок градієнта (клік — «Редактор градієнтів») і стрілка (сітка набору)."""

    changed = Signal()

    def __init__(self, library: GradientLibrary, colors=None, ask_color=None,
                 parent: QWidget | None = None, width: int = 120, height: int = 20) -> None:
        super().__init__(parent)
        self.library = library
        self.colors = colors
        self.ask_color = ask_color
        self.reverse = False
        self._gradient = (library.gradients[0].copy() if library.gradients
                          else gr.foreground_to_background())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.swatch = QToolButton(self)
        self.swatch.setFixedSize(QSize(width, height))
        self.swatch.setIconSize(QSize(width - 4, height - 4))
        self.swatch.setToolTip(self.tr("Click to edit the gradient"))
        self.swatch.clicked.connect(self.edit)
        self.arrow = QToolButton(self)
        self.arrow.setArrowType(Qt.ArrowType.DownArrow)
        self.arrow.setFixedSize(QSize(16, height))
        self.arrow.setToolTip(self.tr("Click to open Gradient picker"))
        self.arrow.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        popup = QMenu(self.arrow)
        box = QWidget()
        box_row = QHBoxLayout(box)
        box_row.setContentsMargins(4, 4, 4, 4)
        self.presets = GradientPresetsList(library, colors, self.gradient, box)
        self.presets.setFixedSize(260, 160)
        self.presets.chosen.connect(self._chosen)
        menu_button = QToolButton(box)
        menu_button.setText("▸")
        menu_button.setAutoRaise(True)
        menu_button.clicked.connect(
            lambda: self.presets.menu(self).exec(menu_button.mapToGlobal(
                menu_button.rect().bottomLeft())))
        box_row.addWidget(self.presets)
        box_row.addWidget(menu_button, 0, Qt.AlignmentFlag.AlignTop)
        action = QWidgetAction(popup)
        action.setDefaultWidget(box)
        popup.addAction(action)
        self._popup = popup
        self.arrow.setMenu(popup)
        row.addWidget(self.swatch)
        row.addWidget(self.arrow)
        self.refresh()

    def gradient(self) -> gr.Gradient:
        return self._gradient

    def set_gradient(self, gradient: gr.Gradient, emit: bool = False) -> None:
        self._gradient = gradient.copy()
        self.refresh()
        if emit:
            self.changed.emit()

    def _chosen(self, gradient: gr.Gradient) -> None:
        self._popup.hide()
        self.set_gradient(gradient, emit=True)

    def refresh(self) -> None:
        size = self.swatch.iconSize()
        self.swatch.setIcon(QIcon(gradient_pixmap(self._gradient, size.width(), size.height(),
                                                  self.colors, self.reverse)))

    def edit(self) -> None:
        dialog = GradientEditor(self.library, self._gradient, self.colors, self.ask_color, self)
        dialog.changed.connect(lambda g: self.set_gradient(g, emit=True))
        before = self._gradient.copy()
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.set_gradient(dialog.gradient, emit=True)
        else:
            self.set_gradient(before, emit=True)


# --- смуга з контрольними точками ---------------------------------------------------------

STOP_W = 10
STOP_H = 12
MARGIN = 10
REMOVE_DISTANCE = 24   # перетягнути точку так далеко від смуги — видалити (як у CS5)


class GradientBar(QWidget):
    """Смуга «Редактора градієнтів»: точки непрозорості зверху, кольору знизу,
    ромбики середніх точок біля вибраної точки."""

    changed = Signal()
    selected = Signal()          # вибрано іншу точку
    color_requested = Signal()   # подвійний клік по точці кольору

    def __init__(self, colors=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.colors = colors
        self.gradient = gr.foreground_to_background()
        self.selection: tuple[str, int] | None = ("color", 0)   # ("color"/"opacity", номер)
        self._drag = None        # ("stop"/"mid", вид, номер)
        self.setMinimumHeight(STOP_H * 2 + 36)
        self.setMinimumWidth(320)

    def set_gradient(self, gradient: gr.Gradient) -> None:
        self.gradient = gradient
        if self.selection is not None:
            kind, i = self.selection
            if i >= len(self._stops(kind)):
                self.selection = ("color", 0) if gradient.colors else None
        self.update()

    def _stops(self, kind: str) -> list:
        return self.gradient.colors if kind == "color" else self.gradient.opacities

    def _bar(self) -> QRectF:
        return QRectF(MARGIN, STOP_H + 4, self.width() - 2 * MARGIN, self.height() - 2 * STOP_H - 8)

    def _x(self, location: float) -> float:
        bar = self._bar()
        return bar.left() + location * bar.width()

    def _loc(self, x: float) -> float:
        bar = self._bar()
        return min(1.0, max(0.0, (x - bar.left()) / max(1.0, bar.width())))

    def _neighbors(self, kind: str, index: int) -> tuple[int | None, int | None]:
        """Сусідні точки за розташуванням (номери в списку)."""
        stops = self._stops(kind)
        order = sorted(range(len(stops)), key=lambda i: stops[i].location)
        pos = order.index(index)
        before = order[pos - 1] if pos > 0 else None
        after = order[pos + 1] if pos + 1 < len(order) else None
        return before, after

    def _mid_points(self):
        """Ромбики середніх точок біля вибраної точки: (вид, номер лівої точки, x)."""
        if self.selection is None:
            return []
        kind, index = self.selection
        stops = self._stops(kind)
        before, after = self._neighbors(kind, index)
        out = []
        for left, right in ((before, index), (index, after)):
            if left is None or right is None:
                continue
            a, b = stops[left], stops[right]
            out.append((kind, left, self._x(a.location + (b.location - a.location) * a.midpoint)))
        return out

    # --- малювання ---------------------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bar = self._bar()
        image = gradient_image(self.gradient, int(bar.width()), int(bar.height()), self.colors)
        p.drawImage(bar.topLeft(), image)
        p.setPen(QPen(QColor("#202020"), 1))
        p.drawRect(bar)
        fg, bg = self.colors() if callable(self.colors) else ((0, 0, 0), (255, 255, 255))
        for kind in ("opacity", "color"):
            for i, stop in enumerate(self._stops(kind)):
                x = self._x(stop.location)
                selected = self.selection == (kind, i)
                if kind == "color":
                    color = {gr.FOREGROUND: fg, gr.BACKGROUND: bg}.get(stop.kind, stop.color)
                    fill = QColor(*color)
                    y = bar.bottom() + 2
                    tip, body = y, QRectF(x - STOP_W / 2, y + 5, STOP_W, STOP_H - 4)
                else:
                    v = int(round(255 * (1 - stop.opacity)))
                    fill = QColor(v, v, v)
                    y = bar.top() - 2
                    tip, body = y, QRectF(x - STOP_W / 2, y - STOP_H + 1, STOP_W, STOP_H - 4)
                path = QPainterPath()
                path.moveTo(x, tip)
                if kind == "color":
                    path.lineTo(x - STOP_W / 2, tip + 5)
                    path.lineTo(x + STOP_W / 2, tip + 5)
                else:
                    path.lineTo(x - STOP_W / 2, tip - 5)
                    path.lineTo(x + STOP_W / 2, tip - 5)
                path.closeSubpath()
                p.setBrush(QColor(0, 0, 0) if selected else QColor(230, 230, 230))
                p.setPen(QPen(QColor(40, 40, 40), 1))
                p.drawPath(path)
                p.setBrush(fill)
                p.drawRect(body)
        for kind, _left, x in self._mid_points():
            y = bar.bottom() + 6 if kind == "color" else bar.top() - 6
            diamond = QPainterPath()
            diamond.moveTo(x, y - 4)
            diamond.lineTo(x + 4, y)
            diamond.lineTo(x, y + 4)
            diamond.lineTo(x - 4, y)
            diamond.closeSubpath()
            p.setBrush(QColor(250, 250, 250))
            p.setPen(QPen(QColor(40, 40, 40), 1))
            p.drawPath(diamond)

    # --- миша ------------------------------------------------------------------------------

    def _hit(self, pos: QPointF):
        bar = self._bar()
        above = pos.y() < bar.top()
        below = pos.y() > bar.bottom()
        if not (above or below):
            return None
        kind = "opacity" if above else "color"
        for mkind, left, x in self._mid_points():
            if mkind == kind and abs(pos.x() - x) <= 4 and abs(
                    pos.y() - (bar.bottom() + 6 if kind == "color" else bar.top() - 6)) <= 6:
                return ("mid", kind, left)
        best, best_d = None, STOP_W / 2 + 1
        for i, stop in enumerate(self._stops(kind)):
            d = abs(self._x(stop.location) - pos.x())
            if d <= best_d:
                best, best_d = i, d
        if best is not None:
            return ("stop", kind, best)
        return ("new", kind, None)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        hit = self._hit(event.position())
        if hit is None:
            return
        what, kind, index = hit
        if what == "new":
            loc = self._loc(event.position().x())
            fg, bg = self.colors() if callable(self.colors) else ((0, 0, 0), (255, 255, 255))
            rgb_t, a_t = gr.table(self.gradient, fg, bg, size=1025)
            rgb, alpha = gr.lookup(rgb_t, a_t, np.array([loc]))
            if kind == "color":
                color = tuple(int(round(v * 255)) for v in rgb[0])
                self.gradient.colors.append(gr.ColorStop(loc, color))
            else:
                self.gradient.opacities.append(gr.OpacityStop(loc, float(round(alpha[0], 2))))
            index = len(self._stops(kind)) - 1
            what = "stop"
            self.changed.emit()
        if what == "stop":
            self.selection = (kind, index)
            self.selected.emit()
        self._drag = (what, kind, index)
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is None:
            return
        what, kind, index = self._drag
        stops = self._stops(kind)
        x = event.position().x()
        if what == "stop":
            bar = self._bar()
            far = (event.position().y() > bar.bottom() + STOP_H + REMOVE_DISTANCE if kind == "color"
                   else event.position().y() < bar.top() - STOP_H - REMOVE_DISTANCE)
            stops[index].location = round(self._loc(x), 4)
            self.setCursor(Qt.CursorShape.ForbiddenCursor if far and len(stops) > 2
                           else Qt.CursorShape.ArrowCursor)
        else:
            right = self._neighbors(kind, index)[1]
            if right is None:
                return
            a, b = stops[index].location, stops[right].location
            if b - a > 1e-6:
                stops[index].midpoint = min(0.95, max(0.05, (self._loc(x) - a) / (b - a)))
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag is None:
            return
        what, kind, index = self._drag
        self._drag = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if what == "stop":
            bar = self._bar()
            stops = self._stops(kind)
            far = (event.position().y() > bar.bottom() + STOP_H + REMOVE_DISTANCE if kind == "color"
                   else event.position().y() < bar.top() - STOP_H - REMOVE_DISTANCE)
            if far and len(stops) > 2:
                self.delete_stop(kind, index)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        hit = self._hit(event.position())
        if hit is not None and hit[0] == "stop" and hit[1] == "color":
            self.selection = ("color", hit[2])
            self.color_requested.emit()

    def delete_stop(self, kind: str, index: int) -> None:
        stops = self._stops(kind)
        if len(stops) <= 2:
            return
        del stops[index]
        self.selection = (kind, min(index, len(stops) - 1))
        self.update()
        self.changed.emit()
        self.selected.emit()


# --- «Редактор градієнтів» -----------------------------------------------------------------

class GradientEditor(QDialog):
    """«Редактор градієнтів», як у CS5. changed — кожна зміна (для перегляду наживо)."""

    changed = Signal(object)

    def __init__(self, library: GradientLibrary, gradient: gr.Gradient, colors=None,
                 ask_color=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Gradient Editor"))
        self.library = library
        self.colors = colors
        self.ask_color = ask_color
        self.gradient = gradient.copy()
        self._updating = False
        top = QHBoxLayout()
        presets_box = QGroupBox(self.tr("Presets"), self)
        presets_row = QHBoxLayout(presets_box)
        self.presets = GradientPresetsList(library, colors, lambda: self.gradient, presets_box)
        self.presets.setMinimumSize(300, 110)
        self.presets.chosen.connect(self._preset_chosen)
        menu_button = QToolButton(presets_box)
        menu_button.setText("▸")
        menu_button.setAutoRaise(True)
        menu_button.clicked.connect(lambda: self.presets.menu(self).exec(
            menu_button.mapToGlobal(menu_button.rect().bottomLeft())))
        presets_row.addWidget(self.presets)
        presets_row.addWidget(menu_button, 0, Qt.AlignmentFlag.AlignTop)
        top.addWidget(presets_box, 1)
        buttons = QVBoxLayout()
        ok = QPushButton(self.tr("OK"), self)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        cancel = QPushButton(self.tr("Cancel"), self)
        cancel.clicked.connect(self.reject)
        load = QPushButton(self.tr("Load..."), self)
        load.clicked.connect(lambda: self.presets.load())
        save = QPushButton(self.tr("Save..."), self)
        save.clicked.connect(self.presets.save)
        for button in (ok, cancel, load, save):
            buttons.addWidget(button)
        buttons.addStretch(1)
        top.addLayout(buttons)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel(self.tr("Name:"), self))
        self.name = QLineEdit(self)
        self.name.textEdited.connect(self._name_edited)
        name_row.addWidget(self.name, 1)
        new = QPushButton(self.tr("New"), self)
        new.clicked.connect(self._new)
        name_row.addWidget(new)

        type_row = QHBoxLayout()
        type_row.addWidget(QLabel(self.tr("Gradient Type:"), self))
        self.kind = QComboBox(self)
        self.kind.addItem(self.tr("Solid"), gr.SOLID)
        self.kind.addItem(self.tr("Noise"), gr.NOISE)
        self.kind.activated.connect(self._kind_changed)
        type_row.addWidget(self.kind)
        type_row.addStretch(1)

        self.pages = QStackedWidget(self)
        self.pages.addWidget(self._solid_page())
        self.pages.addWidget(self._noise_page())

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(name_row)
        layout.addLayout(type_row)
        layout.addWidget(self.pages)
        self._load()

    # --- сторінки ----------------------------------------------------------------------

    def _solid_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        smooth_row = QHBoxLayout()
        smooth_row.addWidget(QLabel(self.tr("Smoothness:"), page))
        self.smoothness = QSpinBox(page)
        self.smoothness.setRange(0, 100)
        self.smoothness.setSuffix("%")
        self.smoothness.valueChanged.connect(self._smoothness_changed)
        smooth_row.addWidget(self.smoothness)
        smooth_row.addStretch(1)
        layout.addLayout(smooth_row)
        self.bar = GradientBar(self.colors, page)
        self.bar.changed.connect(self._bar_changed)
        self.bar.selected.connect(self._show_stop)
        self.bar.color_requested.connect(self._pick_stop_color)
        layout.addWidget(self.bar)
        stops = QGroupBox(self.tr("Stops"), page)
        grid = QFormLayout(stops)
        op_row = QHBoxLayout()
        self.stop_opacity = QSpinBox(stops)
        self.stop_opacity.setRange(0, 100)
        self.stop_opacity.setSuffix("%")
        self.stop_opacity.valueChanged.connect(self._stop_opacity_changed)
        self.opacity_location = QSpinBox(stops)
        self.opacity_location.setRange(0, 100)
        self.opacity_location.setSuffix("%")
        self.opacity_location.valueChanged.connect(lambda v: self._location_changed("opacity", v))
        self.opacity_delete = QPushButton(self.tr("Delete"), stops)
        self.opacity_delete.clicked.connect(lambda: self._delete("opacity"))
        op_row.addWidget(QLabel(self.tr("Opacity:"), stops))
        op_row.addWidget(self.stop_opacity)
        op_row.addWidget(QLabel(self.tr("Location:"), stops))
        op_row.addWidget(self.opacity_location)
        op_row.addWidget(self.opacity_delete)
        grid.addRow(op_row)
        color_row = QHBoxLayout()
        self.stop_color = QToolButton(stops)
        self.stop_color.setFixedSize(QSize(40, 20))
        self.stop_color.clicked.connect(self._pick_stop_color)
        self.stop_color_menu = QToolButton(stops)
        self.stop_color_menu.setArrowType(Qt.ArrowType.RightArrow)
        self.stop_color_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        kinds = QMenu(self.stop_color_menu)
        for key, title in ((gr.FOREGROUND, self.tr("Foreground")),
                           (gr.BACKGROUND, self.tr("Background")),
                           (gr.USER, self.tr("User Color"))):
            action = QAction(title, kinds)
            action.triggered.connect(lambda _c=False, k=key: self._set_stop_kind(k))
            kinds.addAction(action)
        self.stop_color_menu.setMenu(kinds)
        self.color_location = QSpinBox(stops)
        self.color_location.setRange(0, 100)
        self.color_location.setSuffix("%")
        self.color_location.valueChanged.connect(lambda v: self._location_changed("color", v))
        self.color_delete = QPushButton(self.tr("Delete"), stops)
        self.color_delete.clicked.connect(lambda: self._delete("color"))
        color_row.addWidget(QLabel(self.tr("Color:"), stops))
        color_row.addWidget(self.stop_color)
        color_row.addWidget(self.stop_color_menu)
        color_row.addWidget(QLabel(self.tr("Location:"), stops))
        color_row.addWidget(self.color_location)
        color_row.addWidget(self.color_delete)
        grid.addRow(color_row)
        layout.addWidget(stops)
        return page

    def _noise_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel(self.tr("Roughness:"), page))
        self.roughness = QSpinBox(page)
        self.roughness.setRange(0, 100)
        self.roughness.setSuffix("%")
        self.roughness.valueChanged.connect(lambda v: self._noise_set(roughness=v / 100))
        row.addWidget(self.roughness)
        row.addStretch(1)
        layout.addLayout(row)
        self.noise_preview = QLabel(page)
        self.noise_preview.setFixedHeight(24)
        layout.addWidget(self.noise_preview)
        model_row = QHBoxLayout()
        model_row.addWidget(QLabel(self.tr("Color Model:"), page))
        self.model = QComboBox(page)
        for key, title in ((gr.MODEL_RGB, "RGB"), (gr.MODEL_HSB, "HSB"), (gr.MODEL_LAB, "LAB")):
            self.model.addItem(title, key)
        self.model.activated.connect(lambda _i: self._noise_set(model=self.model.currentData()))
        model_row.addWidget(self.model)
        model_row.addStretch(1)
        layout.addLayout(model_row)
        self.channel_rows = []
        form = QFormLayout()
        for _c in range(3):
            lo = QSpinBox(page)
            hi = QSpinBox(page)
            for spin in (lo, hi):
                spin.setRange(0, 100)
                spin.setSuffix("%")
                spin.valueChanged.connect(self._channels_changed)
            pair = QHBoxLayout()
            pair.addWidget(lo)
            pair.addWidget(QLabel("–", page))
            pair.addWidget(hi)
            label = QLabel(page)
            form.addRow(label, pair)
            self.channel_rows.append((label, lo, hi))
        layout.addLayout(form)
        options = QVBoxLayout()
        self.restrict = QCheckBox(self.tr("Restrict Colors"), page)
        self.restrict.toggled.connect(lambda on: self._noise_set(restrict=on))
        self.add_transparency = QCheckBox(self.tr("Add Transparency"), page)
        self.add_transparency.toggled.connect(lambda on: self._noise_set(transparency=on))
        randomize = QPushButton(self.tr("Randomize"), page)
        randomize.clicked.connect(lambda: self._noise_set(seed=random.randint(1, 2 ** 31 - 1)))
        options.addWidget(self.restrict)
        options.addWidget(self.add_transparency)
        options.addWidget(randomize, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addLayout(options)
        layout.addStretch(1)
        return page

    # --- стан ------------------------------------------------------------------------------

    def _load(self) -> None:
        self._updating = True
        g = self.gradient
        self.name.setText(g.name)
        self.kind.setCurrentIndex(max(0, self.kind.findData(g.kind)))
        self.pages.setCurrentIndex(1 if g.kind == gr.NOISE else 0)
        self.smoothness.setValue(round(g.smoothness * 100))
        self.bar.set_gradient(g)
        n = g.noise
        self.roughness.setValue(round(n.roughness * 100))
        self.model.setCurrentIndex(max(0, self.model.findData(n.model)))
        self.restrict.setChecked(n.restrict)
        self.add_transparency.setChecked(n.transparency)
        self._channel_labels()
        for c, (_label, lo, hi) in enumerate(self.channel_rows):
            lo.setValue(int(n.minimum[c]))
            hi.setValue(int(n.maximum[c]))
        self._updating = False
        self._show_stop()
        self._refresh_noise()

    def _channel_labels(self) -> None:
        names = {gr.MODEL_RGB: ("R:", "G:", "B:"), gr.MODEL_HSB: ("H:", "S:", "B:"),
                 gr.MODEL_LAB: ("L:", "a:", "b:")}[self.gradient.noise.model]
        for (label, _lo, _hi), text in zip(self.channel_rows, names, strict=True):
            label.setText(text)

    def _emit(self) -> None:
        if not self._updating:
            self.changed.emit(self.gradient.copy())

    def _preset_chosen(self, gradient: gr.Gradient) -> None:
        self.gradient = gradient
        self._load()
        self._emit()

    def _name_edited(self, text: str) -> None:
        self.gradient.name = text

    def _new(self) -> None:
        gradient = self.gradient.copy()
        gradient.name = self.name.text().strip() or self.library.default_name()
        self.library.add(gradient)

    def _kind_changed(self, _index: int) -> None:
        self.gradient.kind = self.kind.currentData()
        self.pages.setCurrentIndex(1 if self.gradient.kind == gr.NOISE else 0)
        self._refresh_noise()
        self._emit()

    def _smoothness_changed(self, value: int) -> None:
        if self._updating:
            return
        self.gradient.smoothness = value / 100
        self.bar.update()
        self._emit()

    def _bar_changed(self) -> None:
        self._show_stop()
        self._emit()

    def _selected_stop(self, kind: str):
        sel = self.bar.selection
        if sel is None or sel[0] != kind:
            return None
        stops = self.bar._stops(kind)
        return stops[sel[1]] if sel[1] < len(stops) else None

    def _show_stop(self) -> None:
        """Поля «Контрольні точки» для вибраної точки (інші — сірі)."""
        self._updating = True
        opacity = self._selected_stop("opacity")
        color = self._selected_stop("color")
        for widget in (self.stop_opacity, self.opacity_location, self.opacity_delete):
            widget.setEnabled(opacity is not None)
        for widget in (self.stop_color, self.stop_color_menu, self.color_location, self.color_delete):
            widget.setEnabled(color is not None)
        if opacity is not None:
            self.stop_opacity.setValue(round(opacity.opacity * 100))
            self.opacity_location.setValue(round(opacity.location * 100))
        if color is not None:
            self.color_location.setValue(round(color.location * 100))
            fg, bg = self.colors() if callable(self.colors) else ((0, 0, 0), (255, 255, 255))
            rgb = {gr.FOREGROUND: fg, gr.BACKGROUND: bg}.get(color.kind, color.color)
            pixmap = QPixmap(36, 16)
            pixmap.fill(QColor(*rgb))
            self.stop_color.setIcon(QIcon(pixmap))
            self.stop_color.setIconSize(QSize(36, 16))
        self.opacity_delete.setEnabled(opacity is not None and len(self.gradient.opacities) > 2)
        self.color_delete.setEnabled(color is not None and len(self.gradient.colors) > 2)
        self._updating = False

    def _stop_opacity_changed(self, value: int) -> None:
        stop = self._selected_stop("opacity")
        if self._updating or stop is None:
            return
        stop.opacity = value / 100
        self.bar.update()
        self._emit()

    def _location_changed(self, kind: str, value: int) -> None:
        stop = self._selected_stop(kind)
        if self._updating or stop is None:
            return
        stop.location = value / 100
        self.bar.update()
        self._emit()

    def _delete(self, kind: str) -> None:
        sel = self.bar.selection
        if sel is not None and sel[0] == kind:
            self.bar.delete_stop(kind, sel[1])

    def _set_stop_kind(self, kind: str) -> None:
        stop = self._selected_stop("color")
        if stop is None:
            return
        if kind == gr.USER and stop.kind != gr.USER:
            fg, bg = self.colors() if callable(self.colors) else ((0, 0, 0), (255, 255, 255))
            stop.color = tuple({gr.FOREGROUND: fg, gr.BACKGROUND: bg}[stop.kind])
        stop.kind = kind
        self.bar.update()
        self._show_stop()
        self._emit()

    def _pick_stop_color(self) -> None:
        stop = self._selected_stop("color")
        if stop is None or self.ask_color is None:
            return
        fg, bg = self.colors() if callable(self.colors) else ((0, 0, 0), (255, 255, 255))
        start = {gr.FOREGROUND: fg, gr.BACKGROUND: bg}.get(stop.kind, stop.color)
        color = self.ask_color(tuple(start), self.tr("Select stop color:"))
        if color is None:
            return
        stop.color = tuple(color)
        stop.kind = gr.USER
        self.bar.update()
        self._show_stop()
        self._emit()

    def _noise_set(self, **values) -> None:
        if self._updating:
            return
        for key, value in values.items():
            setattr(self.gradient.noise, key, value)
        if "model" in values:
            self._channel_labels()
        self._refresh_noise()
        self._emit()

    def _channels_changed(self) -> None:
        if self._updating:
            return
        lows = [lo.value() for _l, lo, _h in self.channel_rows]
        highs = [hi.value() for _l, _lo, hi in self.channel_rows]
        n = self.gradient.noise
        n.minimum = (*lows, n.minimum[3])
        n.maximum = (*highs, n.maximum[3])
        self._refresh_noise()
        self._emit()

    def _refresh_noise(self) -> None:
        width = max(200, self.noise_preview.width())
        if self.gradient.kind == gr.NOISE:
            self.noise_preview.setPixmap(gradient_pixmap(self.gradient, width, 24, self.colors))

