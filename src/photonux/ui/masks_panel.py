"""Палітра «Маски» («Вікно → Маски»), як у CS5.

Угорі — назва маски й кнопки «Додати маску шару» та «Додати векторну маску»
(векторних масок ще немає). Далі — повзунки «Щільність» і «Розтушовка»,
кнопки «Край маски…», «Колірний діапазон…» (з'являться на окремому етапі)
та «Інвертувати». Унизу — «Завантажити виділення з маски», «Застосувати
маску», «Вимкнути/увімкнути маску» і «Видалити маску».

Повзунки, поки їх тягнуть, лише показують результат; крок історії
записується, коли кнопку миші відпущено (як повзунок непрозорості шару).
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox,
    QToolButton, QVBoxLayout, QWidget,
)

from photonux.core import mask as mk
from photonux.core.selection import SelectCommand
from photonux.ui.icons import icon

MAX_FEATHER = 250.0   # пікселів, як у CS5


class MasksPanel(QWidget):
    """Параметри маски вибраного шару."""

    # Додано або видалено маску (головне вікно оновлює вибір маски й кольори)
    mask_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.canvas = None
        self._before: dict | None = None
        self._updating = False

        self.title = QLabel(self.tr("No Mask Selected"), self)
        self.add_pixel = self._button("layer_mask", self.tr("Add Pixel Mask"))
        self.add_pixel.setObjectName("add_pixel_mask")
        self.add_pixel.clicked.connect(self._add_pixel_mask)
        self.add_vector = self._button("square_plus", self.tr("Add Vector Mask"))
        self.add_vector.setEnabled(False)  # векторних масок ще немає (немає «Пера»)
        top = QHBoxLayout()
        top.addWidget(self.title, 1)
        top.addWidget(self.add_pixel)
        top.addWidget(self.add_vector)

        self.density_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.density_slider.setRange(0, 100)
        self.density = QSpinBox(self)
        self.density.setObjectName("mask_density")
        self.density.setRange(0, 100)
        self.density.setSuffix("%")
        self.density.setKeyboardTracking(False)
        self.feather_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.feather_slider.setRange(0, int(MAX_FEATHER * 10))
        self.feather = QDoubleSpinBox(self)
        self.feather.setObjectName("mask_feather")
        self.feather.setRange(0.0, MAX_FEATHER)
        self.feather.setDecimals(1)
        self.feather.setSuffix(" " + self.tr("px"))
        self.feather.setKeyboardTracking(False)

        self.density_slider.sliderPressed.connect(lambda: self._press("mask_density"))
        self.density_slider.sliderMoved.connect(
            lambda v: self._preview("mask_density", v / 100.0))
        self.density_slider.sliderReleased.connect(lambda: self._release("mask_density"))
        self.density.valueChanged.connect(lambda v: self._typed("mask_density", v / 100.0))
        self.feather_slider.sliderPressed.connect(lambda: self._press("mask_feather"))
        self.feather_slider.sliderMoved.connect(
            lambda v: self._preview("mask_feather", v / 10.0))
        self.feather_slider.sliderReleased.connect(lambda: self._release("mask_feather"))
        self.feather.valueChanged.connect(lambda v: self._typed("mask_feather", float(v)))

        grid = QGridLayout()
        grid.addWidget(QLabel(self.tr("Density:"), self), 0, 0)
        grid.addWidget(self.density_slider, 0, 1)
        grid.addWidget(self.density, 0, 2)
        grid.addWidget(QLabel(self.tr("Feather:"), self), 1, 0)
        grid.addWidget(self.feather_slider, 1, 1)
        grid.addWidget(self.feather, 1, 2)

        self.mask_edge = QPushButton(self.tr("Mask Edge..."), self)
        self.mask_edge.setEnabled(False)     # окремий етап («Уточнити край»)
        self.color_range = QPushButton(self.tr("Color Range..."), self)
        self.color_range.setEnabled(False)   # окремий етап
        self.invert = QPushButton(self.tr("Invert"), self)
        self.invert.setObjectName("mask_invert")
        self.invert.clicked.connect(self._invert)
        refine = QGridLayout()
        refine.addWidget(QLabel(self.tr("Refine:"), self), 0, 0)
        refine.addWidget(self.mask_edge, 0, 1)
        refine.addWidget(self.color_range, 1, 1)
        refine.addWidget(self.invert, 2, 1)

        self.load = self._button("sel_new", self.tr("Load Selection from Mask"))
        self.load.clicked.connect(self._load_selection)
        self.apply = self._button("commit", self.tr("Apply Mask"))
        self.apply.clicked.connect(lambda: self._run(mk.ApplyMaskCommand(), changed=True))
        self.disable = self._button("eye", self.tr("Disable/Enable Mask"))
        self.disable.clicked.connect(self._toggle_enabled)
        self.delete = self._button("trash", self.tr("Delete Mask"))
        self.delete.clicked.connect(lambda: self._run(mk.DeleteMaskCommand(), changed=True))
        bottom = QHBoxLayout()
        bottom.addWidget(self.load)
        bottom.addStretch(1)
        bottom.addWidget(self.apply)
        bottom.addWidget(self.disable)
        bottom.addWidget(self.delete)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addLayout(top)
        layout.addLayout(grid)
        layout.addLayout(refine)
        layout.addStretch(1)
        layout.addLayout(bottom)
        self.setMinimumSize(220, 215)
        self.refresh()

    def _button(self, name: str, tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(icon(name))
        button.setIconSize(QSize(16, 16))
        button.setToolTip(tip)
        return button

    # --- документ ----------------------------------------------------------

    def set_canvas(self, canvas) -> None:
        self.canvas = canvas
        self.refresh()

    def _layer(self):
        if self.canvas is None or not self.canvas.document.layers:
            return None
        doc = self.canvas.document
        return doc.layers[doc.active]

    def _run(self, command, changed: bool = False) -> None:
        if self.canvas is not None:
            self.canvas.history.push(command)
            if changed:
                self.canvas.set_mask_view(None)
                self.mask_changed.emit()

    def refresh(self) -> None:
        """Показати параметри маски вибраного шару."""
        self._updating = True
        layer = self._layer()
        has_mask = layer is not None and layer.mask is not None
        if has_mask:
            self.title.setText(self.tr("Layer Mask"))
        else:
            self.title.setText(self.tr("No Mask Selected"))
        for widget in (self.density_slider, self.density, self.feather_slider, self.feather,
                       self.invert, self.load, self.apply, self.disable, self.delete):
            widget.setEnabled(has_mask)
        self.add_pixel.setEnabled(layer is not None and mk.can_add_mask(self.canvas.document))
        density = layer.mask_density if has_mask else 1.0
        feather = layer.mask_feather if has_mask else 0.0
        self.density_slider.setValue(round(density * 100))
        self.density.setValue(round(density * 100))
        self.feather_slider.setValue(round(feather * 10))
        self.feather.setValue(feather)
        self.apply.setEnabled(has_mask and mk.ApplyMaskCommand.allowed(self.canvas.document))
        self._updating = False

    # --- дії ---------------------------------------------------------------

    def _add_pixel_mask(self) -> None:
        doc = self.canvas.document if self.canvas is not None else None
        if doc is None or not mk.can_add_mask(doc):
            return
        mode = mk.REVEAL_ALL if doc.selection is None else mk.REVEAL_SELECTION
        self._run(mk.AddMaskCommand(mode), changed=True)

    def _invert(self) -> None:
        if self._layer() is not None and self._layer().mask is not None:
            self._run(mk.InvertMaskCommand())

    def _toggle_enabled(self) -> None:
        layer = self._layer()
        if layer is not None and layer.mask is not None:
            doc = self.canvas.document
            self._run(mk.MaskPropsCommand(doc.active, mask_enabled=not layer.mask_enabled))

    def _load_selection(self) -> None:
        layer = self._layer()
        if layer is None or layer.mask is None:
            return
        doc = self.canvas.document
        source = mk.effective_mask(layer) if layer.mask_enabled else layer.mask
        self._run(SelectCommand(mk.LOAD_SELECTION_NAME,
                                mk.selection_from_mask(source, doc.width, doc.height)))

    # --- повзунки ----------------------------------------------------------

    def _press(self, key: str) -> None:
        layer = self._layer()
        if layer is not None and layer.mask is not None:
            self._before = {key: getattr(layer, key)}

    def _preview(self, key: str, value: float) -> None:
        """Поки тягнуть повзунок — лише показ, без кроку історії."""
        layer = self._layer()
        if layer is None or layer.mask is None:
            return
        setattr(layer, key, value)
        layer.touch_mask()
        field = self.density if key == "mask_density" else self.feather
        field.blockSignals(True)
        field.setValue(round(value * 100) if key == "mask_density" else value)
        field.blockSignals(False)
        self.canvas.viewport().update()

    def _release(self, key: str) -> None:
        layer = self._layer()
        before, self._before = self._before, None
        if layer is None or layer.mask is None or before is None:
            return
        value = getattr(layer, key)
        if before[key] != value:
            doc = self.canvas.document
            self._run(mk.MaskPropsCommand(doc.active, before=before, **{key: value}))

    def _typed(self, key: str, value: float) -> None:
        if self._updating:
            return
        layer = self._layer()
        if layer is None or layer.mask is None or getattr(layer, key) == value:
            return
        doc = self.canvas.document
        self._run(mk.MaskPropsCommand(doc.active, **{key: value}))
