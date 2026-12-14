"""Вікна «Властивості шару» / «Властивості групи» і «Заблокувати всі шари в групі», як у CS5."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QGridLayout, QGroupBox, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from photonux.ui.new_layer_dialog import color_combo


def _buttons(dialog: QDialog) -> QDialogButtonBox:
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dialog)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText(QCoreApplication.translate("NewLayerDialog", "OK"))
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(
        QCoreApplication.translate("NewLayerDialog", "Cancel"))
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return buttons


class LayerPropertiesDialog(QDialog):
    """Назва й колір рядка в палітрі «Шари»."""

    def __init__(self, name: str, color: str, group: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Group Properties") if group else self.tr("Layer Properties"))
        self.name = QLineEdit(name, self)
        self.name.setObjectName("layer_name")
        self.name.selectAll()
        self.color = color_combo(self, color)
        grid = QGridLayout()
        grid.addWidget(QLabel(self.tr("Name:"), self), 0, 0)
        grid.addWidget(self.name, 0, 1)
        grid.addWidget(QLabel(self.tr("Color:"), self), 1, 0)
        grid.addWidget(self.color, 1, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(grid)
        layout.addWidget(_buttons(self))
        self.setMinimumWidth(360)

    def values(self) -> tuple[str, str]:
        return self.name.text().strip(), self.color.currentData()


class LockGroupDialog(QDialog):
    """«Заблокувати всі шари в групі»: замки для групи й усього вмісту.

    Як у CS5, у вікні чотири замки; «Зображення» й «Положення» в Photonux ще
    немає, тож вони сірі."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Lock All Layers in Group"))
        box = QGroupBox(self.tr("Lock:"), self)
        self.transparency = QCheckBox(self.tr("Transparency"), box)
        self.transparency.setObjectName("lock_transparency")
        self.image = QCheckBox(self.tr("Image"), box)
        self.image.setEnabled(False)
        self.position = QCheckBox(self.tr("Position"), box)
        self.position.setEnabled(False)
        self.all = QCheckBox(self.tr("All"), box)
        self.all.setObjectName("lock_all")
        self.all.setChecked(True)
        inner = QVBoxLayout(box)
        for widget in (self.transparency, self.image, self.position, self.all):
            inner.addWidget(widget)
        layout = QVBoxLayout(self)
        layout.addWidget(box)
        layout.addWidget(_buttons(self))

    def values(self) -> tuple[bool, bool]:
        """(прозорість, усе) — як поставити замки вмісту групи."""
        return self.transparency.isChecked(), self.all.isChecked()
