"""Візерунки в інтерфейсі (етап 12б), як у CS5:

- зразок візерунка з кнопкою вибору (вікно «Заливка», панель параметрів відра,
  «Візерункового штампа» й відновлювальних пензлів, шар-заливка, стилі шару):
  клік відкриває сітку набору;
- сітка набору з меню (новий, перейменувати, видалити, вигляд, «Відновити»,
  «Завантажити», «Зберегти», «Замінити»; «Керування наборами…» сіре).

Набір один на всю програму (shared_library): зберігається PNG-файлами в теці
даних програми й оновлюється в усіх вікнах одразу.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QSize, QStandardPaths, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu, QMessageBox, QToolButton,
    QVBoxLayout, QWidget, QWidgetAction,
)

from photonux.core import pattern as pt
from photonux.core.pattern_presets import PatternLibrary

CHECK = 6

# Спільний набір програми (ключ "library")
_shared: dict[str, PatternLibrary] = {}


def library_dir() -> Path:
    """Тека набору візерунків (~/.local/share/Photonux/patterns на Linux)."""
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(base) / "patterns"


def _save_shared() -> None:
    try:
        shared_library().save_to(library_dir())
    except OSError:
        pass   # нема куди писати — набір живе до кінця сеансу


def shared_library() -> PatternLibrary:
    """Набір візерунків програми (завантажується з теки при першому зверненні)."""
    library = _shared.get("library")
    if library is None:
        library = PatternLibrary.load_from(library_dir())
        _shared["library"] = library
        library.add_listener(_save_shared)
    return library


def reset_shared() -> None:
    """Забути набір (для тестів: наступне звернення прочитає теку знову)."""
    _shared.clear()


# --- картинки ------------------------------------------------------------------------------

def pattern_image(pattern: pt.Pattern, width: int, height: int) -> QImage:
    """Мініатюра візерунка: плитка, зменшена до розміру (або повторена, якщо менша),
    прозорі місця — на шахівниці (QImage RGB32)."""
    width, height = max(1, width), max(1, height)
    fit = min(width / pattern.width, height / pattern.height, 1.0)
    if fit < 1.0:
        tile = pt.sample_u8(pattern, 0, 0, width, height, fit, (0, 0))
    else:
        tile = pt.sample_u8(pattern, 0, 0, width, height)
    rgba = tile.astype(np.float32) / 255
    yy, xx = np.mgrid[0:height, 0:width]
    checker = np.where(((xx // CHECK) + (yy // CHECK)) % 2 == 0, 1.0, 0.8)[..., None]
    alpha = rgba[..., 3:4]
    out = rgba[..., :3] * alpha + checker * (1 - alpha)
    data = np.empty((height, width, 4), np.uint8)
    data[..., :3] = np.clip(np.rint(out[..., ::-1] * 255), 0, 255)
    data[..., 3] = 255
    return QImage(data.data, width, height, width * 4, QImage.Format.Format_RGB32).copy()


def pattern_pixmap(pattern: pt.Pattern, width: int, height: int) -> QPixmap:
    return QPixmap.fromImage(pattern_image(pattern, width, height))


# --- сітка набору -----------------------------------------------------------------------------

VIEW_TEXT = "text"
VIEW_SMALL = "small"
VIEW_LARGE = "large"
VIEW_SMALL_LIST = "small_list"
VIEW_LARGE_LIST = "large_list"


class PatternPresetsList(QListWidget):
    """Мініатюри набору візерунків з меню, як у CS5.

    define — () -> Pattern | None: «Новий візерунок…» з поточного документа
    (None — пункт сірий)."""

    chosen = Signal(object)        # Pattern (копія)

    def __init__(self, library: PatternLibrary, define=None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.library = library
        self.define = define
        self.view = VIEW_SMALL
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.itemClicked.connect(self._clicked)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        callback = self._library_changed
        library.add_listener(callback)
        self.destroyed.connect(lambda *_: library.remove_listener(callback))
        self.fill()

    def _library_changed(self) -> None:
        try:
            self.fill()
        except RuntimeError:
            pass   # віджет уже знищено (вікно закрито), а набір живе далі

    def fill(self) -> None:
        self.clear()
        icon_view = self.view in (VIEW_SMALL, VIEW_LARGE)
        self.setViewMode(QListView.ViewMode.IconMode if icon_view else QListView.ViewMode.ListMode)
        size = {VIEW_SMALL: 32, VIEW_LARGE: 64, VIEW_SMALL_LIST: 16, VIEW_LARGE_LIST: 32}.get(
            self.view, 0)
        self.setIconSize(QSize(size, size))
        self.setGridSize(QSize(size + 4, size + 4) if icon_view else QSize())
        for pattern in self.library.patterns:
            item = QListWidgetItem("" if icon_view else pattern.name)
            if size:
                item.setIcon(QIcon(pattern_pixmap(pattern, size, size)))
            item.setToolTip(f"{pattern.name}\n{pattern.width} × {pattern.height}")
            self.addItem(item)

    def _clicked(self, item) -> None:
        row = self.row(item)
        if 0 <= row < len(self.library.patterns):
            self.chosen.emit(self.library.patterns[row].copy())

    def menu(self, parent=None) -> QMenu:
        """Меню панелі (кнопка ▸ і правий клік)."""
        menu = QMenu(parent or self)
        new = menu.addAction(self.tr("New Pattern..."), self.new_pattern)
        new.setEnabled(self.define is not None)
        menu.addSeparator()
        rename = menu.addAction(self.tr("Rename Pattern..."), self.rename_current)
        delete = menu.addAction(self.tr("Delete Pattern"), self.delete_current)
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
        menu.addAction(self.tr("Reset Patterns..."), self.reset_patterns)
        menu.addAction(self.tr("Load Patterns..."), self.load)
        menu.addAction(self.tr("Save Patterns..."), self.save)
        menu.addAction(self.tr("Replace Patterns..."), self.replace)
        return menu

    def _context_menu(self, pos) -> None:
        item = self.itemAt(pos)
        if item is not None:
            self.setCurrentItem(item)
        self.menu().exec(self.mapToGlobal(pos))

    def set_view(self, view: str) -> None:
        self.view = view
        self.fill()

    def new_pattern(self) -> None:
        pattern = self.define() if callable(self.define) else None
        if pattern is None:
            return
        name, ok = QInputDialog.getText(self, self.tr("Pattern Name"), self.tr("Name:"),
                                        text=self.library.next_name())
        if ok:
            self.library.add(pattern.renamed(name.strip() or self.library.next_name()))

    def rename_current(self) -> None:
        row = self.currentRow()
        if row < 0:
            return
        name, ok = QInputDialog.getText(self, self.tr("Pattern Name"), self.tr("Name:"),
                                        text=self.library.patterns[row].name)
        if ok and name.strip():
            self.library.rename(row, name.strip())

    def delete_current(self) -> None:
        row = self.currentRow()
        if row >= 0:
            self.library.remove(row)

    def reset_patterns(self) -> None:
        answer = QMessageBox.question(self, "Photonux",
                                      self.tr("Replace current patterns with the default patterns?"))
        if answer == QMessageBox.StandardButton.Yes:
            self.library.reset()

    def _file_filter(self) -> str:
        return self.tr("Patterns (*.pat)")

    def load(self, replace: bool = False) -> None:
        from photonux.io import pat
        path, _ = QFileDialog.getOpenFileName(self, self.tr("Load"), "", self._file_filter())
        if not path:
            return
        try:
            patterns = pat.load(Path(path))
        except (OSError, pat.PatError):
            QMessageBox.warning(self, "Photonux", self.tr(
                "Could not load the patterns because the file is not compatible with this "
                "version of Photonux."))
            return
        if replace:
            self.library.replace(patterns)
        else:
            self.library.extend(patterns)

    def replace(self) -> None:
        self.load(replace=True)

    def save(self) -> None:
        from photonux.io import pat
        path, _ = QFileDialog.getSaveFileName(self, self.tr("Save"), "", self._file_filter())
        if not path:
            return
        if not path.lower().endswith(pat.EXTENSION):
            path += pat.EXTENSION
        try:
            pat.save(Path(path), self.library.patterns)
        except OSError as error:
            QMessageBox.warning(self, "Photonux", str(error))


# --- зразок з кнопкою вибору -------------------------------------------------------------------

class PatternPicker(QWidget):
    """Зразок візерунка зі стрілкою: обидва відкривають сітку набору (як у CS5)."""

    changed = Signal()

    def __init__(self, library: PatternLibrary | None = None, parent: QWidget | None = None,
                 size: int = 40, define=None) -> None:
        super().__init__(parent)
        self.library = library if library is not None else shared_library()
        self._pattern = (self.library.patterns[0].copy() if self.library.patterns
                         else pt.default_pattern())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.swatch = QToolButton(self)
        self.swatch.setFixedSize(QSize(size, size))
        self.swatch.setIconSize(QSize(size - 4, size - 4))
        self.swatch.setToolTip(self.tr("Click to open Pattern picker"))
        self.arrow = QToolButton(self)
        self.arrow.setArrowType(Qt.ArrowType.DownArrow)
        self.arrow.setFixedSize(QSize(16, size))
        self.arrow.setToolTip(self.tr("Click to open Pattern picker"))
        popup = QMenu(self)
        box = QWidget()
        box_row = QHBoxLayout(box)
        box_row.setContentsMargins(4, 4, 4, 4)
        self.presets = PatternPresetsList(self.library, define, box)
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
        for button in (self.swatch, self.arrow):
            button.clicked.connect(self.open_picker)
        row.addWidget(self.swatch)
        row.addWidget(self.arrow)
        self.refresh()

    def open_picker(self) -> None:
        self._popup.popup(self.mapToGlobal(self.rect().bottomLeft()))

    def pattern(self) -> pt.Pattern:
        return self._pattern

    def set_pattern(self, pattern: pt.Pattern | None, emit: bool = False) -> None:
        if pattern is None:
            return
        self._pattern = pattern.copy()
        self.refresh()
        if emit:
            self.changed.emit()

    def _chosen(self, pattern: pt.Pattern) -> None:
        self._popup.hide()
        self.set_pattern(pattern, emit=True)

    def refresh(self) -> None:
        size = self.swatch.iconSize()
        self.swatch.setIcon(QIcon(pattern_pixmap(self._pattern, size.width(), size.height())))
        self.swatch.setToolTip(self._pattern.name)


class PatternNameDialog(QDialog):
    """«Назва візерунка» (Редагування → Визначити візерунок…): мініатюра й назва."""

    def __init__(self, pattern: pt.Pattern, name: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Pattern Name"))
        thumb = QLabel(self)
        thumb.setObjectName("pattern_thumbnail")
        thumb.setFixedSize(64, 64)
        thumb.setFrameShape(QLabel.Shape.Box)
        thumb.setPixmap(pattern_pixmap(pattern, 62, 62))
        self.name = QLineEdit(name, self)
        self.name.setObjectName("pattern_name")
        self.name.selectAll()
        form = QFormLayout()
        form.addRow(self.tr("Name:"), self.name)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        side = QVBoxLayout()
        side.addLayout(form)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(thumb, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(side, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(buttons)
