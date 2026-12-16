"""Діалоги «Розмір зображення» (Alt+Ctrl+I) і «Розмір полотна» (Alt+Ctrl+C), як у CS5."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QToolButton, QVBoxLayout,
    QWidget,
)

from photonux.core.i18n import QT_TRANSLATE_NOOP, fill
from photonux.core import resize as rs
from photonux.ui import app_preferences
from photonux.ui.decimal_spin import DecimalSpinBox

# Одиниці розміру документа: ключ → (назва, пікселів на одиницю при res пікс./дюйм)
LENGTH_UNITS = {
    "percent": (QT_TRANSLATE_NOOP("Units", "percent"), None),
    "px": (QT_TRANSLATE_NOOP("Units", "pixels"), lambda res: 1.0),
    "in": (QT_TRANSLATE_NOOP("Units", "inches"), lambda res: res),
    "cm": (QT_TRANSLATE_NOOP("Units", "cm"), lambda res: res / 2.54),
    "mm": (QT_TRANSLATE_NOOP("Units", "mm"), lambda res: res / 25.4),
    "pt": (QT_TRANSLATE_NOOP("Units", "points"), lambda res: res / 72),
    "pica": (QT_TRANSLATE_NOOP("Units", "picas"), lambda res: res / 6),
}
RES_UNITS = {"ppi": QT_TRANSLATE_NOOP("Units", "pixels/inch"),
             "ppcm": QT_TRANSLATE_NOOP("Units", "pixels/cm")}


def megabytes(w: float, h: float) -> str:
    """Скільки займає зображення RGB 8 біт (як у CS5: «34,3M»)."""
    size = w * h * 3 / (1024 * 1024)
    if size < 1:
        return QApplication.translate("ImageSizeDialog", "%1K").replace(
            "%1", f"{w * h * 3 / 1024:.0f}")
    return QApplication.translate("ImageSizeDialog", "%1M").replace(
        "%1", f"{size:.1f}".replace(".", ","))


def unit_combo(parent: QWidget, keys: list[str], name: str) -> QComboBox:
    combo = QComboBox(parent)
    combo.setObjectName(name)
    for key in keys:
        combo.addItem(QApplication.translate("Units", LENGTH_UNITS[key][0]), key)
    return combo


def value_spin(parent: QWidget, name: str) -> QDoubleSpinBox:
    spin = DecimalSpinBox(parent)
    spin.setObjectName(name)
    spin.setRange(0, 300000)
    spin.setKeyboardTracking(False)
    spin.setMinimumWidth(90)
    return spin


class ImageSizeDialog(QDialog):
    """«Розмірність у пікселях», «Розмір документа», «Зберігати пропорції»,
    «Інтерполяція»."""

    def __init__(self, doc, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Image Size"))
        self.doc = doc
        self.orig_w, self.orig_h = doc.width, doc.height
        self.w_px, self.h_px = float(doc.width), float(doc.height)
        self.resolution = float(doc.resolution)
        self._updating = False

        self.pixel_box = QGroupBox(self)
        self.px_width = value_spin(self, "px_width")
        self.px_height = value_spin(self, "px_height")
        self.px_width_unit = unit_combo(self, ["px", "percent"], "px_width_unit")
        self.px_height_unit = unit_combo(self, ["px", "percent"], "px_height_unit")
        grid = QGridLayout(self.pixel_box)
        grid.addWidget(QLabel(self.tr("Width:"), self), 0, 0)
        grid.addWidget(self.px_width, 0, 1)
        grid.addWidget(self.px_width_unit, 0, 2)
        grid.addWidget(QLabel(self.tr("Height:"), self), 1, 0)
        grid.addWidget(self.px_height, 1, 1)
        grid.addWidget(self.px_height_unit, 1, 2)
        self.px_link = QLabel("⛓", self)
        grid.addWidget(self.px_link, 0, 3, 2, 1)

        doc_box = QGroupBox(self.tr("Document Size:"), self)
        self.doc_width = value_spin(self, "doc_width")
        self.doc_height = value_spin(self, "doc_height")
        self.doc_res = value_spin(self, "doc_resolution")
        units = ["percent", "in", "cm", "mm", "pt", "pica"]
        self.doc_width_unit = unit_combo(self, units, "doc_width_unit")
        self.doc_height_unit = unit_combo(self, units, "doc_height_unit")
        self.res_unit = QComboBox(self)
        self.res_unit.setObjectName("res_unit")
        for key, name in RES_UNITS.items():
            self.res_unit.addItem(QApplication.translate("Units", name), key)
        for combo in (self.doc_width_unit, self.doc_height_unit):
            combo.setCurrentIndex(combo.findData("cm"))
        grid = QGridLayout(doc_box)
        grid.addWidget(QLabel(self.tr("Width:"), self), 0, 0)
        grid.addWidget(self.doc_width, 0, 1)
        grid.addWidget(self.doc_width_unit, 0, 2)
        grid.addWidget(QLabel(self.tr("Height:"), self), 1, 0)
        grid.addWidget(self.doc_height, 1, 1)
        grid.addWidget(self.doc_height_unit, 1, 2)
        grid.addWidget(QLabel(self.tr("Resolution:"), self), 2, 0)
        grid.addWidget(self.doc_res, 2, 1)
        grid.addWidget(self.res_unit, 2, 2)
        self.doc_link = QLabel("⛓", self)
        grid.addWidget(self.doc_link, 0, 3, 2, 1)

        self.scale_styles = QCheckBox(self.tr("Scale Styles"), self)
        self.scale_styles.setObjectName("scale_styles")
        self.scale_styles.setChecked(True)
        self.constrain = QCheckBox(self.tr("Constrain Proportions"), self)
        self.constrain.setObjectName("constrain")
        self.constrain.setChecked(True)
        self.resample = QCheckBox(self.tr("Resample Image:"), self)
        self.resample.setObjectName("resample")
        self.resample.setChecked(True)
        self.method = QComboBox(self)
        self.method.setObjectName("method")
        for key, name in rs.METHODS:
            self.method.addItem(QApplication.translate("Resize", name), key)
        # Типовий метод — «Інтерполяція зображення» з «Налаштувань», як у CS5
        method = self.method.findData(app_preferences.stored().interpolation)
        self.method.setCurrentIndex(method if method >= 0 else self.method.findData(rs.BICUBIC))

        for spin in (self.px_width, self.px_height, self.doc_width, self.doc_height, self.doc_res):
            spin.valueChanged.connect(lambda _v, s=spin: self._edited(s))
        for combo in (self.px_width_unit, self.px_height_unit, self.doc_width_unit,
                      self.doc_height_unit, self.res_unit):
            combo.currentIndexChanged.connect(lambda _i, c=combo: self._unit_changed(c))
        self.constrain.toggled.connect(lambda _on: self._show())
        self.resample.toggled.connect(self._resample_toggled)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
                                   Qt.Orientation.Vertical, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        left = QVBoxLayout()
        left.addWidget(self.pixel_box)
        left.addWidget(doc_box)
        left.addWidget(self.scale_styles)
        left.addWidget(self.constrain)
        row = QHBoxLayout()
        row.addWidget(self.resample)
        left.addLayout(row)
        left.addWidget(self.method)
        layout = QHBoxLayout(self)
        layout.addLayout(left, 1)
        layout.addWidget(buttons)
        self._show()

    # --- перерахунок одиниць ---------------------------------------------------------

    def _ppi(self) -> float:
        return self.resolution

    def _length(self, px: float, unit: str, orig_px: float) -> float:
        if unit == "percent":
            return px / orig_px * 100
        return px / LENGTH_UNITS[unit][1](self._ppi())

    def _pixels(self, value: float, unit: str, orig_px: float) -> float:
        if unit == "percent":
            return value * orig_px / 100
        return value * LENGTH_UNITS[unit][1](self._ppi())

    def _show(self) -> None:
        self._updating = True
        wu, hu = self.px_width_unit.currentData(), self.px_height_unit.currentData()
        for spin, unit in ((self.px_width, wu), (self.px_height, hu)):
            spin.setDecimals(0 if unit == "px" else 2)
        self.px_width.setValue(self._length(self.w_px, wu, self.orig_w) if wu == "percent"
                               else round(self.w_px))
        self.px_height.setValue(self._length(self.h_px, hu, self.orig_h) if hu == "percent"
                                else round(self.h_px))
        for spin, combo, px, orig in ((self.doc_width, self.doc_width_unit, self.w_px,
                                       self.orig_w),
                                      (self.doc_height, self.doc_height_unit, self.h_px,
                                       self.orig_h)):
            spin.setDecimals(2)
            spin.setValue(self._length(px, combo.currentData(), orig))
        res = self.resolution if self.res_unit.currentData() == "ppi" else self.resolution / 2.54
        self.doc_res.setDecimals(3 if self.res_unit.currentData() == "ppcm" else 2)
        self.doc_res.setValue(res)
        resample = self.resample.isChecked()
        self.px_width.setEnabled(resample)
        self.px_height.setEnabled(resample)
        self.px_width_unit.setEnabled(resample)
        self.px_height_unit.setEnabled(resample)
        self.method.setEnabled(resample)
        self.constrain.setEnabled(resample)
        # Як у CS5: «Масштабувати стилі» — лише зі збереженням пропорцій
        self.scale_styles.setEnabled(resample and self.constrain.isChecked())
        linked = self.constrain.isChecked() or not resample
        self.px_link.setVisible(linked and resample)
        self.doc_link.setVisible(linked)
        new = megabytes(round(self.w_px), round(self.h_px))
        old = megabytes(self.orig_w, self.orig_h)
        if (round(self.w_px), round(self.h_px)) == (self.orig_w, self.orig_h):
            self.pixel_box.setTitle(self.tr("Pixel Dimensions: %1").replace("%1", new))
        else:
            self.pixel_box.setTitle(fill(self.tr("Pixel Dimensions: %1 (was %2)"), new, old))
        self._updating = False

    def _unit_changed(self, combo: QComboBox) -> None:
        if self._updating:
            return
        # Як у CS5: одиниця ширини й висоти міняються разом
        pairs = {self.px_width_unit: self.px_height_unit, self.px_height_unit: self.px_width_unit,
                 self.doc_width_unit: self.doc_height_unit,
                 self.doc_height_unit: self.doc_width_unit}
        other = pairs.get(combo)
        if other is not None and (combo.currentData() == "percent"
                                  or other.currentData() == "percent"):
            other.blockSignals(True)
            other.setCurrentIndex(other.findData(combo.currentData()))
            other.blockSignals(False)
        self._show()

    def _edited(self, spin: QDoubleSpinBox) -> None:
        if self._updating:
            return
        resample = self.resample.isChecked()
        ratio = self.orig_h / self.orig_w
        linked = self.constrain.isChecked() or not resample
        if spin is self.doc_res:
            value = spin.value()
            new_res = value if self.res_unit.currentData() == "ppi" else value * 2.54
            if new_res <= 0:
                return
            if resample:
                # Розмір документа той самий — змінюється кількість пікселів
                self.w_px *= new_res / self.resolution
                self.h_px *= new_res / self.resolution
            self.resolution = new_res
        elif spin in (self.px_width, self.px_height):
            unit = (self.px_width_unit if spin is self.px_width else self.px_height_unit)
            orig = self.orig_w if spin is self.px_width else self.orig_h
            px = self._pixels(spin.value(), unit.currentData(), orig)
            if spin is self.px_width:
                self.w_px = px
                if linked:
                    self.h_px = px * ratio
            else:
                self.h_px = px
                if linked:
                    self.w_px = px / ratio
        else:
            unit = (self.doc_width_unit if spin is self.doc_width else self.doc_height_unit)
            orig = self.orig_w if spin is self.doc_width else self.orig_h
            if resample:
                px = self._pixels(spin.value(), unit.currentData(), orig)
                if spin is self.doc_width:
                    self.w_px = px
                    if linked:
                        self.h_px = px * ratio
                else:
                    self.h_px = px
                    if linked:
                        self.w_px = px / ratio
            else:
                # Без перерахунку пікселі ті самі — змінюється роздільна здатність
                current = self.w_px if spin is self.doc_width else self.h_px
                if unit.currentData() == "percent":
                    factor = spin.value() / 100
                    self.resolution = self.doc.resolution / max(factor, 1e-6)
                else:
                    per = LENGTH_UNITS[unit.currentData()][1](1.0)  # пікселів на одиницю при 1 ppi
                    self.resolution = current / max(spin.value() * per, 1e-6)
        self._show()

    def _resample_toggled(self, on: bool) -> None:
        if not on:
            # Без перерахунку пікселі лишаються як були
            self.w_px, self.h_px = float(self.orig_w), float(self.orig_h)
        self._show()

    # --- результат ------------------------------------------------------------------

    def command(self) -> rs.ImageSizeCommand | None:
        w, h = max(1, round(self.w_px)), max(1, round(self.h_px))
        if (w, h) == (self.orig_w, self.orig_h) and self.resolution == self.doc.resolution:
            return None
        return rs.ImageSizeCommand(w, h, self.resolution, self.method.currentData(),
                                   self.scale_styles.isChecked()
                                   and self.scale_styles.isEnabled())


EXTENSION_COLORS = [
    ("foreground", QT_TRANSLATE_NOOP("CanvasSizeDialog", "Foreground")),
    ("background", QT_TRANSLATE_NOOP("CanvasSizeDialog", "Background")),
    ("white", QT_TRANSLATE_NOOP("CanvasSizeDialog", "White")),
    ("black", QT_TRANSLATE_NOOP("CanvasSizeDialog", "Black")),
    ("gray", QT_TRANSLATE_NOOP("CanvasSizeDialog", "Gray")),
    ("other", QT_TRANSLATE_NOOP("CanvasSizeDialog", "Other...")),
]


class CanvasSizeDialog(QDialog):
    """«Поточний розмір», «Новий розмір», «Відносно», «Прив'язка»,
    «Колір розширення полотна»."""

    def __init__(self, doc, colors, ask_color, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Canvas Size"))
        self.doc = doc
        self.colors = colors
        self.ask_color = ask_color
        self.anchor = rs.CENTER
        self.other_color = (255, 255, 255)
        self.new_w, self.new_h = float(doc.width), float(doc.height)
        self._updating = False

        current = QGroupBox(self.tr("Current Size: %1").replace(
            "%1", megabytes(doc.width, doc.height)), self)
        self.unit = unit_combo(self, ["px", "in", "cm", "mm", "pt", "pica", "percent"],
                               "canvas_unit")
        self.unit.setCurrentIndex(self.unit.findData("cm"))
        self.current_w = QLabel(self)
        self.current_h = QLabel(self)
        grid = QGridLayout(current)
        grid.addWidget(QLabel(self.tr("Width:"), self), 0, 0)
        grid.addWidget(self.current_w, 0, 1)
        grid.addWidget(QLabel(self.tr("Height:"), self), 1, 0)
        grid.addWidget(self.current_h, 1, 1)

        self.new_box = QGroupBox(self)
        self.width = value_spin(self, "canvas_width")
        self.height = value_spin(self, "canvas_height")
        self.width.setMinimum(-300000)
        self.height.setMinimum(-300000)
        self.height_unit = QLabel(self)
        self.relative = QCheckBox(self.tr("Relative"), self)
        self.relative.setObjectName("relative")
        self.anchor_buttons: dict[tuple[int, int], QToolButton] = {}
        # Сітка 3×3 фіксованого розміру, кожна клітинка має рамку (як у CS5)
        anchor_box = QWidget(self)
        anchor_grid = QGridLayout(anchor_box)
        anchor_grid.setContentsMargins(0, 0, 0, 0)
        anchor_grid.setSpacing(1)
        for row in range(3):
            for col in range(3):
                b = QToolButton(self)
                b.setObjectName(f"anchor_{col}_{row}")
                b.setFixedSize(24, 24)
                b.setStyleSheet("QToolButton { border: 1px solid #666; }")
                b.clicked.connect(lambda _=False, c=col, r=row: self.set_anchor((c, r)))
                self.anchor_buttons[(col, row)] = b
                anchor_grid.addWidget(b, row, col)
        grid = QGridLayout(self.new_box)
        grid.addWidget(QLabel(self.tr("Width:"), self), 0, 0)
        grid.addWidget(self.width, 0, 1)
        grid.addWidget(self.unit, 0, 2)
        grid.addWidget(QLabel(self.tr("Height:"), self), 1, 0)
        grid.addWidget(self.height, 1, 1)
        grid.addWidget(self.height_unit, 1, 2)
        grid.addWidget(self.relative, 2, 1, 1, 2)
        grid.addWidget(QLabel(self.tr("Anchor:"), self), 3, 0)
        grid.addWidget(anchor_box, 3, 1, 1, 2, Qt.AlignmentFlag.AlignLeft)

        self.extension = QComboBox(self)
        self.extension.setObjectName("extension")
        for key, name in EXTENSION_COLORS:
            self.extension.addItem(QApplication.translate("CanvasSizeDialog", name), key)
        self.extension.setCurrentIndex(self.extension.findData("background"))
        self.swatch = QPushButton(self)
        self.swatch.setFixedSize(24, 20)
        self.swatch.clicked.connect(self._pick_other)
        self.extension.activated.connect(self._extension_chosen)
        has_background = any(layer.is_background for layer in doc.layers)
        self.extension.setEnabled(has_background)
        self.swatch.setEnabled(has_background)
        ext_row = QHBoxLayout()
        self.extension_label = QLabel(self.tr("Canvas extension color:"), self)
        ext_row.addWidget(self.extension_label)
        ext_row.addWidget(self.extension, 1)
        ext_row.addWidget(self.swatch)

        self.width.valueChanged.connect(lambda _v: self._edited())
        self.height.valueChanged.connect(lambda _v: self._edited())
        self.unit.currentIndexChanged.connect(lambda _i: self._show())
        self.relative.toggled.connect(lambda _on: self._show())

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
                                   Qt.Orientation.Vertical, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        left = QVBoxLayout()
        left.addWidget(current)
        left.addWidget(self.new_box)
        left.addLayout(ext_row)
        layout = QHBoxLayout(self)
        layout.addLayout(left, 1)
        layout.addWidget(buttons)
        self.set_anchor(rs.CENTER)
        self._show_swatch()
        self._show()

    # --- одиниці --------------------------------------------------------------------

    def _per_unit(self) -> float | None:
        factory = LENGTH_UNITS[self.unit.currentData()][1]
        return None if factory is None else factory(self.doc.resolution)

    def _to_unit(self, px: float, orig: int) -> float:
        per = self._per_unit()
        return px / orig * 100 if per is None else px / per

    def _to_px(self, value: float, orig: int) -> float:
        per = self._per_unit()
        return value * orig / 100 if per is None else value * per

    def _show(self) -> None:
        self._updating = True
        unit = self.unit.currentData()
        decimals = 0 if unit == "px" else 2
        name = self.unit.currentText()
        self.height_unit.setText(name)
        self.current_w.setText(f"{self._to_unit(self.doc.width, self.doc.width):.{decimals}f} "
                               f"{name}")
        self.current_h.setText(f"{self._to_unit(self.doc.height, self.doc.height):.{decimals}f}"
                               f" {name}")
        for spin, px, orig in ((self.width, self.new_w, self.doc.width),
                               (self.height, self.new_h, self.doc.height)):
            spin.setDecimals(decimals)
            if self.relative.isChecked():
                delta = px - orig
                spin.setValue(self._to_unit(delta, orig))
            else:
                spin.setValue(self._to_unit(px, orig))
        self.new_box.setTitle(self.tr("New Size: %1").replace(
            "%1", megabytes(max(1, round(self.new_w)), max(1, round(self.new_h)))))
        self._updating = False

    def _edited(self) -> None:
        if self._updating:
            return
        unit = self.unit.currentData()
        w, h = self.width.value(), self.height.value()
        if self.relative.isChecked():
            if unit == "percent":
                self.new_w = self.doc.width * (1 + w / 100)
                self.new_h = self.doc.height * (1 + h / 100)
            else:
                self.new_w = self.doc.width + self._to_px(w, self.doc.width)
                self.new_h = self.doc.height + self._to_px(h, self.doc.height)
        else:
            self.new_w = self._to_px(w, self.doc.width)
            self.new_h = self._to_px(h, self.doc.height)
        self.new_box.setTitle(self.tr("New Size: %1").replace(
            "%1", megabytes(max(1, round(self.new_w)), max(1, round(self.new_h)))))

    # --- прив'язка й колір ---------------------------------------------------------

    def set_anchor(self, anchor: tuple[int, int]) -> None:
        """Стрілки навколо вибраної клітинки показують, куди росте полотно."""
        self.anchor = anchor
        arrows = {(-1, -1): "↖", (0, -1): "↑", (1, -1): "↗", (-1, 0): "←", (1, 0): "→",
                  (-1, 1): "↙", (0, 1): "↓", (1, 1): "↘"}
        for (col, row), b in self.anchor_buttons.items():
            d = (col - anchor[0], row - anchor[1])
            b.setText("●" if d == (0, 0) else arrows.get(d, ""))

    def _extension_chosen(self, index: int) -> None:
        if self.extension.itemData(index) == "other":
            self._pick_other()
        self._show_swatch()

    def _pick_other(self) -> None:
        color = self.ask_color(self.extension_color())
        if color is not None:
            self.other_color = tuple(int(v) for v in color[:3])
            self.extension.setCurrentIndex(self.extension.findData("other"))
        self._show_swatch()

    def extension_color(self) -> tuple[int, int, int]:
        key = self.extension.currentData()
        return {"foreground": tuple(self.colors.foreground),
                "background": tuple(self.colors.background),
                "white": (255, 255, 255), "black": (0, 0, 0), "gray": (128, 128, 128),
                "other": self.other_color}[key]

    def _show_swatch(self) -> None:
        self.swatch.setStyleSheet("background-color: %s; border: 1px solid #222;"
                                  % QColor(*self.extension_color()).name())

    # --- результат ------------------------------------------------------------------

    def new_size(self) -> tuple[int, int]:
        return max(0, round(self.new_w)), max(0, round(self.new_h))

    def command(self) -> rs.CanvasSizeCommand | None:
        w, h = self.new_size()
        if not rs.can_resize_canvas(self.doc, w, h):
            return None
        return rs.CanvasSizeCommand(w, h, self.anchor, self.extension_color())

    def accept(self) -> None:
        w, h = self.new_size()
        if (w < self.doc.width or h < self.doc.height) and not self.confirm_clip():
            return
        super().accept()

    def confirm_clip(self) -> bool:
        """Як у CS5: попередити, що полотно стане меншим і частину буде обрізано."""
        answer = QMessageBox.question(
            self, "Photonux",
            self.tr("The new canvas size is smaller than the current canvas size; "
                    "some clipping will occur."),
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        return answer == QMessageBox.StandardButton.Ok
