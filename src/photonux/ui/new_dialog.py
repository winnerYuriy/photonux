"""Діалог «Файл → Новий»."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
    QLineEdit, QWidget,
)

from photonux.core.document import RGB, Background
from photonux.ui.decimal_spin import DecimalSpinBox

# Скільки пікселів в одиниці виміру при роздільній здатності res (пікс./дюйм)
UNITS = {
    "px": lambda res: 1.0,
    "cm": lambda res: res / 2.54,
    "in": lambda res: res,
}


@dataclass
class NewDocumentParams:
    name: str = ""
    width: int = 1920
    height: int = 1080
    resolution: float = 72.0
    background: Background | RGB = field(default=Background.WHITE)


class NewDocumentDialog(QDialog):
    """Назва, розмір (пікселі/см/дюйми), роздільна здатність, вміст фону.

    Останні значення запам'ятовуються (у пікселях).
    """

    def __init__(self, background_color: RGB, default_name: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("New"))
        self._background_color = background_color
        self._unit = "px"

        settings = QSettings()
        self._px_width = int(settings.value("new/width", 1920))
        self._px_height = int(settings.value("new/height", 1080))

        self.name = QLineEdit(default_name, self)
        self.width = self._size_spin()
        self.height = self._size_spin()
        self.units = QComboBox(self)
        for key, text in (("px", self.tr("Pixels")), ("cm", self.tr("Centimeters")),
                          ("in", self.tr("Inches"))):
            self.units.addItem(text, key)
        self.units.currentIndexChanged.connect(lambda _i: self.set_unit(self.units.currentData()))

        self.resolution = DecimalSpinBox(self)
        self.resolution.setRange(1, 10000)
        self.resolution.setDecimals(1)
        self.resolution.setValue(float(settings.value("new/resolution", 72.0)))
        self.resolution.setSuffix(self.tr(" px/inch"))
        self.resolution.valueChanged.connect(self._resolution_changed)

        self.background = QComboBox(self)
        for key, text in (("white", self.tr("White")),
                          ("background_color", self.tr("Background Color")),
                          ("transparent", self.tr("Transparent"))):
            self.background.addItem(text, key)
        self.set_background(str(settings.value("new/background", "white")))

        self.pixel_size = QLabel(self)

        form = QFormLayout(self)
        form.addRow(self.tr("Name:"), self.name)
        form.addRow(self.tr("Width:"), self.width)
        form.addRow(self.tr("Height:"), self.height)
        form.addRow(self.tr("Units:"), self.units)
        form.addRow(self.tr("Resolution:"), self.resolution)
        form.addRow(self.tr("Background Contents:"), self.background)
        form.addRow("", self.pixel_size)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self._show_size()
        self.width.valueChanged.connect(self._size_edited)
        self.height.valueChanged.connect(self._size_edited)

    def _size_spin(self) -> QDoubleSpinBox:
        spin = DecimalSpinBox(self)
        spin.setRange(0.01, 300000)
        return spin

    # --- одиниці ----------------------------------------------------------

    def _per_unit(self) -> float:
        return UNITS[self._unit](self.resolution.value())

    def _show_size(self) -> None:
        """Показати збережений розмір у пікселях у поточних одиницях."""
        per = self._per_unit()
        decimals = 0 if self._unit == "px" else 2
        for spin, px in ((self.width, self._px_width), (self.height, self._px_height)):
            spin.blockSignals(True)
            spin.setDecimals(decimals)
            spin.setValue(px / per)
            spin.blockSignals(False)
        self._update_pixel_label()

    def _size_edited(self) -> None:
        per = self._per_unit()
        self._px_width = max(1, round(self.width.value() * per))
        self._px_height = max(1, round(self.height.value() * per))
        self._update_pixel_label()

    def _resolution_changed(self) -> None:
        # Як у CS5: у пікселях розмір не змінюється, у см/дюймах — перераховуються пікселі
        if self._unit == "px":
            self._update_pixel_label()
        else:
            self._size_edited()

    def _update_pixel_label(self) -> None:
        self.pixel_size.setText(self.tr("%1 × %2 px")
                                .replace("%1", str(self._px_width))
                                .replace("%2", str(self._px_height)))

    def set_unit(self, unit: str) -> None:
        self._unit = unit
        index = self.units.findData(unit)
        if self.units.currentIndex() != index:
            self.units.blockSignals(True)
            self.units.setCurrentIndex(index)
            self.units.blockSignals(False)
        self._show_size()

    def set_background(self, key: str) -> None:
        index = self.background.findData(key)
        self.background.setCurrentIndex(max(0, index))

    # --- результат --------------------------------------------------------

    def params(self) -> NewDocumentParams:
        key = self.background.currentData()
        background: Background | RGB
        if key == "transparent":
            background = Background.TRANSPARENT
        elif key == "background_color":
            background = self._background_color
        else:
            background = Background.WHITE
        return NewDocumentParams(self.name.text().strip(), self._px_width, self._px_height,
                                 self.resolution.value(), background)

    def accept(self) -> None:
        settings = QSettings()
        settings.setValue("new/width", self._px_width)
        settings.setValue("new/height", self._px_height)
        settings.setValue("new/resolution", self.resolution.value())
        settings.setValue("new/background", self.background.currentData())
        super().accept()
