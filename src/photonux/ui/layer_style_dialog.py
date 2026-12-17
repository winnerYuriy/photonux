"""Вікно «Стиль шару», як у CS5.

Ліворуч — «Стилі», «Параметри накладання» і десять ефектів з галочками
(у «Тисненні» ще «Контур» і «Текстура»). Праворуч — параметри вибраного.
Поки вікно відкрите, зміни одразу видно на полотні («Перегляд»); «Скасувати»
повертає все як було, «Так» — один крок «Історії» «Стиль шару».

Градієнти в «Накладанні градієнта», світіннях і «Обведенні» — з етапу 12а;
«Накладання візерунка», «Текстура» й варіант «Візерунок» сірі до етапу 12б.
Поки відкрите «Накладання градієнта», перетягування по зображенню зсуває
градієнт (як у CS5).
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMenu, QPushButton, QRadioButton, QSlider, QSpinBox, QStackedWidget, QToolButton,
    QVBoxLayout, QWidget,
)

from photonux.core import contours as ct
from photonux.core.adjust import Curves
from photonux.core.compositor import composite_list
from photonux.core.layer import Layer
from photonux.core.layer_style import (
    EFFECTS, LIMITS, LayerStyle, effect_name,
)
from photonux.ui import app_preferences
from photonux.ui.icons import icon
from photonux.ui.curves_widget import CurveGraph
from photonux.ui.tool_options import blend_combo

PREVIEW_DELAY_MS = 120   # перегляд на полотні — коли повзунок на мить зупинився
SWATCH = 62              # зразок стилю праворуч
LABEL_WIDTH = 140        # ширина підписів полів (українські назви довші)


# --- маленькі віджети --------------------------------------------------------------

class ColorSwatch(QToolButton):
    """Квадрат кольору; клацання відкриває «Вибір кольору»."""

    changed = Signal(tuple)

    def __init__(self, color, ask_color, title: str, parent=None) -> None:
        super().__init__(parent)
        self.ask_color = ask_color
        self.title = title
        self.setFixedSize(QSize(28, 20))
        self.set_color(color)
        self.clicked.connect(self._pick)

    def set_color(self, color) -> None:
        self.color = tuple(int(c) for c in color)
        r, g, b = self.color
        self.setStyleSheet(f"QToolButton {{ background: rgb({r},{g},{b}); "
                           "border: 1px solid #202020; }")

    def _pick(self) -> None:
        if self.ask_color is None:
            return
        color = self.ask_color(self.color, self.title)
        if color is not None:
            self.set_color(color)
            self.changed.emit(self.color)


class AngleDial(QWidget):
    """Коло з лінією кута, як у CS5: тягнути мишею, щоб змінити кут."""

    changed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.angle = 120
        self.setFixedSize(34, 34)

    def set_angle(self, angle: int) -> None:
        self.angle = int(angle)
        self.update()

    def _angle_at(self, pos) -> int:
        c = QPointF(self.width() / 2, self.height() / 2)
        dx, dy = pos.x() - c.x(), c.y() - pos.y()
        return int(round(math.degrees(math.atan2(dy, dx))))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.set_angle(self._angle_at(event.position()))
        self.changed.emit(self.angle)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.set_angle(self._angle_at(event.position()))
            self.changed.emit(self.angle)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        p.setPen(QPen(QColor("#202020"), 1))
        p.setBrush(QColor("#e6e6e6"))
        p.drawEllipse(r)
        c = r.center()
        rad = math.radians(self.angle)
        end = QPointF(c.x() + math.cos(rad) * r.width() / 2,
                      c.y() - math.sin(rad) * r.height() / 2)
        p.setPen(QPen(QColor("#202020"), 1.5))
        p.drawLine(c, end)
        p.drawEllipse(c, 1.5, 1.5)


def contour_pixmap(points, size: int = 28) -> QPixmap:
    """Мініатюра контуру: крива на білому квадраті."""
    pm = QPixmap(size, size)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    lut = ct.contour_lut(points)
    path = QPainterPath()
    for i in range(0, 256, 4):
        x = 1 + i / 255 * (size - 2)
        y = size - 1 - float(lut[i]) * (size - 2)
        if i == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    p.setPen(QPen(QColor("#000000"), 1.2))
    p.drawPath(path)
    p.setPen(QPen(QColor("#808080"), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return pm


class ContourEditor(QDialog):
    """«Редактор контурів»: крива, як у «Кривих» (клік додає точку, тягнути — рухати)."""

    def __init__(self, points, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Contour Editor"))
        self.curves = Curves()
        self.curves.points["rgb"] = [tuple(p) for p in points]
        self.graph = CurveGraph(self.curves, self)
        self.graph.show_histogram = False
        self.graph.show_overlays = False
        self.graph.show_intersection = False
        self.presets = QComboBox(self)
        self.presets.addItem(self.tr("Custom"), "")
        for key in ct.PRESET_KEYS:
            self.presets.addItem(ct.preset_name(key), key)
        self.presets.activated.connect(self._preset)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(self.tr("Preset:"), self))
        top.addWidget(self.presets, 1)
        layout.addLayout(top)
        layout.addWidget(self.graph, 1)
        layout.addWidget(buttons)
        current = ct.preset_for(points)
        if current:
            self.presets.setCurrentIndex(self.presets.findData(current))

    def _preset(self, row: int) -> None:
        key = self.presets.itemData(row)
        if key:
            self.graph.set_points(ct.preset_points(key))
            self.graph.update()

    def points(self) -> list[tuple[int, int]]:
        return [tuple(int(v) for v in p) for p in self.curves.points["rgb"]]


class ContourField(QWidget):
    """«Контур:» мініатюра (клацання — «Редактор контурів»), стрілка з набором
    контурів і галочка «Згладжування»."""

    changed = Signal()

    def __init__(self, points, anti_alias, label: str, parent=None) -> None:
        super().__init__(parent)
        self.points = [tuple(p) for p in points]
        self.thumb = QToolButton(self)
        self.thumb.setObjectName("contour_thumb")
        self.thumb.setIconSize(QSize(28, 28))
        self.thumb.clicked.connect(self._edit)
        self.arrow = QToolButton(self)
        self.arrow.setArrowType(Qt.ArrowType.DownArrow)
        self.arrow.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        for key in ct.PRESET_KEYS:
            action = menu.addAction(contour_pixmap(ct.preset_points(key), 24),
                                    ct.preset_name(key))
            action.triggered.connect(lambda _=False, k=key: self.set_points(
                ct.preset_points(k), emit=True))
        self.arrow.setMenu(menu)
        self.anti_alias = QCheckBox(self.tr("Anti-aliased"), self)
        self.anti_alias.setChecked(bool(anti_alias))
        self.anti_alias.toggled.connect(lambda _on: self.changed.emit())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(label, self))
        row.addWidget(self.thumb)
        row.addWidget(self.arrow)
        row.addWidget(self.anti_alias)
        row.addStretch(1)
        self._show()

    def _show(self) -> None:
        self.thumb.setIcon(contour_pixmap(self.points))
        key = ct.preset_for(self.points)
        self.thumb.setToolTip(ct.preset_name(key) if key else self.tr("Custom"))

    def set_points(self, points, emit: bool = False) -> None:
        self.points = [tuple(int(v) for v in p) for p in points]
        self._show()
        if emit:
            self.changed.emit()

    def _edit(self) -> None:
        editor = ContourEditor(self.points, self)
        if editor.exec() == QDialog.DialogCode.Accepted:
            self.set_points(editor.points(), emit=True)


class SliderField(QWidget):
    """Параметр: назва, повзунок, поле й одиниці в одному рядку, як у CS5."""

    changed = Signal(int)

    def __init__(self, label: str, low: int, high: int, value: int, unit: str,
                 name: str, parent=None) -> None:
        super().__init__(parent)
        self.label = QLabel(label, self)
        self.label.setMinimumWidth(LABEL_WIDTH)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(low, min(high, 250) if unit == "px" and high > 250 else high)
        self.spin = QSpinBox(self)
        self.spin.setObjectName(name)
        self.spin.setRange(low, high)
        self.spin.setKeyboardTracking(False)
        self.unit = QLabel({"px": self.tr("px"), "%": "%", "": ""}.get(unit, unit), self)
        self.set_value(value)
        self.slider.valueChanged.connect(self._slid)
        self.spin.valueChanged.connect(self._typed)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.label)
        row.addWidget(self.slider, 1)
        row.addWidget(self.spin)
        row.addWidget(self.unit)

    def value(self) -> int:
        return self.spin.value()

    def set_value(self, value: int) -> None:
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.spin.setValue(int(value))
        self.slider.setValue(int(value))
        for w in (self.slider, self.spin):
            w.blockSignals(False)

    def _slid(self, value: int) -> None:
        self.spin.blockSignals(True)
        self.spin.setValue(value)
        self.spin.blockSignals(False)
        self.changed.emit(value)

    def _typed(self, value: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)
        self.changed.emit(value)


class BlendIfBar(QWidget):
    """Смуга «Накладати, якщо» з повзунками чорного й білого. Alt+перетягування
    розділяє повзунок на дві половинки (плавний перехід), як у CS5."""

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.values = [0, 0, 255, 255]
        self.channel = "gray"
        self._drag: list[int] | None = None
        self._grab = 0.0
        self.setFixedHeight(34)
        self.setMinimumWidth(260)

    def _bar(self) -> QRectF:
        return QRectF(6, 4, self.width() - 12, 12)

    def _x(self, value: float) -> float:
        bar = self._bar()
        return bar.left() + value / 255 * bar.width()

    def _value(self, x: float) -> int:
        bar = self._bar()
        return int(round(max(0, min(255, (x - bar.left()) / bar.width() * 255))))

    def set_values(self, values) -> None:
        self.values = [int(v) for v in values]
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        x = event.position().x()
        nearest = min(range(4), key=lambda i: abs(self._x(self.values[i]) - x))
        alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        black = nearest < 2
        pair = [0, 1] if black else [2, 3]
        split = self.values[pair[0]] != self.values[pair[1]]
        if alt or split:
            self._drag = [nearest]       # одна половинка
        else:
            self._drag = pair            # повзунок цілий
        self._grab = x

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._drag:
            return
        value = self._value(event.position().x())
        v = self.values
        for i in self._drag:
            v[i] = value
        # Межі: чорні не правіше за білі, половинки — по порядку
        if self._drag[0] < 2:
            v[0] = min(v[0], v[1]) if len(self._drag) == 1 and self._drag[0] == 0 else v[0]
            v[1] = max(v[1], v[0])
            v[1] = min(v[1], v[2])
            v[0] = min(v[0], v[1])
        else:
            v[3] = max(v[3], v[2])
            v[2] = max(v[2], v[1])
            v[3] = max(v[3], v[2])
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QLinearGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bar = self._bar()
        g = QLinearGradient(bar.topLeft(), bar.topRight())
        end = {"gray": QColor(255, 255, 255), "red": QColor(255, 0, 0),
               "green": QColor(0, 255, 0), "blue": QColor(0, 0, 255)}[self.channel]
        g.setColorAt(0, QColor(0, 0, 0))
        g.setColorAt(1, end)
        p.fillRect(bar, g)
        p.setPen(QPen(QColor("#202020"), 1))
        p.drawRect(bar)
        for i, value in enumerate(self.values):
            x = self._x(value)
            tri = QPainterPath()
            tri.moveTo(x, bar.bottom() + 1)
            tri.lineTo(x - 5, bar.bottom() + 11)
            tri.lineTo(x + 5, bar.bottom() + 11)
            tri.closeSubpath()
            p.setBrush(QColor(0, 0, 0) if i < 2 else QColor(255, 255, 255))
            p.drawPath(tri)

    def text(self) -> str:
        b0, b1, w0, w1 = self.values
        black = f"{b0}" if b0 == b1 else f"{b0}/{b1}"
        white = f"{w0}" if w0 == w1 else f"{w0}/{w1}"
        return f"{black}    {white}"


def style_swatch(style: LayerStyle, size: int = SWATCH, fill: float = 1.0) -> QPixmap:
    """Зразок стилю: квадрат зі скругленими кутами на білому тлі, як у CS5."""
    inner = int(size * 0.6)
    off = (size - inner) // 2
    pixels = np.zeros((size, size, 4), np.uint8)
    yy, xx = np.mgrid[0:size, 0:size]
    radius = inner * 0.18
    cx = np.clip(xx, off + radius, off + inner - 1 - radius)
    cy = np.clip(yy, off + radius, off + inner - 1 - radius)
    inside = (xx - cx) ** 2 + (yy - cy) ** 2 <= radius ** 2
    inside &= (xx >= off) & (xx < off + inner) & (yy >= off) & (yy < off + inner)
    pixels[inside] = (200, 200, 200, 255)
    back = np.full((size, size, 4), 255, np.uint8)
    base = Layer("", back, is_background=True)
    shape = Layer("", pixels)
    shape.style = style.copy()
    shape.fill_opacity = fill
    # Ефекти на маленькому зразку — у меншому масштабі, щоб влізли
    shape.style = shape.style.scaled(0.5)
    out = composite_list([base, shape], size, size)
    image = QImage(np.ascontiguousarray(out).data, size, size, size * 4,
                   QImage.Format.Format_RGBA8888).copy()
    return QPixmap.fromImage(image)


# --- саме вікно --------------------------------------------------------------------

BLEND_PAGE = "blending"
STYLES_PAGE = "styles"
CONTOUR_PAGE = "bevel_contour"
TEXTURE_PAGE = "bevel_texture"


class LayerStyleDialog(QDialog):
    """Вікно «Стиль шару» для одного шару чи групи.

    apply_preview(style, props) — показати на полотні (None — повернути як було);
    ask_color(color, title) — «Вибір кольору»; library — набір стилів палітри «Стилі»
    (core.style_library.StyleLibrary) або None; light — (кут, висота) глобального
    освітлення документа; set_light(кут, висота) — змінити його (у CS5 зміна
    глобального світла в одному ефекті діє на всі)."""

    def __init__(self, layer, start: str = BLEND_PAGE, apply_preview=None, ask_color=None,
                 library=None, light=(120, 30), parent=None, gradients=None, colors=None,
                 canvas=None) -> None:
        super().__init__(parent)
        from photonux.core.gradient_presets import GradientLibrary

        # Набір градієнтів (палітра інструмента «Градієнт») і основний / фоновий кольори
        self.gradients = gradients if gradients is not None else GradientLibrary()
        self.colors = colors
        self.setWindowTitle(self.tr("Layer Style"))
        self.setObjectName("layer_style_dialog")
        self.layer = layer
        self.apply_preview = apply_preview
        self.ask_color = ask_color
        self.library = library
        self.light = list(light)
        self.style = layer.style.copy() if layer.style is not None else LayerStyle()
        self.props = {"opacity": layer.opacity, "blend_mode": layer.blend_mode,
                      "fill_opacity": layer.fill_opacity}
        self.is_group = layer.is_group
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_DELAY_MS)
        self._timer.timeout.connect(self._preview_now)
        self._global_fields: list = []     # поля кута з «Глобальним освітленням»

        self.list = QListWidget(self)
        self.list.setObjectName("style_list")
        self.list.setFixedWidth(275)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages = QStackedWidget(self)
        self._page_of: dict[str, int] = {}
        self._items: dict[str, QListWidgetItem] = {}
        self._build_list()

        self.ok = QPushButton(self.tr("OK"), self)
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        self.cancel = QPushButton(self.tr("Cancel"), self)
        self.cancel.clicked.connect(self.reject)
        self.new_style = QPushButton(self.tr("New Style..."), self)
        self.new_style.setObjectName("new_style")
        self.new_style.clicked.connect(self._new_style)
        self.new_style.setEnabled(library is not None)
        self.preview = QCheckBox(self.tr("Preview"), self)
        self.preview.setObjectName("preview")
        self.preview.setChecked(app_preferences.stored().preview)
        self.preview.toggled.connect(lambda _on: self._preview_now())
        self.swatch = QLabel(self)
        self.swatch.setObjectName("style_swatch")
        self.swatch.setFixedSize(SWATCH + 4, SWATCH + 4)
        self.swatch.setFrameShape(QFrame.Shape.Box)
        self.swatch.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side = QVBoxLayout()
        for w in (self.ok, self.cancel, self.new_style, self.preview):
            side.addWidget(w)
        side.addWidget(self.swatch, 0, Qt.AlignmentFlag.AlignHCenter)
        side.addStretch(1)

        layout = QHBoxLayout(self)
        layout.addWidget(self.list)
        layout.addWidget(self.pages, 1)
        layout.addLayout(side)

        self.list.currentRowChanged.connect(self._row_changed)
        self.list.itemChanged.connect(self._item_checked)
        self.show_page(start)
        self._refresh_list()
        self._update_swatch()
        self._drag = None
        if canvas is not None:
            # Перетягування по зображенню зсуває «Накладання градієнта» і візерунки
            # (накладання, текстура, обведення), як у CS5
            from photonux.ui.fill_layer_dialog import ImageDrag
            self._drag = ImageDrag(self, canvas, self._drag_get, self._drag_put,
                                   pixels=lambda: self._pattern_slot() is not None)

    # --- список ліворуч --------------------------------------------------------------

    def _build_list(self) -> None:
        self._add_item(STYLES_PAGE, self.tr("Styles"), checkable=False,
                       page=self._styles_page())
        self._add_item(BLEND_PAGE, self.tr("Blending Options: Default"), checkable=False,
                       page=self._blending_page())
        for key, _name in EFFECTS:
            self._add_item(key, effect_name(key), checkable=True, page=self._effect_page(key))
            if key == "bevel":
                self._add_item(CONTOUR_PAGE, "    " + self.tr("Contour"), checkable=True,
                               page=self._bevel_contour_page())
                self._add_item(TEXTURE_PAGE, "    " + self.tr("Texture"), checkable=True,
                               page=self._bevel_texture_page())

    def _add_item(self, key: str, text: str, checkable: bool, page: QWidget) -> None:
        item = QListWidgetItem(text, self.list)
        item.setData(Qt.ItemDataRole.UserRole, key)
        flags = item.flags() | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        if checkable:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
            item.setCheckState(Qt.CheckState.Unchecked)
        item.setFlags(flags)
        self._items[key] = item
        self._page_of[key] = self.pages.addWidget(page)

    def _refresh_list(self) -> None:
        self.list.blockSignals(True)
        for key, item in self._items.items():
            if key in self.style.effects:
                on = self.style.effects[key].enabled and self.style.effects[key].present
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            elif key == CONTOUR_PAGE:
                on = self.style.effects["bevel"].params.get("contour_enabled", False)
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            elif key == TEXTURE_PAGE:
                on = self.style.effects["bevel"].params.get("texture_enabled", False)
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        custom = not self.style.blending_is_default() or self.props["fill_opacity"] < 1 \
            or self.props["opacity"] < 1 or self.props["blend_mode"] not in ("normal",
                                                                             "pass_through")
        self._items[BLEND_PAGE].setText(self.tr("Blending Options: Custom") if custom
                                        else self.tr("Blending Options: Default"))
        self.list.blockSignals(False)

    def show_page(self, key: str) -> None:
        """Показати сторінку (ефект вмикається, як у CS5, коли клацнути його назву)."""
        row = list(self._items).index(key)
        self.list.setCurrentRow(row)

    def _row_changed(self, row: int) -> None:
        if row < 0:
            return
        key = self.list.item(row).data(Qt.ItemDataRole.UserRole)
        self.pages.setCurrentIndex(self._page_of[key])
        if key in self.style.effects:
            effect = self.style.effects[key]
            if not (effect.enabled and effect.present):
                effect.enabled = effect.present = True
                self._changed()
        elif key in (CONTOUR_PAGE, TEXTURE_PAGE):
            params = self.style.effects["bevel"].params
            flag = "contour_enabled" if key == CONTOUR_PAGE else "texture_enabled"
            if not params.get(flag):
                params[flag] = True
                effect = self.style.effects["bevel"]
                effect.enabled = effect.present = True
                self._changed()

    def _item_checked(self, item: QListWidgetItem) -> None:
        key = item.data(Qt.ItemDataRole.UserRole)
        on = item.checkState() == Qt.CheckState.Checked
        if key in self.style.effects:
            effect = self.style.effects[key]
            effect.enabled = effect.present = on
        elif key in (CONTOUR_PAGE, TEXTURE_PAGE):
            flag = "contour_enabled" if key == CONTOUR_PAGE else "texture_enabled"
            self.style.effects["bevel"].params[flag] = on
            if on:
                bevel = self.style.effects["bevel"]
                bevel.enabled = bevel.present = True
        self._changed()

    # --- зміни й перегляд ---------------------------------------------------------------

    def _changed(self) -> None:
        self.style.touch()
        self._refresh_list()
        self._update_swatch()
        self._timer.start()

    def _preview_now(self) -> None:
        if self.apply_preview is None:
            return
        if self.preview.isChecked():
            self.apply_preview(self.style, dict(self.props), tuple(self.light))
        else:
            self.apply_preview(None, None, None)

    def _update_swatch(self) -> None:
        self.swatch.setPixmap(style_swatch(self.style, SWATCH, self.props["fill_opacity"]))

    def result_style(self) -> LayerStyle:
        return self.style

    def result_props(self) -> dict:
        props = dict(self.props)
        if self.is_group:
            props.pop("fill_opacity", None)
        return props

    def done(self, code: int) -> None:  # noqa: D401
        self._timer.stop()
        if self._drag is not None:
            self._drag.remove()
            self._drag = None
        super().done(code)

    def _current_key(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _pattern_slot(self):
        """(параметри, ключ зсуву) візерунка на відкритій сторінці або None."""
        key = self._current_key()
        if key == "pattern_overlay":
            return self.style.effects["pattern_overlay"].params, "offset"
        if key == TEXTURE_PAGE:
            return self.style.effects["bevel"].params, "texture_offset"
        p = self.style.effects["stroke"].params
        if key == "stroke" and p.get("fill_type") == "pattern":
            return p, "pattern_offset"
        return None

    def _drag_get(self):
        slot = self._pattern_slot()
        if slot is not None:
            return tuple(slot[0][slot[1]])
        if self._current_key() == "gradient_overlay":
            return self.style.effects["gradient_overlay"].params["offset"]
        return (0.0, 0.0)

    def _drag_put(self, offset) -> None:
        """Зсув перетягуванням по зображенню: «Накладання градієнта» (частки рамки) чи
        візерунок відкритої сторінки (пікселі)."""
        slot = self._pattern_slot()
        if slot is not None:
            slot[0][slot[1]] = (float(offset[0]), float(offset[1]))
            self._changed()
            return
        if self._current_key() != "gradient_overlay":
            return
        params = self.style.effects["gradient_overlay"].params
        params["offset"] = (max(-1.0, min(1.0, offset[0])), max(-1.0, min(1.0, offset[1])))
        self._changed()


    def _new_style(self) -> None:
        if self.library is None:
            return
        dialog = NewStyleDialog(self.library.next_name(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.library.add(dialog.name.text().strip() or self.library.next_name(),
                             self.style if dialog.effects.isChecked() else LayerStyle(),
                             dict(self.props) if dialog.blending.isChecked() else None)

    # --- побудова полів -----------------------------------------------------------------

    def _slider(self, params: dict, key: str, label: str, unit: str, name: str,
                low=None, high=None) -> SliderField:
        lo, hi = LIMITS.get(key, (0, 100))
        lo = lo if low is None else low
        hi = hi if high is None else high
        field = SliderField(label, lo, hi, params[key], unit, name, self)

        def changed(value: int) -> None:
            params[key] = value
            self._changed()
        field.changed.connect(changed)
        return field

    def _mode_row(self, params: dict, mode_key: str, color_key: str | None,
                  label: str, name: str) -> QWidget:
        box = QWidget(self)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        text = QLabel(label, box)
        text.setMinimumWidth(LABEL_WIDTH)
        row.addWidget(text)
        combo = blend_combo(box, painting=False)
        combo.setObjectName(name)
        combo.setCurrentIndex(max(0, combo.findData(params[mode_key])))

        def mode_changed(index: int) -> None:
            params[mode_key] = combo.itemData(index)
            self._changed()
        combo.activated.connect(mode_changed)
        row.addWidget(combo, 1)
        if color_key is not None:
            swatch = ColorSwatch(params[color_key], self.ask_color, self.tr("Select color"), box)
            swatch.setObjectName(name + "_color")

            def color_changed(color) -> None:
                params[color_key] = tuple(color)
                self._changed()
            swatch.changed.connect(color_changed)
            row.addWidget(swatch)
        return box

    def _angle_row(self, params: dict, label: str, name: str, with_global: bool) -> QWidget:
        box = QWidget(self)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        text = QLabel(label, box)
        text.setMinimumWidth(LABEL_WIDTH)
        dial = AngleDial(box)
        spin = QSpinBox(box)
        spin.setObjectName(name)
        spin.setRange(-180, 180)
        spin.setSuffix("°")
        spin.setKeyboardTracking(False)
        check = None
        if with_global:
            check = QCheckBox(self.tr("Use Global Light"), box)
            check.setObjectName(name + "_global")
            check.setChecked(bool(params.get("use_global")))

        def shown() -> int:
            return self.light[0] if params.get("use_global") else params["angle"]

        def show() -> None:
            for w in (dial, spin):
                w.blockSignals(True)
            dial.set_angle(shown())
            spin.setValue(shown())
            for w in (dial, spin):
                w.blockSignals(False)

        def set_angle(value: int) -> None:
            if params.get("use_global"):
                self._set_global(value, self.light[1])
            else:
                params["angle"] = int(value)
            show()
            self._changed()
        dial.changed.connect(set_angle)
        spin.valueChanged.connect(set_angle)
        if check is not None:
            def toggled(on: bool) -> None:
                params["use_global"] = on
                if not on:
                    params["angle"] = self.light[0]
                show()
                self._changed()
            check.toggled.connect(toggled)
        show()
        self._global_fields.append(show)
        row.addWidget(text)
        row.addWidget(dial)
        row.addWidget(spin)
        if check is not None:
            row.addWidget(check)
        row.addStretch(1)
        return box

    def _set_global(self, angle: int, altitude: int) -> None:
        self.light = [int(angle), int(altitude)]
        for show in self._global_fields:
            show()

    def _combo_row(self, params: dict, key: str, label: str, choices, name: str,
                   enabled: bool = True) -> QWidget:
        box = QWidget(self)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        text = QLabel(label, box)
        text.setMinimumWidth(LABEL_WIDTH)
        combo = QComboBox(box)
        combo.setObjectName(name)
        for value, title in choices:
            combo.addItem(title, value)
        combo.setCurrentIndex(max(0, combo.findData(params.get(key))))

        def changed(index: int) -> None:
            params[key] = combo.itemData(index)
            self._changed()
        combo.activated.connect(changed)
        combo.setEnabled(enabled)
        row.addWidget(text)
        row.addWidget(combo, 1)
        return box

    def _radio_row(self, params: dict, key: str, label: str, choices, name: str) -> QWidget:
        box = QWidget(self)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        text = QLabel(label, box)
        text.setMinimumWidth(LABEL_WIDTH)
        row.addWidget(text)
        group = QButtonGroup(box)
        for value, title in choices:
            radio = QRadioButton(title, box)
            radio.setObjectName(f"{name}_{value}")
            radio.setChecked(params.get(key) == value)
            radio.toggled.connect(lambda on, v=value: on and self._set(params, key, v))
            group.addButton(radio)
            row.addWidget(radio)
        row.addStretch(1)
        return box

    def _check(self, params: dict, key: str, label: str, name: str) -> QCheckBox:
        check = QCheckBox(label, self)
        check.setObjectName(name)
        check.setChecked(bool(params.get(key)))
        check.toggled.connect(lambda on: self._set(params, key, on))
        return check

    def _set(self, params: dict, key: str, value) -> None:
        params[key] = value
        self._changed()

    def _contour(self, params: dict, key: str, aa_key: str, label: str,
                 name: str) -> ContourField:
        field = ContourField(params[key], params.get(aa_key, False), label, self)
        field.setObjectName(name)

        def changed() -> None:
            params[key] = list(field.points)
            params[aa_key] = field.anti_alias.isChecked()
            self._changed()
        field.changed.connect(changed)
        return field

    def _gradient_picker(self, params: dict, name: str):
        """Зразок градієнта ефекту (клік — «Редактор градієнтів», стрілка — набір).
        Точки основного / фонового кольору підставляються кольорами, як у CS5."""
        from photonux.ui.gradient_map_dialog import resolved
        from photonux.ui.gradient_widgets import GradientPicker

        picker = GradientPicker(self.gradients, self.colors, self.ask_color, self,
                                width=120, height=20)
        picker.setObjectName(name)
        picker.set_gradient(params["gradient"])
        picker.reverse = bool(params.get("reverse"))
        picker.refresh()

        def changed() -> None:
            params["gradient"] = resolved(picker.gradient(), self.colors) \
                if self.colors is not None else picker.gradient().copy()
            self._changed()
        picker.changed.connect(changed)
        return picker

    def _fill_type_row(self, params: dict, name: str, on_change=None) -> QWidget:
        """Світіння: «Колір» (зразок) або «Градієнт» (зразок градієнта)."""
        box = QWidget(self)
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        group = QButtonGroup(box)
        color = QRadioButton(box)
        color.setObjectName(name + "_fill_color")
        swatch = ColorSwatch(params["color"], self.ask_color, self.tr("Select color"), box)
        swatch.setObjectName(name + "_color")
        swatch.changed.connect(lambda c: self._set(params, "color", tuple(c)))
        gradient = QRadioButton(box)
        gradient.setObjectName(name + "_fill_gradient")
        picker = self._gradient_picker(params, name + "_gradient")
        for radio in (color, gradient):
            group.addButton(radio)
        (gradient if params.get("fill_type") == "gradient" else color).setChecked(True)

        def toggled(on: bool, kind: str) -> None:
            if on:
                self._set(params, "fill_type", kind)
                if on_change is not None:
                    on_change()
        color.toggled.connect(lambda on: toggled(on, "color"))
        gradient.toggled.connect(lambda on: toggled(on, "gradient"))
        # Клік по зразку вибирає й сам варіант, як у CS5
        swatch.clicked.connect(lambda: color.setChecked(True))
        picker.changed.connect(lambda: gradient.setChecked(True))
        row.addWidget(color)
        row.addWidget(swatch)
        row.addSpacing(12)
        row.addWidget(gradient)
        row.addWidget(picker)
        row.addStretch(1)
        return box

    def _pattern_fields(self, params: dict, name: str, pattern_key: str, scale_key: str,
                        link_key: str, offset_key: str) -> list[QWidget]:
        """Поля візерунка, як у CS5: візерунок з кнопками «Створити новий набір із
        цього візерунка» і «Прив'язати до початку», масштаб, «Зв'язати з шаром»."""
        from photonux.ui.pattern_widgets import PatternPicker

        line = QWidget(self)
        row = QHBoxLayout(line)
        row.setContentsMargins(0, 0, 0, 0)
        label = QLabel(self.tr("Pattern:"), line)
        label.setMinimumWidth(LABEL_WIDTH)
        picker = PatternPicker(None, line)
        picker.setObjectName(f"{name}_pattern")
        picker.set_pattern(params[pattern_key])

        def chosen() -> None:
            self._set(params, pattern_key, picker.pattern().copy())
        picker.changed.connect(chosen)
        new = QToolButton(line)
        new.setObjectName(f"{name}_new_preset")
        new.setIcon(icon("square_plus"))
        new.setToolTip(self.tr("Create a new preset from this pattern"))
        new.clicked.connect(lambda: self._new_pattern_preset(params[pattern_key]))
        snap = QPushButton(self.tr("Snap to Origin"), line)
        snap.setObjectName(f"{name}_snap")
        snap.clicked.connect(lambda: self._set(params, offset_key, (0.0, 0.0)))
        row.addWidget(label)
        row.addWidget(picker)
        row.addWidget(new, 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        row.addWidget(snap, 0, Qt.AlignmentFlag.AlignTop)
        return [line,
                self._slider(params, scale_key, self.tr("Scale:"), "%", f"{name}_scale",
                             low=1, high=1000),
                self._check(params, link_key, self.tr("Link with Layer"), f"{name}_link")]

    def _new_pattern_preset(self, pattern) -> None:
        """Додати візерунок ефекту до набору (кнопка біля візерунка)."""
        from PySide6.QtWidgets import QInputDialog

        from photonux.ui.pattern_widgets import shared_library

        if pattern is None:
            return
        library = shared_library()
        name, ok = QInputDialog.getText(self, self.tr("Pattern Name"), self.tr("Name:"),
                                        text=pattern.name or library.next_name())
        if ok:
            from photonux.core.pattern import Pattern
            library.add(Pattern(name.strip() or library.next_name(), pattern.pixels))

    def _gradient_fields(self, params: dict, key: str, burst: bool) -> list[QWidget]:
        """Поля градієнта «Накладання градієнта» й «Обведення»: градієнт з
        «Інверсією», стиль з «Вирівняти по шару», кут, масштаб."""
        from photonux.core import gradient as gr
        from PySide6.QtCore import QCoreApplication

        from photonux.ui.gradient_widgets import STYLE_TITLES

        line = QWidget(self)
        row = QHBoxLayout(line)
        row.setContentsMargins(0, 0, 0, 0)
        label = QLabel(self.tr("Gradient:"), line)
        label.setMinimumWidth(LABEL_WIDTH)
        picker = self._gradient_picker(params, f"{key}_gradient")
        reverse = QCheckBox(self.tr("Reverse"), line)
        reverse.setObjectName(f"{key}_reverse")
        reverse.setChecked(bool(params.get("reverse")))

        def reversed_(on: bool) -> None:
            picker.reverse = on
            picker.refresh()
            self._set(params, "reverse", on)
        reverse.toggled.connect(reversed_)
        row.addWidget(label)
        row.addWidget(picker)
        row.addWidget(reverse)
        row.addStretch(1)
        styles = [(kind, QCoreApplication.translate("Gradients", STYLE_TITLES[kind]))
                  for kind in gr.TYPES]
        if burst:
            styles.append((gr.SHAPE_BURST, self.tr("Shape Burst")))
        style_line = self._combo_row(params, "style", self.tr("Style:"), styles, f"{key}_style")
        align = self._check(params, "align", self.tr("Align with Layer"), f"{key}_align")
        style_line.layout().addWidget(align)
        return [line, style_line,
                self._angle_row(params, self.tr("Angle:"), f"{key}_angle", False),
                self._slider(params, "scale", self.tr("Scale:"), "%", f"{key}_scale",
                             low=10, high=150)]

    @staticmethod
    def _group(title: str, widgets) -> QGroupBox:
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        for w in widgets:
            layout.addWidget(w)
        return box

    def _page(self, title: str, groups) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        header = QLabel(f"<b>{title}</b>", page)
        layout.addWidget(header)
        for group in groups:
            layout.addWidget(group)
        layout.addStretch(1)
        return page

    # --- сторінки -------------------------------------------------------------------

    def _styles_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel(f"<b>{self.tr('Styles')}</b>", page))
        if self.library is not None:
            from photonux.ui.styles_panel import StylesGrid
            grid = StylesGrid(self.library, page)
            grid.setObjectName("dialog_styles_grid")
            grid.chosen.connect(self._preset_chosen)
            layout.addWidget(grid, 1)
        else:
            layout.addStretch(1)
        return page

    def _preset_chosen(self, index: int, add: bool) -> None:
        preset = self.library.styles[index]
        if add:
            for key, effect in preset.style.effects.items():
                if effect.present:
                    self.style.effects[key] = effect.copy()
        else:
            self.style = preset.style.copy()
            if preset.blending:
                for key, value in preset.blending.items():
                    if key in self.props:
                        self.props[key] = value
        self._rebuild_pages()
        self._changed()

    def _rebuild_pages(self) -> None:
        """Після застосування стилю з набору — поля з новими значеннями."""
        current = self.list.currentRow()
        while self.pages.count():
            w = self.pages.widget(0)
            self.pages.removeWidget(w)
            w.deleteLater()
        self._global_fields = []
        self.list.blockSignals(True)
        self.list.clear()
        self._items.clear()
        self._page_of.clear()
        self._build_list()
        self.list.blockSignals(False)
        self.list.setCurrentRow(current)
        self.pages.setCurrentIndex(current)

    def _blending_page(self) -> QWidget:
        props, style = self.props, self.style
        mode_box = QWidget(self)
        mode_row = QHBoxLayout(mode_box)
        mode_row.setContentsMargins(0, 0, 0, 0)
        label = QLabel(self.tr("Blend Mode:"), mode_box)
        label.setMinimumWidth(LABEL_WIDTH)
        combo = blend_combo(mode_box, painting=False)
        combo.setObjectName("blending_mode")
        if self.is_group:
            from photonux.core.blend import GROUP_MODES
            from PySide6.QtCore import QCoreApplication
            for key, name in GROUP_MODES:
                combo.insertItem(0, QCoreApplication.translate("BlendModes", name), key)
        combo.setCurrentIndex(max(0, combo.findData(props["blend_mode"])))

        def mode_changed(index: int) -> None:
            props["blend_mode"] = combo.itemData(index)
            self._changed()
        combo.activated.connect(mode_changed)
        mode_row.addWidget(label)
        mode_row.addWidget(combo, 1)
        opacity = SliderField(self.tr("Opacity:"), 0, 100, round(props["opacity"] * 100), "%",
                              "blending_opacity", self)
        opacity.changed.connect(lambda v: self._set(props, "opacity", v / 100))
        general = self._group(self.tr("General Blending"), [mode_box, opacity])

        fill = SliderField(self.tr("Fill Opacity:"), 0, 100,
                           round(props["fill_opacity"] * 100), "%", "fill_opacity", self)
        fill.changed.connect(lambda v: self._set(props, "fill_opacity", v / 100))
        fill.setEnabled(not self.is_group)
        channels_box = QWidget(self)
        channels_row = QHBoxLayout(channels_box)
        channels_row.setContentsMargins(0, 0, 0, 0)
        channels_row.addWidget(QLabel(self.tr("Channels:"), channels_box))
        checks = []
        for i, letter in enumerate(("R", "G", "B")):
            check = QCheckBox(letter, channels_box)
            check.setObjectName(f"channel_{letter.lower()}")
            check.setChecked(style.channels[i])
            checks.append(check)
            channels_row.addWidget(check)

        def channels_changed(_on=None) -> None:
            self.style.channels = tuple(c.isChecked() for c in checks)
            self._changed()
        for check in checks:
            check.toggled.connect(channels_changed)
        channels_row.addStretch(1)
        knock = QWidget(self)
        knock_row = QHBoxLayout(knock)
        knock_row.setContentsMargins(0, 0, 0, 0)
        knock_label = QLabel(self.tr("Knockout:"), knock)
        knock_label.setMinimumWidth(LABEL_WIDTH)
        knock_combo = QComboBox(knock)
        knock_combo.setObjectName("knockout")
        for value, title in (("none", self.tr("None")), ("shallow", self.tr("Shallow")),
                             ("deep", self.tr("Deep"))):
            knock_combo.addItem(title, value)
        knock_combo.setCurrentIndex(knock_combo.findData(style.knockout))

        def knock_changed(index: int) -> None:
            self.style.knockout = knock_combo.itemData(index)
            self._changed()
        knock_combo.activated.connect(knock_changed)
        knock_row.addWidget(knock_label)
        knock_row.addWidget(knock_combo)
        knock_row.addStretch(1)
        flags = []
        for attr, text, name in (
                ("blend_interior", self.tr("Blend Interior Effects as Group"), "blend_interior"),
                ("blend_clipped", self.tr("Blend Clipped Layers as Group"), "blend_clipped"),
                ("transparency_shapes", self.tr("Transparency Shapes Layer"),
                 "transparency_shapes"),
                ("mask_hides", self.tr("Layer Mask Hides Effects"), "mask_hides")):
            check = QCheckBox(text, self)
            check.setObjectName(name)
            check.setChecked(getattr(style, attr))
            check.toggled.connect(lambda on, a=attr: (setattr(self.style, a, on),
                                                      self._changed()))
            flags.append(check)
        vector = QCheckBox(self.tr("Vector Mask Hides Effects"), self)
        vector.setEnabled(False)
        flags.append(vector)
        advanced = self._group(self.tr("Advanced Blending"),
                               [fill, channels_box, knock, *flags])

        # «Накладати, якщо»
        blend_if_box = QWidget(self)
        bl = QVBoxLayout(blend_if_box)
        bl.setContentsMargins(0, 0, 0, 0)
        channel = QComboBox(blend_if_box)
        channel.setObjectName("blend_if_channel")
        for value, title in (("gray", self.tr("Gray")), ("red", self.tr("Red")),
                             ("green", self.tr("Green")), ("blue", self.tr("Blue"))):
            channel.addItem(title, value)
        channel.setCurrentIndex(channel.findData(style.blend_if_channel))
        this_bar, under_bar = BlendIfBar(blend_if_box), BlendIfBar(blend_if_box)
        this_bar.setObjectName("blend_if_this")
        under_bar.setObjectName("blend_if_under")
        this_text, under_text = QLabel(blend_if_box), QLabel(blend_if_box)

        def show_bars() -> None:
            ch = self.style.blend_if_channel
            for bar, text, which in ((this_bar, this_text, "this"),
                                     (under_bar, under_text, "under")):
                bar.channel = ch
                bar.set_values(self.style.blend_if[ch][which])
                text.setText(bar.text())

        def bars_changed() -> None:
            ch = self.style.blend_if_channel
            self.style.blend_if[ch]["this"] = tuple(this_bar.values)
            self.style.blend_if[ch]["under"] = tuple(under_bar.values)
            this_text.setText(this_bar.text())
            under_text.setText(under_bar.text())
            self._changed()

        def channel_changed(index: int) -> None:
            self.style.blend_if_channel = channel.itemData(index)
            show_bars()
        channel.activated.connect(channel_changed)
        this_bar.changed.connect(bars_changed)
        under_bar.changed.connect(bars_changed)
        head = QHBoxLayout()
        head.addWidget(QLabel(self.tr("Blend If:"), blend_if_box))
        head.addWidget(channel)
        head.addStretch(1)
        bl.addLayout(head)
        for title, bar, text in ((self.tr("This Layer:"), this_bar, this_text),
                                 (self.tr("Underlying Layer:"), under_bar, under_text)):
            line = QHBoxLayout()
            line.addWidget(QLabel(title, blend_if_box))
            line.addWidget(text)
            line.addStretch(1)
            bl.addLayout(line)
            bl.addWidget(bar)
        show_bars()
        return self._page(self.tr("Blending Options"),
                          [general, advanced, self._group("", [blend_if_box])])

    def _effect_page(self, key: str) -> QWidget:
        p = self.style.effects[key].params
        title = effect_name(key)
        if key == "drop_shadow" or key == "inner_shadow":
            spread_key = "spread" if key == "drop_shadow" else "choke"
            spread_label = self.tr("Spread:") if key == "drop_shadow" else self.tr("Choke:")
            structure = self._group(self.tr("Structure"), [
                self._mode_row(p, "mode", "color", self.tr("Blend Mode:"), f"{key}_mode"),
                self._slider(p, "opacity", self.tr("Opacity:"), "%", f"{key}_opacity"),
                self._angle_row(p, self.tr("Angle:"), f"{key}_angle", True),
                self._slider(p, "distance", self.tr("Distance:"), "px", f"{key}_distance"),
                self._slider(p, spread_key, spread_label, "%", f"{key}_{spread_key}"),
                self._slider(p, "size", self.tr("Size:"), "px", f"{key}_size"),
            ])
            quality = [self._contour(p, "contour", "anti_alias", self.tr("Contour:"),
                                     f"{key}_contour"),
                       self._slider(p, "noise", self.tr("Noise:"), "%", f"{key}_noise")]
            if key == "drop_shadow":
                quality.append(self._check(p, "knockout", self.tr("Layer Knocks Out Drop Shadow"),
                                           "drop_shadow_knockout"))
            return self._page(title, [structure, self._group(self.tr("Quality"), quality)])
        if key in ("outer_glow", "inner_glow"):
            jitter = self._slider(p, "jitter", self.tr("Jitter:"), "%", f"{key}_jitter")
            # «Коливання» діє лише на градієнт (як у CS5)
            jitter.setEnabled(p.get("fill_type") == "gradient")
            structure = self._group(self.tr("Structure"), [
                self._mode_row(p, "mode", None, self.tr("Blend Mode:"), f"{key}_mode"),
                self._slider(p, "opacity", self.tr("Opacity:"), "%", f"{key}_opacity"),
                self._slider(p, "noise", self.tr("Noise:"), "%", f"{key}_noise"),
                self._fill_type_row(p, key, lambda: jitter.setEnabled(
                    p.get("fill_type") == "gradient")),
            ])
            spread_key = "spread" if key == "outer_glow" else "choke"
            elements = [
                self._combo_row(p, "technique", self.tr("Technique:"),
                                [("softer", self.tr("Softer")), ("precise", self.tr("Precise"))],
                                f"{key}_technique")]
            if key == "inner_glow":
                elements.append(self._radio_row(p, "source", self.tr("Source:"),
                                                [("center", self.tr("Center")), ("edge", self.tr("Edge"))],
                                                "inner_glow_source"))
            elements += [
                self._slider(p, spread_key, self.tr("Spread:") if key == "outer_glow"
                             else self.tr("Choke:"), "%", f"{key}_{spread_key}"),
                self._slider(p, "size", self.tr("Size:"), "px", f"{key}_size"),
            ]
            quality = [self._contour(p, "contour", "anti_alias", self.tr("Contour:"),
                                     f"{key}_contour"),
                       self._slider(p, "range", self.tr("Range:"), "%", f"{key}_range"), jitter]
            return self._page(title, [structure, self._group(self.tr("Elements"), elements),
                                      self._group(self.tr("Quality"), quality)])
        if key == "bevel":
            structure = self._group(self.tr("Structure"), [
                self._combo_row(p, "style", self.tr("Style:"), [
                    ("outer", self.tr("Outer Bevel")), ("inner", self.tr("Inner Bevel")),
                    ("emboss", self.tr("Emboss")), ("pillow", self.tr("Pillow Emboss")),
                    ("stroke", self.tr("Stroke Emboss"))], "bevel_style"),
                self._combo_row(p, "technique", self.tr("Technique:"), [
                    ("smooth", self.tr("Smooth")), ("chisel_hard", self.tr("Chisel Hard")),
                    ("chisel_soft", self.tr("Chisel Soft"))], "bevel_technique"),
                self._slider(p, "depth", self.tr("Depth:"), "%", "bevel_depth"),
                self._radio_row(p, "direction", self.tr("Direction:"),
                                [("up", self.tr("Up")), ("down", self.tr("Down"))], "bevel_direction"),
                self._slider(p, "size", self.tr("Size:"), "px", "bevel_size"),
                self._slider(p, "soften", self.tr("Soften:"), "px", "bevel_soften"),
            ])
            altitude = self._slider(p, "altitude", self.tr("Altitude:"), "°", "bevel_altitude")
            shading = self._group(self.tr("Shading"), [
                self._angle_row(p, self.tr("Angle:"), "bevel_angle", True),
                altitude,
                self._contour(p, "gloss_contour", "gloss_anti_alias", self.tr("Gloss Contour:"),
                              "bevel_gloss"),
                self._mode_row(p, "highlight_mode", "highlight_color", self.tr("Highlight Mode:"),
                               "bevel_highlight_mode"),
                self._slider(p, "highlight_opacity", self.tr("Opacity:"), "%",
                             "bevel_highlight_opacity"),
                self._mode_row(p, "shadow_mode", "shadow_color", self.tr("Shadow Mode:"),
                               "bevel_shadow_mode"),
                self._slider(p, "shadow_opacity", self.tr("Opacity:"), "%", "bevel_shadow_opacity"),
            ])
            return self._page(title, [structure, shading])
        if key == "satin":
            structure = self._group(self.tr("Structure"), [
                self._mode_row(p, "mode", "color", self.tr("Blend Mode:"), "satin_mode"),
                self._slider(p, "opacity", self.tr("Opacity:"), "%", "satin_opacity"),
                self._angle_row(p, self.tr("Angle:"), "satin_angle", False),
                self._slider(p, "distance", self.tr("Distance:"), "px", "satin_distance"),
                self._slider(p, "size", self.tr("Size:"), "px", "satin_size"),
                self._contour(p, "contour", "anti_alias", self.tr("Contour:"), "satin_contour"),
                self._check(p, "invert", self.tr("Invert"), "satin_invert"),
            ])
            return self._page(title, [structure])
        if key == "color_overlay":
            color = self._group(self.tr("Color"), [
                self._mode_row(p, "mode", "color", self.tr("Blend Mode:"), "color_overlay_mode"),
                self._slider(p, "opacity", self.tr("Opacity:"), "%", "color_overlay_opacity"),
            ])
            return self._page(title, [color])
        if key == "gradient_overlay":
            gradient = self._group(self.tr("Gradient"), [
                self._mode_row(p, "mode", None, self.tr("Blend Mode:"), "gradient_overlay_mode"),
                self._slider(p, "opacity", self.tr("Opacity:"), "%", "gradient_overlay_opacity"),
                *self._gradient_fields(p, "gradient_overlay", burst=False),
            ])
            return self._page(title, [gradient])
        if key == "pattern_overlay":
            pattern = self._group(self.tr("Pattern"), [
                self._mode_row(p, "mode", None, self.tr("Blend Mode:"), "pattern_overlay_mode"),
                self._slider(p, "opacity", self.tr("Opacity:"), "%", "pattern_overlay_opacity"),
                *self._pattern_fields(p, "pattern_overlay", "pattern", "scale", "link",
                                      "offset"),
            ])
            return self._page(title, [pattern])
        if key == "stroke":
            structure = self._group(self.tr("Structure"), [
                self._slider(p, "size", self.tr("Size:"), "px", "stroke_size", low=1),
                self._combo_row(p, "position", self.tr("Position:"), [
                    ("outside", self.tr("Outside")), ("inside", self.tr("Inside")),
                    ("center", self.tr("Center"))], "stroke_position"),
                self._mode_row(p, "mode", None, self.tr("Blend Mode:"), "stroke_mode"),
                self._slider(p, "opacity", self.tr("Opacity:"), "%", "stroke_opacity"),
            ])
            fill_type = QComboBox(self)
            fill_type.setObjectName("stroke_fill_type")
            fill_type.addItem(self.tr("Color"), "color")
            fill_type.addItem(self.tr("Gradient"), "gradient")
            fill_type.addItem(self.tr("Pattern"), "pattern")
            fill_type.setCurrentIndex(max(0, fill_type.findData(p.get("fill_type", "color"))))
            fill_line = QWidget(self)
            fl_row = QHBoxLayout(fill_line)
            fl_row.setContentsMargins(0, 0, 0, 0)
            label = QLabel(self.tr("Fill Type:"), fill_line)
            label.setMinimumWidth(LABEL_WIDTH)
            fl_row.addWidget(label)
            fl_row.addWidget(fill_type)
            fl_row.addStretch(1)
            swatch = ColorSwatch(p["color"], self.ask_color, self.tr("Select stroke color:"), self)
            swatch.setObjectName("stroke_color")
            swatch.changed.connect(lambda c: self._set(p, "color", tuple(c)))
            color_line = QWidget(self)
            cl_row = QHBoxLayout(color_line)
            cl_row.setContentsMargins(0, 0, 0, 0)
            clabel = QLabel(self.tr("Color:"), color_line)
            clabel.setMinimumWidth(LABEL_WIDTH)
            cl_row.addWidget(clabel)
            cl_row.addWidget(swatch)
            cl_row.addStretch(1)
            gradient_box = QWidget(self)
            gb = QVBoxLayout(gradient_box)
            gb.setContentsMargins(0, 0, 0, 0)
            for w in self._gradient_fields(p, "stroke", burst=True):
                gb.addWidget(w)
            fill_pages = QStackedWidget(self)
            fill_pages.setObjectName("stroke_fill_pages")
            pattern_box = QWidget(self)
            pb = QVBoxLayout(pattern_box)
            pb.setContentsMargins(0, 0, 0, 0)
            for w in self._pattern_fields(p, "stroke", "pattern", "pattern_scale",
                                          "pattern_link", "pattern_offset"):
                pb.addWidget(w)
            fill_pages.addWidget(color_line)
            fill_pages.addWidget(gradient_box)
            fill_pages.addWidget(pattern_box)
            kinds = ["color", "gradient", "pattern"]
            fill_pages.setCurrentIndex(max(0, kinds.index(p.get("fill_type", "color"))
                                           if p.get("fill_type") in kinds else 0))

            def fill_changed(index: int) -> None:
                fill_pages.setCurrentIndex(index)
                self._set(p, "fill_type", fill_type.itemData(index))
            fill_type.activated.connect(fill_changed)
            return self._page(title, [structure, self._group("", [fill_line, fill_pages])])
        return self._disabled_page(title)

    def _bevel_contour_page(self) -> QWidget:
        p = self.style.effects["bevel"].params
        elements = self._group(self.tr("Elements"), [
            self._contour(p, "contour", "contour_anti_alias", self.tr("Contour:"), "bevel_contour"),
            self._slider(p, "contour_range", self.tr("Range:"), "%", "bevel_contour_range"),
        ])
        return self._page(self.tr("Contour"), [elements])

    def _bevel_texture_page(self) -> QWidget:
        """«Текстура» тиснення, як у CS5: візерунок, масштаб, глибина, «Інверсія»,
        «Зв'язати з шаром»."""
        p = self.style.effects["bevel"].params
        fields = self._pattern_fields(p, "bevel_texture", "texture_pattern", "texture_scale",
                                      "texture_link", "texture_offset")
        depth = self._slider(p, "texture_depth", self.tr("Depth:"), "%", "bevel_texture_depth",
                             low=-1000, high=1000)
        invert = self._check(p, "texture_invert", self.tr("Invert"), "bevel_texture_invert")
        elements = self._group(self.tr("Elements"), [fields[0], fields[1], depth, invert,
                                                     fields[2]])
        return self._page(self.tr("Texture"), [elements])


class NewStyleDialog(QDialog):
    """«Новий стиль»: назва і що включити."""

    def __init__(self, name: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("New Style"))
        self.name = QLineEdit(name, self)
        self.name.setObjectName("style_name")
        self.name.selectAll()
        self.effects = QCheckBox(self.tr("Include Layer Effects"), self)
        self.effects.setChecked(True)
        self.blending = QCheckBox(self.tr("Include Layer Blending Options"), self)
        self.blending.setChecked(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QGridLayout(self)
        layout.addWidget(QLabel(self.tr("Name:"), self), 0, 0)
        layout.addWidget(self.name, 0, 1)
        layout.addWidget(self.effects, 1, 1)
        layout.addWidget(self.blending, 2, 1)
        layout.addWidget(buttons, 3, 0, 1, 2)


class ScaleEffectsDialog(QDialog):
    """«Масштабувати ефекти…»: масштаб 1…1000 %."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Scale Layer Effects"))
        self.scale = SliderField(self.tr("Scale:"), 1, 1000, 100, "%", "scale_effects", self)
        self.scale.slider.setRange(1, 1000)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.scale)
        layout.addWidget(buttons)


class GlobalLightDialog(QDialog):
    """«Глобальне освітлення»: кут і висота для всіх ефектів документа."""

    changed = Signal(int, int)

    def __init__(self, angle: int, altitude: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Global Light"))
        self.dial = AngleDial(self)
        self.dial.set_angle(angle)
        self.angle = QSpinBox(self)
        self.angle.setObjectName("global_angle")
        self.angle.setRange(-180, 180)
        self.angle.setSuffix("°")
        self.angle.setValue(angle)
        self.altitude = QSpinBox(self)
        self.altitude.setObjectName("global_altitude")
        self.altitude.setRange(0, 90)
        self.altitude.setSuffix("°")
        self.altitude.setValue(altitude)
        self.dial.changed.connect(self.angle.setValue)
        self.angle.valueChanged.connect(self.dial.set_angle)
        self.angle.valueChanged.connect(lambda _v: self._emit())
        self.altitude.valueChanged.connect(lambda _v: self._emit())
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        grid = QGridLayout(self)
        grid.addWidget(QLabel(self.tr("Angle:"), self), 0, 0)
        grid.addWidget(self.dial, 0, 1)
        grid.addWidget(self.angle, 0, 2)
        grid.addWidget(QLabel(self.tr("Altitude:"), self), 1, 0)
        grid.addWidget(self.altitude, 1, 2)
        grid.addWidget(buttons, 2, 0, 1, 3)

    def _emit(self) -> None:
        self.changed.emit(self.angle.value(), self.altitude.value())

    def values(self) -> tuple[int, int]:
        return self.angle.value(), self.altitude.value()
