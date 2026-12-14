"""Палітра «Історія»."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QWidget

from photonux.core.history import History
from photonux.ui import theme


class HistoryPanel(QListWidget):
    """Перший рядок — знімок («Відкрити»/«Новий»), далі кроки.

    Клік по рядку повертає документ у той стан. Кроки після поточного
    показано блідими: їх можна повернути, поки не зроблено нову дію.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.history: History | None = None
        self.itemClicked.connect(self._clicked)
        self.setMinimumSize(200, 120)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)

    def set_history(self, history: History | None) -> None:
        self.history = history
        self.refresh()

    def refresh(self) -> None:
        self.blockSignals(True)
        self.clear()
        if self.history is not None:
            for row, name in enumerate(self.history.names()):
                item = QListWidgetItem(name, self)
                future = row > self.history.position
                item.setForeground(QBrush(QColor(theme.TEXT_DIM if future else theme.TEXT)))
            self.setCurrentRow(self.history.position)
        self.blockSignals(False)

    def _clicked(self, item: QListWidgetItem) -> None:
        if self.history is not None:
            self.history.jump_to(self.row(item))
            self.refresh()
