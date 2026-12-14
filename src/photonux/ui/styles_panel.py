"""Палітра «Стилі» (Вікно → Стилі), як у CS5.

Клацання по стилю застосовує його до вибраних шарів, Shift+клацання додає
ефекти стилю до наявних. Унизу — «Очистити стиль», «Створити новий стиль»
і кошик. У меню палітри — вигляд (мініатюри або список) і «Відновити стилі».
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QInputDialog, QListView, QListWidget, QListWidgetItem, QMenu,
    QToolButton, QVBoxLayout, QWidget,
)

from photonux.ui.icons import icon

THUMB = 30


class StylesGrid(QListWidget):
    """Мініатюри стилів набору (спільні для палітри й вікна «Стиль шару»)."""

    chosen = Signal(int, bool)    # номер стилю, Shift (додати до наявного)

    def __init__(self, library, parent=None, size: int = THUMB) -> None:
        super().__init__(parent)
        self.library = library
        self.thumb = size
        self.with_names = False
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.itemClicked.connect(self._clicked)
        library.add_listener(self.refresh)
        self.set_list_mode(False)

    def set_list_mode(self, with_names: bool) -> None:
        self.with_names = with_names
        if with_names:
            self.setViewMode(QListView.ViewMode.ListMode)
            self.setGridSize(QSize())
        else:
            self.setViewMode(QListView.ViewMode.IconMode)
            self.setGridSize(QSize(self.thumb + 6, self.thumb + 6))
        self.setIconSize(QSize(self.thumb, self.thumb))
        self.refresh()

    def refresh(self) -> None:
        from photonux.ui.layer_style_dialog import style_swatch
        self.clear()
        for preset in self.library.styles:
            fill = (preset.blending or {}).get("fill_opacity", 1.0)
            pixmap = style_swatch(preset.style, 60, fill).scaled(
                self.thumb, self.thumb, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            item = QListWidgetItem(QIcon(pixmap), preset.name if self.with_names else "")
            item.setToolTip(preset.name)
            self.addItem(item)

    def _clicked(self, item: QListWidgetItem) -> None:
        shift = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.chosen.emit(self.row(item), shift)


class StylesPanel(QWidget):
    """Палітра «Стилі».

    apply_requested(номер, додати) — застосувати стиль до вибраних шарів;
    clear_requested — «Очистити стиль»; new_requested — «Новий стиль…» з вибраного шару."""

    apply_requested = Signal(int, bool)
    clear_requested = Signal()
    new_requested = Signal()
    # Файли .asl: "load", "save", "replace" (вікна вибору файла — у головному вікні)
    file_requested = Signal(str)

    def __init__(self, library, parent=None) -> None:
        super().__init__(parent)
        self.library = library
        self.grid = StylesGrid(library, self)
        self.grid.setObjectName("styles_grid")
        self.grid.chosen.connect(self.apply_requested)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._context_menu)
        self.menu_button = QToolButton(self)
        self.menu_button.setObjectName("styles_menu")
        self.menu_button.setArrowType(Qt.ArrowType.DownArrow)
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setMenu(self._build_menu())
        self.clear_button = self._button("no_style", self.tr("Clear Style"))
        self.clear_button.setObjectName("clear_style")
        self.clear_button.clicked.connect(self.clear_requested)
        self.new_button = self._button("square_plus", self.tr("Create new style"))
        self.new_button.setObjectName("new_style_button")
        self.new_button.clicked.connect(self.new_requested)
        self.delete_button = self._button("trash", self.tr("Delete style"))
        self.delete_button.setObjectName("delete_style")
        self.delete_button.clicked.connect(self._delete_current)
        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(self.menu_button)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.clear_button)
        bottom.addWidget(self.new_button)
        bottom.addWidget(self.delete_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(top)
        layout.addWidget(self.grid, 1)
        layout.addLayout(bottom)
        self.set_enabled_for_document(False)

    def _button(self, name: str, tip: str) -> QToolButton:
        button = QToolButton(self)
        try:
            button.setIcon(icon(name))
        except (KeyError, FileNotFoundError):
            pass
        button.setIconSize(QSize(16, 16))
        button.setToolTip(tip)
        return button

    def set_enabled_for_document(self, on: bool) -> None:
        """Без документа стилі не застосовуються (як у CS5 — кнопки сірі)."""
        self.clear_button.setEnabled(on)
        self.new_button.setEnabled(on)

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction(self.tr("New Style..."), self.new_requested.emit)
        menu.addSeparator()
        self.thumbs_action = menu.addAction(self.tr("Small Thumbnail"),
                                            lambda: self.grid.set_list_mode(False))
        self.list_action = menu.addAction(self.tr("Small List"),
                                          lambda: self.grid.set_list_mode(True))
        menu.addSeparator()
        menu.addAction(self.tr("Reset Styles..."), self.library.reset)
        menu.addAction(self.tr("Load Styles..."), lambda: self.file_requested.emit("load"))
        menu.addAction(self.tr("Save Styles..."), lambda: self.file_requested.emit("save"))
        menu.addAction(self.tr("Replace Styles..."),
                       lambda: self.file_requested.emit("replace"))
        return menu

    def _context_menu(self, pos) -> None:
        item = self.grid.itemAt(pos)
        menu = QMenu(self)
        menu.addAction(self.tr("New Style..."), self.new_requested.emit)
        if item is not None:
            row = self.grid.row(item)
            menu.addAction(self.tr("Rename Style..."), lambda: self.rename(row))
            menu.addAction(self.tr("Delete Style"), lambda: self.library.remove(row))
        menu.exec(self.grid.viewport().mapToGlobal(pos))

    def rename(self, row: int) -> None:
        name, ok = QInputDialog.getText(self, self.tr("Style Name"), self.tr("Name:"),
                                        text=self.library.styles[row].name)
        if ok and name.strip():
            self.library.rename(row, name.strip())

    def _delete_current(self) -> None:
        row = self.grid.currentRow()
        if 0 <= row < len(self.library.styles):
            self.library.remove(row)
