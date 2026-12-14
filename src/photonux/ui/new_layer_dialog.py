"""Вікна «Новий шар» і «Нова група», як у CS5.

«Новий шар» (для «Шар → Новий коригувальний шар → …»): ім'я, «Використати
попередній шар для створення обтравлювальної маски», колір, режим
накладання й непрозорість.
«Нова група» («Шар → Новий → Група…», Alt+клік по кнопці-папці): ім'я,
колір, режим (за замовчуванням «Пропускати») і непрозорість.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QSpinBox, QVBoxLayout, QWidget,
)

from photonux.core.blend import BLEND_MODES, GROUP_MODES, IMPLEMENTED
from photonux.core.layer import COLORS


def color_combo(parent: QWidget, current: str = "none") -> QComboBox:
    """Список кольорів рядка палітри «Шари» («Немає», «Червоний»…)."""
    combo = QComboBox(parent)
    combo.setObjectName("layer_color")
    for key, title, _value in COLORS:
        combo.addItem(QCoreApplication.translate("Layers", title), key)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


class NewLayerDialog(QDialog):
    def __init__(self, name: str, parent: QWidget | None = None, group: bool = False,
                 title: str | None = None) -> None:
        super().__init__(parent)
        self.group = group
        self.setWindowTitle(title or (self.tr("New Group") if group else self.tr("New Layer")))
        self.name = QLineEdit(name, self)
        self.name.setObjectName("layer_name")
        self.name.selectAll()
        self.clip = QCheckBox(self.tr("Use Previous Layer to Create Clipping Mask"), self)
        self.clip.setObjectName("use_previous_clip")
        self.color = color_combo(self)
        self.mode = QComboBox(self)
        self.mode.setObjectName("blend_mode")
        if group:
            for key, label in GROUP_MODES:
                self.mode.addItem(QCoreApplication.translate("BlendModes", label), key)
        for key, label in BLEND_MODES:
            if not key:
                self.mode.insertSeparator(self.mode.count())
                continue
            self.mode.addItem(QCoreApplication.translate("BlendModes", label), key)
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
        if group:
            self.clip.hide()     # у вікні «Нова група» CS5 цього прапорця немає
        else:
            grid.addWidget(self.clip, 1, 1, 1, 3)
        grid.addWidget(QLabel(self.tr("Color:"), self), 2, 0)
        grid.addWidget(self.color, 2, 1)
        grid.addWidget(QLabel(self.tr("Mode:"), self), 3, 0)
        grid.addWidget(self.mode, 3, 1)
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel(self.tr("Opacity:"), self))
        opacity_row.addWidget(self.opacity)
        grid.addLayout(opacity_row, 3, 2)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.tr("OK"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.tr("Cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(grid)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, str, float]:
        """(ім'я, режим накладання, непрозорість 0…1)."""
        name = self.name.text().strip()
        return name, self.mode.currentData(), self.opacity.value() / 100

    def extras(self) -> dict:
        """Колір рядка й обтравлювальна маска: {"color": …, "clip": …}."""
        return {"color": self.color.currentData(),
                "clip": (not self.group) and self.clip.isChecked()}
