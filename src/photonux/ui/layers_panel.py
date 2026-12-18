"""Палітра «Шари».

Угорі — режим накладання й непрозорість вибраного шару та замки,
посередині — список шарів (верхній шар — першим рядком, як у CS5),
унизу — кнопки «Додати маску шару», коригувального шару, «Створити нову
групу», «Новий шар» і «Видалити шар».

Групи (етап 10): рядок групи має трикутник «згорнути / розгорнути» і значок
папки, вміст групи показано з відступом. Ctrl+клік і Shift+клік вибирають
кілька шарів, Alt+клік по межі двох шарів — обтравлювальна маска.

Маска шару показується мініатюрою праворуч від мініатюри шару, між
ними — ланцюжок. Як у CS5: клік по мініатюрі маски — малювати по масці,
Alt+клік — показати саму маску, Shift+клік — вимкнути, Ctrl+клік —
завантажити як виділення; Shift+Alt+клік — червона плівка.
Кожна зміна йде через історію документа, тож її можна скасувати.

Стилі шару (етап 11): у рядку шару зі стилем — значок fx і трикутник; під
ним рядки «Ефекти» і кожного ефекту, кожен зі своїм «оком». Подвійний клік
по рядку шару (не по назві) чи по ефекту відкриває вікно «Стиль шару».
Рядок «Ефекти» чи ефект можна перетягнути на інший шар (з Alt — копія) або
на кошик. Поле «Заливка» — непрозорість самого вмісту без ефектів.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QCoreApplication, QItemSelectionModel, QSize, Qt, Signal
from functools import lru_cache

from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core import group_commands as gc
from photonux.core import groups as gr
from photonux.core import layer_commands as lc
from photonux.core import mask as mk
from photonux.core import style_commands as sc
from photonux.core.blend import BLEND_MODES, GROUP_MODES, IMPLEMENTED
from photonux.core.layer_style import EFFECT_KEYS, effect_name
from photonux.core.layer import COLORS
from photonux.core.selection import SelectCommand
from photonux.ui.icons import icon

THUMB_SIZE = 32
EFFECTS_ROW = ""     # ключ рядка «Ефекти» (рядок окремого ефекту — ключ ефекту)
INDENT = 14          # відступ вмісту групи в рядку, пікселі
EXPAND_WIDTH = 18    # ширина трикутника групи

# Колір позначки рядка («Властивості шару» → «Колір»)
COLOR_OF = {key: value for key, _title, value in COLORS}

# Шари заливки (ще не зроблені) у меню кнопки коригувальних шарів
FILL_SOLID = QT_TRANSLATE_NOOP("LayersPanel", "Solid Color...")
FILL_GRADIENT = QT_TRANSLATE_NOOP("LayersPanel", "Gradient...")
FILL_PATTERN = QT_TRANSLATE_NOOP("LayersPanel", "Pattern...")


def thumbnail(pixels: np.ndarray, size: int = THUMB_SIZE) -> QPixmap:
    """Мініатюра шару на шаховому тлі (прозорі місця видно)."""
    h, w = pixels.shape[:2]
    step = max(1, int(np.ceil(max(h, w) / size)))
    small = np.ascontiguousarray(pixels[::step, ::step])
    sh, sw = small.shape[:2]
    image = QImage(small.data, sw, sh, sw * 4, QImage.Format.Format_RGBA8888).copy()
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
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


def adjustment_thumbnail(kind: str, size: int = THUMB_SIZE) -> QPixmap:
    """Мініатюра коригувального шару — значок корекції на світлому тлі (як у CS5)."""
    result = QPixmap(size, size)
    result.fill(QColor("#e8e8e8"))
    p = QPainter(result)
    dark = icon(f"adj_{kind}").pixmap(size - 8, size - 8)
    # Значки світлі (для темної теми) — на світлому тлі малюємо їх темними
    tinted = QPixmap(dark.size())
    tinted.fill(Qt.GlobalColor.transparent)
    tp = QPainter(tinted)
    tp.drawPixmap(0, 0, dark)
    tp.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    tp.fillRect(tinted.rect(), QColor("#303030"))
    tp.end()
    if kind == "hue_saturation":
        tinted = dark  # кольорові смуги лишаємо кольоровими
    p.drawPixmap(4, 4, tinted)
    p.end()
    return result


def type_thumbnail(size: int = THUMB_SIZE) -> QPixmap:
    """Мініатюра текстового шару — велика «T» на світлому тлі, як у CS5."""
    result = QPixmap(size, size)
    result.fill(QColor("#e8e8e8"))
    p = QPainter(result)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = p.font()
    font.setPixelSize(int(size * 0.75))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#303030"))
    p.drawText(result.rect(), Qt.AlignmentFlag.AlignCenter, "T")
    p.end()
    return result


def folder_thumbnail(size: int = THUMB_SIZE) -> QPixmap:
    """Мініатюра групи — значок папки, як у CS5."""
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    p = QPainter(result)
    p.drawPixmap(4, 4, icon("folder").pixmap(size - 8, size - 8))
    p.end()
    return result


def mask_thumbnail(mask: np.ndarray, enabled: bool = True, size: int = THUMB_SIZE) -> QPixmap:
    """Мініатюра маски (відтінки сірого); вимкнена маска — з червоним хрестиком."""
    h, w = mask.shape
    step = max(1, int(np.ceil(max(h, w) / size)))
    small = np.ascontiguousarray(mask[::step, ::step])
    sh, sw = small.shape
    image = QImage(small.data, sw, sh, sw, QImage.Format.Format_Grayscale8).copy()
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    p = QPainter(result)
    x, y = (size - sw) // 2, (size - sh) // 2
    p.drawImage(x, y, image)
    if not enabled:
        pen = p.pen()
        pen.setColor(QColor("#e02020"))
        pen.setWidth(2)
        p.setPen(pen)
        p.drawLine(x + 1, y + 1, x + sw - 2, y + sh - 2)
        p.drawLine(x + sw - 2, y + 1, x + 1, y + sh - 2)
    p.end()
    return result


class ClickLabel(QLabel):
    """Мініатюра, що повідомляє про клік (з клавішами-модифікаторами).

    Подія передається далі, щоб список також вибрав рядок шару.
    """

    clicked = Signal(object)  # Qt.KeyboardModifiers
    double_clicked = Signal()
    handles_double_click = False  # True — подвійний клік не йде в список (не перейменовує)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(event.modifiers())
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                # Ctrl+клік — завантажити виділення, а не вибрати ще один шар
                event.accept()
                return
        event.ignore()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.handles_double_click:
            self.double_clicked.emit()
            event.accept()  # не перейменовувати шар
            return
        event.ignore()


@lru_cache(maxsize=None)
def blank_icon() -> QIcon:
    """Порожня іконка для прихованого шару (місце «ока» лишається)."""
    pm = QPixmap(14, 14)
    pm.fill(Qt.GlobalColor.transparent)
    return QIcon(pm)


class LayerRow(QWidget):
    """Рядок списку: «око», мініатюра, назва, значок замка."""

    visibility_clicked = Signal(int)
    rename_requested = Signal(int, str)
    thumb_clicked = Signal(int, object)   # номер шару, модифікатори
    mask_clicked = Signal(int, object)
    link_clicked = Signal(int)
    thumb_double_clicked = Signal(int)
    expand_clicked = Signal(int, object)   # номер групи, модифікатори
    fx_clicked = Signal(int)               # трикутник біля fx: показати / сховати ефекти
    fx_double_clicked = Signal(int)

    def __init__(self, index: int, layer, parent: QWidget | None = None, *,
                 depth: int = 0, clipped: bool = False, clip_base: bool = False,
                 dimmed: bool = False, fx_expanded: bool = True) -> None:
        super().__init__(parent)
        self.index = index
        self.eye = QToolButton(self)
        self.eye.setObjectName("layer_eye")
        self.eye.setAutoRaise(True)
        self.eye.setIcon(icon("eye") if layer.visible else blank_icon())
        self.eye.setIconSize(QSize(14, 14))
        self.eye.setToolTip(self.tr("Indicates layer visibility"))
        self.eye.clicked.connect(lambda: self.visibility_clicked.emit(self.index))
        color = COLOR_OF.get(layer.color)
        if color:
            # Колір рядка, як у CS5, — фон стовпчика з «оком»
            self.eye.setStyleSheet(f"QToolButton {{ background: {color}; }}")
        self.expand: QToolButton | None = None
        if layer.is_group:
            self.expand = QToolButton(self)
            self.expand.setObjectName("group_expand")
            self.expand.setAutoRaise(True)
            self.expand.setIcon(icon("chevron_down" if layer.expanded else "chevron_right"))
            self.expand.setIconSize(QSize(12, 12))
            self.expand.setFixedWidth(EXPAND_WIDTH)
            self.expand.setToolTip(self.tr("Expand or collapse the group"))
            self.expand.clicked.connect(self._expand_clicked)
        self.clip_arrow: QLabel | None = None
        if clipped:
            self.clip_arrow = QLabel(self)
            self.clip_arrow.setObjectName("clip_arrow")
            self.clip_arrow.setPixmap(icon("clip_arrow").pixmap(12, 12))
        self.thumb = ClickLabel(self)
        self.thumb.setObjectName("layer_thumb")
        self.adjustment = getattr(layer, "adjustment", None) is not None
        self.group = layer.is_group
        if self.group:
            self.thumb.setPixmap(folder_thumbnail())
            self.thumb.setToolTip(self.tr("Double-click to edit the group properties"))
            self.thumb.handles_double_click = True
            self.thumb.double_clicked.connect(
                lambda: self.thumb_double_clicked.emit(self.index))
        elif self.adjustment:
            self.thumb.setPixmap(adjustment_thumbnail(layer.adjustment.kind))
            self.thumb.setToolTip(self.tr("Double-click to edit the adjustment"))
            self.thumb.handles_double_click = True
            self.thumb.double_clicked.connect(
                lambda: self.thumb_double_clicked.emit(self.index))
        elif getattr(layer, "text", None) is not None:
            # Текстовий шар (етап 14): «T»; подвійний клік — правка всього тексту
            self.thumb.setPixmap(type_thumbnail())
            self.thumb.setToolTip(self.tr("Double-click to edit the text"))
            self.thumb.handles_double_click = True
            self.thumb.double_clicked.connect(
                lambda: self.thumb_double_clicked.emit(self.index))
        elif getattr(layer, "fill", None) is not None:
            # Шар-заливка (етап 12а): мініатюра — сама заливка
            self.thumb.setPixmap(thumbnail(layer.pixels))
            self.thumb.setToolTip(self.tr("Double-click to edit the fill"))
            self.thumb.handles_double_click = True
            self.thumb.double_clicked.connect(
                lambda: self.thumb_double_clicked.emit(self.index))
        else:
            self.thumb.setPixmap(thumbnail(layer.pixels))
        self.thumb.setFixedSize(THUMB_SIZE + 4, THUMB_SIZE + 4)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.clicked.connect(lambda m: self.thumb_clicked.emit(self.index, m))
        self.link: QToolButton | None = None
        self.mask_thumb: ClickLabel | None = None
        if layer.mask is not None:
            self.link = QToolButton(self)
            self.link.setObjectName("mask_link")
            self.link.setAutoRaise(True)
            self.link.setIcon(icon("mask_link") if layer.mask_linked else blank_icon())
            self.link.setIconSize(QSize(10, 14))
            self.link.setToolTip(self.tr("Indicates layer mask is linked to layer"))
            self.link.clicked.connect(lambda: self.link_clicked.emit(self.index))
            self.mask_thumb = ClickLabel(self)
            self.mask_thumb.setObjectName("mask_thumb")
            self.mask_thumb.setPixmap(mask_thumbnail(layer.mask, layer.mask_enabled))
            self.mask_thumb.setFixedSize(THUMB_SIZE + 4, THUMB_SIZE + 4)
            self.mask_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.mask_thumb.setToolTip(self.tr("Layer mask thumbnail"))
            self.mask_thumb.clicked.connect(lambda m: self.mask_clicked.emit(self.index, m))
        self.set_target(layer.mask is not None and layer.edit_mask)
        self.name = QLabel(layer.name, self)
        if clip_base:
            # Основа обтравлювальної маски — назва підкреслена, як у CS5
            font = self.name.font()
            font.setUnderline(True)
            self.name.setFont(font)
        self.editor: QLineEdit | None = None
        self.fx: ClickLabel | None = None
        if layer.style is not None and layer.style.present_keys():
            # Значок fx і трикутник, як у CS5
            self.fx = ClickLabel(self)
            self.fx.setObjectName("layer_fx")
            arrow = "chevron_down" if fx_expanded else "chevron_right"
            self.fx.setPixmap(fx_pixmap(arrow, layer.style.visible))
            self.fx.setToolTip(self.tr("Indicates layer effects"))
            self.fx.handles_double_click = True
            self.fx.clicked.connect(lambda _m: self.fx_clicked.emit(self.index))
            self.fx.double_clicked.connect(lambda: self.fx_double_clicked.emit(self.index))
        self.lock = QLabel(self)
        if layer.is_background or layer.lock_all or layer.lock_transparency or dimmed:
            self.lock.setPixmap(icon("lock").pixmap(12, 12))
            if dimmed and not layer.lock_all:
                self.lock.setEnabled(False)   # замок успадковано від групи — сірий
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 4, 2)
        row.setSpacing(6)
        row.addWidget(self.eye)
        if depth:
            row.addSpacing(depth * INDENT)
        if self.expand is not None:
            row.addWidget(self.expand)
        else:
            # Місце трикутника, щоб мініатюри шарів стояли під значком групи
            row.addSpacing(EXPAND_WIDTH)
        if self.clip_arrow is not None:
            row.addWidget(self.clip_arrow)
        row.addWidget(self.thumb)
        if self.mask_thumb is not None:
            row.setSpacing(0)
            row.addWidget(self.link)
            row.addWidget(self.mask_thumb)
            row.addSpacing(6)
        row.addWidget(self.name, 1)
        if self.fx is not None:
            row.addWidget(self.fx)
        row.addWidget(self.lock)

    def _expand_clicked(self) -> None:
        from PySide6.QtWidgets import QApplication
        self.expand_clicked.emit(self.index, QApplication.keyboardModifiers())

    def on_name(self, pos) -> bool:
        """Точка pos (у координатах рядка) — на назві шару."""
        return self.name.isVisible() and self.name.geometry().contains(pos)

    def set_target(self, on_mask: bool) -> None:
        """Рамка навколо мініатюри, по якій зараз малюємо (шар чи маска)."""
        frame = "border: 2px solid #d8d8d8;"
        none = "border: 2px solid transparent;"
        # Без маски рамки немає (вибір очевидний), як у CS5
        self.thumb.setStyleSheet(frame if self.mask_thumb is not None and not on_mask else none)
        if self.mask_thumb is not None:
            self.mask_thumb.setStyleSheet(frame if on_mask else none)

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


@lru_cache(maxsize=None)
def fx_pixmap(arrow: str, visible: bool = True) -> QPixmap:
    """Значок fx із трикутником праворуч (як у рядку шару в CS5)."""
    pm = QPixmap(30, 16)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    if not visible:
        painter.setOpacity(0.45)   # ефекти сховані — значок блідий
    painter.drawPixmap(0, 0, icon("fx").pixmap(16, 16))
    painter.drawPixmap(17, 2, icon(arrow).pixmap(12, 12))
    painter.end()
    return pm


class EffectRow(QWidget):
    """Рядок під шаром: «Ефекти» (key == EFFECTS_ROW) чи окремий ефект, з «оком»."""

    visibility_clicked = Signal(int, str)   # номер шару, ключ рядка

    def __init__(self, index: int, key: str, visible: bool, depth: int = 0,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.index = index
        self.key = key
        self.eye = QToolButton(self)
        self.eye.setObjectName("effect_eye")
        self.eye.setAutoRaise(True)
        self.eye.setIcon(icon("eye") if visible else blank_icon())
        self.eye.setIconSize(QSize(14, 14))
        self.eye.clicked.connect(lambda: self.visibility_clicked.emit(self.index, self.key))
        text = QCoreApplication.translate("LayersPanel", "Effects") if key == EFFECTS_ROW \
            else effect_name(key)
        self.label = QLabel(text, self)
        self.label.setObjectName("effect_name")
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 0, 4, 0)
        row.setSpacing(6)
        row.addWidget(self.eye)
        # Відступ, як у CS5: «Ефекти» — під мініатюрою, ефекти — ще правіше
        row.addSpacing(depth * INDENT + EXPAND_WIDTH + (8 if key == EFFECTS_ROW else 24))
        row.addWidget(self.label, 1)


class LayerList(QListWidget):
    """Список шарів з перетягуванням рядків (вибрані шари переносяться разом)."""

    moved = Signal(int, int)  # рядок звідки, рядок куди (простий перенос одного шару)
    dropped = Signal(int, str)  # рядок і місце: "above", "below", "on", "viewport"
    border_alt_clicked = Signal(int)  # Alt+клік по межі: рядок шару над межею
    # Перетягнули рядок ефектів: рядок звідки, рядок куди (-1 — не на шар), Alt
    effects_dropped = Signal(int, int, bool)

    press_row = -1                 # рядок, з якого почали перетягування
    double_pos = None              # де був останній подвійний клік (координати списку)
    is_effect_row = staticmethod(lambda row: False)   # задає палітра

    def dragging_effects(self) -> bool:
        return self.press_row >= 0 and self.is_effect_row(self.press_row)

    def setCurrentRow(self, row: int, command=None) -> None:  # noqa: N802
        """Як звичайний клік: вибрати лише цей рядок (Ctrl+клік і Shift+клік — мишею)."""
        if command is None:
            command = QItemSelectionModel.SelectionFlag.ClearAndSelect
        super().setCurrentRow(row, command)

    def dropEvent(self, event) -> None:  # noqa: N802
        target = self.indexAt(event.position().toPoint()).row()
        if self.dragging_effects():
            event.ignore()
            alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
            self.effects_dropped.emit(self.press_row, target, alt)
            return
        where = {QAbstractItemView.DropIndicatorPosition.AboveItem: "above", QAbstractItemView.DropIndicatorPosition.BelowItem: "below",
                 QAbstractItemView.DropIndicatorPosition.OnItem: "on"}.get(self.dropIndicatorPosition(), "viewport")
        if target < 0:
            where = "viewport"
        event.ignore()  # самі рядки не переставляємо: список перебудується з документа
        self.dropped.emit(target, where)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.double_pos = event.position().toPoint()
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.press_row = self.indexAt(event.position().toPoint()).row()
        if event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            pos = event.position().toPoint()
            row = self.indexAt(pos).row()
            if row >= 0:
                rect = self.visualItemRect(self.item(row))
                # Межа між рядками: верх рядка row (над ним — рядок row - 1)
                if abs(pos.y() - rect.top()) <= 3 and row > 0:
                    self.border_alt_clicked.emit(row - 1)
                    event.accept()
                    return
                if abs(pos.y() - rect.bottom()) <= 3 and row < self.count() - 1:
                    self.border_alt_clicked.emit(row)
                    event.accept()
                    return
        super().mousePressEvent(event)


class GroupButton(QToolButton):
    """Кнопка «Створити нову групу»: шари, перетягнуті на неї, стають групою (як у CS5)."""

    layers_dropped = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if isinstance(event.source(), LayerList):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        event.acceptProposedAction()
        self.layers_dropped.emit()


class TrashButton(QToolButton):
    """Кнопка «Видалити шар»: на неї можна перетягнути шар чи ефекти (як у CS5)."""

    dropped = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if isinstance(event.source(), LayerList):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        event.acceptProposedAction()
        self.dropped.emit()


class LayersPanel(QWidget):
    """Палітра «Шари» для поточного документа (canvas — CanvasView або None)."""

    # Вибрано мініатюру шару чи маски (головне вікно оновлює кольори й показ)
    target_changed = Signal()
    # Новий коригувальний шар (кнопка-коло внизу) і подвійний клік по його мініатюрі
    adjustment_requested = Signal(str)
    fill_requested = Signal(str)
    adjustment_edit_requested = Signal()
    type_edit_requested = Signal(int)     # подвійний клік по «T» текстового шару
    # Кнопка-папка (True — з Alt: спершу вікно «Нова група»), кнопка-кошик,
    # подвійний клік по значку групи («Властивості групи»)
    new_group_requested = Signal(bool)
    delete_requested = Signal()
    properties_requested = Signal()
    # Вікно «Стиль шару»: номер шару, сторінка ("blending" чи ключ ефекту);
    # стиль перетягнули з шару на шар (номер звідки, куди, -1 — кошик; True — копія)
    style_requested = Signal(int, str)
    style_moved = Signal(int, int, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.canvas = None
        self._opacity_before: float | None = None
        self._updating = False
        self._rows: list[int] = []   # рядок списку → номер шару
        self._effect_keys: list[str | None] = []   # рядок → ключ ефекту (None — рядок шару)
        self._fx_collapsed: set[int] = set()   # id(шару), чиї ефекти згорнуто

        # --- режим і непрозорість
        self.blend = QComboBox(self)
        self.blend.setObjectName("blend_mode")
        self.blend.setToolTip(self.tr("Set the blending mode for the layer"))
        self._blend_keys: list[str] = []
        # «Пропускати» — лише для груп (рядок ховається, коли вибрано шар)
        for key, name in GROUP_MODES:
            self.blend.addItem(QCoreApplication.translate("BlendModes", name), key)
            self._blend_keys.append(key)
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
        self.blend.view().setRowHidden(0, True)   # «Пропускати» — доки не вибрано групу
        self.blend.activated.connect(self._blend_chosen)

        self.opacity = QSpinBox(self)
        self.opacity.setObjectName("opacity")
        self.opacity.setRange(0, 100)
        self.opacity.setSuffix("%")
        self.opacity.setKeyboardTracking(False)
        self.opacity.setToolTip(self.tr("Set the master opacity for the layer"))
        self.opacity.valueChanged.connect(self._opacity_typed)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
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
        # «Заливка» — непрозорість вмісту без ефектів (етап 11)
        self.fill = QSpinBox(self)
        self.fill.setObjectName("fill_opacity")
        self.fill.setRange(0, 100)
        self.fill.setSuffix("%")
        self.fill.setKeyboardTracking(False)
        self.fill.setToolTip(self.tr("Set the fill opacity for the layer"))
        self.fill.valueChanged.connect(self._fill_typed)
        locks.addWidget(QLabel(self.tr("Fill:"), self))
        locks.addWidget(self.fill)

        # --- список
        self.list = LayerList(self)
        self.list.setObjectName("layers_list")
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self._row_selected)
        self.list.itemSelectionChanged.connect(self._selection_changed)
        self.list.itemDoubleClicked.connect(self._row_double_clicked)
        self.list.moved.connect(self._rows_moved)
        self.list.dropped.connect(self._dropped)
        self.list.border_alt_clicked.connect(self._border_alt_clicked)
        self.list.effects_dropped.connect(self._effects_dropped)
        self.list.is_effect_row = self.is_effect_row

        # --- кнопки внизу
        self.fx_button = self._tool_button("fx", self.tr("Add a layer style"))
        self.fx_button.setObjectName("add_style")
        self.fx_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.fx_button.setMenu(self._style_menu())
        self.mask_button = self._tool_button("layer_mask", self.tr("Add layer mask"))
        self.mask_button.setObjectName("add_mask")
        self.mask_button.clicked.connect(self._mask_button_clicked)
        self.adjustment_button = self._tool_button(
            "new_adjustment", self.tr("Create new fill or adjustment layer"))
        self.adjustment_button.setObjectName("new_adjustment")
        self.adjustment_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.adjustment_button.setMenu(self._adjustment_menu())
        self.group_button = GroupButton(self)
        self.group_button.setObjectName("new_group")
        self.group_button.setIcon(icon("folder_plus"))
        self.group_button.setIconSize(QSize(16, 16))
        self.group_button.setToolTip(self.tr("Create a new group"))
        self.group_button.clicked.connect(self._group_button_clicked)
        self.group_button.layers_dropped.connect(self._layers_dropped_on_group_button)
        self.new_button = self._tool_button("square_plus", self.tr("Create a new layer"))
        self.new_button.clicked.connect(lambda: self.run(lc.NewLayerCommand()))
        self.delete_button = TrashButton(self)
        self.delete_button.setIcon(icon("trash"))
        self.delete_button.setIconSize(QSize(16, 16))
        self.delete_button.setToolTip(self.tr("Delete layer"))
        self.delete_button.clicked.connect(self.delete_layer)
        self.delete_button.dropped.connect(self._dropped_on_trash)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.fx_button)
        bottom.addWidget(self.mask_button)
        bottom.addWidget(self.adjustment_button)
        bottom.addWidget(self.group_button)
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

    def _adjustment_menu(self) -> QMenu:
        """Меню кнопки «Створити новий шар заливки чи коригувальний шар», як у CS5:
        шар створюється одразу, без діалогу «Новий шар»."""
        from photonux.ui.adjustments_panel import ALL_KINDS, kind_title
        from photonux.core.adjust_layer import KINDS

        menu = QMenu(self)
        for key, title in (("solid", FILL_SOLID), ("gradient", FILL_GRADIENT),
                           ("pattern", FILL_PATTERN)):
            action = menu.addAction(QCoreApplication.translate("LayersPanel", title))
            action.setObjectName(f"new_fill_{key}")
            action.triggered.connect(lambda _=False, k=key: self.fill_requested.emit(k))
        menu.addSeparator()
        for entry in ALL_KINDS:
            if entry is None:
                menu.addSeparator()
                continue
            key, name = entry
            text = kind_title(name) + ("" if key == "invert" else "...")
            action = menu.addAction(text)
            action.setObjectName(f"new_adj_{key}")
            if key in KINDS:
                action.triggered.connect(
                    lambda _=False, k=key: self.adjustment_requested.emit(k))
            else:
                action.setEnabled(False)
        return menu

    def _style_menu(self) -> QMenu:
        """Меню кнопки fx: «Параметри накладання…» і ефекти, як у CS5."""
        menu = QMenu(self)
        pages = [("blending", QCoreApplication.translate("LayersPanel", "Blending Options..."))]
        pages += [(key, effect_name(key) + "...") for key in EFFECT_KEYS]
        for i, (key, text) in enumerate(pages):
            action = menu.addAction(text)
            action.setObjectName(f"style_page_{key}")
            action.triggered.connect(lambda _=False, k=key: self._style_page(k))
            if i == 0:
                menu.addSeparator()
        return menu

    def _style_page(self, page: str) -> None:
        doc = self.document
        if doc is not None:
            self.style_requested.emit(doc.active, page)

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
        return self._rows[row]

    def is_effect_row(self, row: int) -> bool:
        """Рядок «Ефекти» чи окремого ефекту (а не шару)."""
        return 0 <= row < len(self._effect_keys) and self._effect_keys[row] is not None

    def effect_key(self, row: int) -> str | None:
        return self._effect_keys[row] if 0 <= row < len(self._effect_keys) else None

    def index_to_row(self, index: int) -> int:
        """Номер шару → рядок списку (-1 — шар у згорнутій групі)."""
        for row, value in enumerate(self._rows):
            if value == index and self._effect_keys[row] is None:
                return row
        return -1

    def refresh(self) -> None:
        """Перебудувати палітру з документа (після будь-якої зміни)."""
        self._updating = True
        self.list.clear()
        self._rows = []
        self._effect_keys = []
        doc = self.document
        enabled = doc is not None
        for widget in (self.blend, self.opacity, self.slider, self.lock_transparency,
                       self.lock_all, self.fill, self.fx_button, self.mask_button, self.adjustment_button,
                       self.group_button, self.new_button, self.delete_button):
            widget.setEnabled(enabled)
        if doc is not None:
            doc.clamp_active()
            layers = doc.layers
            # Вибраний шар у згорнутій групі — розгорнути групи над ним (як у CS5)
            for g in gr.ancestors(layers, doc.active):
                layers[g].expanded = True
            for index in reversed(range(len(layers))):
                if not gr.is_row_visible(layers, index):
                    continue
                layer = layers[index]
                base = gr.clip_base(layers, index)
                parent = gr.parent_index(layers, index)
                item = QListWidgetItem(self.list)
                flags = item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled
                if layer.is_group:
                    flags |= Qt.ItemFlag.ItemIsDropEnabled    # на групу можна покласти шари
                item.setFlags(flags)
                expanded = id(layer) not in self._fx_collapsed
                row = LayerRow(index, layer, depth=layer.depth, clipped=base is not None,
                               clip_base=bool(gr.clipped_above(layers, index)),
                               dimmed=parent is not None and gr.is_locked(layers, parent),
                               fx_expanded=expanded)
                row.visibility_clicked.connect(self._toggle_visibility)
                row.rename_requested.connect(self._rename)
                row.thumb_clicked.connect(self._thumb_clicked)
                row.mask_clicked.connect(self._mask_clicked)
                row.link_clicked.connect(self._link_clicked)
                row.thumb_double_clicked.connect(self._thumb_double_clicked)
                row.expand_clicked.connect(self._expand_clicked)
                row.fx_clicked.connect(self._fx_clicked)
                row.fx_double_clicked.connect(
                    lambda i: self.style_requested.emit(i, "blending"))
                if parent is not None and not gr.is_shown(layers, parent):
                    row.eye.setEnabled(False)   # група схована — «око» шару сіре, як у CS5
                item.setSizeHint(row.sizeHint())
                self.list.setItemWidget(item, row)
                self._rows.append(index)
                self._effect_keys.append(None)
                if row.fx is not None and expanded:
                    self._add_effect_rows(index, layer)
            self.list.setCurrentRow(self.index_to_row(doc.active))
            self._select_rows(doc.selected_indices())
            self._show_active()
        self._updating = False

    def _add_effect_rows(self, index: int, layer) -> None:
        """Рядки «Ефекти» і кожного ефекту під шаром (у порядку CS5)."""
        style = layer.style
        keys = [EFFECTS_ROW, *style.present_keys()]
        for key in keys:
            visible = style.visible if key == EFFECTS_ROW else style.effects[key].enabled
            item = QListWidgetItem(self.list)
            item.setFlags((item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled) & ~Qt.ItemFlag.ItemIsSelectable)
            widget = EffectRow(index, key, visible, layer.depth)
            if key != EFFECTS_ROW and not style.visible:
                widget.eye.setEnabled(False)   # усі ефекти сховано — «очі» сірі
            widget.visibility_clicked.connect(self._effect_eye_clicked)
            item.setSizeHint(widget.sizeHint())
            self.list.setItemWidget(item, widget)
            self._rows.append(index)
            self._effect_keys.append(key)

    def _select_rows(self, indices) -> None:
        """Позначити рядки вибраних шарів (без зміни документа)."""
        wanted = set(indices)
        for row, index in enumerate(self._rows):
            if self._effect_keys[row] is None:
                self.list.item(row).setSelected(index in wanted)

    def _show_active(self) -> None:
        doc = self.document
        layer = doc.layers[doc.active]
        # «Пропускати» є в списку лише для групи
        self.blend.view().setRowHidden(0, not layer.is_group)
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
        self.fill.blockSignals(True)
        self.fill.setValue(round(layer.fill_opacity * 100))
        self.fill.blockSignals(False)
        # У групи «Заливки» немає, як у CS5
        self.fill.setEnabled(props_ok and not layer.is_group)
        self.fx_button.setEnabled(len(doc.selected_indices()) == 1
                                  and sc.can_have_style(layer))
        self.delete_button.setEnabled(
            gc.DeleteItemsCommand.allowed(doc, doc.selected_indices()))
        self.mask_button.setEnabled(mk.can_add_mask(doc))

    def row_widget(self, row: int) -> LayerRow:
        return self.list.itemWidget(self.list.item(row))

    # --- дії ---------------------------------------------------------------

    def _row_selected(self, row: int) -> None:
        if self._updating or row < 0 or self.document is None:
            return
        # Вибір шару не є кроком історії (як у CS5)
        self._sync_selection(self.row_to_index(row))

    def _selection_changed(self) -> None:
        if self._updating or self.document is None:
            return
        row = self.list.currentRow()
        self._sync_selection(self.row_to_index(row) if row >= 0 else None)

    def _sync_selection(self, current: int | None) -> None:
        """Вибрані рядки → вибрані шари документа (активний — поточний рядок)."""
        doc = self.document
        chosen = [self._rows[self.list.row(item)] for item in self.list.selectedItems()
                  if self._effect_keys[self.list.row(item)] is None]
        if current is None or (chosen and current not in chosen):
            current = max(chosen) if chosen else doc.active
        if not chosen:
            chosen = [current]   # хоч один шар вибраний завжди
        changed = current != doc.active
        doc.select_layers(chosen, current)
        if changed and self.canvas is not None and self.canvas.mask_view is not None:
            self.canvas.set_mask_view(None)
        self._show_active()
        self.target_changed.emit()

    # --- маски -------------------------------------------------------------

    def _mask_button_clicked(self) -> None:
        """Кнопка «Додати маску шару»: з виділенням — показати виділене; Alt — навпаки."""
        doc = self.document
        if doc is None or not mk.can_add_mask(doc):
            return
        from PySide6.QtWidgets import QApplication

        alt = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier)
        if doc.selection is None:
            mode = mk.HIDE_ALL if alt else mk.REVEAL_ALL
        else:
            mode = mk.HIDE_SELECTION if alt else mk.REVEAL_SELECTION
        self.run(mk.AddMaskCommand(mode))
        self.target_changed.emit()

    def set_target(self, index: int, on_mask: bool) -> None:
        """Вибрати шар index і мініатюру шару (False) чи маски (True)."""
        doc = self.document
        layer = doc.layers[index]
        # У коригувального шару малюємо завжди по масці (пікселів немає)
        layer.edit_mask = ((on_mask or (not layer.has_pixels and not layer.is_text))
                           and layer.mask is not None)
        if self.canvas is not None and self.canvas.mask_view == "mask" and \
                not layer.edit_mask:
            self.canvas.set_mask_view(None)  # клік по мініатюрі шару — знову зображення
        if index != doc.active:
            self.select_layer(index)
        row = self.list.currentRow()
        if row >= 0:
            self.row_widget(row).set_target(layer.edit_mask)
        self.target_changed.emit()

    def _thumb_clicked(self, index: int, modifiers) -> None:
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            # Ctrl+клік по мініатюрі шару — виділити непрозорі пікселі
            doc = self.document
            layer = doc.layers[index]
            if not layer.has_pixels and not layer.is_text:
                # У коригувального шару й групи — виділення з маски (як у CS5)
                if layer.mask is None:
                    return
                alpha = mk.effective_mask(layer) if layer.mask_enabled else layer.mask
            else:
                alpha = layer.pixels[..., 3]
            sel = mk.selection_from_mask(alpha, doc.width, doc.height)
            self.run(SelectCommand(mk.LOAD_SELECTION_NAME, sel))
            return
        self.set_target(index, False)

    def _mask_clicked(self, index: int, modifiers) -> None:
        doc = self.document
        layer = doc.layers[index]
        ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        if ctrl:
            sel = mk.selection_from_mask(mk.effective_mask(layer) if layer.mask_enabled
                                         else layer.mask, doc.width, doc.height)
            self.run(SelectCommand(mk.LOAD_SELECTION_NAME, sel))
            return
        if shift and alt:
            self.set_target(index, True)
            if self.canvas is not None:
                self.canvas.set_mask_view(None if self.canvas.mask_view == "overlay"
                                          else "overlay")
            return
        if shift:
            self.run(mk.MaskPropsCommand(index, mask_enabled=not layer.mask_enabled))
            return
        self.set_target(index, True)
        if alt and self.canvas is not None:
            self.canvas.set_mask_view(None if self.canvas.mask_view == "mask" else "mask")

    def _thumb_double_clicked(self, index: int) -> None:
        """Подвійний клік по мініатюрі коригувального шару — його параметри в палітрі;
        по значку групи — вікно «Властивості групи»."""
        if self.document.layers[index].is_group:
            self.select_layer(index)
            self.properties_requested.emit()
            return
        if self.document.layers[index].is_text:
            self.set_target(index, False)
            self.type_edit_requested.emit(index)
            return
        self.set_target(index, True)
        self.adjustment_edit_requested.emit()

    def _expand_clicked(self, index: int, modifiers) -> None:
        """Трикутник групи: згорнути / розгорнути (Alt — разом із вкладеними групами).
        Як у CS5, це не крок «Історії»."""
        layers = self.document.layers
        group = layers[index]
        expanded = not group.expanded
        targets = [index]
        if modifiers & Qt.KeyboardModifier.AltModifier:
            targets = [i for i in gr.subtree(layers, index) if layers[i].is_group]
        for i in targets:
            layers[i].expanded = expanded
        if not expanded and gr.is_inside(layers, self.document.active, index):
            self.document.select_layers([index])   # вибраний шар сховався — вибрати групу
            self.target_changed.emit()
        self.refresh()

    def _link_clicked(self, index: int) -> None:
        layer = self.document.layers[index]
        self.run(mk.MaskPropsCommand(index, mask_linked=not layer.mask_linked))

    def select_layer(self, index: int) -> None:
        """Вибрати лише шар index (рядок у згорнутій групі стане видно)."""
        doc = self.document
        if self.index_to_row(index) < 0:
            doc.select_layers([index])
            self.refresh()
            self.target_changed.emit()
            return
        self.list.setCurrentRow(self.index_to_row(index))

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
        row = self.list.row(item)
        index = self.row_to_index(row)
        layer = self.document.layers[index]
        key = self.effect_key(row)
        if key is not None:
            # Рядок «Ефекти» — «Параметри накладання», ефект — його сторінка
            self.style_requested.emit(index, key or "blending")
            return
        if layer.is_background:
            # Як у CS5: подвійний клік по «Фону» робить з нього звичайний шар
            self.run(lc.BackgroundToLayerCommand())
            return
        widget = self.list.itemWidget(item)
        pos = self.list.double_pos
        on_name = pos is None or widget.on_name(
            widget.mapFrom(self.list.viewport(), pos))
        if on_name or not sc.can_have_style(layer):
            widget.start_rename()
        else:
            # Подвійний клік поза назвою — вікно «Стиль шару», як у CS5
            self.style_requested.emit(index, "blending")

    # --- ефекти в списку -------------------------------------------------

    def _fx_clicked(self, index: int) -> None:
        """Трикутник біля fx: показати чи сховати рядки ефектів (не крок «Історії»)."""
        key = id(self.document.layers[index])
        if key in self._fx_collapsed:
            self._fx_collapsed.discard(key)
        else:
            self._fx_collapsed.add(key)
        self.refresh()

    def _effect_eye_clicked(self, index: int, key: str) -> None:
        doc = self.document
        if key == EFFECTS_ROW:
            self.run(sc.toggle_effects(doc, index))
        else:
            self.run(sc.toggle_effect(doc, index, key))

    def _effects_dropped(self, source_row: int, target_row: int, alt: bool) -> None:
        """Рядок «Ефекти» (увесь стиль) чи ефект перетягнули на інший шар."""
        if target_row < 0:
            self.refresh()
            return
        source = self.row_to_index(source_row)
        target = self.row_to_index(target_row)
        key = self.effect_key(source_row)
        if key == EFFECTS_ROW:
            self.style_moved.emit(source, target, alt)
        else:
            self._move_effect(source, target, key, alt)
        self.refresh()

    def _move_effect(self, source: int, target: int, key: str, copy: bool) -> None:
        """Один ефект — на інший шар (Alt — копія), як у CS5; target -1 — кошик."""
        from photonux.core.layer_style import LayerStyle

        doc = self.document
        changes = {}
        if target >= 0:
            layer = doc.layers[target]
            if target == source or not sc.can_have_style(layer):
                return
            style = layer.style.copy() if layer.style is not None else LayerStyle()
            style.effects[key] = doc.layers[source].style.effects[key].copy()
            style.touch()
            changes[target] = {"style": style}
        if not copy:
            style = doc.layers[source].style.copy()
            style.effects[key].present = False
            style.effects[key].enabled = False
            style.touch()
            changes[source] = {"style": style}
        name = sc.CLEAR_STYLE if target < 0 else (sc.COPY_STYLE if copy else sc.MOVE_STYLE)
        self.run(sc.SetStyleCommand(changes, name))

    def _dropped_on_trash(self) -> None:
        """На кошик перетягнули ефекти (видалити їх) чи шари (видалити шари)."""
        lst = self.list
        if lst.dragging_effects():
            row = lst.press_row
            index, key = self.row_to_index(row), self.effect_key(row)
            if key == EFFECTS_ROW:
                self.style_moved.emit(index, -1, False)
            else:
                self._move_effect(index, -1, key, False)
            return
        self.delete_layer()

    def _rows_moved(self, source_row: int, target_row: int) -> None:
        """Перенести один шар на місце рядка target_row."""
        source, target = self.row_to_index(source_row), self.row_to_index(target_row)
        where = "below" if target < source else "above"
        self._move_items([source], target, where)

    def _dropped(self, row: int, where: str) -> None:
        """Перетягування вибраних шарів: над рядком, під ним, у групу, на самий низ."""
        doc = self.document
        if doc is None:
            return
        indices = doc.selected_indices()
        if where == "viewport" or row < 0:
            anchor, how = None, "bottom"
        else:
            index = self.row_to_index(row)
            if self.is_effect_row(row):
                where = "below"   # між ефектами шару — отже, під цим шаром
            if where == "on" and doc.layers[index].is_group:
                anchor, how = index, "into"
            elif where == "below":
                after = row + 1
                while self.is_effect_row(after):
                    after += 1
                if after < len(self._rows):
                    anchor, how = self.row_to_index(after), "above"
                else:
                    anchor, how = index, "below"
            else:
                anchor, how = index, "above"
        self._move_items(indices, anchor, how)

    def _move_items(self, indices, anchor, where) -> None:
        doc = self.document
        if gc.MoveItemsCommand.allowed(doc, indices, anchor, where):
            self.run(gc.MoveItemsCommand(indices, anchor, where))
        else:
            self.refresh()

    def _border_alt_clicked(self, row: int) -> None:
        """Alt+клік по межі двох шарів: обтравити верхній до нижнього або звільнити."""
        doc = self.document
        index = self.row_to_index(row)
        layer = doc.layers[index]
        clip = not layer.clipped
        if gc.ClippingMaskCommand.allowed(doc, [index], clip):
            self.run(gc.ClippingMaskCommand([index], clip))

    def _group_button_clicked(self) -> None:
        from PySide6.QtWidgets import QApplication

        alt = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier)
        self.new_group_requested.emit(alt)

    def _layers_dropped_on_group_button(self) -> None:
        """Шари, перетягнуті на кнопку-папку, переходять у нову групу."""
        doc = self.document
        if doc is not None:
            indices = doc.selected_indices()
            if gc.GroupLayersCommand.allowed(doc, indices):
                self.run(gc.GroupLayersCommand(indices))

    def delete_layer(self) -> None:
        """Кнопка-кошик: видаляє головне вікно (з питанням про групу, як у CS5)."""
        if self.document is not None:
            self.delete_requested.emit()

    def _blend_chosen(self, combo_index: int) -> None:
        key = self.blend.itemData(combo_index)
        layer = self.document.layers[self.document.active]
        if key and key != layer.blend_mode:
            self._set_prop(blend_mode=key)

    # --- непрозорість: поле і повзунок -----------------------------------

    def _fill_typed(self, percent: int) -> None:
        """Поле «Заливка»: один крок історії «Зміна непрозорості заливки»."""
        doc = self.document
        if self._updating or doc is None:
            return
        value = max(0, min(100, percent)) / 100
        if doc.layers[doc.active].fill_opacity != value:
            self._set_prop(fill_opacity=value)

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
