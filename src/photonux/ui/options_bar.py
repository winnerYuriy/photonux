"""Панель параметрів інструмента (під меню)."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QLabel, QToolBar, QWidget

from photonux.core.tools import Tool
from photonux.ui.icons import icon
from photonux.ui.toolbox import tool_name


class OptionsBar(QToolBar):
    """Показує іконку та назву вибраного інструмента.

    Власні параметри інструментів (розмір пензля тощо)
    додаватимуться сюди разом із самими інструментами.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("options_bar")
        self.setWindowTitle(self.tr("Options"))
        self.setMovable(False)
        self.setIconSize(QSize(20, 20))
        self._icon = QLabel(self)
        self._name = QLabel(self)
        self.addWidget(self._icon)
        self.addWidget(self._name)

    def show_tool(self, tool: Tool) -> None:
        self._icon.setPixmap(icon(tool.id).pixmap(20, 20))
        self._name.setText(tool_name(tool))

    def tool_name(self) -> str:
        return self._name.text()
