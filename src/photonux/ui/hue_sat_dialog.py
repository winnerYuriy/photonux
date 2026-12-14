"""Діалог «Відтінок/насиченість» (Ctrl+U), як у CS5.

«Редагувати»: «Усі» або діапазон кольорів (Alt+2…8). Повзунки «Колірний
тон», «Насиченість», «Яскравість». Унизу — дві смуги кольорів (до і після)
і, для діапазону, чотири повзунки його меж. Піпетки: вибрати діапазон за
кольором на фото, «Додати до зразка», «Відняти від зразка». Інструмент
«Коригування на зображенні»: клік вибирає діапазон кольору під курсором,
потягніть вліво/вправо — насиченість, з Ctrl — колірний тон.
«Тонування» — один тон і насиченість для всього.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainter, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from photonux.core import adjust as aj
from photonux.core import hue_sat as hs
from photonux.core.render import Preview
from photonux.ui.adjust_dialog import AdjustDialog
from photonux.ui.brightness_dialog import SliderField
from photonux.ui.icons import icon

PAD = 6


def _hue_color(hue: float) -> QColor:
    return QColor.fromHsvF((hue % 360) / 360, 1.0, 1.0)


class HueRangeBar(QWidget):
    """Дві смуги кольорів (до й після зсуву тону) і повзунки меж діапазону."""

    range_changed = Signal(object)   # новий HueRange

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.shift = 0                         # зсув «Колірного тону»
        self.range: hs.HueRange | None = None
        self._drag: int | None = None
        self.setMinimumWidth(240 + 2 * PAD)  # вужча — для палітри «Коригування»
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _x(self, hue: float) -> float:
        return PAD + (hue % 360) / 360 * (self.width() - 2 * PAD)

    def _hue(self, x: float) -> float:
        return float(np.clip((x - PAD) / (self.width() - 2 * PAD), 0, 1) * 360)

    def _values(self) -> list[float]:
        r = self.range
        return [r.a, r.b, r.c, r.d]

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.range is None:
            return
        x = event.position().x()
        values = self._values()
        best = min(range(4), key=lambda i: abs(self._x(values[i]) - x))
        if abs(self._x(values[best]) - x) <= 8:
            self._drag = best

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is None or self.range is None:
            return
        values = self._values()
        values[self._drag] = round(self._hue(event.position().x()))
        self.range = hs.HueRange(*values)
        self.range_changed.emit(self.range)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None

    def _spectrum(self, p: QPainter, rect: QRectF, shift: float) -> None:
        g = QLinearGradient(rect.topLeft(), rect.topRight())
        for i in range(13):
            g.setColorAt(i / 12, _hue_color(i * 30 + shift))
        p.fillRect(rect, g)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        w = self.width() - 2 * PAD
        top = QRectF(PAD, 4, w, 14)
        bottom = QRectF(PAD, 44, w, 14)
        self._spectrum(p, top, 0)
        self._spectrum(p, bottom, self.shift)
        if self.range is not None:
            a, b, c, d = self._values()
            p.setPen(Qt.PenStyle.NoPen)
            band = QRectF(PAD, 24, w, 14)
            # Повна дія — темно-сіра смуга, переходи — світліші
            for x0, x1, color in ((a, b, QColor(150, 150, 150)), (b, c, QColor(90, 90, 90)),
                                  (c, d, QColor(150, 150, 150))):
                span = (x1 - x0) % 360
                start = x0 % 360
                parts = [(start, min(360, start + span))]
                if start + span > 360:
                    parts.append((0, start + span - 360))
                for s0, s1 in parts:
                    p.fillRect(QRectF(self._x(s0), band.top(), (s1 - s0) / 360 * w,
                                      band.height()), color)
            p.setPen(QColor(20, 20, 20))
            for i, v in enumerate((a, b, c, d)):
                x = self._x(v)
                p.setBrush(QColor(240, 240, 240) if i in (0, 3) else QColor(60, 60, 60))
                if i in (0, 3):
                    p.drawPolygon(QPolygonF([QPointF(x, 24), QPointF(x - 5, 38),
                                             QPointF(x + 5, 38)]))
                else:
                    p.drawRect(QRectF(x - 3, 24, 6, 14))
        p.end()


class HueSaturationDialog(AdjustDialog):
    kind = "hue_saturation"
    extension = ".phs"
    name = hs.HUE_SAT_NAME
    presets = hs.PRESETS

    def __init__(self, window, canvas, settings: hs.HueSaturation | None = None,
                 layer=None, parent=None) -> None:
        super().__init__(window, canvas, settings or hs.HueSaturation(),
                         self.tr("Hue/Saturation"), layer, parent)
        self.hide_extras(presets=False)
        self.edit_index = hs.MASTER
        self.edit = QComboBox(self)
        self.edit.setObjectName("edit_range")
        for i, name in enumerate(hs.RANGE_NAMES):
            self.edit.addItem(QApplication.translate("Adjust", name), i - 1)
            self.edit.setItemData(i, f"Alt+{i + 2}", Qt.ItemDataRole.ToolTipRole)
            QShortcut(QKeySequence(f"Alt+{i + 2}"), self,
                      activated=lambda i=i: self._set_edit(i - 1))
        self.edit.activated.connect(lambda i: self._set_edit(self.edit.itemData(i)))

        self.hue = SliderField(self.tr("Hue:"), -180, 180, "hue", self)
        self.saturation = SliderField(self.tr("Saturation:"), -100, 100, "saturation", self)
        self.lightness = SliderField(self.tr("Lightness:"), -100, 100, "lightness", self)
        self.hue.value_changed.connect(lambda v: self._slider("hue", v))
        self.saturation.value_changed.connect(lambda v: self._slider("saturation", v))
        self.lightness.value_changed.connect(lambda v: self._slider("lightness", v))

        self.on_image = QToolButton(self)
        self.on_image.setObjectName("on_image")
        self.on_image.setIcon(icon("hand"))
        self.on_image.setCheckable(True)
        self.on_image.setToolTip(self.tr("Click and drag in image to modify saturation. "
                                         "Ctrl-click and drag to modify hue."))
        self.on_image.toggled.connect(lambda on: on and self.set_eyedropper(None))
        self.picks: dict[str, QToolButton] = {}
        tips = {"sample": self.tr("Eyedropper Tool"),
                "add": self.tr("Add to Sample"),
                "subtract": self.tr("Subtract from Sample")}
        pick_row = QHBoxLayout()
        pick_row.addWidget(self.on_image)
        pick_row.addStretch(1)
        for key, tip in tips.items():
            b = QToolButton(self)
            b.setObjectName(f"pick_{key}")
            b.setIcon(icon("eyedropper"))
            b.setText({"sample": "", "add": "+", "subtract": "−"}[key])
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda on, k=key: self.set_eyedropper(k if on else None))
            self.picks[key] = b
            pick_row.addWidget(b)
        self.colorize = QCheckBox(self.tr("Colorize"), self)
        self.colorize.setObjectName("colorize")
        self.colorize.toggled.connect(self._colorize_toggled)
        self.range_label = QLabel(self)
        self.range_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bar = HueRangeBar(self)
        self.bar.range_changed.connect(self._range_dragged)

        left = QVBoxLayout()
        edit_row = QHBoxLayout()
        edit_row.addWidget(self.edit)
        edit_row.addStretch(1)
        left.addLayout(edit_row)
        left.addWidget(self.hue)
        left.addWidget(self.saturation)
        left.addWidget(self.lightness)
        left.addStretch(1)
        left.addLayout(pick_row)
        left.addWidget(self.range_label)
        left.addWidget(self.bar)
        self.buttons.addStretch(1)
        self.buttons.insertWidget(self.buttons.count() - 2, self.colorize)
        body = self.body_layout()
        body.addLayout(left, 1)
        body.addLayout(self.buttons)
        layout = QVBoxLayout(self)
        layout.addLayout(self.preset_row)
        layout.addLayout(body)
        self._drag: tuple[float, int, int] | None = None

    # --- поточне «Редагувати» -------------------------------------------------------

    @property
    def current(self) -> hs.HueAdjust:
        if self.edit_index == hs.MASTER:
            return self.settings.master
        return self.settings.ranges[self.edit_index]

    def _set_edit(self, index: int) -> None:
        if self.settings.colorize:
            return
        self.edit_index = index
        self.edit.setCurrentIndex(index + 1)
        if index == hs.MASTER:
            self.set_eyedropper(None)
        self.show_settings()

    def show_settings(self) -> None:
        s = self.settings
        colorize = s.colorize
        self.colorize.blockSignals(True)
        self.colorize.setChecked(colorize)
        self.colorize.blockSignals(False)
        self.edit.setEnabled(not colorize)
        if colorize:
            self.hue.set_range(0, 360)
            self.saturation.set_range(0, 100)
            self.hue.set_value(s.colorize_hue)
            self.saturation.set_value(s.colorize_saturation)
            self.lightness.set_value(s.colorize_lightness)
            self.bar.shift = 0
            self.bar.range = None
        else:
            self.hue.set_range(-180, 180)
            self.saturation.set_range(-100, 100)
            cur = self.current
            self.hue.set_value(cur.hue)
            self.saturation.set_value(cur.saturation)
            self.lightness.set_value(cur.lightness)
            self.bar.shift = cur.hue
            self.bar.range = cur.range if self.edit_index != hs.MASTER else None
        ranged = self.bar.range is not None
        for b in self.picks.values():
            b.setEnabled(ranged)
        if ranged:
            r = self.bar.range
            self.range_label.setText(f"{r.a:.0f}°/{r.b:.0f}°    {r.c:.0f}°/{r.d:.0f}°")
        else:
            self.range_label.setText("")
        self.bar.update()

    def _slider(self, attr: str, value: int) -> None:
        if self.settings.colorize:
            setattr(self.settings, "colorize_" + attr, value)
        else:
            setattr(self.current, attr, value)
            if attr == "hue":
                self.bar.shift = value
                self.bar.update()
        self.settings_changed()

    def _range_dragged(self, r: hs.HueRange) -> None:
        if self.edit_index == hs.MASTER:
            return
        self.current.range = r
        self.show_settings()
        self.settings_changed()

    def _colorize_toggled(self, on: bool) -> None:
        self.settings.colorize = on
        if on:
            self.edit_index = hs.MASTER
            self.edit.setCurrentIndex(0)
        self.show_settings()
        self.settings_changed()

    # --- обчислення ------------------------------------------------------------------

    def make_preview(self) -> Preview:
        settings = self.settings.copy()
        if self.gray:
            # Маска — сірі пікселі: діє лише «Яскравість»
            def func(m):
                return hs.apply(np.dstack([m, m, m, np.full_like(m, 255)]), settings)[..., 0]
            return Preview(func, self.target, self.doc.selection)
        return Preview(lambda px: hs.apply(px, settings), "layer", self.doc.selection)

    def command(self):
        if self.settings.is_identity():
            return None
        settings = self.settings.copy()
        return aj.pixel_command(self.doc, lambda px: hs.apply(px, settings), self.name)

    def luts(self):
        raise NotImplementedError("«Відтінок/насиченість» не зводиться до LUT")

    # --- піпетки й фото ---------------------------------------------------------------

    def set_eyedropper(self, key) -> None:
        self.eyedropper = key
        for k, b in self.picks.items():
            b.setChecked(k == key)
        if key is not None:
            self.on_image.setChecked(False)

    def _sample_hue(self, x: float, y: float) -> float | None:
        color = self.sample(x, y)
        if color is None:
            return None
        h, s, _l = hs.rgb_to_hsl(np.array(color, np.float32) / 255)
        return None if float(s) == 0 else float(h)

    def image_pressed(self, x, y, modifiers) -> None:
        hue = self._sample_hue(x, y)
        if hue is None or self.settings.colorize:
            return
        if self.on_image.isChecked():
            if self.edit_index == hs.MASTER:
                self._set_edit(hs.range_index_for_hue(hue))
            cur = self.current
            self._drag = (x, cur.saturation, cur.hue)
            return
        if self.eyedropper is None or self.edit_index == hs.MASTER:
            return
        cur = self.current
        if self.eyedropper == "add" or modifiers & Qt.KeyboardModifier.ShiftModifier:
            cur.range = hs.extend_range(cur.range, hue)
        elif self.eyedropper == "subtract" or modifiers & Qt.KeyboardModifier.AltModifier:
            cur.range = hs.shrink_range(cur.range, hue)
        else:
            cur.range = hs.range_around(hue)
        self.show_settings()
        self.settings_changed()

    def image_moved(self, x, y, buttons, modifiers) -> None:
        if self._drag is None or not buttons & Qt.MouseButton.LeftButton:
            return
        start_x, sat, hue = self._drag
        delta = int(round((x - start_x) * self.canvas.zoom))
        cur = self.current
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            cur.hue = int(np.clip(hue + delta, -180, 180))
        else:
            cur.saturation = int(np.clip(sat + delta, -100, 100))
        self.show_settings()
        self.settings_changed()

    def image_released(self) -> None:
        self._drag = None

    # --- набори ------------------------------------------------------------------

    def read_preset(self, path: str) -> hs.HueSaturation:
        return hs.load_preset(path)

    def write_preset(self, path: str) -> None:
        hs.save_preset(self.settings, path)

    def auto(self) -> None:
        pass
