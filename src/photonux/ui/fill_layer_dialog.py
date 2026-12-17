"""Вікно «Заливка градієнтом» (шар-заливка), як у CS5: «Градієнт», «Стиль»,
«Кут», «Масштаб», «Інверсія», «Дизеринг», «Вирівняти по шару». Поки вікно
відкрите, шар показує зміни одразу, а перетягування по зображенню зсуває
центр градієнта. «Скасувати» повертає те, що було."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QSpinBox, QVBoxLayout,
)

from photonux.core import fill_layer as fl
from photonux.core import gradient as gr
from photonux.ui.gradient_map_dialog import resolved
from photonux.ui.gradient_widgets import STYLE_TITLES, GradientPicker


class ImageDrag(QObject):
    """Перетягування по зображенню, поки відкрите вікно: зсув центру градієнта
    (у частках полотна) або, з pixels=True, зсув візерунка (у пікселях).
    get() — поточний зсув, put(зсув) — новий."""

    def __init__(self, parent, canvas, get, put, pixels: bool = False) -> None:
        super().__init__(parent)
        self.pixels = pixels
        self.canvas = canvas
        self.get = get
        self.put = put
        self.start = None
        QApplication.instance().installEventFilter(self)

    def remove(self) -> None:
        QApplication.instance().removeEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        canvas = self.canvas
        try:
            viewport = canvas.viewport() if canvas is not None else None
        except RuntimeError:     # полотно вже закрито, а вікно — ні
            self.canvas = None
            self.remove()
            return False
        if viewport is None or obj is not viewport:
            return False
        kind = event.type()
        if kind not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
                        QEvent.Type.MouseButtonRelease):
            return False
        inverse, _ok = canvas.viewportTransform().inverted()
        pos = inverse.map(event.position() + QPointF(0.5, 0.5))
        if kind == QEvent.Type.MouseButtonPress:
            self.start = (pos.x(), pos.y(), tuple(self.get()))
        elif kind == QEvent.Type.MouseMove and self.start is not None:
            x0, y0, (ox, oy) = self.start
            doc = canvas.document
            if self.pixels() if callable(self.pixels) else self.pixels:
                self.put((ox + round(pos.x() - x0), oy + round(pos.y() - y0)))
            else:
                self.put((ox + (pos.x() - x0) / doc.width, oy + (pos.y() - y0) / doc.height))
        elif kind == QEvent.Type.MouseButtonRelease:
            self.start = None
        return True


class GradientFillDialog(QDialog):
    """apply(content) викликається на кожну зміну (показ наживо)."""

    def __init__(self, window, content: fl.FillContent, apply=None, canvas=None,
                 parent=None) -> None:
        super().__init__(parent if parent is not None else window)
        self.setWindowTitle(self.tr("Gradient Fill"))
        self.window_ = window
        self.content = content.copy()
        self.apply = apply
        self.canvas = canvas
        self.picker = GradientPicker(window.gradient_library, window.current_colors,
                                     window.ask_color, self, width=180, height=22)
        self.picker.set_gradient(self.content.gradient)
        self.picker.reverse = self.content.reverse
        self.picker.refresh()
        self.picker.changed.connect(self._gradient_changed)
        self.style = QComboBox(self)
        for kind in gr.TYPES:
            self.style.addItem(QCoreApplication.translate("Gradients", STYLE_TITLES[kind]), kind)
        self.style.setCurrentIndex(max(0, self.style.findData(self.content.style)))
        self.style.activated.connect(lambda _i: self._set("style", self.style.currentData()))
        self.angle = QSpinBox(self)
        self.angle.setRange(-180, 180)
        self.angle.setSuffix("°")
        self.angle.setValue(int(round(self.content.angle)))
        self.angle.valueChanged.connect(lambda v: self._set("angle", float(v)))
        self.scale = QSpinBox(self)
        self.scale.setRange(10, 150)
        self.scale.setSuffix("%")
        self.scale.setValue(int(round(self.content.scale * 100)))
        self.scale.valueChanged.connect(lambda v: self._set("scale", v / 100))
        self.reverse = QCheckBox(self.tr("Reverse"), self)
        self.reverse.setChecked(self.content.reverse)
        self.reverse.toggled.connect(self._reverse)
        self.dither = QCheckBox(self.tr("Dither"), self)
        self.dither.setChecked(self.content.dither)
        self.dither.toggled.connect(lambda on: self._set("dither", on))
        self.align = QCheckBox(self.tr("Align with layer"), self)
        self.align.setChecked(self.content.align)
        self.align.toggled.connect(lambda on: self._set("align", on))
        form = QFormLayout()
        form.addRow(self.tr("Gradient:"), self.picker)
        form.addRow(self.tr("Style:"), self.style)
        form.addRow(self.tr("Angle:"), self.angle)
        form.addRow(self.tr("Scale:"), self.scale)
        checks = QHBoxLayout()
        for check in (self.reverse, self.dither, self.align):
            checks.addWidget(check)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(checks)
        layout.addWidget(buttons)
        self._drag = None
        if canvas is not None:
            self._drag = ImageDrag(self, canvas, lambda: self.content.offset,
                                   lambda offset: self._set("offset", offset))
            self.finished.connect(self._cleanup)

    def _cleanup(self) -> None:
        if self._drag is not None:
            self._drag.remove()
            self._drag = None

    def _gradient_changed(self) -> None:
        self.content.gradient = resolved(self.picker.gradient(), self.window_.current_colors)
        self.changed()

    def _reverse(self, on: bool) -> None:
        self.picker.reverse = on
        self.picker.refresh()
        self._set("reverse", on)

    def _set(self, attr: str, value) -> None:
        setattr(self.content, attr, value)
        self.changed()

    def changed(self) -> None:
        if self.apply is not None:
            self.apply(self.content.copy())


class PatternFillDialog(QDialog):
    """Вікно «Заливка візерунком» (шар-заливка), як у CS5: візерунок з кнопками
    «Створити новий набір із цього візерунка» і «Прив'язати до початку», масштаб,
    «Зв'язати з шаром». Перетягування по зображенню зсуває візерунок.
    apply(content) викликається на кожну зміну (показ наживо)."""

    def __init__(self, window, content: fl.FillContent, apply=None, canvas=None,
                 parent=None) -> None:
        from PySide6.QtWidgets import QPushButton, QToolButton

        from photonux.core import pattern as pt
        from photonux.ui.icons import icon
        from photonux.ui.pattern_widgets import PatternPicker

        super().__init__(parent if parent is not None else window)
        self.setWindowTitle(self.tr("Pattern Fill"))
        self.content = content.copy()
        if self.content.pattern is None:
            self.content.pattern = pt.default_pattern()
        self.apply = apply
        self.picker = PatternPicker(None, self, size=48)
        self.picker.setObjectName("fill_pattern")
        self.picker.set_pattern(self.content.pattern)
        self.picker.changed.connect(lambda: self._set("pattern", self.picker.pattern().copy()))
        self.new_preset = QToolButton(self)
        self.new_preset.setIcon(icon("square_plus"))
        self.new_preset.setToolTip(self.tr("Create a new preset from this pattern"))
        self.new_preset.clicked.connect(self._new_preset)
        self.snap = QPushButton(self.tr("Snap to Origin"), self)
        self.snap.setObjectName("snap_to_origin")
        self.snap.clicked.connect(lambda: self._set("phase", (0.0, 0.0)))
        self.scale = QSpinBox(self)
        self.scale.setObjectName("pattern_scale")
        self.scale.setRange(1, 1000)
        self.scale.setSuffix("%")
        self.scale.setValue(int(round(self.content.pattern_scale * 100)))
        self.scale.valueChanged.connect(lambda v: self._set("pattern_scale", v / 100))
        self.link = QCheckBox(self.tr("Link with Layer"), self)
        self.link.setObjectName("link_with_layer")
        self.link.setChecked(self.content.link)
        self.link.toggled.connect(lambda on: self._set("link", on))
        top = QHBoxLayout()
        top.addWidget(self.picker)
        side = QVBoxLayout()
        side.addWidget(self.new_preset)
        side.addStretch(1)
        top.addLayout(side)
        top.addStretch(1)
        top.addWidget(self.snap)
        form = QFormLayout()
        form.addRow(self.tr("Scale:"), self.scale)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(form)
        layout.addWidget(self.link)
        layout.addWidget(buttons)
        self._drag = None
        if canvas is not None:
            self._drag = ImageDrag(self, canvas, lambda: self.content.phase,
                                   lambda phase: self._set("phase", phase), pixels=True)
            self.finished.connect(self._cleanup)

    def _cleanup(self) -> None:
        if self._drag is not None:
            self._drag.remove()
            self._drag = None

    def _new_preset(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        from photonux.core.pattern import Pattern
        from photonux.ui.pattern_widgets import shared_library

        library = shared_library()
        name, ok = QInputDialog.getText(self, self.tr("Pattern Name"), self.tr("Name:"),
                                        text=self.content.pattern.name or library.next_name())
        if ok:
            library.add(Pattern(name.strip() or library.next_name(),
                                self.content.pattern.pixels))

    def _set(self, attr: str, value) -> None:
        setattr(self.content, attr, value)
        if self.apply is not None:
            self.apply(self.content.copy())
