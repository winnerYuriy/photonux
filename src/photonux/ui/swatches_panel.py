"""Палітра «Зразки», як у CS5.

- клік по зразку — основний колір, Ctrl+клік — фоновий;
- клік по порожньому місцю — новий зразок з основного кольору;
- Alt+клік — видалити зразок;
- правий клік — «Новий зразок», «Перейменувати зразок», «Видалити зразок»;
- унизу кнопки «Створити новий зразок» і кошик (перетягніть зразок на кошик
  або клацніть кошик, щоб видалити вибраний зразок);
- меню палітри — вигляд, відновлення, завантаження й збереження.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QListView,
    QListWidget, QListWidgetItem, QMenu, QMessageBox, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core.swatches import SwatchList, load_swatches
from photonux.ui.icons import icon

# Вигляди палітри: ключ → (розмір квадратика, з назвами)
VIEWS = {
    "small_thumbnail": (16, False),
    "large_thumbnail": (32, False),
    "small_list": (16, True),
    "large_list": (32, True),
}
def file_filter() -> str:
    return QCoreApplication.translate("SwatchesPanel", "Swatches (*.pnxswatch)")


def swatch_title(name: str) -> str:
    """Назва для показу: стандартні назви перекладаються, власні лишаються як є."""
    return QCoreApplication.translate("Swatches", name)


def color_icon(rgb, size: int) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(*rgb))
    p = QPainter(pixmap)
    p.setPen(QColor("#1e1e1e"))
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return QIcon(pixmap)


class SwatchNameDialog(QDialog):
    """Вікно «Назва зразка кольору»."""

    def __init__(self, name: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Color Swatch Name"))
        self.edit = QLineEdit(name, self)
        self.edit.selectAll()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form = QFormLayout()
        form.addRow(self.tr("Name:"), self.edit)
        layout = QHBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)


def ask_swatch_name(parent, name: str) -> str | None:
    """Показати «Назва зразка кольору». None — скасовано."""
    dialog = SwatchNameDialog(name, parent)
    return dialog.edit.text() if dialog.exec() == QDialog.DialogCode.Accepted else None


def new_swatch_name(swatches: SwatchList) -> str:
    return QCoreApplication.translate("SwatchesPanel", "Swatch %1").replace(
        "%1", str(swatches.next_number()))


class SwatchListView(QListWidget):
    """Сітка або список зразків; передає клацання з клавішами-модифікаторами."""

    clicked_swatch = Signal(int, object)   # номер зразка, модифікатори
    clicked_empty = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setUniformItemSizes(True)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        item = self.itemAt(event.position().toPoint())
        if item is None:
            self.clicked_empty.emit()
            return
        super().mousePressEvent(event)
        self.clicked_swatch.emit(self.row(item), event.modifiers())


class TrashButton(QToolButton):
    """Кошик: можна клацнути або перетягнути на нього зразок."""

    dropped = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if isinstance(event.source(), QListWidget):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        event.acceptProposedAction()
        self.dropped.emit()


class SwatchesPanel(QWidget):
    def __init__(self, swatches: SwatchList, colors, parent=None) -> None:
        super().__init__(parent)
        self.swatches = swatches
        self.colors = colors
        self.view_mode = "small_thumbnail"
        # Окремі функції, щоб тести могли підмінити вікна
        self.ask_name = lambda name: ask_swatch_name(self, name)
        self.ask_confirm = self._confirm

        self.menu_button = QToolButton(self)
        self.menu_button.setIcon(icon("panel_menu"))
        self.menu_button.setAutoRaise(True)
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setMenu(self._build_menu())
        self.list = SwatchListView(self)
        self.list.clicked_swatch.connect(self._swatch_clicked)
        self.list.clicked_empty.connect(self.new_swatch)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        self.new_button = QToolButton(self)
        self.new_button.setIcon(icon("square_plus"))
        self.new_button.setAutoRaise(True)
        self.new_button.setToolTip(self.tr("Create new swatch of foreground color"))
        self.new_button.clicked.connect(self.new_swatch)
        self.trash = TrashButton(self)
        self.trash.setIcon(icon("trash"))
        self.trash.setAutoRaise(True)
        self.trash.setToolTip(self.tr("Delete swatch"))
        self.trash.clicked.connect(self._delete_selected)
        self.trash.dropped.connect(self._delete_selected)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addStretch(1)
        top.addWidget(self.menu_button)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.addStretch(1)
        bottom.addWidget(self.new_button)
        bottom.addWidget(self.trash)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 0, 2, 2)
        layout.setSpacing(2)
        layout.addLayout(top)
        layout.addWidget(self.list, 1)
        layout.addLayout(bottom)

        swatches.add_listener(self.refresh)
        self.set_view(self.view_mode)

    # --- меню --------------------------------------------------------------

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction(self.tr("New Swatch..."), self.new_swatch)
        menu.addSeparator()
        self.view_actions = {}
        names = {"small_thumbnail": self.tr("Small Thumbnail"),
                 "large_thumbnail": self.tr("Large Thumbnail"),
                 "small_list": self.tr("Small List"), "large_list": self.tr("Large List")}
        for key, name in names.items():
            action = menu.addAction(name, lambda k=key: self.set_view(k))
            action.setCheckable(True)
            self.view_actions[key] = action
        menu.addSeparator()
        menu.addAction(self.tr("Reset Swatches..."), self.reset_swatches)
        menu.addAction(self.tr("Load Swatches..."), lambda: self.load_swatches(append=True))
        menu.addAction(self.tr("Save Swatches..."), self.save_swatches)
        menu.addAction(self.tr("Replace Swatches..."), lambda: self.load_swatches(append=False))
        return menu

    def _context_menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        menu = QMenu(self)
        menu.addAction(self.tr("New Swatch..."), self.new_swatch)
        if item is not None:
            row = self.list.row(item)
            menu.addAction(self.tr("Rename Swatch..."), lambda: self.rename_swatch(row))
            menu.addAction(self.tr("Delete Swatch"), lambda: self.swatches.remove(row))
        menu.exec(self.list.viewport().mapToGlobal(pos))

    # --- вигляд ------------------------------------------------------------

    def set_view(self, key: str) -> None:
        self.view_mode = key
        size, with_names = VIEWS[key]
        for k, action in self.view_actions.items():
            action.setChecked(k == key)
        if with_names:
            self.list.setViewMode(QListView.ViewMode.ListMode)
            self.list.setGridSize(QSize())
            self.list.setSpacing(0)
        else:
            self.list.setViewMode(QListView.ViewMode.IconMode)
            self.list.setGridSize(QSize(size + 2, size + 2))
            self.list.setSpacing(0)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setIconSize(QSize(size, size))
        self.refresh()

    def refresh(self) -> None:
        size, with_names = VIEWS[self.view_mode]
        self.list.clear()
        for swatch in self.swatches.swatches:
            title = swatch_title(swatch.name)
            item = QListWidgetItem(color_icon(swatch.rgb, size), title if with_names else "")
            item.setToolTip(title)
            item.setSizeHint(QSize(size + 2, size + 2) if not with_names else QSize(-1, size + 2))
            self.list.addItem(item)

    # --- дії -----------------------------------------------------------------

    def _swatch_clicked(self, row: int, modifiers) -> None:
        if modifiers & Qt.KeyboardModifier.AltModifier:
            self.swatches.remove(row)       # Alt+клік — видалити
            return
        rgb = self.swatches[row].rgb
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            self.colors.set_background(rgb)
        else:
            self.colors.set_foreground(rgb)

    def new_swatch(self) -> None:
        """Новий зразок з основного кольору (з вікном «Назва зразка кольору»)."""
        name = self.ask_name(new_swatch_name(self.swatches))
        if name is not None:
            self.swatches.add(name, self.colors.foreground)

    def rename_swatch(self, row: int) -> None:
        name = self.ask_name(swatch_title(self.swatches[row].name))
        if name is not None:
            self.swatches.rename(row, name)

    def _delete_selected(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.swatches):
            self.swatches.remove(row)

    def _confirm(self, text: str) -> str:
        """Як у CS5: «OK» — замінити, «Додати» — додати в кінець, інакше скасувати."""
        box = QMessageBox(QMessageBox.Icon.Question, "Photonux", text, parent=self)
        ok = box.addButton(QMessageBox.StandardButton.Ok)
        append = box.addButton(self.tr("Append"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is ok:
            return "replace"
        if box.clickedButton() is append:
            return "append"
        return "cancel"

    def reset_swatches(self) -> None:
        answer = self.ask_confirm(self.tr("Replace current color swatches with the default "
                                          "colors?"))
        if answer != "cancel":
            self.swatches.reset(append=(answer == "append"))

    def ask_open_path(self) -> str:
        path, _ = QFileDialog.getOpenFileName(self, self.tr("Load"), "", file_filter())
        return path

    def ask_save_path(self) -> str:
        path, _ = QFileDialog.getSaveFileName(self, self.tr("Save"), "", file_filter())
        if path and not path.endswith(".pnxswatch"):
            path += ".pnxswatch"
        return path

    def load_swatches(self, append: bool) -> None:
        path = self.ask_open_path()
        if not path:
            return
        try:
            loaded = load_swatches(path)
        except (OSError, ValueError, KeyError, TypeError):
            QMessageBox.warning(self, "Photonux",
                                self.tr("Could not load the swatches because the file is "
                                        "not compatible with this version of Photonux."))
            return
        self.swatches.replace_all(loaded, append=append)

    def save_swatches(self) -> None:
        path = self.ask_save_path()
        if path:
            self.swatches.save(path)
