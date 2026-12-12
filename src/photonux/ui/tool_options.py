"""Параметри інструментів малювання на панелі параметрів (як у CS5)."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QListView, QListWidget,
    QListWidgetItem, QMenu, QSlider, QSpinBox, QToolButton, QWidget, QWidgetAction,
)

from photonux.core.blend import BLEND_MODES, IMPLEMENTED, PAINT_ONLY_MODES
from photonux.core.brush import MAX_SIZE
from photonux.core.sample import SAMPLE_SIZES
from photonux.core.tool_settings import ToolSettings
from photonux.ui.icons import icon


class SliderPopupField(QWidget):
    """Поле з числом і кнопкою ▾, що відкриває повзунок (як «Непрозорість» у CS5)."""

    value_changed = Signal(int)

    def __init__(self, label: str, minimum: int, maximum: int, suffix: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = QLabel(label, self)
        self.spin = QSpinBox(self)
        self.spin.setRange(minimum, maximum)
        self.spin.setSuffix(suffix)
        self.spin.setKeyboardTracking(False)
        self.spin.setButtonSymbols(QSpinBox.NoButtons)
        self.spin.setFixedWidth(52)
        self.button = QToolButton(self)
        self.button.setArrowType(Qt.DownArrow)
        self.button.setAutoRaise(True)
        self.button.setFixedSize(14, 20)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setFixedWidth(160)
        menu = QMenu(self)
        action = QWidgetAction(menu)
        action.setDefaultWidget(self.slider)
        menu.addAction(action)
        self.button.setMenu(menu)
        self.button.setPopupMode(QToolButton.InstantPopup)
        self.spin.valueChanged.connect(self._spin_changed)
        self.slider.valueChanged.connect(self._slider_changed)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        row.addWidget(self.label)
        row.addWidget(self.spin)
        row.addWidget(self.button)

    def value(self) -> int:
        return self.spin.value()

    def set_value(self, value: int) -> None:
        for widget in (self.spin, self.slider):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)

    def _spin_changed(self, value: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)
        self.value_changed.emit(value)

    def _slider_changed(self, value: int) -> None:
        self.spin.blockSignals(True)
        self.spin.setValue(value)
        self.spin.blockSignals(False)
        self.value_changed.emit(value)


class BrushPicker(QToolButton):
    """Кнопка «Пензель:» з розміром; спадне вікно з розміром і жорсткістю."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = None
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.setMinimumWidth(56)
        self.setToolTip(self.tr("Click to open the Brush Preset picker"))
        box = QWidget()
        form = QFormLayout(box)
        form.setContentsMargins(8, 8, 8, 8)
        self.size_spin = QSpinBox(box)
        self.size_spin.setRange(1, MAX_SIZE)
        self.size_spin.setSuffix(self.tr(" px"))
        self.size_spin.setKeyboardTracking(False)
        self.size_slider = QSlider(Qt.Horizontal, box)
        self.size_slider.setRange(1, MAX_SIZE)
        self.size_slider.setFixedWidth(200)
        self.hard_spin = QSpinBox(box)
        self.hard_spin.setRange(0, 100)
        self.hard_spin.setSuffix("%")
        self.hard_spin.setKeyboardTracking(False)
        self.hard_slider = QSlider(Qt.Horizontal, box)
        self.hard_slider.setRange(0, 100)
        size_row = QHBoxLayout()
        size_row.addWidget(self.size_slider)
        size_row.addWidget(self.size_spin)
        hard_row = QHBoxLayout()
        hard_row.addWidget(self.hard_slider)
        hard_row.addWidget(self.hard_spin)
        form.addRow(self.tr("Size:"), size_row)
        self.hard_label = QLabel(self.tr("Hardness:"), box)
        form.addRow(self.hard_label, hard_row)
        # Список наборів пензлів (як у CS5 — під повзунками)
        self.presets = None
        self.preset_list = QListWidget(box)
        self.preset_list.setViewMode(QListView.IconMode)
        self.preset_list.setIconSize(QSize(32, 32))
        self.preset_list.setGridSize(QSize(44, 50))
        self.preset_list.setMovement(QListView.Static)
        self.preset_list.setResizeMode(QListView.Adjust)
        self.preset_list.setFixedSize(300, 180)
        self.preset_list.itemClicked.connect(self._preset_chosen)
        form.addRow(self.preset_list)
        menu = QMenu(self)
        action = QWidgetAction(menu)
        action.setDefaultWidget(box)
        menu.addAction(action)
        self.setMenu(menu)
        self.size_spin.valueChanged.connect(lambda v: self._set(size=v))
        self.size_slider.valueChanged.connect(lambda v: self._set(size=v))
        self.hard_spin.valueChanged.connect(lambda v: self._set(hardness=v / 100))
        self.hard_slider.valueChanged.connect(lambda v: self._set(hardness=v / 100))

    def bind(self, settings) -> None:
        self.settings = settings
        self.refresh()

    def set_presets(self, presets) -> None:
        """Показати набори пензлів (core.brush_presets.PresetList) у спадному вікні."""
        self.presets = presets
        presets.add_listener(self._fill_presets)
        self._fill_presets()

    def _fill_presets(self) -> None:
        from photonux.ui.brush_panel import preset_title, tip_image
        self.preset_list.clear()
        for preset in self.presets.presets:
            item = QListWidgetItem(QIcon(QPixmap.fromImage(tip_image(preset.settings, 32))),
                                   str(preset.settings.size))
            item.setToolTip(f"{preset_title(preset.name)} {preset.settings.size}")
            self.preset_list.addItem(item)

    def _preset_chosen(self, item) -> None:
        if self.settings is None or self.presets is None:
            return
        self.settings.copy_from(self.presets[self.preset_list.row(item)].settings)
        self.refresh()
        self.changed.emit()

    def _set(self, **values) -> None:
        if self.settings is None:
            return
        for key, value in values.items():
            setattr(self.settings, key, value)
        self.refresh()
        self.changed.emit()

    def refresh(self) -> None:
        s = self.settings
        if s is None:
            return
        self.setText(f"● {s.size}")
        for widget, value in ((self.size_spin, s.size), (self.size_slider, s.size),
                              (self.hard_spin, round(s.hardness * 100)),
                              (self.hard_slider, round(s.hardness * 100))):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
        for widget in (self.hard_spin, self.hard_slider, self.hard_label):
            widget.setEnabled(not s.pencil)


def blend_combo(parent: QWidget, painting: bool = True) -> QComboBox:
    """Список режимів як у CS5; для інструментів малювання ще «Позаду» і «Очистити»."""
    combo = QComboBox(parent)
    for key, name in BLEND_MODES:
        if not key:
            combo.insertSeparator(combo.count())
            continue
        combo.addItem(QCoreApplication.translate("BlendModes", name), key)
        if key not in IMPLEMENTED:
            combo.model().item(combo.count() - 1).setEnabled(False)
        if key == "dissolve" and painting:
            for paint_key, paint_name in PAINT_ONLY_MODES:
                combo.addItem(QCoreApplication.translate("BlendModes", paint_name), paint_key)
    return combo


def _set_combo(combo: QComboBox, data) -> None:
    combo.blockSignals(True)
    combo.setCurrentIndex(max(0, combo.findData(data)))
    combo.blockSignals(False)


def _set_check(check: QCheckBox, value: bool) -> None:
    check.blockSignals(True)
    check.setChecked(value)
    check.blockSignals(False)


def airbrush_button(parent: QWidget, brush) -> QToolButton:
    """Кнопка «Аерограф» (той самий прапорець, що й у палітрі «Пензель»)."""
    button = QToolButton(parent)
    button.setIcon(icon("airbrush"))
    button.setCheckable(True)
    button.setAutoRaise(True)
    button.setToolTip(QCoreApplication.translate("ToolOptions",
                                                 "Enable airbrush-style build-up effects"))
    button.toggled.connect(lambda on: setattr(brush, "airbrush", on))
    return button


class ToolOptions(QWidget):
    """Параметри одного інструмента. Змінює ToolSettings напряму."""

    def __init__(self, tool_id: str, settings: ToolSettings,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tool_id = tool_id
        self.settings = settings
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(4, 0, 4, 0)
        self.row.setSpacing(10)
        self.build()
        self.row.addStretch(1)
        self.refresh()

    def build(self) -> None:
        pass

    def refresh(self) -> None:
        pass

    def _label(self, text: str) -> QLabel:
        label = QLabel(text, self)
        self.row.addWidget(label)
        return label


class BrushOptions(ToolOptions):
    """Пензель і олівець: пензель, режим, непрозорість, натиск (у олівця — «Автостирання»)."""

    def build(self) -> None:
        brush = self.settings.settings_for(self.tool_id)
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self._label(self.tr("Mode:"))
        self.mode = blend_combo(self)
        self.mode.activated.connect(lambda i: setattr(brush, "mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self.opacity = SliderPopupField(self.tr("Opacity:"), 1, 100, "%", self)
        self.opacity.value_changed.connect(lambda v: setattr(brush, "opacity", v / 100))
        self.row.addWidget(self.opacity)
        if self.tool_id == "pencil":
            self.auto_erase = QCheckBox(self.tr("Auto Erase"), self)
            self.auto_erase.toggled.connect(
                lambda on: setattr(self.settings, "pencil_auto_erase", on))
            self.row.addWidget(self.auto_erase)
        else:
            self.flow = SliderPopupField(self.tr("Flow:"), 1, 100, "%", self)
            self.flow.value_changed.connect(lambda v: setattr(brush, "flow", v / 100))
            self.row.addWidget(self.flow)
            self.airbrush = airbrush_button(self, brush)
            self.row.addWidget(self.airbrush)

    def refresh(self) -> None:
        brush = self.settings.settings_for(self.tool_id)
        self.picker.refresh()
        _set_combo(self.mode, brush.mode)
        self.opacity.set_value(round(brush.opacity * 100))
        if self.tool_id == "pencil":
            _set_check(self.auto_erase, self.settings.pencil_auto_erase)
        else:
            self.flow.set_value(round(brush.flow * 100))
            _set_check(self.airbrush, brush.airbrush)


class EraserOptions(ToolOptions):
    """Гумка: пензель, режим (Пензель / Олівець / Блок), непрозорість, натиск."""

    def build(self) -> None:
        brush = self.settings.eraser
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self._label(self.tr("Mode:"))
        self.mode = QComboBox(self)
        self.mode.addItem(self.tr("Brush"), "brush")
        self.mode.addItem(self.tr("Pencil"), "pencil")
        self.mode.addItem(self.tr("Block"), "block")
        self.mode.activated.connect(self._mode_chosen)
        self.row.addWidget(self.mode)
        self.opacity = SliderPopupField(self.tr("Opacity:"), 1, 100, "%", self)
        self.opacity.value_changed.connect(lambda v: setattr(brush, "opacity", v / 100))
        self.row.addWidget(self.opacity)
        self.flow = SliderPopupField(self.tr("Flow:"), 1, 100, "%", self)
        self.flow.value_changed.connect(lambda v: setattr(brush, "flow", v / 100))
        self.row.addWidget(self.flow)
        self.airbrush = airbrush_button(self, brush)
        self.row.addWidget(self.airbrush)

    def _mode_chosen(self, index: int) -> None:
        self.settings.eraser_mode = self.mode.itemData(index)
        self.refresh()
        self.picker.changed.emit()  # палітри «Пензель» у режимі «Блок» неактивні

    def refresh(self) -> None:
        brush = self.settings.eraser
        mode = self.settings.eraser_mode
        self.picker.refresh()
        _set_combo(self.mode, mode)
        self.opacity.set_value(round(brush.opacity * 100))
        self.flow.set_value(round(brush.flow * 100))
        _set_check(self.airbrush, brush.airbrush)
        # Як у CS5: у режимі «Блок» немає пензля й непрозорості, натиск — лише для «Пензля»
        self.picker.setEnabled(mode != "block")
        self.opacity.setEnabled(mode != "block")
        self.flow.setEnabled(mode == "brush")
        self.airbrush.setEnabled(mode == "brush")


class FillOptions(ToolOptions):
    """Заливка: джерело, режим, непрозорість, допуск, згладжування, суміжні, усі шари."""

    def build(self) -> None:
        fill = self.settings.fill
        self.source = QComboBox(self)
        self.source.addItem(self.tr("Foreground"), "foreground")
        self.source.addItem(self.tr("Pattern"), "pattern")
        self.source.model().item(1).setEnabled(False)  # візерунки — пізніше
        self.row.addWidget(self.source)
        self._label(self.tr("Mode:"))
        self.mode = blend_combo(self)
        self.mode.activated.connect(lambda i: setattr(fill, "mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self.opacity = SliderPopupField(self.tr("Opacity:"), 1, 100, "%", self)
        self.opacity.value_changed.connect(lambda v: setattr(fill, "opacity", v / 100))
        self.row.addWidget(self.opacity)
        self._label(self.tr("Tolerance:"))
        self.tolerance = QSpinBox(self)
        self.tolerance.setRange(0, 255)
        self.tolerance.setKeyboardTracking(False)
        self.tolerance.valueChanged.connect(lambda v: setattr(fill, "tolerance", v))
        self.row.addWidget(self.tolerance)
        self.anti_alias = QCheckBox(self.tr("Anti-alias"), self)
        self.anti_alias.toggled.connect(lambda on: setattr(fill, "anti_alias", on))
        self.contiguous = QCheckBox(self.tr("Contiguous"), self)
        self.contiguous.toggled.connect(lambda on: setattr(fill, "contiguous", on))
        self.all_layers = QCheckBox(self.tr("All Layers"), self)
        self.all_layers.toggled.connect(lambda on: setattr(fill, "all_layers", on))
        for check in (self.anti_alias, self.contiguous, self.all_layers):
            self.row.addWidget(check)

    def refresh(self) -> None:
        fill = self.settings.fill
        _set_combo(self.mode, fill.mode)
        self.opacity.set_value(round(fill.opacity * 100))
        self.tolerance.blockSignals(True)
        self.tolerance.setValue(fill.tolerance)
        self.tolerance.blockSignals(False)
        _set_check(self.anti_alias, fill.anti_alias)
        _set_check(self.contiguous, fill.contiguous)
        _set_check(self.all_layers, fill.all_layers)


class EyedropperOptions(ToolOptions):
    """Піпетка: розмір зразка і джерело (поточний шар / усі шари)."""

    def build(self) -> None:
        self._label(self.tr("Sample Size:"))
        self.size = QComboBox(self)
        names = [self.tr("Point Sample"), self.tr("3 by 3 Average"), self.tr("5 by 5 Average"),
                 self.tr("11 by 11 Average"), self.tr("31 by 31 Average"),
                 self.tr("51 by 51 Average"), self.tr("101 by 101 Average")]
        for key, name in zip(SAMPLE_SIZES, names):
            self.size.addItem(name, key)
        self.size.activated.connect(
            lambda i: setattr(self.settings, "sample_size", self.size.itemData(i)))
        self.row.addWidget(self.size)
        self._label(self.tr("Sample:"))
        self.source = QComboBox(self)
        self.source.addItem(self.tr("Current Layer"), False)
        self.source.addItem(self.tr("All Layers"), True)
        self.source.activated.connect(
            lambda i: setattr(self.settings, "sample_all_layers", self.source.itemData(i)))
        self.row.addWidget(self.source)

    def refresh(self) -> None:
        _set_combo(self.size, self.settings.sample_size)
        _set_combo(self.source, self.settings.sample_all_layers)


OPTIONS_CLASSES = {
    "brush": BrushOptions,
    "pencil": BrushOptions,
    "eraser": EraserOptions,
    "paint_bucket": FillOptions,
    "eyedropper": EyedropperOptions,
}
