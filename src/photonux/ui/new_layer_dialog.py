"""Діалог «Новий шар» для «Шар → Новий коригувальний шар → …», як у CS5.

Ім'я, режим накладання й непрозорість. «Використати попередній шар для
створення обтравочної маски» та «Колір» видно, але вони ще не працюють
(обтравлювальні маски — разом із групами шарів).
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QSpinBox, QVBoxLayout, QWidget,
)

from photonux.core.blend import BLEND_MODES, IMPLEMENTED


class NewLayerDialog(QDialog):
    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("New Layer"))
        self.name = QLineEdit(name, self)
        self.name.setObjectName("layer_name")
        self.name.selectAll()
        self.clip = QCheckBox(self.tr("Use Previous Layer to Create Clipping Mask"), self)
        self.clip.setEnabled(False)
        self.color = QComboBox(self)
        self.color.addItem(self.tr("None"))
        self.color.setEnabled(False)
        self.mode = QComboBox(self)
        self.mode.setObjectName("blend_mode")
        for key, title in BLEND_MODES:
            if not key:
                self.mode.insertSeparator(self.mode.count())
                continue
            self.mode.addItem(QCoreApplication.translate("BlendModes", title), key)
            if key not in IMPLEMENTED:
                self.mode.model().item(self.mode.count() - 1).setEnabled(False)
        self.opacity = QSpinBox(self)
        self.opacity.setObjectName("opacity")
        self.opacity.setRange(0, 100)
        self.opacity.setValue(100)
        self.opacity.setSuffix("%")

        grid = QGridLayout()
        grid.addWidget(QLabel(self.tr("Name:"), self), 0, 0)
        grid.addWidget(self.name, 0, 1, 1, 3)
        grid.addWidget(self.clip, 1, 1, 1, 3)
        grid.addWidget(QLabel(self.tr("Color:"), self), 2, 0)
        grid.addWidget(self.color, 2, 1)
        grid.addWidget(QLabel(self.tr("Mode:"), self), 3, 0)
        grid.addWidget(self.mode, 3, 1)
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel(self.tr("Opacity:"), self))
        opacity_row.addWidget(self.opacity)
        grid.addLayout(opacity_row, 3, 2)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.button(QDialogButtonBox.Ok).setText(self.tr("OK"))
        buttons.button(QDialogButtonBox.Cancel).setText(self.tr("Cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(grid)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, str, float]:
        """(ім'я, режим накладання, непрозорість 0…1)."""
        name = self.name.text().strip()
        return name, self.mode.currentData(), self.opacity.value() / 100
