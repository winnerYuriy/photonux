"""Панель інструментів ліворуч."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QGridLayout, QMenu, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core.colors import ColorPair
from photonux.core.tools import TR_CONTEXT, Tool, ToolBox
from photonux.ui import app_preferences
from photonux.ui.icons import icon


def tool_name(tool: Tool) -> str:
    """Перекладена назва інструмента."""
    return QCoreApplication.translate(TR_CONTEXT, tool.name)


class ColorSwatches(QWidget):
    """Два квадрати: основний (зверху) і фоновий (знизу) колір.

    Клік по стрілочці справа зверху міняє кольори місцями,
    по мініатюрі зліва знизу — скидає на чорний/білий.
    """

    SIZE = QSize(48, 48)

    # Клік по квадрату кольору: True — основний, False — фоновий
    pick_requested = Signal(bool)

    def __init__(self, colors: ColorPair, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.colors = colors
        self.colors.add_listener(self.update)
        self.setFixedSize(self.SIZE)
        self.setToolTip(self.tr("Colors (D — default, X — swap)"))

    # Області всередині віджета
    FG = QRect(4, 4, 26, 26)
    BG = QRect(18, 18, 26, 26)
    SWAP = QRect(32, 2, 14, 14)
    RESET = QRect(2, 32, 14, 14)

    def paintEvent(self, event) -> None:  # noqa: N802 (назва з Qt)
        p = QPainter(self)
        p.setPen(QPen(QColor("#111111")))
        p.setBrush(QColor(*self.colors.background))
        p.drawRect(self.BG)
        p.setBrush(QColor(*self.colors.foreground))
        p.drawRect(self.FG)
        icon("swap_colors").paint(p, self.SWAP)
        icon("reset_colors").paint(p, self.RESET)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if self.SWAP.contains(pos):
            self.colors.swap()
        elif self.RESET.contains(pos):
            self.colors.reset()
        elif self.FG.contains(pos):
            self.pick_requested.emit(True)
        elif self.BG.contains(pos):
            self.pick_requested.emit(False)


class QuickMaskButton(QToolButton):
    """Кнопка «Швидка маска» під кольорами: клік — увімкнути/вимкнути,
    подвійний клік — параметри (як у CS5)."""

    double_clicked = Signal()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.double_clicked.emit()


class ToolboxWidget(QWidget):
    """Кнопки інструментів у класичному порядку + кольори і «Швидка маска» внизу."""

    columns_changed = Signal(int)
    quick_mask_clicked = Signal()
    quick_mask_options = Signal()

    def __init__(self, toolbox: ToolBox, colors: ColorPair, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.toolbox = toolbox
        toolbox.shift_switch = app_preferences.stored().shift_tool_switch
        self.columns = 1
        self._buttons: dict[int, QToolButton] = {}   # номер групи → кнопка
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        # Кнопка перемикання «одна / дві колонки»
        self._columns_button = QToolButton(self)
        self._columns_button.setIcon(icon("columns"))
        self._columns_button.setIconSize(QSize(14, 14))
        self._columns_button.setToolTip(self.tr("One or two columns"))
        self._columns_button.clicked.connect(self.toggle_columns)

        for g in range(len(toolbox.groups)):
            self._buttons[g] = self._make_button(g)
            self._update_button(g)

        self._grid = QGridLayout()
        self._grid.setSpacing(1)
        self._grid.setContentsMargins(0, 0, 0, 0)

        self.swatches = ColorSwatches(colors, self)
        self.quick_mask = QuickMaskButton(self)
        self.quick_mask.setObjectName("quick_mask")
        self.quick_mask.setAutoRaise(True)
        self.quick_mask.setIconSize(QSize(20, 20))
        self.quick_mask.clicked.connect(self.quick_mask_clicked.emit)
        self.quick_mask.double_clicked.connect(self.quick_mask_options.emit)
        self.set_quick_mask(False)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(3, 3, 3, 3)
        outer.setSpacing(6)
        outer.addWidget(self._columns_button, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addLayout(self._grid)
        outer.addWidget(self.swatches, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(self.quick_mask, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(1)

        self._relayout()
        toolbox.add_listener(self._on_tool_changed)
        self._on_tool_changed(toolbox.current)

    def set_quick_mask(self, on: bool) -> None:
        """Показати, чи ввімкнено «Швидку маску»."""
        self.quick_mask.setIcon(icon("quick_mask_on" if on else "quick_mask"))
        self.quick_mask.setToolTip(self.tr("Edit in Standard Mode (Q)") if on
                                   else self.tr("Edit in Quick Mask Mode (Q)"))

    # --- кнопки -----------------------------------------------------------

    def _make_button(self, g: int) -> QToolButton:
        group = self.toolbox.groups[g]
        button = QToolButton(self)
        button.setCheckable(True)
        button.setAutoRaise(True)
        button.setIconSize(QSize(20, 20))
        button.clicked.connect(lambda _=False, g=g: self.toolbox.select(self.toolbox.groups[g].current.id))
        if len(group.tools) > 1:
            # Група з кількома інструментами: утримання кнопки відкриває список
            menu = QMenu(button)
            for tool in group.tools:
                text = f"{tool_name(tool)}\t{tool.key}" if tool.key else tool_name(tool)
                action = menu.addAction(icon(tool.id), text)
                action.setEnabled(tool.enabled)
                action.triggered.connect(lambda _=False, t=tool.id: self.toolbox.select(t))
            button.setMenu(menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)
        self._group.addButton(button)
        return button

    def _update_button(self, g: int) -> None:
        tool = self.toolbox.groups[g].current
        button = self._buttons[g]
        button.setIcon(icon(tool.id))
        button.setToolTip(f"{tool_name(tool)} ({tool.key})" if tool.key else tool_name(tool))

    def button_for(self, tool_id: str) -> QToolButton:
        """Кнопка, під якою знаходиться інструмент."""
        g, _ = self.toolbox.find(tool_id)
        return self._buttons[g]

    def _on_tool_changed(self, tool: Tool) -> None:
        g, _ = self.toolbox.find(tool.id)
        self._update_button(g)
        self._buttons[g].setChecked(True)

    # --- колонки ----------------------------------------------------------

    def set_columns(self, columns: int) -> None:
        self.columns = 2 if columns == 2 else 1
        self._relayout()
        self.columns_changed.emit(self.columns)

    def toggle_columns(self) -> None:
        self.set_columns(1 if self.columns == 2 else 2)

    def _relayout(self) -> None:
        for button in self._buttons.values():
            self._grid.removeWidget(button)
        for g, button in self._buttons.items():
            self._grid.addWidget(button, g // self.columns, g % self.columns)
