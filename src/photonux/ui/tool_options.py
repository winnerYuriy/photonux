"""Параметри інструментів малювання на панелі параметрів (як у CS5)."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QListView, QListWidget,
    QListWidgetItem, QMenu, QSlider, QSpinBox, QToolButton, QWidget, QWidgetAction,
)

from photonux.core.blend import BLEND_MODES, IMPLEMENTED, PAINT_ONLY_MODES
from photonux.core.brush import MAX_SIZE
from photonux.core.heal import (
    CONTENT_AWARE, HEAL_MODES, PATCH_DESTINATION, PATCH_SOURCE, PROXIMITY, TEXTURE,
)
from photonux.core import retouch as rt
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
        self.spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spin.setFixedWidth(52)
        self.button = QToolButton(self)
        self.button.setArrowType(Qt.ArrowType.DownArrow)
        self.button.setAutoRaise(True)
        self.button.setFixedSize(14, 20)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setFixedWidth(160)
        menu = QMenu(self)
        action = QWidgetAction(menu)
        action.setDefaultWidget(self.slider)
        menu.addAction(action)
        self.button.setMenu(menu)
        self.button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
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
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setMinimumWidth(56)
        self.setToolTip(self.tr("Click to open the Brush Preset picker"))
        box = QWidget()
        form = QFormLayout(box)
        form.setContentsMargins(8, 8, 8, 8)
        self.size_spin = QSpinBox(box)
        self.size_spin.setRange(1, MAX_SIZE)
        self.size_spin.setSuffix(self.tr(" px"))
        self.size_spin.setKeyboardTracking(False)
        self.size_slider = QSlider(Qt.Orientation.Horizontal, box)
        self.size_slider.setRange(1, MAX_SIZE)
        self.size_slider.setFixedWidth(200)
        self.hard_spin = QSpinBox(box)
        self.hard_spin.setRange(0, 100)
        self.hard_spin.setSuffix("%")
        self.hard_spin.setKeyboardTracking(False)
        self.hard_slider = QSlider(Qt.Orientation.Horizontal, box)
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
        self.preset_list.setViewMode(QListView.ViewMode.IconMode)
        self.preset_list.setIconSize(QSize(32, 32))
        self.preset_list.setGridSize(QSize(44, 50))
        self.preset_list.setMovement(QListView.Movement.Static)
        self.preset_list.setResizeMode(QListView.ResizeMode.Adjust)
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


class ToningOptions(ToolOptions):
    """Освітлювач і затемнювач, як у CS5: пензель, «Діапазон», «Експонування»,
    аерограф, «Захист тонів»."""

    def build(self) -> None:
        brush = self.settings.settings_for(self.tool_id)
        options = self.settings.retouch_options(self.tool_id)
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self._label(self.tr("Range:"))
        self.range = QComboBox(self)
        for key, text in ((rt.SHADOWS, self.tr("Shadows")), (rt.MIDTONES, self.tr("Midtones")),
                          (rt.HIGHLIGHTS, self.tr("Highlights"))):
            self.range.addItem(text, key)
        self.range.activated.connect(
            lambda i: setattr(options, "tone_range", self.range.itemData(i)))
        self.row.addWidget(self.range)
        self.exposure = SliderPopupField(self.tr("Exposure:"), 1, 100, "%", self)
        self.exposure.value_changed.connect(lambda v: setattr(options, "exposure", v / 100))
        self.row.addWidget(self.exposure)
        self.airbrush = airbrush_button(self, brush)
        self.row.addWidget(self.airbrush)
        self.protect = QCheckBox(self.tr("Protect Tones"), self)
        self.protect.toggled.connect(lambda on: setattr(options, "protect_tones", on))
        self.row.addWidget(self.protect)

    def refresh(self) -> None:
        brush = self.settings.settings_for(self.tool_id)
        options = self.settings.retouch_options(self.tool_id)
        self.picker.refresh()
        _set_combo(self.range, options.tone_range)
        self.exposure.set_value(round(options.exposure * 100))
        _set_check(self.airbrush, brush.airbrush)
        _set_check(self.protect, options.protect_tones)


class SpongeOptions(ToolOptions):
    """Губка, як у CS5: пензель, «Режим» (зменшити насиченість / насичення),
    «Натиск», аерограф, «Природна насиченість»."""

    def build(self) -> None:
        brush = self.settings.sponge
        options = self.settings.sponge_options
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self._label(self.tr("Mode:"))
        self.mode = QComboBox(self)
        self.mode.addItem(self.tr("Desaturate"), rt.DESATURATE)
        self.mode.addItem(self.tr("Saturate"), rt.SATURATE)
        self.mode.activated.connect(
            lambda i: setattr(options, "sponge_mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self.flow = SliderPopupField(self.tr("Flow:"), 1, 100, "%", self)
        self.flow.value_changed.connect(lambda v: setattr(brush, "flow", v / 100))
        self.row.addWidget(self.flow)
        self.airbrush = airbrush_button(self, brush)
        self.row.addWidget(self.airbrush)
        self.vibrance = QCheckBox(self.tr("Vibrance"), self)
        self.vibrance.toggled.connect(lambda on: setattr(options, "vibrance", on))
        self.row.addWidget(self.vibrance)

    def refresh(self) -> None:
        brush = self.settings.sponge
        options = self.settings.sponge_options
        self.picker.refresh()
        _set_combo(self.mode, options.sponge_mode)
        self.flow.set_value(round(brush.flow * 100))
        _set_check(self.airbrush, brush.airbrush)
        _set_check(self.vibrance, options.vibrance)


class FocusOptions(ToolOptions):
    """Розмиття, різкість і палець, як у CS5: пензель, режим, «Інтенсивність»,
    «Зразок з усіх шарів»; у різкості — «Захист деталей», у пальця —
    «Малювання пальцем»."""

    def build(self) -> None:
        brush = self.settings.settings_for(self.tool_id)
        options = self.settings.retouch_options(self.tool_id)
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self._label(self.tr("Mode:"))
        self.mode = QComboBox(self)
        names = dict(BLEND_MODES)
        for key in rt.FOCUS_MODES:
            self.mode.addItem(QCoreApplication.translate("BlendModes", names[key]), key)
        self.mode.activated.connect(lambda i: setattr(brush, "mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self.strength = SliderPopupField(self.tr("Strength:"), 1, 100, "%", self)
        self.strength.value_changed.connect(lambda v: setattr(options, "strength", v / 100))
        self.row.addWidget(self.strength)
        self.sample_all = QCheckBox(self.tr("Sample All Layers"), self)
        self.sample_all.toggled.connect(lambda on: setattr(options, "sample_all", on))
        self.row.addWidget(self.sample_all)
        self.extra = None
        if self.tool_id == rt.SHARPEN:
            self.extra = QCheckBox(self.tr("Protect Detail"), self)
            self.extra.toggled.connect(lambda on: setattr(options, "protect_detail", on))
        elif self.tool_id == rt.SMUDGE:
            self.extra = QCheckBox(self.tr("Finger Painting"), self)
            self.extra.toggled.connect(lambda on: setattr(options, "finger_painting", on))
        if self.extra is not None:
            self.row.addWidget(self.extra)

    def refresh(self) -> None:
        brush = self.settings.settings_for(self.tool_id)
        options = self.settings.retouch_options(self.tool_id)
        self.picker.refresh()
        _set_combo(self.mode, brush.mode)
        self.strength.set_value(round(options.strength * 100))
        _set_check(self.sample_all, options.sample_all)
        if self.tool_id == rt.SHARPEN:
            _set_check(self.extra, options.protect_detail)
        elif self.tool_id == rt.SMUDGE:
            _set_check(self.extra, options.finger_painting)


class CloneOptions(ToolOptions):
    """Штамп, як у CS5: пензель, кнопка палітри «Джерело клонування», режим,
    непрозорість, натиск, аерограф, «Вирівн.», «Зразок»."""

    brush_panel_requested = Signal()
    clone_source_requested = Signal()

    def build(self) -> None:
        brush = self.settings.clone_stamp
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self.brush_button = QToolButton(self)
        self.brush_button.setIcon(icon("brush_panel"))
        self.brush_button.setAutoRaise(True)
        self.brush_button.setToolTip(self.tr("Toggle the Brush panel"))
        self.brush_button.clicked.connect(self.brush_panel_requested.emit)
        self.row.addWidget(self.brush_button)
        self.source_button = QToolButton(self)
        self.source_button.setIcon(icon("clone_source"))
        self.source_button.setAutoRaise(True)
        self.source_button.setToolTip(self.tr("Toggle the Clone Source panel"))
        self.source_button.clicked.connect(self.clone_source_requested.emit)
        self.row.addWidget(self.source_button)
        self._label(self.tr("Mode:"))
        self.mode = blend_combo(self)
        self.mode.activated.connect(lambda i: setattr(brush, "mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self.opacity = SliderPopupField(self.tr("Opacity:"), 1, 100, "%", self)
        self.opacity.value_changed.connect(lambda v: setattr(brush, "opacity", v / 100))
        self.row.addWidget(self.opacity)
        self.flow = SliderPopupField(self.tr("Flow:"), 1, 100, "%", self)
        self.flow.value_changed.connect(lambda v: setattr(brush, "flow", v / 100))
        self.row.addWidget(self.flow)
        self.airbrush = airbrush_button(self, brush)
        self.row.addWidget(self.airbrush)
        self.aligned = QCheckBox(self.tr("Aligned"), self)
        self.aligned.toggled.connect(lambda on: setattr(self.settings, "clone_aligned", on))
        self.row.addWidget(self.aligned)
        self._label(self.tr("Sample:"))
        self.sample = QComboBox(self)
        self.sample.addItem(self.tr("Current Layer"), "current")
        self.sample.addItem(self.tr("Current & Below"), "current_below")
        self.sample.addItem(self.tr("All Layers"), "all")
        self.sample.activated.connect(
            lambda i: setattr(self.settings, "clone_sample", self.sample.itemData(i)))
        self.row.addWidget(self.sample)

    def refresh(self) -> None:
        brush = self.settings.clone_stamp
        self.picker.refresh()
        _set_combo(self.mode, brush.mode)
        self.opacity.set_value(round(brush.opacity * 100))
        self.flow.set_value(round(brush.flow * 100))
        _set_check(self.airbrush, brush.airbrush)
        _set_check(self.aligned, self.settings.clone_aligned)
        _set_combo(self.sample, self.settings.clone_sample)


class PatternStampOptions(ToolOptions):
    """«Візерунковий штамп», як у CS5: пензель, режим, непрозорість, натиск,
    аерограф, візерунок, «Вирівн.», «Імпресіоніст»."""

    brush_panel_requested = Signal()

    def build(self) -> None:
        from photonux.ui.pattern_widgets import PatternPicker

        s = self.settings
        brush = s.pattern_stamp
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self.brush_button = QToolButton(self)
        self.brush_button.setIcon(icon("brush_panel"))
        self.brush_button.setAutoRaise(True)
        self.brush_button.setToolTip(self.tr("Toggle the Brush panel"))
        self.brush_button.clicked.connect(self.brush_panel_requested.emit)
        self.row.addWidget(self.brush_button)
        self._label(self.tr("Mode:"))
        self.mode = blend_combo(self)
        self.mode.activated.connect(lambda i: setattr(brush, "mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self.opacity = SliderPopupField(self.tr("Opacity:"), 1, 100, "%", self)
        self.opacity.value_changed.connect(lambda v: setattr(brush, "opacity", v / 100))
        self.row.addWidget(self.opacity)
        self.flow = SliderPopupField(self.tr("Flow:"), 1, 100, "%", self)
        self.flow.value_changed.connect(lambda v: setattr(brush, "flow", v / 100))
        self.row.addWidget(self.flow)
        self.airbrush = airbrush_button(self, brush)
        self.row.addWidget(self.airbrush)
        self.pattern = PatternPicker(None, self, size=24)
        self.pattern.setObjectName("stamp_pattern")
        self.pattern.changed.connect(
            lambda: setattr(s, "pattern_stamp_pattern", self.pattern.pattern()))
        self.row.addWidget(self.pattern)
        self.aligned = QCheckBox(self.tr("Aligned"), self)
        self.aligned.toggled.connect(lambda on: setattr(s, "pattern_stamp_aligned", on))
        self.row.addWidget(self.aligned)
        self.impressionist = QCheckBox(self.tr("Impressionist"), self)
        self.impressionist.toggled.connect(
            lambda on: setattr(s, "pattern_stamp_impressionist", on))
        self.row.addWidget(self.impressionist)

    def refresh(self) -> None:
        s = self.settings
        brush = s.pattern_stamp
        self.picker.refresh()
        _set_combo(self.mode, brush.mode)
        self.opacity.set_value(round(brush.opacity * 100))
        self.flow.set_value(round(brush.flow * 100))
        _set_check(self.airbrush, brush.airbrush)
        if s.pattern_stamp_pattern is not None:
            self.pattern.set_pattern(s.pattern_stamp_pattern)
        _set_check(self.aligned, s.pattern_stamp_aligned)
        _set_check(self.impressionist, s.pattern_stamp_impressionist)


def heal_mode_combo(parent: QWidget) -> QComboBox:
    """Режими відновлювальних пензлів, як у CS5 (коротший список, є «Заміна»)."""
    names = dict(BLEND_MODES)
    combo = QComboBox(parent)
    for key in HEAL_MODES:
        if key == "replace":
            combo.addItem(QCoreApplication.translate("ToolOptions", "Replace"), key)
        else:
            combo.addItem(QCoreApplication.translate("BlendModes", names[key]), key)
    return combo


class SpotHealingOptions(ToolOptions):
    """Точковий відновлювальний пензель, як у CS5: пензель, режим, «Тип»,
    «Зразок з усіх шарів»."""

    def build(self) -> None:
        from PySide6.QtWidgets import QButtonGroup, QRadioButton
        s = self.settings
        brush = s.spot_healing
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self._label(self.tr("Mode:"))
        self.mode = heal_mode_combo(self)
        self.mode.activated.connect(lambda i: setattr(brush, "mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self._label(self.tr("Type:"))
        self.types = {}
        group = QButtonGroup(self)
        for key, text in ((PROXIMITY, self.tr("Proximity Match")),
                          (TEXTURE, self.tr("Create Texture")),
                          (CONTENT_AWARE, self.tr("Content-Aware"))):
            button = QRadioButton(text, self)
            button.toggled.connect(lambda on, k=key: on and setattr(s, "spot_type", k))
            group.addButton(button)
            self.row.addWidget(button)
            self.types[key] = button
        self.sample_all = QCheckBox(self.tr("Sample All Layers"), self)
        self.sample_all.toggled.connect(lambda on: setattr(s, "spot_sample_all", on))
        self.row.addWidget(self.sample_all)

    def refresh(self) -> None:
        s = self.settings
        self.picker.refresh()
        _set_combo(self.mode, s.spot_healing.mode)
        _set_check(self.types[s.spot_type], True)
        _set_check(self.sample_all, s.spot_sample_all)


class HealingOptions(ToolOptions):
    """Відновлювальний пензель, як у CS5: пензель, кнопка палітри «Джерело
    клонування», режим, «Джерело» (зразок / візерунок), «Вирівн.», «Зразок»."""

    brush_panel_requested = Signal()
    clone_source_requested = Signal()

    def build(self) -> None:
        from PySide6.QtWidgets import QButtonGroup, QRadioButton
        s = self.settings
        brush = s.healing_brush
        self._label(self.tr("Brush:"))
        self.picker = BrushPicker(self)
        self.picker.bind(brush)
        self.row.addWidget(self.picker)
        self.source_button = QToolButton(self)
        self.source_button.setIcon(icon("clone_source"))
        self.source_button.setAutoRaise(True)
        self.source_button.setToolTip(self.tr("Toggle the Clone Source panel"))
        self.source_button.clicked.connect(self.clone_source_requested.emit)
        self.row.addWidget(self.source_button)
        self._label(self.tr("Mode:"))
        self.mode = heal_mode_combo(self)
        self.mode.activated.connect(lambda i: setattr(brush, "mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self._label(self.tr("Source:"))
        group = QButtonGroup(self)
        self.sampled = QRadioButton(self.tr("Sampled"), self)
        self.pattern = QRadioButton(self.tr("Pattern"), self)
        self.sampled.toggled.connect(lambda on: on and self._source("sampled"))
        self.pattern.toggled.connect(lambda on: on and self._source("pattern"))
        for button in (self.sampled, self.pattern):
            group.addButton(button)
            self.row.addWidget(button)
        from photonux.ui.pattern_widgets import PatternPicker
        self.pattern_picker = PatternPicker(None, self, size=24)
        self.pattern_picker.setObjectName("healing_pattern")
        self.pattern_picker.changed.connect(
            lambda: setattr(s, "healing_pattern", self.pattern_picker.pattern()))
        self.row.addWidget(self.pattern_picker)
        self.aligned = QCheckBox(self.tr("Aligned"), self)
        self.aligned.toggled.connect(lambda on: setattr(s, "healing_aligned", on))
        self.row.addWidget(self.aligned)
        self._label(self.tr("Sample:"))
        self.sample = QComboBox(self)
        self.sample.addItem(self.tr("Current Layer"), "current")
        self.sample.addItem(self.tr("Current & Below"), "current_below")
        self.sample.addItem(self.tr("All Layers"), "all")
        self.sample.activated.connect(
            lambda i: setattr(s, "healing_sample", self.sample.itemData(i)))
        self.row.addWidget(self.sample)

    def refresh(self) -> None:
        s = self.settings
        self.picker.refresh()
        _set_combo(self.mode, s.healing_brush.mode)
        _set_check(self.pattern if s.healing_source == "pattern" else self.sampled, True)
        self.pattern_picker.setEnabled(s.healing_source == "pattern")
        if s.healing_pattern is not None:
            self.pattern_picker.set_pattern(s.healing_pattern)
        _set_check(self.aligned, s.healing_aligned)
        _set_combo(self.sample, s.healing_sample)

    def _source(self, kind: str) -> None:
        """«Джерело»: «Зразок» чи «Візерунок» (вибір візерунка — лише для нього)."""
        self.settings.healing_source = kind
        self.pattern_picker.setEnabled(kind == "pattern")


class PatchOptions(ToolOptions):
    """Латка, як у CS5: спосіб поєднання виділення, «Латка: Джерело / Призначення»,
    «Прозора», «Використати візерунок» з вибором візерунка."""

    OPS = ("new", "add", "subtract", "intersect")
    use_pattern_requested = Signal()

    def build(self) -> None:
        from PySide6.QtWidgets import QButtonGroup, QPushButton, QRadioButton
        s = self.settings
        tips = [self.tr("New selection"), self.tr("Add to selection"),
                self.tr("Subtract from selection"), self.tr("Intersect with selection")]
        self.op_group = QButtonGroup(self)
        self.op_buttons = {}
        ops_row = QHBoxLayout()
        ops_row.setSpacing(0)
        for op, tip in zip(self.OPS, tips, strict=True):
            button = QToolButton(self)
            button.setIcon(icon("sel_" + op))
            button.setCheckable(True)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, o=op: setattr(s, "selection_op", o))
            self.op_group.addButton(button)
            self.op_buttons[op] = button
            ops_row.addWidget(button)
        self.row.addLayout(ops_row)
        self._label(self.tr("Patch:"))
        group = QButtonGroup(self)
        self.modes = {}
        for key, text in ((PATCH_SOURCE, self.tr("Source")),
                          (PATCH_DESTINATION, self.tr("Destination"))):
            button = QRadioButton(text, self)
            button.toggled.connect(lambda on, k=key: on and setattr(s, "patch_mode", k))
            group.addButton(button)
            self.row.addWidget(button)
            self.modes[key] = button
        self.transparent = QCheckBox(self.tr("Transparent"), self)
        self.transparent.toggled.connect(lambda on: setattr(s, "patch_transparent", on))
        self.row.addWidget(self.transparent)
        self.use_pattern = QPushButton(self.tr("Use Pattern"), self)
        self.use_pattern.setObjectName("use_pattern")
        self.use_pattern.clicked.connect(self.use_pattern_requested.emit)
        self.row.addWidget(self.use_pattern)
        from photonux.ui.pattern_widgets import PatternPicker
        self.pattern_picker = PatternPicker(None, self, size=24)
        self.pattern_picker.setObjectName("patch_pattern")
        self.pattern_picker.changed.connect(
            lambda: setattr(s, "patch_pattern", self.pattern_picker.pattern()))
        self.row.addWidget(self.pattern_picker)

    def refresh(self) -> None:
        s = self.settings
        self.op_buttons[s.selection_op].setChecked(True)
        _set_check(self.modes[s.patch_mode], True)
        _set_check(self.transparent, s.patch_transparent)
        if s.patch_pattern is not None:
            self.pattern_picker.set_pattern(s.patch_pattern)


class RedEyeOptions(ToolOptions):
    """Червоні очі, як у CS5: «Розмір зіниці» і «Ступінь затемнення»."""

    def build(self) -> None:
        s = self.settings
        self.pupil = SliderPopupField(self.tr("Pupil Size:"), 1, 100, "%", self)
        self.pupil.value_changed.connect(lambda v: setattr(s, "red_eye_pupil", v))
        self.row.addWidget(self.pupil)
        self.darken = SliderPopupField(self.tr("Darken Amount:"), 1, 100, "%", self)
        self.darken.value_changed.connect(lambda v: setattr(s, "red_eye_darken", v))
        self.row.addWidget(self.darken)

    def refresh(self) -> None:
        s = self.settings
        self.pupil.set_value(s.red_eye_pupil)
        self.darken.set_value(s.red_eye_darken)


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
        self.source.activated.connect(self._source_chosen)
        self.row.addWidget(self.source)
        from photonux.ui.pattern_widgets import PatternPicker
        self.pattern = PatternPicker(None, self, size=24)
        self.pattern.setObjectName("bucket_pattern")
        self.pattern.changed.connect(lambda: setattr(fill, "pattern", self.pattern.pattern()))
        self.row.addWidget(self.pattern)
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

    def _source_chosen(self, index: int) -> None:
        self.settings.fill.source = self.source.itemData(index)
        self.pattern.setEnabled(self.settings.fill.source == "pattern")

    def refresh(self) -> None:
        fill = self.settings.fill
        _set_combo(self.source, fill.source)
        self.pattern.setEnabled(fill.source == "pattern")
        if fill.pattern is not None:
            self.pattern.set_pattern(fill.pattern)
        _set_combo(self.mode, fill.mode)
        self.opacity.set_value(round(fill.opacity * 100))
        self.tolerance.blockSignals(True)
        self.tolerance.setValue(fill.tolerance)
        self.tolerance.blockSignals(False)
        _set_check(self.anti_alias, fill.anti_alias)
        _set_check(self.contiguous, fill.contiguous)
        _set_check(self.all_layers, fill.all_layers)


class GradientOptions(ToolOptions):
    """«Градієнт», як у CS5: зразок і вибір градієнта, п'ять типів, «Режим»,
    «Непрозорість», «Інверсія», «Дизеринг», «Прозорість»."""

    TYPES = ("linear", "radial", "angle", "reflected", "diamond")

    def build(self) -> None:
        from photonux.ui.gradient_widgets import TYPE_TITLES, type_icon
        g = self.settings.gradient
        self.picker = None
        self.picker_slot = QHBoxLayout()
        self.row.addLayout(self.picker_slot)
        self.type_buttons = {}
        for kind in self.TYPES:
            button = QToolButton(self)
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setIcon(type_icon(kind))
            button.setToolTip(QCoreApplication.translate("Gradients", TYPE_TITLES[kind]))
            button.clicked.connect(lambda _c=False, k=kind: self._set_kind(k))
            self.row.addWidget(button)
            self.type_buttons[kind] = button
        self._label(self.tr("Mode:"))
        self.mode = blend_combo(self)
        self.mode.activated.connect(lambda i: setattr(g, "mode", self.mode.itemData(i)))
        self.row.addWidget(self.mode)
        self.opacity = SliderPopupField(self.tr("Opacity:"), 1, 100, "%", self)
        self.opacity.value_changed.connect(lambda v: setattr(g, "opacity", v / 100))
        self.row.addWidget(self.opacity)
        self.reverse = QCheckBox(self.tr("Reverse"), self)
        self.reverse.toggled.connect(self._set_reverse)
        self.dither = QCheckBox(self.tr("Dither"), self)
        self.dither.toggled.connect(lambda on: setattr(g, "dither", on))
        self.transparency = QCheckBox(self.tr("Transparency"), self)
        self.transparency.toggled.connect(lambda on: setattr(g, "transparency", on))
        for check in (self.reverse, self.dither, self.transparency):
            self.row.addWidget(check)

    def attach(self, library, colors, ask_color) -> None:
        """Набір градієнтів і кольори головного вікна (після побудови панелі)."""
        from photonux.ui.gradient_widgets import GradientPicker
        self.picker = GradientPicker(library, colors, ask_color, self)
        self.picker.set_gradient(self.settings.gradient.gradient)
        self.picker.changed.connect(self._gradient_changed)
        self.picker_slot.addWidget(self.picker)
        self.refresh()

    def _gradient_changed(self) -> None:
        self.settings.gradient.gradient = self.picker.gradient().copy()

    def _set_kind(self, kind: str) -> None:
        self.settings.gradient.kind = kind
        self.refresh()

    def _set_reverse(self, on: bool) -> None:
        self.settings.gradient.reverse = on
        if self.picker is not None:
            self.picker.reverse = on
            self.picker.refresh()

    def refresh(self) -> None:
        g = self.settings.gradient
        for kind, button in self.type_buttons.items():
            button.setChecked(kind == g.kind)
        _set_combo(self.mode, g.mode)
        self.opacity.set_value(round(g.opacity * 100))
        _set_check(self.reverse, g.reverse)
        _set_check(self.dither, g.dither)
        _set_check(self.transparency, g.transparency)
        if self.picker is not None:
            self.picker.reverse = g.reverse
            self.picker.refresh()


class EyedropperOptions(ToolOptions):
    """Піпетка: розмір зразка і джерело (поточний шар / усі шари)."""

    def build(self) -> None:
        self._label(self.tr("Sample Size:"))
        self.size = QComboBox(self)
        names = [self.tr("Point Sample"), self.tr("3 by 3 Average"), self.tr("5 by 5 Average"),
                 self.tr("11 by 11 Average"), self.tr("31 by 31 Average"),
                 self.tr("51 by 51 Average"), self.tr("101 by 101 Average")]
        for key, name in zip(SAMPLE_SIZES, names, strict=True):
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


class SelectionOptions(ToolOptions):
    """Виділення: спосіб поєднання, розтушовка, згладжування, стиль (як у CS5)."""

    OPS = ("new", "add", "subtract", "intersect")

    def build(self) -> None:
        from PySide6.QtWidgets import QDoubleSpinBox, QPushButton
        s = self.settings
        self._build_ops()
        self._label(self.tr("Feather:"))
        self.feather = QDoubleSpinBox(self)
        self.feather.setRange(0, 250)
        self.feather.setDecimals(1)
        self.feather.setSuffix(self.tr(" px"))
        self.feather.setKeyboardTracking(False)
        self.feather.valueChanged.connect(lambda v: setattr(s, "feather", v))
        self.row.addWidget(self.feather)
        self.anti_alias = QCheckBox(self.tr("Anti-alias"), self)
        self.anti_alias.toggled.connect(lambda on: setattr(s, "anti_alias", on))
        self.row.addWidget(self.anti_alias)
        self.marquee = self.tool_id in ("rect_marquee", "elliptical_marquee")
        if self.marquee:
            self._label(self.tr("Style:"))
            self.style = QComboBox(self)
            self.style.addItem(self.tr("Normal"), "normal")
            self.style.addItem(self.tr("Fixed Ratio"), "fixed_ratio")
            self.style.addItem(self.tr("Fixed Size"), "fixed_size")
            self.style.activated.connect(self._style_chosen)
            self.row.addWidget(self.style)
            self.width_label = self._label(self.tr("Width:"))
            self.style_w = QDoubleSpinBox(self)
            self.style_w.setRange(0.001, 30000)
            self.style_w.valueChanged.connect(lambda v: setattr(s, "style_width", v))
            self.row.addWidget(self.style_w)
            self.height_label = self._label(self.tr("Height:"))
            self.style_h = QDoubleSpinBox(self)
            self.style_h.setRange(0.001, 30000)
            self.style_h.valueChanged.connect(lambda v: setattr(s, "style_height", v))
            self.row.addWidget(self.style_h)
        refine = QPushButton(self.tr("Refine Edge..."), self)
        refine.setEnabled(False)  # з'явиться разом із масками
        self.row.addWidget(refine)

    def _build_ops(self) -> None:
        """Кнопки способу поєднання: нове, додати, відняти, перетин."""
        from PySide6.QtWidgets import QButtonGroup
        from photonux.ui.icons import icon
        s = self.settings
        tips = [self.tr("New selection"), self.tr("Add to selection"),
                self.tr("Subtract from selection"), self.tr("Intersect with selection")]
        self.op_group = QButtonGroup(self)
        self.op_buttons = {}
        ops_row = QHBoxLayout()
        ops_row.setSpacing(0)
        for op, tip in zip(self.OPS, tips, strict=True):
            button = QToolButton(self)
            button.setIcon(icon("sel_" + op))
            button.setCheckable(True)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, o=op: setattr(s, "selection_op", o))
            self.op_group.addButton(button)
            self.op_buttons[op] = button
            ops_row.addWidget(button)
        self.row.addLayout(ops_row)

    def _style_chosen(self, index: int) -> None:
        s = self.settings
        s.marquee_style = self.style.itemData(index)
        if s.marquee_style == "fixed_ratio":
            s.style_width, s.style_height = 1.0, 1.0
        elif s.marquee_style == "fixed_size":
            s.style_width, s.style_height = 64.0, 64.0
        self.refresh()

    def refresh(self) -> None:
        s = self.settings
        self.op_buttons[s.selection_op].setChecked(True)
        self.feather.blockSignals(True)
        self.feather.setValue(s.feather)
        self.feather.blockSignals(False)
        _set_check(self.anti_alias, s.anti_alias)
        # У прямокутного виділення згладжування немає (як у CS5)
        self.anti_alias.setEnabled(self.tool_id != "rect_marquee")
        if self.marquee:
            _set_combo(self.style, s.marquee_style)
            fields = s.marquee_style != "normal"
            for widget, value in ((self.style_w, s.style_width), (self.style_h, s.style_height)):
                widget.blockSignals(True)
                widget.setValue(value)
                widget.blockSignals(False)
                widget.setEnabled(fields)
            self.width_label.setEnabled(fields)
            self.height_label.setEnabled(fields)


class WandOptions(SelectionOptions):
    """Чарівна паличка: спосіб поєднання, допуск, згладжування, суміжні пікселі,
    «Зразок з усіх шарів», «Уточнити край…» (сіра), як у CS5."""

    def build(self) -> None:
        from PySide6.QtWidgets import QPushButton
        wand = self.settings.wand
        self._build_ops()
        self._label(self.tr("Tolerance:"))
        self.tolerance = QSpinBox(self)
        self.tolerance.setRange(0, 255)
        self.tolerance.setKeyboardTracking(False)
        self.tolerance.valueChanged.connect(lambda v: setattr(wand, "tolerance", v))
        self.row.addWidget(self.tolerance)
        self.anti_alias = QCheckBox(self.tr("Anti-alias"), self)
        self.anti_alias.toggled.connect(lambda on: setattr(wand, "anti_alias", on))
        self.contiguous = QCheckBox(self.tr("Contiguous"), self)
        self.contiguous.toggled.connect(lambda on: setattr(wand, "contiguous", on))
        self.sample_all = QCheckBox(self.tr("Sample All Layers"), self)
        self.sample_all.toggled.connect(lambda on: setattr(wand, "sample_all", on))
        for check in (self.anti_alias, self.contiguous, self.sample_all):
            self.row.addWidget(check)
        refine = QPushButton(self.tr("Refine Edge..."), self)
        refine.setEnabled(False)   # «Уточнити край» — пізніше
        self.row.addWidget(refine)

    def refresh(self) -> None:
        wand = self.settings.wand
        self.op_buttons[self.settings.selection_op].setChecked(True)
        self.tolerance.blockSignals(True)
        self.tolerance.setValue(wand.tolerance)
        self.tolerance.blockSignals(False)
        _set_check(self.anti_alias, wand.anti_alias)
        _set_check(self.contiguous, wand.contiguous)
        _set_check(self.sample_all, wand.sample_all)


class MoveOptions(ToolOptions):
    """«Переміщення»: «Автовибір» (шар), «Показати елементи трансформування»."""

    def build(self) -> None:
        self.auto_select = QCheckBox(self.tr("Auto-Select:"), self)
        self.auto_select.toggled.connect(
            lambda on: setattr(self.settings, "auto_select_layer", on))
        self.row.addWidget(self.auto_select)
        self.target = QComboBox(self)
        self.target.addItem(self.tr("Layer"), "layer")
        self.target.addItem(self.tr("Group"), "group")
        self.target.setObjectName("auto_select_target")
        self.target.activated.connect(
            lambda i: setattr(self.settings, "auto_select_target", self.target.itemData(i)))
        self.row.addWidget(self.target)
        self.transform_controls = QCheckBox(self.tr("Show Transform Controls"), self)
        self.transform_controls.setEnabled(False)       # рамка трансформування — Ctrl+T
        self.row.addWidget(self.transform_controls)

    def refresh(self) -> None:
        _set_check(self.auto_select, self.settings.auto_select_layer)
        index = self.target.findData(self.settings.auto_select_target)
        self.target.setCurrentIndex(max(0, index))


class CropOptions(ToolOptions):
    """«Рамка». До рамки: ширина, висота, роздільна здатність, «Передній план»,
    «Очистити». Коли рамку намальовано: «Екран», колір і непрозорість, ✓ і ✗."""

    commit_requested = Signal()
    cancel_requested = Signal()

    def build(self) -> None:
        s = self.settings
        self.is_active = lambda: False      # головне вікно підставляє перевірку рамки
        self.document = lambda: None        # і поточний документ («Передній план»)
        self.before = QWidget(self)
        row = QHBoxLayout(self.before)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.width_spin = self._size_spin(row, self.tr("Width:"), "crop_width")
        swap = QToolButton(self.before)
        swap.setIcon(icon("swap_colors"))
        swap.setAutoRaise(True)
        swap.setToolTip(self.tr("Swaps height and width"))
        swap.clicked.connect(self._swap)
        row.addWidget(swap)
        self.height_spin = self._size_spin(row, self.tr("Height:"), "crop_height")
        row.addWidget(QLabel(self.tr("Resolution:"), self.before))
        self.res_spin = QSpinBox(self.before)
        self.res_spin.setRange(0, 10000)
        self.res_spin.setSpecialValueText(" ")
        self.res_spin.setKeyboardTracking(False)
        self.res_spin.valueChanged.connect(lambda v: setattr(s, "crop_resolution", float(v)))
        row.addWidget(self.res_spin)
        row.addWidget(QLabel(self.tr("pixels/inch"), self.before))
        front = QToolButton(self.before)
        front.setText(self.tr("Front Image"))
        front.clicked.connect(self._front_image)
        row.addWidget(front)
        clear = QToolButton(self.before)
        clear.setText(self.tr("Clear"))
        clear.clicked.connect(self._clear)
        row.addWidget(clear)
        self.row.addWidget(self.before)

        self.during = QWidget(self)
        row = QHBoxLayout(self.during)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(QLabel(self.tr("Cropped Area:"), self.during))
        delete = QComboBox(self.during)
        delete.addItem(self.tr("Delete"))
        delete.addItem(self.tr("Hide"))
        delete.model().item(1).setEnabled(False)   # шари завбільшки з полотно
        row.addWidget(delete)
        self.shield = QCheckBox(self.tr("Shield"), self.during)
        self.shield.toggled.connect(lambda on: self._set("crop_shield", on))
        row.addWidget(self.shield)
        row.addWidget(QLabel(self.tr("Color:"), self.during))
        self.shield_color = QToolButton(self.during)
        self.shield_color.setFixedSize(22, 18)
        self.shield_color.clicked.connect(self._pick_shield_color)
        row.addWidget(self.shield_color)
        self.shield_opacity = SliderPopupField(self.tr("Opacity:"), 0, 100, "%", self.during)
        self.shield_opacity.value_changed.connect(
            lambda v: self._set("crop_shield_opacity", v / 100))
        row.addWidget(self.shield_opacity)
        perspective = QCheckBox(self.tr("Perspective"), self.during)
        perspective.setEnabled(False)             # перспектива — пізніше
        row.addWidget(perspective)
        self.cancel_button = QToolButton(self.during)
        self.cancel_button.setIcon(icon("cancel"))
        self.cancel_button.setToolTip(self.tr("Cancel current crop operation"))
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.commit_button = QToolButton(self.during)
        self.commit_button.setIcon(icon("commit"))
        self.commit_button.setToolTip(self.tr("Commit current crop operation"))
        self.commit_button.clicked.connect(self.commit_requested)
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        row.addWidget(self.commit_button)
        self.row.addWidget(self.during)

    def _size_spin(self, row, label: str, attr: str) -> QSpinBox:
        row.addWidget(QLabel(label, self.before))
        spin = QSpinBox(self.before)
        spin.setRange(0, 300000)
        spin.setSpecialValueText(" ")       # 0 — поле порожнє, як у CS5
        spin.setSuffix(self.tr(" px"))
        spin.setKeyboardTracking(False)
        spin.valueChanged.connect(lambda v: setattr(self.settings, attr, v))
        row.addWidget(spin)
        return spin

    def _set(self, attr: str, value) -> None:
        setattr(self.settings, attr, value)
        self.window_update()

    def window_update(self) -> None:
        """Перемалювати полотно (екран поза рамкою)."""

    def _swap(self) -> None:
        s = self.settings
        s.crop_width, s.crop_height = s.crop_height, s.crop_width
        self.refresh()

    def _front_image(self) -> None:
        doc = self.document()
        if doc is not None:
            s = self.settings
            s.crop_width, s.crop_height = doc.width, doc.height
            s.crop_resolution = float(doc.resolution)
            self.refresh()

    def _clear(self) -> None:
        s = self.settings
        s.crop_width = s.crop_height = 0
        s.crop_resolution = 0.0
        self.refresh()

    def _pick_shield_color(self) -> None:
        ask = getattr(self, "ask_color", None)
        if ask is None:
            return
        color = ask(self.settings.crop_shield_color)
        if color is not None:
            self._set("crop_shield_color", tuple(color))
            self.refresh()

    def refresh(self) -> None:
        s = self.settings
        active = self.is_active()
        self.before.setVisible(not active)
        self.during.setVisible(active)
        for spin, value in ((self.width_spin, s.crop_width), (self.height_spin, s.crop_height),
                            (self.res_spin, int(round(s.crop_resolution)))):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        _set_check(self.shield, s.crop_shield)
        self.shield_opacity.set_value(round(s.crop_shield_opacity * 100))
        r, g, b = s.crop_shield_color
        self.shield_color.setStyleSheet(f"background: rgb({r}, {g}, {b});")


class TransformOptions(QWidget):
    """Панель параметрів під час «Вільного трансформування»: X, Y, Ш, В, кут, ✗, ✓."""

    commit_requested = Signal()
    cancel_requested = Signal()
    edited = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.box = None
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 0, 4, 0)
        row.setSpacing(6)
        self.spins = {}
        for key, label, suffix, lo, hi in (("x", "X:", self.tr(" px"), -300000, 300000),
                                           ("y", "Y:", self.tr(" px"), -300000, 300000),
                                           ("w", self.tr("W:"), "%", -100000, 100000),
                                           ("h", self.tr("H:"), "%", -100000, 100000),
                                           ("angle", "∠", "°", -180, 180)):
            row.addWidget(QLabel(label, self))
            spin = QDoubleSpinBox(self)
            spin.setRange(lo, hi)
            spin.setDecimals(1)
            spin.setSuffix(suffix)
            spin.setKeyboardTracking(False)
            spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            spin.setFixedWidth(80)
            spin.valueChanged.connect(lambda v, k=key: self._typed(k, v))
            row.addWidget(spin)
            self.spins[key] = spin
        row.addStretch(1)
        self.cancel_button = QToolButton(self)
        self.cancel_button.setIcon(icon("cancel"))
        self.cancel_button.setToolTip(self.tr("Cancel transform (Esc)"))
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.commit_button = QToolButton(self)
        self.commit_button.setIcon(icon("commit"))
        self.commit_button.setToolTip(self.tr("Commit transform (Return)"))
        self.commit_button.clicked.connect(self.commit_requested)
        row.addWidget(self.cancel_button)
        row.addWidget(self.commit_button)

    def _typed(self, key: str, value: float) -> None:
        box = self.box
        if box is None:
            return
        if key == "x":
            box.cx = value
        elif key == "y":
            box.cy = value
        elif key == "w":
            box.kx = value / 100 if value else box.kx
        elif key == "h":
            box.ky = value / 100 if value else box.ky
        else:
            box.angle = value
        self.edited.emit()

    def refresh(self) -> None:
        box = self.box
        if box is None:
            return
        for key, value in (("x", box.cx), ("y", box.cy), ("w", box.kx * 100),
                           ("h", box.ky * 100), ("angle", box.angle)):
            spin = self.spins[key]
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)


OPTIONS_CLASSES = {
    "crop": CropOptions,
    "move": MoveOptions,
    "rect_marquee": SelectionOptions,
    "elliptical_marquee": SelectionOptions,
    "lasso": SelectionOptions,
    "polygonal_lasso": SelectionOptions,
    "magic_wand": WandOptions,
    "brush": BrushOptions,
    "pencil": BrushOptions,
    "clone_stamp": CloneOptions,
    "pattern_stamp": PatternStampOptions,
    "spot_healing": SpotHealingOptions,
    "healing_brush": HealingOptions,
    "patch": PatchOptions,
    "red_eye": RedEyeOptions,
    "eraser": EraserOptions,
    "paint_bucket": FillOptions,
    "gradient": GradientOptions,
    "blur": FocusOptions,
    "sharpen": FocusOptions,
    "smudge": FocusOptions,
    "dodge": ToningOptions,
    "burn": ToningOptions,
    "sponge": SpongeOptions,
    "eyedropper": EyedropperOptions,
}

# Панель «Тексту» — в окремому модулі (він бере ToolOptions звідси, тож імпорт — у кінці)
from photonux.ui.type_options import TypeOptions  # noqa: E402

OPTIONS_CLASSES["type_horizontal"] = TypeOptions
OPTIONS_CLASSES["type_vertical"] = TypeOptions
OPTIONS_CLASSES["type_mask_horizontal"] = TypeOptions
OPTIONS_CLASSES["type_mask_vertical"] = TypeOptions
