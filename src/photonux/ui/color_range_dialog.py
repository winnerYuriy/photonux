"""Вікно «Колірний діапазон…» (меню «Виділення»), як у CS5.

Зразки беруться піпетками в мініатюрі вікна (Shift — додати, Alt — відняти).
«Перегляд виділення» показує результат поверх фото: відтінки сірого,
чорний чи білий фон або швидка маска.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QRadioButton, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core import select_color as sc
from photonux.ui.filter_dialog import to_qimage
from photonux.ui.icons import icon

THUMB_SIZE = 220      # мініатюра у вікні
OVERLAY_SIZE = 1200   # перегляд на полотні рахується в такому розмірі (більша сторона)

PREVIEW_NONE, PREVIEW_GRAY, PREVIEW_BLACK, PREVIEW_WHITE, PREVIEW_QUICK = (
    "none", "grayscale", "black", "white", "quick_mask")

SAMPLE, ADD, SUBTRACT = "sample", "add", "subtract"


def _downscale(image: np.ndarray, size: int) -> tuple[np.ndarray, float]:
    """Зменшити зображення так, щоб більша сторона була не більша за size."""
    h, w = image.shape[:2]
    k = min(1.0, size / max(w, h))
    if k >= 1.0:
        return image, 1.0
    ys = np.minimum((np.arange(max(1, round(h * k))) / k).astype(int), h - 1)
    xs = np.minimum((np.arange(max(1, round(w * k))) / k).astype(int), w - 1)
    return image[ys][:, xs], k


def _scaled_state(state: sc.ColorRange, k: float) -> sc.ColorRange:
    """Той самий стан для зменшеного зображення (точки зразків — у його координатах)."""
    from dataclasses import replace
    return replace(state, points=[(x * k, y * k) for x, y in state.points])


def overlay_image(mask: np.ndarray, mode: str) -> QImage | None:
    """Плівка «Перегляду виділення» поверх фото (None — без перегляду)."""
    if mode == PREVIEW_NONE:
        return None
    h, w = mask.shape
    out = np.zeros((h, w, 4), np.uint8)
    rest = 255 - mask
    if mode == PREVIEW_GRAY:
        out[..., 0] = out[..., 1] = out[..., 2] = mask
        out[..., 3] = 255
    elif mode == PREVIEW_BLACK:
        out[..., 3] = rest
    elif mode == PREVIEW_WHITE:
        out[..., :3] = 255
        out[..., 3] = rest
    else:   # швидка маска: червона плівка 50 % на невиділеному
        out[..., 0] = 255
        out[..., 3] = rest // 2
    out = np.ascontiguousarray(out)
    return QImage(out.data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()


class Thumbnail(QLabel):
    """Мініатюра, по якій клацають піпетками."""

    clicked = Signal(QPoint, object)   # точка в мініатюрі, модифікатори

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(event.position().toPoint(), event.modifiers())


class ColorRangeDialog(QDialog):
    """«Колірний діапазон». Після «Так» результат — у mask() (0..255, увесь документ)."""

    def __init__(self, canvas, state: sc.ColorRange, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Color Range"))
        self.canvas = canvas
        doc = canvas.document
        self.image = doc.composite()
        self.within = (doc.selection.full_mask(doc.width, doc.height)
                       if doc.selection is not None else None)
        self.state = state
        self.thumb, self.thumb_k = _downscale(self.image, THUMB_SIZE)
        self.small, self.small_k = _downscale(self.image, OVERLAY_SIZE)
        self.tool = SAMPLE

        # «Вибрати»
        self.select = QComboBox(self)
        names = [
            (sc.SAMPLED, self.tr("Sampled Colors")), None,
            (sc.REDS, self.tr("Reds")), (sc.YELLOWS, self.tr("Yellows")),
            (sc.GREENS, self.tr("Greens")), (sc.CYANS, self.tr("Cyans")),
            (sc.BLUES, self.tr("Blues")), (sc.MAGENTAS, self.tr("Magentas")), None,
            (sc.HIGHLIGHTS, self.tr("Highlights")), (sc.MIDTONES, self.tr("Midtones")),
            (sc.SHADOWS, self.tr("Shadows")), None,
            (sc.OUT_OF_GAMUT, self.tr("Out Of Gamut")),
        ]
        for item in names:
            if item is None:
                self.select.insertSeparator(self.select.count())
            else:
                self.select.addItem(item[1], item[0])
        # «За межами гами» потребує перегляду CMYK, якого немає
        self.select.model().item(self.select.count() - 1).setEnabled(False)
        self.select.setCurrentIndex(self.select.findData(state.select))
        self.select.currentIndexChanged.connect(self._select_changed)

        self.localized = QCheckBox(self.tr("Localized Color Clusters"), self)
        self.localized.setChecked(state.localized)
        self.localized.toggled.connect(self._localized_changed)

        self.fuzziness, fuzz_row = self._slider(self.tr("Fuzziness:"), 0, 200, state.fuzziness, "")
        self.fuzziness.valueChanged.connect(self._fuzziness_changed)
        self.range, range_row = self._slider(self.tr("Range:"), 0, 100, state.range_percent, "%")
        self.range.valueChanged.connect(self._range_changed)

        self.preview = Thumbnail(self)
        self.preview.setFixedSize(THUMB_SIZE, THUMB_SIZE)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.clicked.connect(self._thumb_clicked)
        self.show_selection = QRadioButton(self.tr("Selection"), self)
        self.show_image = QRadioButton(self.tr("Image"), self)
        self.show_selection.setChecked(True)
        view_group = QButtonGroup(self)
        for button in (self.show_selection, self.show_image):
            view_group.addButton(button)
            button.toggled.connect(lambda _on: self._refresh_thumb())

        self.canvas_preview = QComboBox(self)
        for key, name in ((PREVIEW_NONE, self.tr("None")), (PREVIEW_GRAY, self.tr("Grayscale")),
                          (PREVIEW_BLACK, self.tr("Black Matte")),
                          (PREVIEW_WHITE, self.tr("White Matte")),
                          (PREVIEW_QUICK, self.tr("Quick Mask"))):
            self.canvas_preview.addItem(name, key)
        self.canvas_preview.currentIndexChanged.connect(lambda _i: self._schedule())

        ok = QPushButton(self.tr("OK"), self)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        cancel = QPushButton(self.tr("Cancel"), self)
        cancel.clicked.connect(self.reject)
        # Файли .axt — закритий формат, тож «Завантажити» і «Зберегти» сірі
        load = QPushButton(self.tr("Load..."), self)
        save = QPushButton(self.tr("Save..."), self)
        load.setEnabled(False)
        save.setEnabled(False)

        self.droppers = {}
        dropper_group = QButtonGroup(self)
        droppers = QHBoxLayout()
        for key, name, tip in ((SAMPLE, "eyedropper", self.tr("Eyedropper Tool")),
                               (ADD, "eyedropper_plus", self.tr("Add to Sample")),
                               (SUBTRACT, "eyedropper_minus", self.tr("Subtract from Sample"))):
            button = QToolButton(self)
            button.setIcon(icon(name))
            button.setCheckable(True)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, k=key: setattr(self, "tool", k))
            dropper_group.addButton(button)
            droppers.addWidget(button)
            self.droppers[key] = button
        self.droppers[SAMPLE].setChecked(True)
        self.invert = QCheckBox(self.tr("Invert"), self)
        self.invert.setChecked(state.invert)
        self.invert.toggled.connect(self._invert_changed)

        left = QVBoxLayout()
        select_row = QHBoxLayout()
        select_row.addWidget(QLabel(self.tr("Select:"), self))
        select_row.addWidget(self.select, 1)
        left.addLayout(select_row)
        left.addWidget(self.localized)
        left.addLayout(fuzz_row)
        left.addLayout(range_row)
        left.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        radios = QHBoxLayout()
        radios.addWidget(self.show_selection)
        radios.addWidget(self.show_image)
        left.addLayout(radios)
        preview_row = QHBoxLayout()
        preview_row.addWidget(QLabel(self.tr("Selection Preview:"), self))
        preview_row.addWidget(self.canvas_preview, 1)
        left.addLayout(preview_row)

        right = QVBoxLayout()
        for button in (ok, cancel, load, save):
            right.addWidget(button)
        right.addSpacing(12)
        right.addLayout(droppers)
        right.addWidget(self.invert)
        right.addStretch(1)

        layout = QHBoxLayout(self)
        layout.addLayout(left, 1)
        layout.addLayout(right)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._update_canvas)
        self._update_enabled()
        self._refresh_thumb()

    def _slider(self, label: str, low: int, high: int, value: int, suffix: str):
        slider = QSlider(Qt.Orientation.Horizontal, self)
        slider.setRange(low, high)
        spin = QSpinBox(self)
        spin.setRange(low, high)
        spin.setSuffix(suffix)
        slider.valueChanged.connect(spin.setValue)
        spin.valueChanged.connect(slider.setValue)
        slider.setValue(value)
        spin.setValue(value)
        grid = QGridLayout()
        grid.addWidget(QLabel(label, self), 0, 0)
        grid.addWidget(spin, 0, 1)
        grid.addWidget(slider, 1, 0, 1, 2)
        spin.slider = slider   # щоб вмикати й вимикати разом
        return spin, grid

    # --- зміни параметрів ----------------------------------------------------------

    def _select_changed(self, _index: int) -> None:
        self.state.select = self.select.currentData()
        self._update_enabled()
        self._changed()

    def _localized_changed(self, on: bool) -> None:
        self.state.localized = on
        self._update_enabled()
        self._changed()

    def _fuzziness_changed(self, value: int) -> None:
        self.state.fuzziness = value
        self._changed()

    def _range_changed(self, value: int) -> None:
        self.state.range_percent = value
        self._changed()

    def _invert_changed(self, on: bool) -> None:
        self.state.invert = on
        self._changed()

    def _update_enabled(self) -> None:
        """Як у CS5: «Розкид», піпетки й кластери — лише для «За зразками»."""
        sampled = self.state.select == sc.SAMPLED
        for spin, on in ((self.fuzziness, sampled),
                         (self.range, sampled and self.state.localized)):
            spin.setEnabled(on)
            spin.slider.setEnabled(on)
        self.localized.setEnabled(sampled)
        for button in self.droppers.values():
            button.setEnabled(sampled)

    def _changed(self) -> None:
        self._refresh_thumb()
        self._schedule()

    # --- піпетки ------------------------------------------------------------------

    def _thumb_clicked(self, point: QPoint, modifiers) -> None:
        if self.state.select != sc.SAMPLED:
            return
        th, tw = self.thumb.shape[:2]
        ox, oy = (THUMB_SIZE - tw) // 2, (THUMB_SIZE - th) // 2
        tx, ty = point.x() - ox, point.y() - oy
        if not (0 <= tx < tw and 0 <= ty < th):
            return
        h, w = self.image.shape[:2]
        x = min(int(tx / self.thumb_k), w - 1)
        y = min(int(ty / self.thumb_k), h - 1)
        self.sample_at(x, y, modifiers)

    def sample_at(self, x: int, y: int, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        """Піпетка в точці документа: Shift — додати, Alt — відняти (як у CS5)."""
        tool = self.tool
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            tool = ADD
        elif modifiers & Qt.KeyboardModifier.AltModifier:
            tool = SUBTRACT
        color = self.image[y, x]
        if tool == SAMPLE:
            self.state.sample(color, (x, y))
        elif tool == ADD:
            self.state.add(color, (x, y))
        else:
            self.state.subtract(color)
        self._changed()

    # --- перегляд -----------------------------------------------------------------

    def _mask_for(self, image: np.ndarray, k: float) -> np.ndarray:
        mask = sc.color_range_mask(image, _scaled_state(self.state, k))
        if self.within is not None:
            # Як у CS5: з наявним виділенням діапазон шукається лише в ньому
            within, _ = _downscale(self.within, max(image.shape[:2]))
            within = within[:image.shape[0], :image.shape[1]]
            mask = np.minimum(mask, within)
        return mask

    def _refresh_thumb(self) -> None:
        if self.show_image.isChecked():
            data = self.thumb
        else:
            data = self._mask_for(self.thumb, self.thumb_k)
        self.preview.setPixmap(QPixmap.fromImage(to_qimage(data)))

    def _schedule(self) -> None:
        self._timer.start()

    def _update_canvas(self) -> None:
        mode = self.canvas_preview.currentData()
        image = None
        if mode != PREVIEW_NONE:
            image = overlay_image(self._mask_for(self.small, self.small_k), mode)
        self.canvas.preview_overlay = image
        self.canvas.viewport().update()

    def _clear_canvas(self) -> None:
        self._timer.stop()
        self.canvas.preview_overlay = None
        self.canvas.viewport().update()

    def mask(self) -> np.ndarray:
        """Маска на весь документ за поточними параметрами."""
        return self._mask_for(self.image, 1.0)

    def done(self, result: int) -> None:
        self._clear_canvas()
        super().done(result)
