"""Вікно «Виконати заливку» (Shift+F5, Shift+Backspace), як у CS5.

«Вміст»: що заливати («Використати»: основний чи фоновий колір, «Колір…»,
«З урахуванням вмісту», «Візерунок» з вибором візерунка, чорний, 50 % сірого,
білий; «Історія» поки сіра). «Накладання»: режим, непрозорість, «Зберегти
прозорість».
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QVBoxLayout,
)

from photonux.core import fill as fl
from photonux.ui.tool_options import blend_combo


@dataclass
class FillOptions:
    """Останні значення вікна (CS5 пам'ятає їх до кінця сеансу)."""
    use: str = fl.FOREGROUND
    color: tuple[int, int, int] = (0, 0, 0)    # для «Колір…»
    mode: str = "normal"
    opacity: int = 100
    preserve: bool = False
    pattern: object = None                     # для «Візерунок» (core.pattern.Pattern)


class FillDialog(QDialog):
    def __init__(self, window, options: FillOptions, has_selection: bool,
                 preserve_allowed: bool) -> None:
        super().__init__(window)
        self.window_ = window
        self.setWindowTitle(self.tr("Fill"))
        self.color = options.color

        self.use = QComboBox(self)
        self.use.setObjectName("use")
        names = {
            fl.FOREGROUND: self.tr("Foreground Color"),
            fl.BACKGROUND: self.tr("Background Color"),
            fl.COLOR: self.tr("Color..."),
            fl.CONTENT_AWARE: self.tr("Content-Aware"),
            fl.PATTERN: self.tr("Pattern"),
            fl.HISTORY: self.tr("History"),
            fl.BLACK: self.tr("Black"),
            fl.GRAY: self.tr("50% Gray"),
            fl.WHITE: self.tr("White"),
        }
        for key in fl.FILL_USES:
            if key in (fl.CONTENT_AWARE, fl.BLACK):
                self.use.insertSeparator(self.use.count())   # групи, як у списку CS5
            self.use.addItem(names[key], key)
            disabled = key == fl.HISTORY or (
                key == fl.CONTENT_AWARE and not has_selection)
            if disabled:
                self.use.model().item(self.use.count() - 1).setEnabled(False)
        use = options.use
        if use == fl.CONTENT_AWARE and not has_selection:
            use = fl.FOREGROUND
        self.use.setCurrentIndex(self.use.findData(use))
        self._last_use = self.use.currentIndex()
        self.use.activated.connect(self._use_chosen)

        self.mode = blend_combo(self, painting=False)
        self.mode.setCurrentIndex(max(0, self.mode.findData(options.mode)))
        self.opacity = QSpinBox(self)
        self.opacity.setObjectName("opacity")
        self.opacity.setRange(1, 100)
        self.opacity.setSuffix(" %")
        self.opacity.setValue(options.opacity)
        self.preserve = QCheckBox(self.tr("Preserve Transparency"), self)
        self.preserve.setChecked(options.preserve and preserve_allowed)
        self.preserve.setEnabled(preserve_allowed)

        from photonux.ui.pattern_widgets import PatternPicker
        self.pattern = PatternPicker(None, self)
        self.pattern.setObjectName("custom_pattern")
        if options.pattern is not None:
            self.pattern.set_pattern(options.pattern)
        contents = QGroupBox(self.tr("Contents"), self)
        cgrid = QGridLayout(contents)
        cgrid.addWidget(QLabel(self.tr("Use:"), self), 0, 0)
        cgrid.addWidget(self.use, 0, 1)
        self.pattern_label = QLabel(self.tr("Custom Pattern:"), self)
        cgrid.addWidget(self.pattern_label, 1, 0)
        cgrid.addWidget(self.pattern, 1, 1)
        self._pattern_shown()
        blending = QGroupBox(self.tr("Blending"), self)
        grid = QGridLayout(blending)
        grid.addWidget(QLabel(self.tr("Mode:"), self), 0, 0)
        grid.addWidget(self.mode, 0, 1)
        grid.addWidget(QLabel(self.tr("Opacity:"), self), 1, 0)
        grid.addWidget(self.opacity, 1, 1)
        grid.addWidget(self.preserve, 2, 0, 1, 2)

        ok = QPushButton(self.tr("OK"), self)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        cancel = QPushButton(self.tr("Cancel"), self)
        cancel.clicked.connect(self.reject)
        buttons = QVBoxLayout()
        buttons.addWidget(ok)
        buttons.addWidget(cancel)
        buttons.addStretch(1)
        left = QVBoxLayout()
        left.addWidget(contents)
        left.addWidget(blending)
        layout = QHBoxLayout(self)
        layout.addLayout(left, 1)
        layout.addLayout(buttons)

    def _use_chosen(self, index: int) -> None:
        """«Колір…» одразу відкриває вибір кольору (як у CS5); скасовано — попередній пункт."""
        if self.use.itemData(index) == fl.COLOR:
            color = self.window_.ask_color(self.color, self.tr("Choose a color:"))
            if color is None:
                self.use.setCurrentIndex(self._last_use)
                return
            self.color = tuple(color)
        self._last_use = index
        self._pattern_shown()

    def _pattern_shown(self) -> None:
        """«Власний візерунок» активний лише для «Візерунка» (як у CS5)."""
        on = self.use.currentData() == fl.PATTERN
        self.pattern.setEnabled(on)
        self.pattern_label.setEnabled(on)

    def options(self) -> FillOptions:
        return FillOptions(self.use.currentData(), self.color, self.mode.currentData(),
                           self.opacity.value(), self.preserve.isChecked(),
                           self.pattern.pattern())
