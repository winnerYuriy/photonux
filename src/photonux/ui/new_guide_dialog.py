"""Вікно «Перегляд → Нова напрямна…», як у CS5.

«Орієнтація»: горизонтальна чи вертикальна; «Положення»: відстань від верхнього
чи лівого краю документа в одиницях лінійок (можна вибрати інші).
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout, QLabel, QRadioButton, QVBoxLayout,
    QWidget,
)

from photonux.core import guides as gd
from photonux.ui.image_size_dialog import unit_combo, value_spin


class NewGuideDialog(QDialog):
    def __init__(self, width: int, height: int, resolution: float, unit: str = "cm",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("New Guide"))
        self.doc_size = (width, height)
        self.resolution = resolution
        box = QGroupBox(self.tr("Orientation"), self)
        self.horizontal = QRadioButton(self.tr("&Horizontal"), box)
        self.horizontal.setObjectName("guide_horizontal")
        self.vertical = QRadioButton(self.tr("&Vertical"), box)
        self.vertical.setObjectName("guide_vertical")
        self.horizontal.setChecked(True)   # у CS5 за замовчуванням — горизонтальна
        box_layout = QVBoxLayout(box)
        box_layout.addWidget(self.horizontal)
        box_layout.addWidget(self.vertical)

        self.position = value_spin(self, "guide_position")
        self.position.setRange(-300000, 300000)
        self.unit = unit_combo(self, list(gd.UNITS), "guide_unit")
        self.unit.setCurrentIndex(max(0, self.unit.findData(unit)))
        self.unit.currentIndexChanged.connect(lambda _i: self._unit_changed())
        self._shown_unit = self.unit.currentData()
        self.position.setDecimals(0 if self._shown_unit == "px" else 2)
        row = QHBoxLayout()
        label = QLabel(self.tr("&Position:"), self)
        label.setBuddy(self.position)
        row.addWidget(label)
        row.addWidget(self.position, 1)
        row.addWidget(self.unit)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(box)
        layout.addLayout(row)
        layout.addWidget(buttons)
        self.position.setFocus()

    def _length(self) -> float:
        """Розмір документа вздовж напрямку положення (для відсотків)."""
        width, height = self.doc_size
        return height if self.horizontal.isChecked() else width

    def _unit_changed(self) -> None:
        """Нова одиниця — те саме положення, перераховане в неї."""
        px = gd.to_pixels(self.position.value(), self._shown_unit, self.resolution,
                          self._length())
        self._shown_unit = self.unit.currentData()
        self.position.setDecimals(0 if self._shown_unit == "px" else 2)
        self.position.setValue(gd.from_pixels(px, self._shown_unit, self.resolution,
                                              self._length()))

    def set_position(self, value: float, unit: str) -> None:
        self.unit.setCurrentIndex(self.unit.findData(unit))
        self.position.setValue(value)

    def guide(self) -> gd.Guide:
        orientation = gd.HORIZONTAL if self.horizontal.isChecked() else gd.VERTICAL
        px = gd.to_pixels(self.position.value(), self.unit.currentData(), self.resolution,
                          self._length())
        return gd.Guide(orientation, round(px, 3))
