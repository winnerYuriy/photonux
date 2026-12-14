"""Діалог «Параметри JPEG»: якість від 0 до 12, як у CS5."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QSettings, Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.io.images import DEFAULT_JPEG_QUALITY


# Підписи якості, як у CS5: (найбільше значення, підпис)
QUALITY_LABELS = [
    (4, QT_TRANSLATE_NOOP("JpegDialog", "Low")),
    (7, QT_TRANSLATE_NOOP("JpegDialog", "Medium")),
    (9, QT_TRANSLATE_NOOP("JpegDialog", "High")),
    (12, QT_TRANSLATE_NOOP("JpegDialog", "Maximum")),
]


def quality_label(value: int) -> str:
    """Підпис для якості 0–12."""
    for limit, text in QUALITY_LABELS:
        if value <= limit:
            return QCoreApplication.translate("JpegDialog", text)
    return ""


class JpegDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("JPEG Options"))
        start = int(QSettings().value("jpeg/quality", DEFAULT_JPEG_QUALITY))

        self.spin = QSpinBox(self)
        self.spin.setRange(0, 12)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(0, 12)
        self.label = QLabel(self)
        self.slider.valueChanged.connect(self.spin.setValue)
        self.spin.valueChanged.connect(self.slider.setValue)
        self.spin.valueChanged.connect(lambda v: self.label.setText(quality_label(v)))
        self.spin.setValue(start)
        self.label.setText(quality_label(start))

        row = QHBoxLayout()
        row.addWidget(QLabel(self.tr("Quality:"), self))
        row.addWidget(self.spin)
        row.addWidget(self.label)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        hints = QHBoxLayout()
        hints.addWidget(QLabel(self.tr("smaller file"), self))
        hints.addStretch(1)
        hints.addWidget(QLabel(self.tr("larger file"), self))
        layout.addWidget(self.slider)
        layout.addLayout(hints)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def quality(self) -> int:
        return self.spin.value()

    def accept(self) -> None:
        QSettings().setValue("jpeg/quality", self.quality())
        super().accept()
