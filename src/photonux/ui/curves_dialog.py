"""Діалог «Криві» (Ctrl+M), як у CS5.

Ліворуч від сітки — інструмент «Коригування на зображенні» і режими
«Точки» / «Олівець». Під сіткою — «Вихід», «Вхід», піпетки,
«Показати відсічення» і «Параметри відображення кривої».

На фото: клік показує тон колом на кривій; Ctrl+клік додає точку на
кривій «RGB» (Shift+Ctrl+клік — на кривих каналів); з інструментом
«Коригування на зображенні» — потягніть вгору чи вниз, і точка тону під
курсором зсунеться. Alt+2…5 — канали RGB, червоний, зелений, синій.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QRadioButton, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core import adjust as aj
from photonux.core.render import Preview
from photonux.ui.adjust_dialog import AdjustDialog
from photonux.ui.curves_widget import CurveGraph
from photonux.ui.icons import icon

CHANNEL_NAMES = {
    "rgb": QT_TRANSLATE_NOOP("Adjust", "RGB"),
    "r": QT_TRANSLATE_NOOP("Adjust", "Red"),
    "g": QT_TRANSLATE_NOOP("Adjust", "Green"),
    "b": QT_TRANSLATE_NOOP("Adjust", "Blue"),
}
GRAY_NAME = QT_TRANSLATE_NOOP("Adjust", "Gray")


def channel_combo(parent: QWidget, gray: bool) -> QComboBox:
    """«Канал»: RGB, Червоний, Зелений, Синій (на масці — лише «Сірий»)."""
    from PySide6.QtWidgets import QApplication

    combo = QComboBox(parent)
    combo.setObjectName("channel")
    if gray:
        combo.addItem(QApplication.translate("Adjust", GRAY_NAME), "rgb")
        return combo
    for i, (key, name) in enumerate(CHANNEL_NAMES.items()):
        combo.addItem(QApplication.translate("Adjust", name), key)
        combo.setItemData(i, f"Alt+{i + 2}", Qt.ItemDataRole.ToolTipRole)
    return combo


class CurvesDialog(AdjustDialog):
    kind = "curves"
    extension = ".acv"
    name = aj.CURVES_NAME
    presets = aj.CURVES_PRESETS

    def __init__(self, window, canvas, settings: aj.Curves | None = None,
                 layer=None, parent=None) -> None:
        super().__init__(window, canvas, settings or aj.Curves(), self.tr("Curves"),
                         layer, parent)
        self.graph = CurveGraph(self.settings, self)
        self.graph.histograms = self.histograms
        self.graph.changed.connect(self.settings_changed)
        self.graph.selection_changed.connect(self._show_point)

        self.channel = channel_combo(self, self.gray)
        self.channel.activated.connect(lambda i: self.graph.set_channel(self.channel.itemData(i)))
        for i in range(self.channel.count()):
            QShortcut(QKeySequence(f"Alt+{i + 2}"), self,
                      activated=lambda i=i: self._set_channel(i))

        # Інструменти ліворуч від сітки
        self.on_image = QToolButton(self)
        self.on_image.setObjectName("on_image")
        self.on_image.setIcon(icon("hand"))
        self.on_image.setCheckable(True)
        self.on_image.setToolTip(self.tr("Click and drag in image to modify the curve"))
        self.on_image.toggled.connect(self._on_image_toggled)
        self.points_mode = QToolButton(self)
        self.points_mode.setObjectName("points_mode")
        self.points_mode.setText("∿")
        self.points_mode.setCheckable(True)
        self.points_mode.setChecked(True)
        self.points_mode.setToolTip(self.tr("Edit points to modify the curve"))
        self.pencil_mode = QToolButton(self)
        self.pencil_mode.setObjectName("pencil_mode")
        self.pencil_mode.setIcon(icon("pencil"))
        self.pencil_mode.setCheckable(True)
        self.pencil_mode.setToolTip(self.tr("Draw to modify the curve"))
        modes = QButtonGroup(self)
        modes.addButton(self.points_mode)
        modes.addButton(self.pencil_mode)
        self.pencil_mode.toggled.connect(self._pencil_toggled)
        tools = QVBoxLayout()
        tools.addWidget(self.on_image)
        tools.addWidget(self.points_mode)
        tools.addWidget(self.pencil_mode)
        tools.addStretch(1)

        self.output = self._spin("curve_output")
        self.input = self._spin("curve_input")
        self.output.valueChanged.connect(self._fields_edited)
        self.input.valueChanged.connect(self._fields_edited)
        self.show_clipping = QCheckBox(self.tr("Show Clipping"), self)
        self.show_clipping.setObjectName("show_clipping")
        self.show_clipping.toggled.connect(lambda _on: self.update_preview())

        fields = QGridLayout()
        fields.addWidget(QLabel(self.tr("Output:"), self), 0, 0)
        fields.addWidget(self.output, 0, 1)
        fields.addWidget(QLabel(self.tr("Input:"), self), 1, 0)
        fields.addWidget(self.input, 1, 1)
        fields.setColumnStretch(2, 1)
        fields.addLayout(self.eyedropper_row, 0, 3, 2, 1)
        fields.addWidget(self.show_clipping, 2, 0, 1, 4)

        # «Параметри відображення кривої»
        self.display_toggle = QToolButton(self)
        self.display_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.display_toggle.setAutoRaise(True)
        self.display_toggle.setCheckable(True)
        self.display_toggle.toggled.connect(self._toggle_display)
        display_header = QHBoxLayout()
        display_header.addWidget(self.display_toggle)
        display_header.addWidget(QLabel(self.tr("Curve Display Options"), self))
        display_header.addStretch(1)
        self.display_box = QWidget(self)
        self.light = QRadioButton(self.tr("Light (0-255)"), self.display_box)
        self.pigment = QRadioButton(self.tr("Pigment/Ink %"), self.display_box)
        self.light.setChecked(True)
        self.pigment.setObjectName("pigment")
        self.pigment.toggled.connect(self._pigment_toggled)
        self.grid4 = QToolButton(self.display_box)
        self.grid4.setText("⊞")
        self.grid4.setToolTip(self.tr("Simple grid"))
        self.grid10 = QToolButton(self.display_box)
        self.grid10.setText("▦")
        self.grid10.setToolTip(self.tr("Detailed grid"))
        self.grid4.clicked.connect(lambda: self._set_grid(False))
        self.grid10.clicked.connect(lambda: self._set_grid(True))
        self.show_overlays = QCheckBox(self.tr("Channel Overlays"), self.display_box)
        self.show_histogram = QCheckBox(self.tr("Histogram"), self.display_box)
        self.show_baseline = QCheckBox(self.tr("Baseline"), self.display_box)
        self.show_intersection = QCheckBox(self.tr("Intersection Line"), self.display_box)
        for box, attr in ((self.show_overlays, "show_overlays"),
                          (self.show_histogram, "show_histogram"),
                          (self.show_baseline, "show_baseline"),
                          (self.show_intersection, "show_intersection")):
            box.setChecked(True)
            box.toggled.connect(lambda on, a=attr: self._set_display(a, on))
        grid = QGridLayout(self.display_box)
        grid.addWidget(QLabel(self.tr("Show Amount of:"), self.display_box), 0, 0)
        grid.addWidget(self.light, 0, 1)
        grid.addWidget(self.grid4, 0, 2)
        grid.addWidget(self.pigment, 1, 1)
        grid.addWidget(self.grid10, 1, 2)
        grid.addWidget(QLabel(self.tr("Show:"), self.display_box), 2, 0)
        grid.addWidget(self.show_overlays, 2, 1)
        grid.addWidget(self.show_baseline, 2, 2)
        grid.addWidget(self.show_histogram, 3, 1)
        grid.addWidget(self.show_intersection, 3, 2)
        self.display_box.hide()

        self.smooth_button = QPushButton(self.tr("Smooth"), self)
        self.smooth_button.setObjectName("smooth")
        self.smooth_button.setEnabled(False)
        self.smooth_button.clicked.connect(self.smooth)
        self.extra_buttons.addWidget(self.smooth_button)
        self.buttons.addStretch(1)

        left = QVBoxLayout()
        channel_row = QHBoxLayout()
        channel_row.addWidget(QLabel(self.tr("Channel:"), self))
        channel_row.addWidget(self.channel)
        channel_row.addStretch(1)
        left.addLayout(channel_row)
        graph_row = QHBoxLayout()
        graph_row.addLayout(tools)
        graph_row.addWidget(self.graph, 1)
        left.addLayout(graph_row, 1)
        left.addLayout(fields)
        left.addLayout(display_header)
        left.addWidget(self.display_box)

        body = self.body_layout()
        body.addLayout(left, 1)
        body.addLayout(self.buttons)
        layout = QVBoxLayout(self)
        layout.addLayout(self.preset_row)
        layout.addLayout(body)
        self._drag_tone: tuple[int, float, int] | None = None
        self._show_point()

    def _spin(self, name: str) -> QSpinBox:
        spin = QSpinBox(self)
        spin.setObjectName(name)
        spin.setRange(0, 255)
        spin.setKeyboardTracking(False)
        spin.setEnabled(False)
        return spin

    # --- показ ------------------------------------------------------------------

    def show_settings(self) -> None:
        self.graph.curves = self.settings
        self.graph.selected = None
        self.graph.update()
        self._show_point()

    def _set_channel(self, index: int) -> None:
        if index < self.channel.count():
            self.channel.setCurrentIndex(index)
            self.graph.set_channel(self.channel.itemData(index))

    def _show_point(self) -> None:
        point = self.graph.selected_point()
        self._updating = True
        for spin in (self.input, self.output):
            spin.setEnabled(point is not None)
            if self.graph.pigment:
                spin.setRange(0, 100)
                spin.setSuffix("%")
            else:
                spin.setRange(0, 255)
                spin.setSuffix("")
        if point is not None:
            x, y = point
            if self.graph.pigment:
                x, y = round((255 - x) / 2.55), round((255 - y) / 2.55)
            self.input.setValue(x)
            self.output.setValue(y)
        self._updating = False

    def _fields_edited(self) -> None:
        if self._updating:
            return
        x, y = self.input.value(), self.output.value()
        if self.graph.pigment:
            x, y = round(255 - x * 2.55), round(255 - y * 2.55)
        self.graph.move_selected(x, y)

    def _toggle_display(self, on: bool) -> None:
        self.display_toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.display_box.setVisible(on)
        self.adjustSize()

    def _pigment_toggled(self, on: bool) -> None:
        self.graph.pigment = on
        self.graph.update()
        self._show_point()

    def _set_grid(self, detailed: bool) -> None:
        self.graph.grid10 = detailed
        self.graph.update()

    def _set_display(self, attr: str, on: bool) -> None:
        setattr(self.graph, attr, on)
        self.graph.update()

    def _pencil_toggled(self, on: bool) -> None:
        self.graph.pencil_mode = on
        self.smooth_button.setEnabled(on)
        if not on:
            # Назад до точок: крива «Олівця» стає кривою з точок (як у CS5)
            raw = self.settings.pencil[self.graph.channel]
            if raw is not None:
                xs = np.linspace(0, 255, 9).round().astype(int)
                self.settings.points[self.graph.channel] = [(int(x), int(np.clip(round(raw[x]),
                                                                            0, 255)))
                                                            for x in xs]
                self.settings.pencil[self.graph.channel] = None
                self.settings_changed()
        self.graph.update()

    def smooth(self) -> None:
        raw = self.settings.pencil[self.graph.channel]
        if raw is None:
            return
        self.settings.pencil[self.graph.channel] = aj.smooth_pencil(raw)
        self.graph.update()
        self.settings_changed()

    # --- перегляд: показ відсічення ----------------------------------------------

    def make_preview(self) -> Preview:
        if not self.show_clipping.isChecked() or self.gray:
            return super().make_preview()
        luts = self.luts()
        # Біла точка рухається частіше; показуємо обидва відсічення: чорне тло — світлі,
        # біле тло — темні (як Alt на повзунках у CS5)
        def clipping(px):
            out = aj.apply_luts(px, luts)
            rgb = out[..., :3]
            high = rgb == 255
            low = rgb == 0
            show = np.zeros_like(out)
            show[..., 3] = 255
            show[..., :3] = np.where(high, 255, 0)
            any_low = low.any(axis=-1)
            show[any_low, :3] = np.where(low[any_low], 0, 255)
            return show
        return Preview(clipping, "layer", self.doc.selection)

    # --- «Авто», піпетки, фото ---------------------------------------------------

    def auto(self) -> None:
        self.set_settings(aj.levels_to_curves(self.auto_levels()))
        self._select_preset("custom")

    def apply_eyedropper(self, key: str, color) -> None:
        target = self.eyedropper_targets[key]
        if key == "black":
            aj.curves_set_black(self.settings, color, target)
        elif key == "white":
            aj.curves_set_white(self.settings, color, target)
        else:
            aj.curves_set_gray(self.settings, color)

    def _on_image_toggled(self, on: bool) -> None:
        if on:
            self.set_eyedropper(None)

    def set_eyedropper(self, key) -> None:
        super().set_eyedropper(key)
        if key is not None:
            self.on_image.setChecked(False)

    def _tone(self, color) -> int:
        """Тон точки фото на кривій вибраного каналу."""
        channel = self.graph.channel
        if channel == "rgb":
            return int(round(sum(color) / 3))
        return int(color[("r", "g", "b").index(channel)])

    def image_pressed(self, x, y, modifiers) -> None:
        color = self.sample(x, y)
        if color is None:
            return
        if self.eyedropper is not None:
            super().image_pressed(x, y, modifiers)
            return
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            if modifiers & Qt.KeyboardModifier.ShiftModifier and not self.gray:
                # Shift+Ctrl+клік: точки на кривих кожного каналу
                current = self.graph.channel
                for i, ch in enumerate(("r", "g", "b")):
                    self.graph.channel = ch
                    self.graph.add_point(color[i])
                self.graph.channel = current
                self.graph.update()
            else:
                self.graph.add_point(self._tone(color))
            return
        tone = self._tone(color)
        if self.on_image.isChecked():
            self.graph.add_point(tone)
            point = self.graph.selected_point()
            if point is not None:
                self._drag_tone = (point[0], y, point[1])
        self.graph.marker = tone
        self.graph.update()

    def image_moved(self, x, y, buttons, modifiers) -> None:
        if self._drag_tone is not None and buttons & Qt.MouseButton.LeftButton:
            tone, start_y, start_out = self._drag_tone
            # Вгору — світліше, як у CS5 (1 пікс. екрана ≈ 1 рівень)
            delta = (start_y - y) * self.canvas.zoom
            self.graph.move_selected(tone, int(round(start_out + delta)))
            return
        color = self.sample(x, y)
        self.graph.marker = None if color is None else self._tone(color)
        self.graph.update()

    def image_released(self) -> None:
        self._drag_tone = None

    # --- набори ------------------------------------------------------------------

    def read_preset(self, path: str) -> aj.Curves:
        return aj.load_acv(path)

    def write_preset(self, path: str) -> None:
        aj.save_acv(self.settings, path)
