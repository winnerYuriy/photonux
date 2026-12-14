"""Вікно «Максимальна сумісність» під час збереження в PSD, як у CS5."""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget,
)

# Ключі налаштувань: чи показувати вікно і останній вибір
ASK_KEY = "psd/ask_maximize"
MAXIMIZE_KEY = "psd/maximize"


def remembered_choice() -> bool | None:
    """Вибір, якщо користувач поставив «Більше не показувати», інакше None."""
    settings = QSettings()
    if settings.value(ASK_KEY, True, type=bool):
        return None
    return settings.value(MAXIMIZE_KEY, True, type=bool)


class MaximizeCompatibilityDialog(QDialog):
    """Записати у файл злите зображення, щоб PSD відкривався й там,
    де шарів не розуміють (переглядачі, старі програми)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("PSD Format Options"))
        settings = QSettings()
        self.maximize = QCheckBox(self.tr("Maximize compatibility"), self)
        self.maximize.setObjectName("maximize")
        self.maximize.setChecked(settings.value(MAXIMIZE_KEY, True, type=bool))
        text = QLabel(self.tr("Without maximum compatibility the file is smaller, but programs "
                              "that do not read layers will show an empty image."), self)
        text.setWordWrap(True)
        self.dont_ask = QCheckBox(self.tr("Don't show again"), self)
        self.dont_ask.setObjectName("dont_ask")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.maximize)
        layout.addWidget(text)
        layout.addWidget(self.dont_ask)
        layout.addWidget(buttons)
        self.setMinimumWidth(380)

    def accept(self) -> None:
        settings = QSettings()
        settings.setValue(MAXIMIZE_KEY, self.maximize.isChecked())
        if self.dont_ask.isChecked():
            settings.setValue(ASK_KEY, False)
        super().accept()
