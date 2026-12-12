"""Палітра «Шари».

Угорі — режим накладання й непрозорість вибраного шару та замки,
посередині — список шарів (верхній шар — першим рядком, як у CS5),
унизу — кнопки «Новий шар» і «Видалити шар».
Кожна зміна йде через історію документа, тож її можна скасувати.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QCoreApplication, QSize, Qt, Signal
from functools import lru_cache

from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core import layer_commands as lc
from photonux.core.blend import BLEND_MODES, IMPLEMENTED
from photonux.ui.icons import icon

THUMB_SIZE = 32


def thumbnail(pixels: np.ndarray, size: int = THUMB_SIZE) -> QPixmap:
    """Мініатюра шару на шаховому тлі (прозорі місця видно)."""
    h, w = pixels.shape[:2]
    step = max(1, int(np.ceil(max(h, w) / size)))
    small = np.ascontiguousarray(pixels[::step, ::step])
    sh, sw = small.shape[:2]
    image = QImage(small.data, sw, sh, sw * 4, QImage.Format_RGBA8888).copy()
    result = QPixmap(size, size)
    result.fill(Qt.transparent)
    p = QPainter(result)
    x, y = (size - sw) // 2, (size - sh) // 2
    cell = 4
    for cy in range(0, sh, cell):
        for cx in range(0, sw, cell):
            grey = (cx // cell + cy // cell) % 2
            p.fillRect(x + cx, y + cy, min(cell, sw - cx), min(cell, sh - cy),
                       QColor("#cccccc" if grey else "#ffffff"))
    p.drawImage(x, y, image)
    p.end()
    return result


@lru_cache(maxsize=None)
def blank_icon() -> QIcon:
    """Порожня іконка для прихованого шару (місце «ока» лишається)."""
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    return QIcon(pm)


class LayerRow(QWidget):
    """Рядок списку: «око», мініатюра, назва, значок замка."""

    visibility_clicked = Signal(int)
    rename_requested = Signal(int, str)

    def __init__(self, index: int, layer, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.index = index
        self.eye = QToolButton(self)
        self.eye.setObjectName("layer_eye")
        self.eye.setAutoRaise(True)
        self.eye.setIcon(icon("eye") if layer.visible else blank_icon())
        self.eye.setIconSize(QSize(14, 14))
        self.eye.setToolTip(self.tr("Indicates layer visibility"))
        self.eye.clicked.connect(lambda: self.visibility_clicked.emit(self.index))
        self.thumb = QLabel(self)
        self.thumb.setPixmap(thumbnail(layer.pixels))
        self.thumb.setFixedSize(THUMB_SIZE, THUMB_SIZE)
        self.name = QLabel(layer.name, self)
        self.editor: QLineEdit | None = None
        self.lock = QLabel(self)
        if layer.is_background or layer.lock_all or layer.lock_transparency:
            self.lock.setPixmap(icon("lock").pixmap(12, 12))
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 4, 2)
        row.setSpacing(6)
        row.addWidget(self.eye)
        row.addWidget(self.thumb)
        row.addWidget(self.name, 1)
        row.addWidget(self.lock)

    def start_rename(self) -> None:
        """Подвійний клік по назві — поле для нової назви."""
        self.editor = QLineEdit(self.name.text(), self)
        self.editor.selectAll()
        self.layout().replaceWidget(self.name, self.editor)
        self.name.hide()
        self.editor.setFocus()
        self.editor.editingFinished.connect(self._finish_rename)

    def _finish_rename(self) -> None:
        if self.editor is None:
            return
        text = self.editor.text().strip()
        self.editor.deleteLater()
        self.editor = None
        if text and text != self.name.text():
            self.rename_requested.emit(self.index, text)


class LayerList(QListWidget):
    """Список шарів з перетягуванням рядків."""

    moved = Signal(int, int)  # рядок звідки, рядок куди

    def dropEvent(self, event) -> None:  # noqa: N802
        source = self.currentRow()
        target = self.indexAt(event.position().toPoint()).row()
        if target < 0:
            target = self.count() - 1
        event.ignore()  # самі рядки не переставляємо: список перебудується з документа
        if source >= 0 and target != source:
            self.moved.emit(source, target)


class LayersPanel(QWidget):
    """Палітра «Шари» для поточного документа (canvas — CanvasView або None)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.canvas = None
        self._opacity_before: float | None = None
        self._updating = False

        # --- режим і непрозорість
        self.blend = QComboBox(self)
        self.blend.setObjectName("blend_mode")
        self.blend.setToolTip(self.tr("Set the blending mode for the layer"))
        self._blend_keys: list[str] = []
        for key, name in BLEND_MODES:
            if not key:
                self.blend.insertSeparator(self.blend.count())
                self._blend_keys.append("")
                continue
            self.blend.addItem(QCoreApplication.translate("BlendModes", name), key)
            self._blend_keys.append(key)
            if key not in IMPLEMENTED:
                # Режими, яких ще немає, видно у списку, але вибрати їх не можна
                self.blend.model().item(self.blend.count() - 1).setEnabled(False)
        self.blend.activated.connect(self._blend_chosen)

        self.opacity = QSpinBox(self)
        self.opacity.setObjectName("opacity")
        self.opacity.setRange(0, 100)
        self.opacity.setSuffix("%")
        self.opacity.setKeyboardTracking(False)
        self.opacity.setToolTip(self.tr("Set the master opacity for the layer"))
        self.opacity.valueChanged.connect(self._opacity_typed)
        self.slider = QSlider(Qt.Horizontal, self)
        self.slider.setRange(0, 100)
        self.slider.sliderPressed.connect(self._slider_pressed)
        self.slider.sliderMoved.connect(self._slider_moved)
        self.slider.sliderReleased.connect(self._slider_released)

        top = QHBoxLayout()
        top.addWidget(self.blend, 1)
        top.addWidget(QLabel(self.tr("Opacity:"), self))
        top.addWidget(self.opacity)

        # --- замки
        self.lock_transparency = self._tool_button(
            "grid_pattern", self.tr("Lock transparent pixels"), checkable=True)
        self.lock_transparency.clicked.connect(
            lambda on: self._set_prop(lock_transparency=on))
        self.lock_all = self._tool_button("lock", self.tr("Lock all"), checkable=True)
        self.lock_all.clicked.connect(lambda on: self._set_prop(lock_all=on))
        locks = QHBoxLayout()
        locks.addWidget(QLabel(self.tr("Lock:"), self))
        locks.addWidget(self.lock_transparency)
        locks.addWidget(self.lock_all)
        locks.addStretch(1)
        locks.addWidget(self.slider, 2)

        # --- список
        self.list = LayerList(self)
        self.list.setObjectName("layers_list")
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self._row_selected)
        self.list.itemDoubleClicked.connect(self._row_double_clicked)
        self.list.moved.connect(self._rows_moved)

        # --- кнопки внизу
        self.new_button = self._tool_button("square_plus", self.tr("Create a new layer"))
        self.new_button.clicked.connect(lambda: self.run(lc.NewLayerCommand()))
        self.delete_button = self._tool_button("trash", self.tr("Delete layer"))
        self.delete_button.clicked.connect(self.delete_layer)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.new_button)
        bottom.addWidget(self.delete_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        layout.addLayout(top)
        layout.addLayout(locks)
        layout.addWidget(self.list, 1)
        layout.addLayout(bottom)
        self.setMinimumSize(220, 160)
        self.refresh()

    def _tool_button(self, name: str, tip: str, checkable: bool = False) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(icon(name))
        button.setIconSize(QSize(16, 16))
        button.setToolTip(tip)
        button.setCheckable(checkable)
        return button

    # --- підключення документа -------------------------------------------

    def set_canvas(self, canvas) -> None:
        self.canvas = canvas
        self.refresh()

    @property
    def document(self):
        return self.canvas.document if self.canvas is not None else None

    def run(self, command) -> None:
        if self.canvas is not None:
            self.canvas.history.push(command)

    # --- показ -----------------------------------------------------------

    def row_to_index(self, row: int) -> int:
        """Рядок списку → номер шару (верхній рядок — найвищий шар)."""
        return len(self.document.layers) - 1 - row

    def refresh(self) -> None:
        """Перебудувати палітру з документа (після будь-якої зміни)."""
        self._updating = True
        self.list.clear()
        doc = self.document
        enabled = doc is not None
        for widget in (self.blend, self.opacity, self.slider, self.lock_transparency,
                       self.lock_all, self.new_button, self.delete_button):
            widget.setEnabled(enabled)
        if doc is not None:
            doc.clamp_active()
            for index in reversed(range(len(doc.layers))):
                item = QListWidgetItem(self.list)
                row = LayerRow(index, doc.layers[index])
                row.visibility_clicked.connect(self._toggle_visibility)
                row.rename_requested.connect(self._rename)
                item.setSizeHint(row.sizeHint())
                self.list.setItemWidget(item, row)
            self.list.setCurrentRow(self.row_to_index(doc.active))
            self._show_active()
        self._updating = False

    def _show_active(self) -> None:
        doc = self.document
        layer = doc.layers[doc.active]
        self.blend.setCurrentIndex(self._blend_keys.index(layer.blend_mode)
                                   if layer.blend_mode in self._blend_keys else 0)
        percent = round(layer.opacity * 100)
        self.opacity.blockSignals(True)
        self.opacity.setValue(percent)
        self.opacity.blockSignals(False)
        self.slider.setValue(percent)
        props_ok = lc.SetLayerPropsCommand.allowed(doc, doc.active, opacity=1.0)
        self.blend.setEnabled(props_ok)
        self.opacity.setEnabled(props_ok)
        self.slider.setEnabled(props_ok)
        self.lock_transparency.setChecked(layer.lock_transparency)
        self.lock_all.setChecked(layer.lock_all or layer.is_background)
        self.lock_transparency.setEnabled(
            lc.SetLayerPropsCommand.allowed(doc, doc.active, lock_transparency=True))
        self.lock_all.setEnabled(not layer.is_background)
        self.delete_button.setEnabled(lc.DeleteLayerCommand.allowed(doc))

    def row_widget(self, row: int) -> LayerRow:
        return self.list.itemWidget(self.list.item(row))

    # --- дії ---------------------------------------------------------------

    def _row_selected(self, row: int) -> None:
        if self._updating or row < 0 or self.document is None:
            return
        # Вибір шару не є кроком історії (як у CS5)
        self.document.active = self.row_to_index(row)
        self._show_active()

    def select_layer(self, index: int) -> None:
        self.list.setCurrentRow(self.row_to_index(index))

    def _set_prop(self, **props) -> None:
        doc = self.document
        if doc is None:
            return
        if lc.SetLayerPropsCommand.allowed(doc, doc.active, **props):
            self.run(lc.SetLayerPropsCommand(doc.active, **props))
        else:
            self.refresh()

    def _toggle_visibility(self, index: int) -> None:
        layer = self.document.layers[index]
        self.run(lc.SetLayerPropsCommand(index, visible=not layer.visible))

    def _rename(self, index: int, name: str) -> None:
        self.run(lc.SetLayerPropsCommand(index, name=name))

    def _row_double_clicked(self, item: QListWidgetItem) -> None:
        index = self.row_to_index(self.list.row(item))
        if self.document.layers[index].is_background:
            # Як у CS5: подвійний клік по «Фону» робить з нього звичайний шар
            self.run(lc.BackgroundToLayerCommand())
        else:
            self.list.itemWidget(item).start_rename()

    def _rows_moved(self, source_row: int, target_row: int) -> None:
        source, target = self.row_to_index(source_row), self.row_to_index(target_row)
        if lc.MoveLayerCommand.allowed(self.document, source, target):
            self.run(lc.MoveLayerCommand(source, target))
        else:
            self.refresh()

    def delete_layer(self) -> None:
        if self.document is not None and lc.DeleteLayerCommand.allowed(self.document):
            self.run(lc.DeleteLayerCommand())

    def _blend_chosen(self, combo_index: int) -> None:
        key = self.blend.itemData(combo_index)
        layer = self.document.layers[self.document.active]
        if key and key != layer.blend_mode:
            self._set_prop(blend_mode=key)

    # --- непрозорість: поле і повзунок -----------------------------------

    def set_opacity(self, percent: int) -> None:
        """Встановити непрозорість вибраного шару одним кроком історії."""
        doc = self.document
        if doc is None:
            return
        value = max(0, min(100, percent)) / 100
        if doc.layers[doc.active].opacity != value:
            self._set_prop(opacity=value)

    def _opacity_typed(self, percent: int) -> None:
        if not self._updating:
            self.set_opacity(percent)

    def _slider_pressed(self) -> None:
        self._opacity_before = self.document.layers[self.document.active].opacity

    def _slider_moved(self, percent: int) -> None:
        """Поки тягнуть повзунок — лише попередній перегляд, без кроків історії."""
        doc = self.document
        doc.layers[doc.active].opacity = percent / 100
        self.opacity.blockSignals(True)
        self.opacity.setValue(percent)
        self.opacity.blockSignals(False)
        self.canvas.refresh()

    def _slider_released(self) -> None:
        doc = self.document
        before = self._opacity_before
        self._opacity_before = None
        value = doc.layers[doc.active].opacity
        if before is not None and before != value:
            self.run(lc.SetLayerPropsCommand(doc.active, before={"opacity": before},
                                             opacity=value))
