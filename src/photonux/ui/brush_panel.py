"""Палітри «Пензель» (F5) і «Набори пензлів», як у CS5.

Обидві змінюють пензель вибраного інструмента (пензель, олівець, гумка).
Для інших інструментів вони неактивні, як у CS5.

«Пензель»: ліворуч розділи з прапорцями, праворуч параметри вибраного
розділу, унизу попередній перегляд мазка.
«Набори пензлів»: повзунок «Розмір», список наборів, кнопки й меню палітри.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
from PySide6.QtCore import QCoreApplication, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu,
    QMessageBox, QSlider, QSpinBox, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.brush import MAX_SIZE, BrushSettings, Stroke, brush_tip
from photonux.core.brush_presets import PresetList, load_presets
from photonux.core.document import Background, Document
from photonux.ui.icons import ICON_DIR, icon


def preset_title(name: str) -> str:
    """Стандартні назви перекладаються, власні лишаються як є."""
    return QCoreApplication.translate("BrushPresets", name)


def _gray_image(alpha: np.ndarray) -> QImage:
    """Чорна фарба з прозорістю alpha на білому тлі (як мініатюри CS5)."""
    level = np.clip(np.rint(255.0 * (1.0 - alpha)), 0, 255).astype(np.uint8)
    arr = np.ascontiguousarray(np.stack([level, level, level, np.full_like(level, 255)], -1))
    h, w = level.shape
    return QImage(arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()


def tip_image(settings: BrushSettings, box: int) -> QImage:
    """Мініатюра відбитка в квадраті box × box (великий пензель — зменшено)."""
    size = max(1, min(settings.size, box - 2))
    tip = brush_tip(size, settings.hardness, settings.pencil, settings.angle,
                    settings.roundness)
    alpha = np.zeros((box, box), np.float32)
    o = (box - size) // 2
    alpha[o:o + size, o:o + size] = tip
    return _gray_image(alpha)


def stroke_image(settings: BrushSettings, width: int, height: int) -> QImage:
    """Попередній перегляд: мазок-хвиля поточним пензлем (як унизу палітри «Пензель»)."""
    preview = settings.copy()
    # Розмір зменшено, щоб мазок уміщався, як у CS5
    preview.size = max(1, min(settings.size, height - 8))
    preview.opacity, preview.mode = 1.0, "normal"
    doc = Document.new("preview", width, height, Background.TRANSPARENT)
    stroke = Stroke(doc, 0, (0, 0, 0), preview, seed=7)
    margin = preview.size / 2 + 2
    steps = 60
    for i in range(steps + 1):
        t = i / steps
        x = margin + t * (width - 2 * margin)
        y = height / 2 + math.sin(t * 2 * math.pi) * (height / 2 - margin) * 0.6
        stroke.dab_to(x, y)
    stroke.flush()
    return _gray_image(doc.layers[0].pixels[..., 3].astype(np.float32) / 255.0)


def ask_brush_name(parent, name: str) -> str | None:
    """Вікно «Назва пензля». None — скасовано."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(QCoreApplication.translate("BrushPanel", "Brush Name"))
    edit = QLineEdit(name, dialog)
    edit.selectAll()
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dialog)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form = QFormLayout()
    form.addRow(QCoreApplication.translate("BrushPanel", "Name:"), edit)
    layout = QHBoxLayout(dialog)
    layout.addLayout(form)
    layout.addWidget(buttons)
    return edit.text() if dialog.exec() == QDialog.DialogCode.Accepted else None


def new_brush_name(presets: PresetList) -> str:
    return QCoreApplication.translate("BrushPanel", "Brush %1").replace(
        "%1", str(presets.next_number()))


def file_filter() -> str:
    return QCoreApplication.translate("BrushPanel", "Brushes (*.pnxbrush)")


class SliderRow(QWidget):
    """Підпис, повзунок і поле з числом."""

    value_changed = Signal(int)

    def __init__(self, label: str, minimum: int, maximum: int, suffix: str = "",
                 parent=None) -> None:
        super().__init__(parent)
        self.label = QLabel(label, self)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(minimum, maximum)
        self.spin = QSpinBox(self)
        self.spin.setRange(minimum, maximum)
        self.spin.setSuffix(suffix)
        self.spin.setKeyboardTracking(False)
        self.spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spin.setFixedWidth(60)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(self.label, 0, 0)
        grid.addWidget(self.spin, 0, 1, Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.slider, 1, 0, 1, 2)

    def set_value(self, value: int) -> None:
        for widget in (self.slider, self.spin):
            widget.blockSignals(True)
            widget.setValue(int(value))
            widget.blockSignals(False)

    def _from_slider(self, value: int) -> None:
        self.spin.blockSignals(True)
        self.spin.setValue(value)
        self.spin.blockSignals(False)
        self.value_changed.emit(value)

    def _from_spin(self, value: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)
        self.value_changed.emit(value)


class AngleRoundnessWidget(QWidget):
    """Кружечок з еліпсом відбитка: тягніть — змінюється кут (як у CS5)."""

    angle_changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(64, 64)
        self.angle = 0.0
        self.roundness = 1.0

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(32, 32)
        p.setPen(QPen(QColor("#d4d4d4"), 1))
        p.drawEllipse(c, 28, 28)
        p.translate(c)
        p.rotate(-self.angle)
        p.setBrush(QColor("#d4d4d4"))
        p.drawEllipse(QPointF(0, 0), 26, max(1.0, 26 * self.roundness))
        p.setPen(QPen(QColor("#1e1e1e"), 2))
        p.drawLine(QPointF(0, 0), QPointF(26, 0))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pick(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event)

    def _pick(self, event) -> None:
        pos = event.position()
        angle = math.degrees(math.atan2(-(pos.y() - 32), pos.x() - 32))
        self.angle_changed.emit(int(round(angle)))


# Розділи палітри «Пензель»: ключ, назва, атрибут прапорця (None — без прапорця),
# чи працює (False — видно, але вимкнено: потрібні візерунки й пензлі з картинки)
SECTIONS = [
    ("tip", QT_TRANSLATE_NOOP("BrushPanel", "Brush Tip Shape"), None, True),
    ("shape", QT_TRANSLATE_NOOP("BrushPanel", "Shape Dynamics"), "shape_dynamics", True),
    ("scatter", QT_TRANSLATE_NOOP("BrushPanel", "Scattering"), "scattering", True),
    ("texture", QT_TRANSLATE_NOOP("BrushPanel", "Texture"), None, False),
    ("dual", QT_TRANSLATE_NOOP("BrushPanel", "Dual Brush"), None, False),
    ("color", QT_TRANSLATE_NOOP("BrushPanel", "Color Dynamics"), "color_dynamics", True),
    ("other", QT_TRANSLATE_NOOP("BrushPanel", "Other Dynamics"), "other_dynamics", True),
    ("noise", QT_TRANSLATE_NOOP("BrushPanel", "Noise"), "noise", True),
    ("wet", QT_TRANSLATE_NOOP("BrushPanel", "Wet Edges"), "wet_edges", True),
    ("airbrush", QT_TRANSLATE_NOOP("BrushPanel", "Airbrush"), "airbrush", True),
    ("smoothing", QT_TRANSLATE_NOOP("BrushPanel", "Smoothing"), "smoothing", True),
    ("protect", QT_TRANSLATE_NOOP("BrushPanel", "Protect Texture"), None, False),
]


def _get(settings: BrushSettings, path: str):
    obj = settings
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


def _set(settings: BrushSettings, path: str, value) -> None:
    *parents, last = path.split(".")
    obj = settings
    for part in parents:
        obj = getattr(obj, part)
    setattr(obj, last, value)


class BrushPanel(QWidget):
    """Палітра «Пензель». current — функція, що дає пензель інструмента (або None)."""

    changed = Signal()
    presets_requested = Signal()   # кнопка «Набори пензлів»

    def __init__(self, current: Callable[[], BrushSettings | None], presets: PresetList,
                 parent=None) -> None:
        super().__init__(parent)
        self.current = current
        self.presets = presets
        self.ask_name = lambda name: ask_brush_name(self, name)
        self._refreshing = False
        # прив'язки: (віджет, шлях до параметра, множник для показу)
        self._sliders: list[tuple[SliderRow, str, float]] = []
        self._checks: list[tuple[QCheckBox, str]] = []
        self._combos: list[tuple[QComboBox, str]] = []
        self._spins: list[tuple[QSpinBox, str]] = []

        self.presets_button = QToolButton(self)
        self.presets_button.setText(self.tr("Brush Presets"))
        self.presets_button.clicked.connect(self.presets_requested)
        self.sections = QListWidget(self)
        self.sections.setFixedWidth(150)
        # Прапорці розділів видно й на темній темі
        check = (ICON_DIR / "check.svg").as_posix()
        self.sections.setStyleSheet(
            "QListWidget::indicator { width: 11px; height: 11px; border: 1px solid #8c8c8c;"
            " background: #2e2e2e; }"
            f"QListWidget::indicator:checked {{ image: url({check}); }}"
            "QListWidget::indicator:disabled { border-color: #555555; }")
        self.pages = QStackedWidget(self)
        self._page_index: dict[str, int] = {}
        for key, name, flag, works in SECTIONS:
            item = QListWidgetItem(QCoreApplication.translate("BrushPanel", name))
            item.setData(Qt.ItemDataRole.UserRole, key)
            flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
            if flag is not None or not works:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
                item.setCheckState(Qt.CheckState.Unchecked)
            if not works:
                flags &= ~Qt.ItemFlag.ItemIsEnabled
                item.setToolTip(self.tr("Not available yet: needs patterns and sampled "
                                        "brushes."))
            item.setFlags(flags)
            self.sections.addItem(item)
        self.sections.itemChanged.connect(self._section_checked)
        self.sections.currentRowChanged.connect(self._section_chosen)
        for key, builder in (("tip", self._build_tip), ("shape", self._build_shape),
                             ("scatter", self._build_scatter), ("color", self._build_color),
                             ("other", self._build_other)):
            page = QWidget(self)
            column = QVBoxLayout(page)
            column.setContentsMargins(4, 0, 4, 0)
            builder(page, column)
            column.addStretch(1)
            self._page_index[key] = self.pages.addWidget(page)

        self.preview = QLabel(self)
        self.preview.setFixedHeight(56)
        self.preview.setMinimumWidth(200)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.new_button = QToolButton(self)
        self.new_button.setIcon(icon("square_plus"))
        self.new_button.setAutoRaise(True)
        self.new_button.setToolTip(self.tr("Create new brush"))
        self.new_button.clicked.connect(self.new_preset)

        left = QVBoxLayout()
        left.addWidget(self.presets_button)
        left.addWidget(self.sections, 1)
        top = QHBoxLayout()
        top.addLayout(left)
        top.addWidget(self.pages, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(self.preview, 1)
        bottom.addWidget(self.new_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.addLayout(top, 1)
        layout.addLayout(bottom)
        self.sections.setCurrentRow(0)
        self.refresh()

    # --- побудова сторінок --------------------------------------------------

    def _slider(self, page, column, label: str, path: str, minimum: int, maximum: int,
                suffix: str = "%", scale: float = 100.0) -> SliderRow:
        row = SliderRow(label, minimum, maximum, suffix, page)
        row.value_changed.connect(lambda v, p=path, k=scale: self._edit(p, v / k))
        column.addWidget(row)
        self._sliders.append((row, path, scale))
        return row

    def _check(self, page, layout, label: str, path: str) -> QCheckBox:
        check = QCheckBox(label, page)
        check.toggled.connect(lambda on, p=path: self._edit(p, on))
        layout.addWidget(check)
        self._checks.append((check, path))
        return check

    def _control(self, page, column, path: str, angle: bool = False) -> None:
        """«Керування»: Вимк. / Згасання (з кроками); для кута — за напрямком."""
        row = QHBoxLayout()
        row.addWidget(QLabel(self.tr("Control:"), page))
        combo = QComboBox(page)
        combo.addItem(self.tr("Off"), "off")
        if angle:
            combo.addItem(self.tr("Initial Direction"), "initial_direction")
            combo.addItem(self.tr("Direction"), "direction")
        else:
            combo.addItem(self.tr("Fade"), "fade")
        combo.activated.connect(lambda i, c=combo, p=path: self._edit(p + ".control",
                                                                      c.itemData(i)))
        row.addWidget(combo, 1)
        self._combos.append((combo, path + ".control"))
        if not angle:
            steps = QSpinBox(page)
            steps.setRange(1, 9999)
            steps.setKeyboardTracking(False)
            steps.setToolTip(self.tr("Fade steps"))
            steps.valueChanged.connect(lambda v, p=path: self._edit(p + ".steps", v))
            row.addWidget(steps)
            self._spins.append((steps, path + ".steps"))
        column.addLayout(row)

    def _build_tip(self, page, column) -> None:
        self.tips = QListWidget(page)
        self.tips.setViewMode(QListView.ViewMode.IconMode)
        self.tips.setIconSize(QSize(28, 28))
        self.tips.setMovement(QListView.Movement.Static)
        self.tips.setResizeMode(QListView.ResizeMode.Adjust)
        self.tips.setFixedHeight(84)
        self.tips.itemClicked.connect(self._tip_chosen)
        column.addWidget(self.tips)
        self.size_row = self._slider(page, column, self.tr("Size"), "size", 1, MAX_SIZE,
                                     self.tr(" px"), 1.0)
        flips = QHBoxLayout()
        self._check(page, flips, self.tr("Flip X"), "flip_x")
        self._check(page, flips, self.tr("Flip Y"), "flip_y")
        column.addLayout(flips)
        shape = QHBoxLayout()
        form = QFormLayout()
        self.angle_spin = QSpinBox(page)
        self.angle_spin.setRange(-180, 180)
        self.angle_spin.setSuffix("°")
        self.angle_spin.setKeyboardTracking(False)
        self.angle_spin.valueChanged.connect(lambda v: self._edit("angle", float(v)))
        self._spins.append((self.angle_spin, "angle"))
        self.round_spin = QSpinBox(page)
        self.round_spin.setRange(1, 100)
        self.round_spin.setSuffix("%")
        self.round_spin.setKeyboardTracking(False)
        self.round_spin.valueChanged.connect(lambda v: self._edit("roundness", v / 100))
        form.addRow(self.tr("Angle:"), self.angle_spin)
        form.addRow(self.tr("Roundness:"), self.round_spin)
        shape.addLayout(form)
        self.angle_widget = AngleRoundnessWidget(page)
        self.angle_widget.angle_changed.connect(lambda v: self._edit("angle", float(v)))
        shape.addWidget(self.angle_widget)
        column.addLayout(shape)
        self.hardness_row = self._slider(page, column, self.tr("Hardness"), "hardness", 0, 100)
        spacing = QHBoxLayout()
        self.spacing_check = self._check(page, spacing, self.tr("Spacing"), "spacing_on")
        column.addLayout(spacing)
        self.spacing_row = self._slider(page, column, "", "spacing", 1, 1000)

    def _build_shape(self, page, column) -> None:
        self._slider(page, column, self.tr("Size Jitter"), "size_dynamic.jitter", 0, 100)
        self._control(page, column, "size_dynamic")
        self._slider(page, column, self.tr("Minimum Diameter"), "size_dynamic.minimum", 0, 100)
        self._slider(page, column, self.tr("Angle Jitter"), "angle_dynamic.jitter", 0, 100)
        self._control(page, column, "angle_dynamic", angle=True)
        self._slider(page, column, self.tr("Roundness Jitter"), "roundness_dynamic.jitter",
                     0, 100)
        self._control(page, column, "roundness_dynamic")
        self._slider(page, column, self.tr("Minimum Roundness"), "roundness_dynamic.minimum",
                     0, 100)

    def _build_scatter(self, page, column) -> None:
        self._slider(page, column, self.tr("Scatter"), "scatter", 0, 1000)
        row = QHBoxLayout()
        self._check(page, row, self.tr("Both Axes"), "both_axes")
        column.addLayout(row)
        self._slider(page, column, self.tr("Count"), "count", 1, 16, "", 1.0)
        self._slider(page, column, self.tr("Count Jitter"), "count_jitter", 0, 100)

    def _build_color(self, page, column) -> None:
        self._slider(page, column, self.tr("Foreground/Background Jitter"), "fg_bg_jitter",
                     0, 100)
        self._slider(page, column, self.tr("Hue Jitter"), "hue_jitter", 0, 100)
        self._slider(page, column, self.tr("Saturation Jitter"), "saturation_jitter", 0, 100)
        self._slider(page, column, self.tr("Brightness Jitter"), "brightness_jitter", 0, 100)
        self._slider(page, column, self.tr("Purity"), "purity", -100, 100)

    def _build_other(self, page, column) -> None:
        self._slider(page, column, self.tr("Opacity Jitter"), "opacity_dynamic.jitter", 0, 100)
        self._control(page, column, "opacity_dynamic")
        self._slider(page, column, self.tr("Flow Jitter"), "flow_dynamic.jitter", 0, 100)
        self._control(page, column, "flow_dynamic")

    # --- зміни --------------------------------------------------------------

    def _edit(self, path: str, value) -> None:
        settings = self.current()
        if settings is None or self._refreshing:
            return
        if path == "size":
            value = int(round(value))
        elif path == "count":
            value = int(round(value))
        _set(settings, path, value)
        # Як у CS5: зміна параметра розділу вмикає його прапорець
        section_flag = {"size_dynamic": "shape_dynamics", "angle_dynamic": "shape_dynamics",
                        "roundness_dynamic": "shape_dynamics", "scatter": "scattering",
                        "both_axes": "scattering", "count": "scattering",
                        "count_jitter": "scattering", "fg_bg_jitter": "color_dynamics",
                        "hue_jitter": "color_dynamics", "saturation_jitter": "color_dynamics",
                        "brightness_jitter": "color_dynamics", "purity": "color_dynamics",
                        "opacity_dynamic": "other_dynamics",
                        "flow_dynamic": "other_dynamics"}.get(path.split(".")[0])
        if section_flag:
            setattr(settings, section_flag, True)
        self.refresh()
        self.changed.emit()

    def _section_checked(self, item: QListWidgetItem) -> None:
        if self._refreshing:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        flag = next((f for k, _n, f, _w in SECTIONS if k == key), None)
        if flag is not None:
            self._edit(flag, item.checkState() == Qt.CheckState.Checked)

    def _section_chosen(self, row: int) -> None:
        key = self.sections.item(row).data(Qt.ItemDataRole.UserRole) if row >= 0 else "tip"
        if key in self._page_index:
            self.pages.setCurrentIndex(self._page_index[key])

    def _tip_chosen(self, item: QListWidgetItem) -> None:
        """Відбиток зі списку: беремо його розмір і жорсткість."""
        preset = self.presets[self.tips.row(item)]
        settings = self.current()
        if settings is None:
            return
        settings.size, settings.hardness = preset.settings.size, preset.settings.hardness
        self.refresh()
        self.changed.emit()

    def new_preset(self) -> None:
        settings = self.current()
        if settings is None:
            return
        name = self.ask_name(new_brush_name(self.presets))
        if name is not None:
            self.presets.add(name, settings)

    def show_section(self, key: str) -> None:
        for i in range(self.sections.count()):
            if self.sections.item(i).data(Qt.ItemDataRole.UserRole) == key:
                self.sections.setCurrentRow(i)

    # --- показ ----------------------------------------------------------------

    def refresh_tips(self) -> None:
        self.tips.clear()
        for preset in self.presets.presets:
            item = QListWidgetItem(QIcon(QPixmap.fromImage(tip_image(preset.settings, 28))), "")
            item.setToolTip(f"{preset_title(preset.name)} {preset.settings.size}")
            self.tips.addItem(item)

    def refresh(self) -> None:
        settings = self.current()
        self.setEnabled(settings is not None and not settings.block)
        if self.tips.count() != len(self.presets):
            self.refresh_tips()
        if settings is None:
            self.preview.clear()
            return
        self._refreshing = True
        for row, path, scale in self._sliders:
            row.set_value(round(_get(settings, path) * scale))
        for check, path in self._checks:
            check.blockSignals(True)
            check.setChecked(bool(_get(settings, path)))
            check.blockSignals(False)
        for combo, path in self._combos:
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(_get(settings, path))))
            combo.blockSignals(False)
        for spin, path in self._spins:
            spin.blockSignals(True)
            spin.setValue(int(round(_get(settings, path))))
            spin.blockSignals(False)
        self.round_spin.blockSignals(True)
        self.round_spin.setValue(round(settings.roundness * 100))
        self.round_spin.blockSignals(False)
        self.angle_widget.angle = settings.angle
        self.angle_widget.roundness = settings.roundness
        self.angle_widget.update()
        self.hardness_row.setEnabled(not settings.pencil)
        self.spacing_row.setEnabled(settings.spacing_on)
        self.sections.blockSignals(True)
        for i, (_key, _name, flag, _works) in enumerate(SECTIONS):
            if flag is not None:
                self.sections.item(i).setCheckState(
                    Qt.CheckState.Checked if getattr(settings, flag) else Qt.CheckState.Unchecked)
        self.sections.blockSignals(False)
        self._refreshing = False
        width = max(200, self.preview.width())
        self.preview.setPixmap(QPixmap.fromImage(stroke_image(settings, width, 52)))


# Вигляди «Наборів пензлів»: ключ → (розмір мініатюри, режим)
PRESET_VIEWS = {
    "text_only": (0, "list"),
    "small_thumbnail": (24, "icons"),
    "large_thumbnail": (48, "icons"),
    "small_list": (24, "list"),
    "large_list": (48, "list"),
    "stroke_thumbnail": (24, "stroke"),
}


class BrushPresetsPanel(QWidget):
    """Палітра «Набори пензлів»."""

    changed = Signal()
    brush_panel_requested = Signal()   # кнопка «Показати палітру Пензель»

    def __init__(self, current: Callable[[], BrushSettings | None], presets: PresetList,
                 parent=None) -> None:
        super().__init__(parent)
        self.current = current
        self.presets = presets
        self.view_mode = "large_list"
        self.ask_name = lambda name: ask_brush_name(self, name)
        self.ask_confirm = self._confirm

        self.menu_button = QToolButton(self)
        self.menu_button.setIcon(icon("panel_menu"))
        self.menu_button.setAutoRaise(True)
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setMenu(self._build_menu())
        self.size_row = SliderRow(self.tr("Size:"), 1, MAX_SIZE, self.tr(" px"), self)
        self.size_row.value_changed.connect(self._size_changed)
        self.list = QListWidget(self)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.itemClicked.connect(self._chosen)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        self.toggle_button = QToolButton(self)
        self.toggle_button.setIcon(icon("brush_panel"))
        self.toggle_button.setAutoRaise(True)
        self.toggle_button.setToolTip(self.tr("Toggle the Brush panel"))
        self.toggle_button.clicked.connect(self.brush_panel_requested)
        self.new_button = QToolButton(self)
        self.new_button.setIcon(icon("square_plus"))
        self.new_button.setAutoRaise(True)
        self.new_button.setToolTip(self.tr("Create new brush"))
        self.new_button.clicked.connect(self.new_preset)
        self.trash = QToolButton(self)
        self.trash.setIcon(icon("trash"))
        self.trash.setAutoRaise(True)
        self.trash.setToolTip(self.tr("Delete brush"))
        self.trash.clicked.connect(self.delete_selected)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.size_row, 1)
        top.addWidget(self.menu_button, 0, Qt.AlignmentFlag.AlignTop)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.addWidget(self.toggle_button)
        bottom.addStretch(1)
        bottom.addWidget(self.new_button)
        bottom.addWidget(self.trash)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.addLayout(top)
        layout.addWidget(self.list, 1)
        layout.addLayout(bottom)
        presets.add_listener(self.refresh_list)
        self.set_view(self.view_mode)

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction(self.tr("New Brush Preset..."), self.new_preset)
        menu.addAction(self.tr("Rename Brush..."), self.rename_selected)
        menu.addAction(self.tr("Delete Brush"), self.delete_selected)
        menu.addSeparator()
        names = {"text_only": self.tr("Text Only"),
                 "small_thumbnail": self.tr("Small Thumbnail"),
                 "large_thumbnail": self.tr("Large Thumbnail"),
                 "small_list": self.tr("Small List"), "large_list": self.tr("Large List"),
                 "stroke_thumbnail": self.tr("Stroke Thumbnail")}
        self.view_actions = {}
        for key, name in names.items():
            action = menu.addAction(name, lambda k=key: self.set_view(k))
            action.setCheckable(True)
            self.view_actions[key] = action
        menu.addSeparator()
        menu.addAction(self.tr("Reset Brushes..."), self.reset_presets)
        menu.addAction(self.tr("Load Brushes..."), lambda: self.load_presets(append=True))
        menu.addAction(self.tr("Save Brushes..."), self.save_presets)
        menu.addAction(self.tr("Replace Brushes..."), lambda: self.load_presets(append=False))
        return menu

    def _context_menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        if item is None:
            return
        self.list.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction(self.tr("Rename Brush..."), self.rename_selected)
        menu.addAction(self.tr("Delete Brush"), self.delete_selected)
        menu.exec(self.list.viewport().mapToGlobal(pos))

    def set_view(self, key: str) -> None:
        self.view_mode = key
        for k, action in self.view_actions.items():
            action.setChecked(k == key)
        size, kind = PRESET_VIEWS[key]
        if kind == "icons":
            self.list.setViewMode(QListView.ViewMode.IconMode)
            self.list.setIconSize(QSize(size, size))
            self.list.setGridSize(QSize(size + 12, size + 18))
        else:
            self.list.setViewMode(QListView.ViewMode.ListMode)
            self.list.setGridSize(QSize())
            self.list.setIconSize(QSize(120, size) if kind == "stroke" else QSize(size, size))
        self.list.setMovement(QListView.Movement.Static)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.refresh_list()

    def refresh_list(self) -> None:
        size, kind = PRESET_VIEWS[self.view_mode]
        row = self.list.currentRow()
        self.list.clear()
        for preset in self.presets.presets:
            title = f"{preset_title(preset.name)} {preset.settings.size}"
            if kind == "icons":
                item = QListWidgetItem(QIcon(QPixmap.fromImage(
                    tip_image(preset.settings, size))), str(preset.settings.size))
            elif kind == "stroke":
                item = QListWidgetItem(QIcon(QPixmap.fromImage(
                    stroke_image(preset.settings, 120, size))), title)
            elif size:
                item = QListWidgetItem(QIcon(QPixmap.fromImage(
                    tip_image(preset.settings, size))), title)
            else:
                item = QListWidgetItem(title)
            item.setToolTip(title)
            self.list.addItem(item)
        if 0 <= row < self.list.count():
            self.list.setCurrentRow(row)

    def refresh(self) -> None:
        settings = self.current()
        self.setEnabled(settings is not None and not settings.block)
        if settings is not None:
            self.size_row.set_value(settings.size)

    # --- дії -----------------------------------------------------------------

    def _size_changed(self, value: int) -> None:
        settings = self.current()
        if settings is not None:
            settings.size = value
            self.changed.emit()

    def _chosen(self, item: QListWidgetItem) -> None:
        self.choose(self.list.row(item))

    def choose(self, row: int) -> None:
        """Вибрати набір: його параметри — у пензель інструмента."""
        settings = self.current()
        if settings is None or not 0 <= row < len(self.presets):
            return
        settings.copy_from(self.presets[row].settings)
        self.list.setCurrentRow(row)
        self.refresh()
        self.changed.emit()

    def new_preset(self) -> None:
        settings = self.current()
        if settings is None:
            return
        name = self.ask_name(new_brush_name(self.presets))
        if name is not None:
            self.presets.add(name, settings)

    def rename_selected(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.presets):
            name = self.ask_name(preset_title(self.presets[row].name))
            if name is not None:
                self.presets.rename(row, name)

    def delete_selected(self) -> None:
        row = self.list.currentRow()
        if 0 <= row < len(self.presets):
            self.presets.remove(row)

    def _confirm(self, text: str) -> str:
        box = QMessageBox(QMessageBox.Icon.Question, "Photonux", text, parent=self)
        ok = box.addButton(QMessageBox.StandardButton.Ok)
        append = box.addButton(self.tr("Append"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is ok:
            return "replace"
        if box.clickedButton() is append:
            return "append"
        return "cancel"

    def reset_presets(self) -> None:
        answer = self.ask_confirm(self.tr("Replace current brushes with the default brushes?"))
        if answer != "cancel":
            self.presets.reset(append=(answer == "append"))

    def ask_open_path(self) -> str:
        path, _ = QFileDialog.getOpenFileName(self, self.tr("Load"), "", file_filter())
        return path

    def ask_save_path(self) -> str:
        path, _ = QFileDialog.getSaveFileName(self, self.tr("Save"), "", file_filter())
        if path and not path.endswith(".pnxbrush"):
            path += ".pnxbrush"
        return path

    def load_presets(self, append: bool) -> None:
        path = self.ask_open_path()
        if not path:
            return
        try:
            loaded = load_presets(path)
        except (OSError, ValueError, KeyError, TypeError):
            QMessageBox.warning(self, "Photonux",
                                self.tr("Could not load the brushes because the file is "
                                        "not compatible with this version of Photonux."))
            return
        self.presets.replace_all(loaded, append=append)

    def save_presets(self) -> None:
        path = self.ask_save_path()
        if path:
            self.presets.save(path)
