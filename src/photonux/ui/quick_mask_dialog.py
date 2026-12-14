"""Діалог «Параметри швидкої маски» (подвійний клік по кнопці «Швидка маска»)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QRadioButton,
    QSpinBox, QVBoxLayout, QWidget,
)


class QuickMaskDialog(QDialog):
    """«Колір показує: Масковані / Виділені області», колір і непрозорість плівки."""

    def __init__(self, settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(self.tr("Quick Mask Options"))
        self.color = tuple(settings.quick_mask_color)

        indicates = QGroupBox(self.tr("Color Indicates:"), self)
        self.masked = QRadioButton(self.tr("Masked Areas"), indicates)
        self.selected = QRadioButton(self.tr("Selected Areas"), indicates)
        (self.masked if settings.quick_mask_masked_areas else self.selected).setChecked(True)
        box = QVBoxLayout(indicates)
        box.addWidget(self.masked)
        box.addWidget(self.selected)

        color_box = QGroupBox(self.tr("Color"), self)
        self.color_button = QPushButton(color_box)
        self.color_button.setFixedSize(36, 24)
        self.color_button.clicked.connect(self._pick_color)
        self.opacity = QSpinBox(color_box)
        self.opacity.setRange(0, 100)
        self.opacity.setSuffix("%")
        self.opacity.setValue(round(settings.quick_mask_opacity * 100))
        row = QHBoxLayout(color_box)
        row.addWidget(self.color_button)
        row.addWidget(QLabel(self.tr("Opacity:"), color_box))
        row.addWidget(self.opacity)
        row.addStretch(1)
        self._show_color()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(indicates)
        layout.addWidget(color_box)
        layout.addWidget(buttons)

    def _show_color(self) -> None:
        self.color_button.setStyleSheet(
            "background-color: rgb(%d, %d, %d); border: 1px solid #222;" % self.color)

    def _pick_color(self) -> None:
        from photonux.ui.color_picker import ColorPickerDialog

        dialog = ColorPickerDialog(self.color, self.tr("Select quick mask color:"), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.color = tuple(int(v) for v in dialog.color()[:3])
            self._show_color()

    def apply(self) -> None:
        """Записати вибране в параметри інструментів."""
        s = self.settings
        s.quick_mask_masked_areas = self.masked.isChecked()
        s.quick_mask_color = self.color
        s.quick_mask_opacity = self.opacity.value() / 100.0
