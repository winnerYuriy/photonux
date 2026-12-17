"""Вікно «Невідповідність вбудованого профілю», як у CS5.

Показується при відкритті зображення з профілем, відмінним від sRGB (Adobe RGB,
ProPhoto, Display P3, CMYK…), якщо в «Налаштуваннях → Обробка файлів» увімкнено
«Невідповідність профілів: питати при відкритті». Інакше кольори мовчки
перетворюються в sRGB.

Photonux працює лише в sRGB, тому «Використати вбудований профіль» сірий
(вимушене відхилення від CS5).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QRadioButton,
    QVBoxLayout, QWidget,
)

from photonux.core.i18n import fill
from photonux.io.images import PROFILE_CONVERT, PROFILE_DISCARD

WORKING_SPACE = "sRGB IEC61966-2.1"


class ProfileMismatchDialog(QDialog):
    def __init__(self, file: str, profile: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Embedded Profile Mismatch"))
        body = QVBoxLayout()
        text = QLabel(fill(self.tr("The document “%1” has an embedded color profile that "
                                   "does not match the current RGB working space."), file), self)
        text.setWordWrap(True)
        body.addWidget(text)
        names = QGridLayout()
        names.addWidget(QLabel(self.tr("Embedded:"), self), 0, 0)
        names.addWidget(QLabel(profile, self), 0, 1)
        names.addWidget(QLabel(self.tr("Working:"), self), 1, 0)
        names.addWidget(QLabel(WORKING_SPACE, self), 1, 1)
        names.setColumnStretch(1, 1)
        body.addLayout(names)
        body.addWidget(QLabel(self.tr("What would you like to do?"), self))
        self.group = QButtonGroup(self)
        choices = [
            (self.tr("Use the embedded profile (instead of the working space)"), None),
            (self.tr("Convert document's colors to the working space"), PROFILE_CONVERT),
            (self.tr("Discard the embedded profile (don't color manage)"), PROFILE_DISCARD),
        ]
        for label, value in choices:
            button = QRadioButton(label, self)
            button.setProperty("value", value)
            if value is None:
                button.setEnabled(False)
                button.setToolTip(self.tr("Photonux works in sRGB only."))
            button.setChecked(value == PROFILE_CONVERT)
            self.group.addButton(button)
            body.addWidget(button)
        row = QHBoxLayout(self)
        row.addLayout(body, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Vertical, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons, 0, Qt.AlignmentFlag.AlignTop)

    def choice(self) -> str:
        button = self.group.checkedButton()
        value = button.property("value") if button is not None else None
        return value or PROFILE_CONVERT


def ask_profile_mismatch(file: str, profile: str, parent: QWidget | None = None) -> str | None:
    """Що робити з профілем: PROFILE_CONVERT, PROFILE_DISCARD або None («Скасувати»)."""
    dialog = ProfileMismatchDialog(file, profile, parent)
    return dialog.choice() if dialog.exec() == QDialog.DialogCode.Accepted else None
