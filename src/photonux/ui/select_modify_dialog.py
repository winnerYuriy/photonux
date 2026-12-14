"""Малі вікна «Виділення → Модифікація»: одне поле в пікселях, як у CS5."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QDoubleSpinBox, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout,
    QWidget,
)


class ModifyDialog(QDialog):
    """«Межа…», «Згладити…», «Розширити…», «Стиснути…», «Розтушовка…»."""

    def __init__(self, title: str, label: str, low, high, value,
                 decimals: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        if decimals:
            self.field = QDoubleSpinBox(self)
            self.field.setDecimals(decimals)
        else:
            self.field = QSpinBox(self)
        self.field.setRange(low, high)
        self.field.setValue(value)
        self.field.selectAll()
        row = QHBoxLayout()
        row.addWidget(QLabel(label, self))
        row.addWidget(self.field)
        row.addWidget(QLabel(self.tr("pixels"), self))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(buttons)

    def value(self):
        return self.field.value()
