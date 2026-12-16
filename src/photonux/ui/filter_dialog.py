"""Вікна фільтрів («Розмиття за Гаусом…», «Контурна різкість…», «Медіана…» тощо)
і «Редагування → Ослабити…», як у CS5.

Вікно фільтра: маленький перегляд (масштаб «−»/«+», перетягування; поки кнопку
миші натиснуто — видно оригінал), «Так», «Скасувати», «Перегляд» (результат
одразу на полотні) і параметри з повзунками в межах CS5.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QRadioButton, QSlider, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core import filters as fl
from photonux.core.adjust import blend_selected
from photonux.core.fade import fade_command
from photonux.ui import app_preferences
from photonux.ui.decimal_spin import DecimalSpinBox
from photonux.ui.tool_options import blend_combo

PREVIEW_SIZE = 200
ZOOMS = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0)
CANVAS_DELAY_MS = 300   # перегляд на полотні — коли користувач на мить зупинився


class ParamField(QWidget):
    """Параметр фільтра: назва, поле, одиниці й повзунок під ними (як у CS5)."""

    value_changed = Signal(float)

    def __init__(self, label: str, low: float, high: float, decimals: int, unit: str,
                 name: str, parent=None) -> None:
        super().__init__(parent)
        self.scale = 10 ** decimals
        self.spin = DecimalSpinBox(self)
        self.spin.setObjectName(name)
        self.spin.setDecimals(decimals)
        self.spin.setRange(low, high)
        self.spin.setSingleStep(1 if decimals == 0 else 0.1)
        self.spin.setKeyboardTracking(False)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(int(round(low * self.scale)), int(round(high * self.scale)))
        self.spin.valueChanged.connect(self._spin_changed)
        self.slider.valueChanged.connect(
            lambda v: self.spin.setValue(v / self.scale))
        top = QHBoxLayout()
        top.addWidget(QLabel(label, self))
        top.addWidget(self.spin)
        top.addWidget(QLabel(unit, self))
        top.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.slider)

    def value(self) -> float:
        return self.spin.value()

    def set_value(self, value: float) -> None:
        self.spin.setValue(value)

    def _spin_changed(self, value: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(value * self.scale)))
        self.slider.blockSignals(False)
        self.value_changed.emit(value)


class PreviewBox(QLabel):
    """Маленький перегляд у вікні фільтра: тягнути — зсув, натиснуто — оригінал."""

    moved = Signal(int, int)      # зсув у пікселях екрана
    pressed_changed = Signal(bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(QSize(PREVIEW_SIZE + 2, PREVIEW_SIZE + 2))
        self.setFrameShape(QLabel.Shape.Box)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._last: QPoint | None = None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._last = event.position().toPoint()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.pressed_changed.emit(True)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._last is None:
            return
        pos = event.position().toPoint()
        delta = pos - self._last
        self._last = pos
        self.moved.emit(delta.x(), delta.y())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._last = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.pressed_changed.emit(False)


def _checker(w: int, h: int) -> np.ndarray:
    """Сіро-біла «шахівниця» під прозорими пікселями (як на полотні)."""
    yy, xx = np.mgrid[0:h, 0:w]
    cells = ((yy // 8 + xx // 8) % 2).astype(bool)
    out = np.full((h, w, 3), 255, np.float32)
    out[cells] = 204
    return out


def to_qimage(data: np.ndarray) -> QImage:
    """RGBA чи сірі пікселі → QImage для перегляду (прозорість — на «шахівниці»)."""
    if data.ndim == 2:
        rgb = np.dstack([data, data, data]).astype(np.uint8)
    else:
        a = data[..., 3:].astype(np.float32) / 255
        rgb = np.rint(data[..., :3] * a + _checker(data.shape[1], data.shape[0]) * (1 - a))
        rgb = rgb.astype(np.uint8)
    rgb = np.ascontiguousarray(rgb)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


class FilterDialog(QDialog):
    """Вікно фільтра з параметрами (key — назва фільтра з core.filters)."""

    def __init__(self, window, canvas, key: str, params: dict | None = None) -> None:
        super().__init__(window)
        self.window_ = window
        self.canvas = canvas
        self.doc = canvas.document
        self.key = key
        self.params = {**fl.default_params(key), **(params or {})}
        self.params.pop("seed", None)
        self.setWindowTitle(self.title())
        self.setModal(True)
        self._applied = None          # крок, уже показаний на полотні («Перегляд»)
        self._applied_params = None
        self._show_original = False

        # Центр маленького перегляду — середина виділення або документа
        if self.doc.selection is not None:
            x, y, w, h = self.doc.selection.bounds()
        else:
            x, y, w, h = 0, 0, self.doc.width, self.doc.height
        self.center = [x + w / 2, y + h / 2]
        self.zoom = 1.0

        self.preview_box = PreviewBox(self)
        self.preview_box.moved.connect(self._pan)
        self.preview_box.pressed_changed.connect(self._press_preview)
        self.zoom_out_button = QToolButton(self)
        self.zoom_out_button.setText("−")
        self.zoom_out_button.clicked.connect(lambda: self._zoom(-1))
        self.zoom_in_button = QToolButton(self)
        self.zoom_in_button.setText("+")
        self.zoom_in_button.clicked.connect(lambda: self._zoom(1))
        self.zoom_label = QLabel(self)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        zoom_row = QHBoxLayout()
        zoom_row.addWidget(self.zoom_out_button)
        zoom_row.addWidget(self.zoom_label, 1)
        zoom_row.addWidget(self.zoom_in_button)

        self.ok_button = QPushButton(self.tr("OK"), self)
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.cancel_button.clicked.connect(self.reject)
        self.preview_check = QCheckBox(self.tr("Preview"), self)
        self.preview_check.setChecked(app_preferences.stored().preview)
        self.preview_check.toggled.connect(lambda _on: self._schedule_canvas())
        buttons = QVBoxLayout()
        buttons.addWidget(self.ok_button)
        buttons.addWidget(self.cancel_button)
        buttons.addSpacing(8)
        buttons.addWidget(self.preview_check)
        buttons.addStretch(1)

        left = QVBoxLayout()
        left.addWidget(self.preview_box, 0, Qt.AlignmentFlag.AlignHCenter)
        left.addLayout(zoom_row)
        top = QHBoxLayout()
        top.addLayout(left)
        top.addLayout(buttons)

        self.fields = QVBoxLayout()
        self.build_fields()
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(self.fields)

        self._canvas_timer = QTimer(self)
        self._canvas_timer.setSingleShot(True)
        self._canvas_timer.setInterval(CANVAS_DELAY_MS)
        self._canvas_timer.timeout.connect(self.update_canvas)
        self._update_zoom_label()

    def title(self) -> str:
        return {
            fl.GAUSSIAN_BLUR: self.tr("Gaussian Blur"),
            fl.UNSHARP_MASK: self.tr("Unsharp Mask"),
            fl.DUST_AND_SCRATCHES: self.tr("Dust & Scratches"),
            fl.MEDIAN: self.tr("Median"),
            fl.ADD_NOISE: self.tr("Add Noise"),
        }[self.key]

    # --- параметри -----------------------------------------------------------------

    def _field(self, key: str, label: str, limits, decimals: int, unit: str) -> ParamField:
        field = ParamField(label, limits[0], limits[1], decimals, unit, key, self)
        field.set_value(self.params[key])
        field.value_changed.connect(lambda v, k=key: self.set_param(k, v))
        self.fields.addWidget(field)
        setattr(self, f"{key}_field", field)
        return field

    def build_fields(self) -> None:
        pixels, levels, percent = self.tr("pixels"), self.tr("levels"), "%"
        if self.key == fl.GAUSSIAN_BLUR:
            self._field("radius", self.tr("Radius:"), fl.GAUSSIAN_RADIUS, 1, pixels)
        elif self.key == fl.UNSHARP_MASK:
            self._field("amount", self.tr("Amount:"), fl.UNSHARP_AMOUNT, 0, percent)
            self._field("radius", self.tr("Radius:"), fl.UNSHARP_RADIUS, 1, pixels)
            self._field("threshold", self.tr("Threshold:"), fl.THRESHOLD, 0, levels)
        elif self.key == fl.MEDIAN:
            self._field("radius", self.tr("Radius:"), fl.MEDIAN_RADIUS, 0, pixels)
        elif self.key == fl.DUST_AND_SCRATCHES:
            self._field("radius", self.tr("Radius:"), fl.MEDIAN_RADIUS, 0, pixels)
            self._field("threshold", self.tr("Threshold:"), fl.THRESHOLD, 0, levels)
        elif self.key == fl.ADD_NOISE:
            self._field("amount", self.tr("Amount:"), fl.NOISE_AMOUNT, 2, percent)
            box = QGridLayout()
            box.addWidget(QLabel(self.tr("Distribution"), self), 0, 0, 1, 2)
            self.uniform = QRadioButton(self.tr("Uniform"), self)
            self.gaussian = QRadioButton(self.tr("Gaussian"), self)
            (self.gaussian if self.params["distribution"] == fl.GAUSSIAN
             else self.uniform).setChecked(True)
            self.uniform.toggled.connect(lambda on: self.set_param(
                "distribution", fl.UNIFORM if on else fl.GAUSSIAN))
            box.addWidget(self.uniform, 1, 0)
            box.addWidget(self.gaussian, 2, 0)
            self.monochromatic = QCheckBox(self.tr("Monochromatic"), self)
            self.monochromatic.setChecked(bool(self.params["monochromatic"]))
            self.monochromatic.toggled.connect(lambda on: self.set_param("monochromatic", on))
            box.addWidget(self.monochromatic, 3, 0)
            self.fields.addLayout(box)
            # Шум випадковий, але той самий, доки вікно відкрите
            self.seed = int(np.random.default_rng().integers(0, 2**31))

    def set_param(self, key: str, value) -> None:
        if isinstance(value, float) and key in ("threshold", "amount") \
                and self.key != fl.ADD_NOISE:
            value = int(round(value))
        if key == "radius" and self.key in (fl.MEDIAN, fl.DUST_AND_SCRATCHES):
            value = int(round(value))
        self.params[key] = value
        self.update_small_preview()
        self._schedule_canvas()

    def result_params(self) -> dict:
        params = dict(self.params)
        if self.key == fl.ADD_NOISE:
            params["seed"] = self.seed
        return params

    # --- маленький перегляд ------------------------------------------------------------

    def _region(self):
        """Прямокутник документа, видимий у маленькому перегляді."""
        size = PREVIEW_SIZE / self.zoom
        w = int(min(self.doc.width, np.ceil(size)))
        h = int(min(self.doc.height, np.ceil(size)))
        x = int(np.clip(round(self.center[0] - w / 2), 0, self.doc.width - w))
        y = int(np.clip(round(self.center[1] - h / 2), 0, self.doc.height - h))
        return x, y, w, h

    def preview_pixels(self, original: bool = False) -> np.ndarray:
        """Пікселі маленького перегляду (до масштабування)."""
        x, y, w, h = self._region()
        source = fl.target_pixels(self.doc)
        if self._applied is not None:
            # На полотні вже показано результат: беремо пікселі «до» з кроку
            source = source.copy()
            c = self._applied
            bh, bw = c.before.shape[:2]
            source[c.y:c.y + bh, c.x:c.x + bw] = c.before
        before = source[y:y + h, x:x + w]
        if original:
            return before
        spec = fl.FILTERS[self.key]
        m = spec.margin(self.params)
        x0, y0 = max(0, x - m), max(0, y - m)
        x1, y1 = min(self.doc.width, x + w + m), min(self.doc.height, y + h + m)
        out = fl.apply_filter(self.key, source[y0:y1, x0:x1], self.result_params())
        out = out[y - y0:y - y0 + h, x - x0:x - x0 + w]
        if self.doc.selection is not None:
            out = blend_selected(before, out, self.doc.selection.crop(x, y, x + w, y + h))
        return out

    def update_small_preview(self) -> None:
        pixmap = QPixmap.fromImage(to_qimage(self.preview_pixels(self._show_original)))
        if self.zoom != 1.0:
            mode = Qt.TransformationMode.FastTransformation if self.zoom > 1 else Qt.TransformationMode.SmoothTransformation
            pixmap = pixmap.scaled(int(pixmap.width() * self.zoom),
                                   int(pixmap.height() * self.zoom), Qt.AspectRatioMode.KeepAspectRatio, mode)
        canvas = QPixmap(PREVIEW_SIZE, PREVIEW_SIZE)
        canvas.fill(QColor(255, 255, 255))
        painter = QPainter(canvas)
        painter.drawPixmap((PREVIEW_SIZE - pixmap.width()) // 2,
                           (PREVIEW_SIZE - pixmap.height()) // 2, pixmap)
        painter.end()
        self.preview_box.setPixmap(canvas)

    def _pan(self, dx: int, dy: int) -> None:
        self.center[0] = float(np.clip(self.center[0] - dx / self.zoom, 0, self.doc.width))
        self.center[1] = float(np.clip(self.center[1] - dy / self.zoom, 0, self.doc.height))
        self.update_small_preview()

    def _press_preview(self, on: bool) -> None:
        self._show_original = on
        self.update_small_preview()

    def _zoom(self, step: int) -> None:
        index = ZOOMS.index(self.zoom) + step
        if 0 <= index < len(ZOOMS):
            self.zoom = ZOOMS[index]
            self._update_zoom_label()
            self.update_small_preview()

    def _update_zoom_label(self) -> None:
        self.zoom_label.setText(f"{round(self.zoom * 100)}%")
        self.zoom_out_button.setEnabled(self.zoom > ZOOMS[0])
        self.zoom_in_button.setEnabled(self.zoom < ZOOMS[-1])

    # --- перегляд на полотні ------------------------------------------------------------

    def _schedule_canvas(self) -> None:
        self._canvas_timer.start()

    def _restore(self) -> None:
        if self._applied is not None:
            self._applied.undo(self.doc)
            self._applied = None
            self._applied_params = None

    def update_canvas(self) -> None:
        """«Перегляд»: показати результат на самому фото (поки без кроку «Історії»)."""
        self._canvas_timer.stop()
        params = self.result_params()
        if not self.preview_check.isChecked():
            self._restore()
        elif self._applied is None or self._applied_params != params:
            from photonux.ui.background import Cancelled
            self._restore()
            try:
                command = self.window_.compute_filter(self.doc, self.key, params)
            except Cancelled:
                # Перегляд на фото надто довгий: вимкнути його, параметри лишити
                self.preview_check.blockSignals(True)
                self.preview_check.setChecked(False)
                self.preview_check.blockSignals(False)
            else:
                if command is not None:
                    command.do(self.doc)
                self._applied, self._applied_params = command, params
        self.canvas.viewport().update()

    # --- запуск і завершення ---------------------------------------------------------

    def start(self) -> None:
        self.update_small_preview()
        self.show()
        self.update_canvas()

    def accept(self) -> None:
        self._canvas_timer.stop()
        params = self.result_params()
        if self._applied is not None and self._applied_params == params:
            command = self._applied
            self._restore()
        else:
            from photonux.ui.background import Cancelled
            self._restore()
            try:
                command = self.window_.compute_filter(self.doc, self.key, params)
            except Cancelled:
                self.canvas.viewport().update()
                return   # вікно фільтра лишається відкритим
        if command is not None:
            self.canvas.history.push(command)
        self.window_.remember_filter(self.key, params)
        self.canvas.viewport().update()
        super().accept()

    def reject(self) -> None:
        self._canvas_timer.stop()
        self._restore()
        self.canvas.viewport().update()
        super().reject()


class FadeDialog(QDialog):
    """«Ослабити…» (Shift+Ctrl+F): непрозорість і режим щойно зробленої дії."""

    def __init__(self, window, canvas) -> None:
        super().__init__(window)
        self.window_ = window
        self.canvas = canvas
        self.doc = canvas.document
        self.setWindowTitle(self.tr("Fade"))
        self.setModal(True)
        self._applied = None

        self.opacity = ParamField(self.tr("Opacity:"), 0, 100, 0, "%", "opacity", self)
        self.opacity.set_value(100)
        self.opacity.value_changed.connect(lambda _v: self.update_canvas())
        self.mode = blend_combo(self, painting=False)
        dissolve = self.mode.findData("dissolve")
        self.mode.model().item(dissolve).setEnabled(True)
        self.mode.currentIndexChanged.connect(lambda _i: self.update_canvas())
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel(self.tr("Mode:"), self))
        mode_row.addWidget(self.mode, 1)
        fields = QVBoxLayout()
        fields.addWidget(self.opacity)
        fields.addLayout(mode_row)
        fields.addStretch(1)

        self.ok_button = QPushButton(self.tr("OK"), self)
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.cancel_button.clicked.connect(self.reject)
        self.preview_check = QCheckBox(self.tr("Preview"), self)
        self.preview_check.setChecked(app_preferences.stored().preview)
        self.preview_check.toggled.connect(lambda _on: self.update_canvas())
        buttons = QVBoxLayout()
        for w in (self.ok_button, self.cancel_button):
            buttons.addWidget(w)
        buttons.addSpacing(8)
        buttons.addWidget(self.preview_check)
        buttons.addStretch(1)
        layout = QHBoxLayout(self)
        layout.addLayout(fields, 1)
        layout.addLayout(buttons)

    def command(self):
        return fade_command(self.canvas.history, self.opacity.value() / 100,
                            self.mode.currentData())

    def _restore(self) -> None:
        if self._applied is not None:
            self._applied.undo(self.doc)
            self._applied = None

    def update_canvas(self) -> None:
        self._restore()
        if self.preview_check.isChecked():
            command = self.command()
            if command is not None:
                command.do(self.doc)
                self._applied = command
        self.canvas.viewport().update()

    def start(self) -> None:
        self.show()

    def accept(self) -> None:
        self._restore()
        command = self.command()
        if command is not None:
            self.canvas.history.push(command)
        self.canvas.viewport().update()
        super().accept()

    def reject(self) -> None:
        self._restore()
        self.canvas.viewport().update()
        super().reject()

