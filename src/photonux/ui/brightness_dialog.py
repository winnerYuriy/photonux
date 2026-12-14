"""Діалог «Яскравість/контраст», як у CS5: два повзунки, «Як у старих версіях»,
«Перегляд». Тут же — повзунок із полем (SliderField) для інших діалогів корекції.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QGridLayout, QHBoxLayout, QLabel, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from photonux.core import adjust as aj
from photonux.ui.adjust_dialog import AdjustDialog


class SliderField(QWidget):
    """Назва, поле зі значенням і повзунок під ними (як у діалогах CS5)."""

    value_changed = Signal(int)

    def __init__(self, label: str, low: int, high: int, name: str, parent=None) -> None:
        super().__init__(parent)
        self.label = QLabel(label, self)
        self.spin = QSpinBox(self)
        self.spin.setObjectName(name)
        self.spin.setRange(low, high)
        self.spin.setKeyboardTracking(False)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(low, high)
        self.spin.valueChanged.connect(self._spin_changed)
        self.slider.valueChanged.connect(self._slider_changed)
        top = QHBoxLayout()
        top.addWidget(self.label)
        top.addStretch(1)
        top.addWidget(self.spin)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.slider)
        self._quiet = False

    def value(self) -> int:
        return self.spin.value()

    def set_value(self, value: int) -> None:
        """Показати значення без сигналу value_changed."""
        self._quiet = True
        self.spin.setValue(int(value))
        self.slider.setValue(int(value))
        self._quiet = False

    def set_range(self, low: int, high: int) -> None:
        self._quiet = True
        self.spin.setRange(low, high)
        self.slider.setRange(low, high)
        self._quiet = False

    def _spin_changed(self, value: int) -> None:
        if self.slider.value() != value:
            self.slider.blockSignals(True)
            self.slider.setValue(value)
            self.slider.blockSignals(False)
        if not self._quiet:
            self.value_changed.emit(value)

    def _slider_changed(self, value: int) -> None:
        if self.spin.value() != value:
            self.spin.setValue(value)


class BrightnessContrastDialog(AdjustDialog):
    kind = "brightness_contrast"
    name = aj.BRIGHTNESS_CONTRAST_NAME

    def __init__(self, window, canvas, settings: aj.BrightnessContrast | None = None,
                 layer=None, parent=None) -> None:
        super().__init__(window, canvas, settings or aj.BrightnessContrast(),
                         self.tr("Brightness/Contrast"), layer, parent)
        self.hide_extras()
        self.brightness = SliderField(self.tr("Brightness:"), -150, 150, "brightness", self)
        self.contrast = SliderField(self.tr("Contrast:"), -50, 100, "contrast", self)
        self.legacy = QCheckBox(self.tr("Use Legacy"), self)
        self.legacy.setObjectName("legacy")
        self.brightness.value_changed.connect(lambda v: self._set("brightness", v))
        self.contrast.value_changed.connect(lambda v: self._set("contrast", v))
        self.legacy.toggled.connect(self._legacy_toggled)
        left = QGridLayout()
        left.addWidget(self.brightness, 0, 0)
        left.addWidget(self.contrast, 1, 0)
        left.setRowStretch(2, 1)
        left.addWidget(self.legacy, 3, 0)
        self.buttons.addStretch(1)
        body = QHBoxLayout(self)
        body.addLayout(left, 1)
        body.addLayout(self.buttons)
        if not self.layer_mode:
            self.setMinimumWidth(380)

    def show_settings(self) -> None:
        self.brightness.set_value(self.settings.brightness)
        self.contrast.set_value(self.settings.contrast)
        self.legacy.blockSignals(True)
        self.legacy.setChecked(self.settings.legacy)
        self.legacy.blockSignals(False)

    def _set(self, attr: str, value: int) -> None:
        setattr(self.settings, attr, value)
        self.settings_changed()

    def _legacy_toggled(self, on: bool) -> None:
        self.settings.legacy = on
        self.settings_changed()

    def auto(self) -> None:
        pass
