"""Палітра «Джерело клонування» («Вікно → Джерело клонування»), як у CS5.

Угорі — п'ять кнопок джерел (Alt+клік штампом задає вибране). Далі —
«Зсув» X/Y у пікселях, ширина й висота у % (з кнопкою «Зберігати
пропорції»), кут і кнопка «Скинути перетворення». Унизу — накладання:
«Показати накладання», «Непрозорість», «Обрізано», «Автоприховування»,
«Інвертувати» і режим накладання.

Поля для відео (кадр, «Зафіксувати кадр») не додано — відео в Photonux немає.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from photonux.core.clone import SOURCE_COUNT
from photonux.ui.icons import icon


class CloneSourcePanel(QWidget):
    """Джерела штампа та накладання (правки йдуть одразу в tool_settings)."""

    # Щось змінилося — перемалювати полотно (накладання)
    changed = Signal()

    def __init__(self, settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._updating = False

        top = QHBoxLayout()
        self.source_group = QButtonGroup(self)
        self.source_group.setExclusive(True)
        self.source_buttons: list[QToolButton] = []
        for i in range(SOURCE_COUNT):
            button = QToolButton(self)
            button.setObjectName(f"clone_source_{i + 1}")
            button.setIcon(icon("clone_source"))
            button.setIconSize(QSize(20, 20))
            button.setCheckable(True)
            button.setAutoRaise(True)
            self.source_group.addButton(button, i)
            self.source_buttons.append(button)
            top.addWidget(button)
        top.addStretch(1)
        self.source_group.idClicked.connect(self._select_source)
        self.source_label = QLabel(self)
        self.source_label.setObjectName("clone_source_label")

        self.offset_x = self._spin(-30000, 30000, " " + self.tr("px"), "clone_offset_x")
        self.offset_y = self._spin(-30000, 30000, " " + self.tr("px"), "clone_offset_y")
        self.scale_w = self._double(-1000.0, 1000.0, "%", "clone_scale_w")
        self.scale_h = self._double(-1000.0, 1000.0, "%", "clone_scale_h")
        self.angle = self._double(-360.0, 360.0, "°", "clone_angle")
        self.link = QToolButton(self)
        self.link.setObjectName("clone_scale_link")
        self.link.setIcon(icon("mask_link"))
        self.link.setCheckable(True)
        self.link.setChecked(True)
        self.link.setAutoRaise(True)
        self.link.setToolTip(self.tr("Maintain aspect ratio"))
        self.reset = QToolButton(self)
        self.reset.setObjectName("clone_reset")
        self.reset.setIcon(icon("reset_colors"))
        self.reset.setAutoRaise(True)
        self.reset.setToolTip(self.tr("Reset transform"))
        self.reset.clicked.connect(self._reset_transform)

        self.offset_x.valueChanged.connect(self._offset_edited)
        self.offset_y.valueChanged.connect(self._offset_edited)
        self.scale_w.valueChanged.connect(lambda v: self._scale_edited("w", v))
        self.scale_h.valueChanged.connect(lambda v: self._scale_edited("h", v))
        self.angle.valueChanged.connect(self._angle_edited)

        grid = QGridLayout()
        grid.addWidget(QLabel(self.tr("Offset:"), self), 0, 0, 1, 4)
        grid.addWidget(QLabel("X:", self), 1, 0)
        grid.addWidget(self.offset_x, 1, 1)
        grid.addWidget(QLabel(self.tr("W:"), self), 1, 2)
        grid.addWidget(self.scale_w, 1, 3)
        grid.addWidget(self.link, 1, 4, 2, 1)
        grid.addWidget(QLabel("Y:", self), 2, 0)
        grid.addWidget(self.offset_y, 2, 1)
        grid.addWidget(QLabel(self.tr("H:"), self), 2, 2)
        grid.addWidget(self.scale_h, 2, 3)
        grid.addWidget(QLabel("∠", self), 3, 2)
        grid.addWidget(self.angle, 3, 3)
        grid.addWidget(self.reset, 3, 4)

        self.show_overlay = QCheckBox(self.tr("Show Overlay"), self)
        self.show_overlay.setObjectName("clone_show_overlay")
        self.overlay_opacity = QSpinBox(self)
        self.overlay_opacity.setObjectName("clone_overlay_opacity")
        self.overlay_opacity.setRange(1, 100)
        self.overlay_opacity.setSuffix("%")
        self.overlay_opacity.setKeyboardTracking(False)
        self.clipped = QCheckBox(self.tr("Clipped"), self)
        self.clipped.setObjectName("clone_clipped")
        self.auto_hide = QCheckBox(self.tr("Auto Hide"), self)
        self.auto_hide.setObjectName("clone_auto_hide")
        self.invert = QCheckBox(self.tr("Invert"), self)
        self.invert.setObjectName("clone_invert")
        self.overlay_mode = QComboBox(self)
        self.overlay_mode.setObjectName("clone_overlay_mode")
        self.overlay_mode.addItem(self.tr("Normal"), "normal")
        self.overlay_mode.addItem(self.tr("Darken"), "darken")
        self.overlay_mode.addItem(self.tr("Lighten"), "lighten")
        self.overlay_mode.addItem(self.tr("Difference"), "difference")

        self.show_overlay.toggled.connect(lambda on: self._set("clone_overlay", on))
        self.overlay_opacity.valueChanged.connect(
            lambda v: self._set("clone_overlay_opacity", v / 100.0))
        self.clipped.toggled.connect(lambda on: self._set("clone_overlay_clipped", on))
        self.auto_hide.toggled.connect(lambda on: self._set("clone_overlay_auto_hide", on))
        self.invert.toggled.connect(lambda on: self._set("clone_overlay_invert", on))
        self.overlay_mode.activated.connect(
            lambda i: self._set("clone_overlay_mode", self.overlay_mode.itemData(i)))

        overlay = QGridLayout()
        overlay.addWidget(self.show_overlay, 0, 0)
        overlay.addWidget(self.auto_hide, 0, 1)
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel(self.tr("Opacity:"), self))
        opacity_row.addWidget(self.overlay_opacity)
        overlay.addLayout(opacity_row, 1, 0)
        overlay.addWidget(self.invert, 1, 1)
        overlay.addWidget(self.clipped, 2, 0)
        overlay.addWidget(self.overlay_mode, 2, 1)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.source_label)
        layout.addLayout(grid)
        layout.addLayout(overlay)
        layout.addStretch(1)
        self.refresh()

    # --- побудова ------------------------------------------------------------

    def _spin(self, low: int, high: int, suffix: str, name: str) -> QSpinBox:
        spin = QSpinBox(self)
        spin.setObjectName(name)
        spin.setRange(low, high)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        return spin

    def _double(self, low: float, high: float, suffix: str, name: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(self)
        spin.setObjectName(name)
        spin.setRange(low, high)
        spin.setDecimals(1)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        return spin

    @property
    def source(self):
        return self.settings.clone_sources.active

    # --- показ ---------------------------------------------------------------

    def refresh(self) -> None:
        """Показати вибране джерело й параметри накладання."""
        s = self.settings
        src = self.source
        self._updating = True
        try:
            self.source_buttons[s.clone_sources.current].setChecked(True)
            for i, (button, item) in enumerate(zip(self.source_buttons,
                                                   s.clone_sources.sources)):
                button.setToolTip(self._source_text(item, i))
            self.source_label.setText(self._source_text(src, s.clone_sources.current))
            offset = src.offset or (0.0, 0.0)
            self.offset_x.setValue(round(offset[0]))
            self.offset_y.setValue(round(offset[1]))
            self.scale_w.setValue(src.scale_w * 100)
            self.scale_h.setValue(src.scale_h * 100)
            self.angle.setValue(src.angle)
            self.show_overlay.setChecked(s.clone_overlay)
            self.overlay_opacity.setValue(round(s.clone_overlay_opacity * 100))
            self.clipped.setChecked(s.clone_overlay_clipped)
            self.auto_hide.setChecked(s.clone_overlay_auto_hide)
            self.invert.setChecked(s.clone_overlay_invert)
            index = self.overlay_mode.findData(s.clone_overlay_mode)
            self.overlay_mode.setCurrentIndex(max(0, index))
        finally:
            self._updating = False

    def _source_text(self, src, index: int) -> str:
        doc = src.document
        if doc is None:
            return self.tr("Clone Source %1: not set").replace("%1", str(index + 1))
        layer = doc.layers[min(src.layer, len(doc.layers) - 1)].name
        return self.tr("Clone Source %1: %2 / %3").replace("%1", str(index + 1)).replace(
            "%2", doc.name).replace("%3", layer)

    # --- правки --------------------------------------------------------------

    def _select_source(self, index: int) -> None:
        self.settings.clone_sources.current = index
        self.refresh()
        self.changed.emit()

    def _set(self, name: str, value) -> None:
        if self._updating:
            return
        setattr(self.settings, name, value)
        self.changed.emit()

    def _offset_edited(self) -> None:
        if self._updating:
            return
        self.source.offset = (float(self.offset_x.value()), float(self.offset_y.value()))
        self.changed.emit()

    def _scale_edited(self, which: str, value: float) -> None:
        if self._updating or value == 0:
            return
        src = self.source
        if self.link.isChecked():
            src.scale_w = src.scale_h = value / 100.0
            self._updating = True
            (self.scale_h if which == "w" else self.scale_w).setValue(value)
            self._updating = False
        elif which == "w":
            src.scale_w = value / 100.0
        else:
            src.scale_h = value / 100.0
        self.changed.emit()

    def _angle_edited(self, value: float) -> None:
        if self._updating:
            return
        self.source.angle = float(value)
        self.changed.emit()

    def _reset_transform(self) -> None:
        """Як кнопка в CS5: W/H — 100 %, кут — 0 (зсув лишається)."""
        src = self.source
        src.scale_w = src.scale_h = 1.0
        src.angle = 0.0
        self.refresh()
        self.changed.emit()
