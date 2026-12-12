"""Панель параметрів інструмента (під меню)."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QLabel, QToolBar, QWidget

from photonux.core.tool_settings import ToolSettings
from photonux.core.tools import Tool
from photonux.ui.icons import icon
from photonux.ui.tool_options import OPTIONS_CLASSES, ToolOptions, TransformOptions
from photonux.ui.toolbox import tool_name


class OptionsBar(QToolBar):
    """Іконка вибраного інструмента та його параметри.

    Для інструментів, параметри яких ще не зроблено, показується назва.
    """

    def __init__(self, settings: ToolSettings | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("options_bar")
        self.setWindowTitle(self.tr("Options"))
        self.setMovable(False)
        self.setIconSize(QSize(20, 20))
        self.settings = settings or ToolSettings()
        self._icon = QLabel(self)
        self._name = QLabel(self)
        self.addWidget(self._icon)
        self._name_action = self.addWidget(self._name)
        self.panels: dict[str, ToolOptions] = {}
        self._panel_actions = {}
        for tool_id, cls in OPTIONS_CLASSES.items():
            panel = cls(tool_id, self.settings, self)
            self.panels[tool_id] = panel
            self._panel_actions[tool_id] = self.addWidget(panel)
            self._panel_actions[tool_id].setVisible(False)
        self.current_tool: str | None = None
        # Під час «Вільного трансформування» замість параметрів інструмента
        self.transform = TransformOptions(self)
        self._transform_action = self.addWidget(self.transform)
        self._transform_action.setVisible(False)
        self.transforming = False

    def show_tool(self, tool: Tool) -> None:
        self.current_tool = tool.id
        self._icon.setPixmap(icon(tool.id).pixmap(20, 20))
        self._icon.setToolTip(tool_name(tool))
        self._name.setText(tool_name(tool))
        self._update_visible()
        self.refresh()

    def _update_visible(self) -> None:
        tool_id = self.current_tool
        self._name_action.setVisible(tool_id not in self.panels and not self.transforming)
        for key, action in self._panel_actions.items():
            action.setVisible(key == tool_id and not self.transforming)
        self._transform_action.setVisible(self.transforming)

    def show_transform(self, active: bool, box=None) -> None:
        """Показати поля трансформування (active) або знову параметри інструмента."""
        self.transforming = active
        self.transform.box = box if active else None
        self.transform.refresh()
        self._update_visible()

    def refresh(self) -> None:
        """Оновити поля після зміни параметрів клавішами ([ ], цифри)."""
        panel = self.panels.get(self.current_tool)
        if panel is not None:
            panel.refresh()

    def tool_name(self) -> str:
        return self._name.text()
