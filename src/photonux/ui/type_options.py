"""Панель параметрів інструмента «Горизонтальний текст» (T), як у CS5 (етап 14а).

Зліва направо: перемикач орієнтації, гарнітура, накреслення, кегль, метод
згладжування, три кнопки вирівнювання, колір тексту, «Деформувати текст»,
кнопка палітр «Символ» і «Абзац», а під час набору — ✓ і ⊘.

Значення беруться з того, що зараз редагується (символ біля курсора чи
виділення), з вибраного текстового шару або зі стилю для нового тексту.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QLocale, Signal
from PySide6.QtGui import QFont, QFontDatabase, QIcon, QTransform
from PySide6.QtWidgets import QComboBox, QFontComboBox, QToolButton

from photonux.core import text as tx
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.ui.icons import icon
from photonux.ui.tool_options import ToolOptions, _set_combo

# Кеглі в списку, як у CS5
SIZES = (6, 8, 9, 10, 11, 12, 14, 18, 24, 30, 36, 48, 60, 72)

ANTIALIAS_TITLES = {
    tx.ANTIALIAS_NONE: QT_TRANSLATE_NOOP("TypeOptions", "None"),
    tx.ANTIALIAS_SHARP: QT_TRANSLATE_NOOP("TypeOptions", "Sharp"),
    tx.ANTIALIAS_CRISP: QT_TRANSLATE_NOOP("TypeOptions", "Crisp"),
    tx.ANTIALIAS_STRONG: QT_TRANSLATE_NOOP("TypeOptions", "Strong"),
    tx.ANTIALIAS_SMOOTH: QT_TRANSLATE_NOOP("TypeOptions", "Smooth"),
}
ALIGN_TITLES = {
    tx.ALIGN_LEFT: QT_TRANSLATE_NOOP("TypeOptions", "Left align text"),
    tx.ALIGN_CENTER: QT_TRANSLATE_NOOP("TypeOptions", "Center text"),
    tx.ALIGN_RIGHT: QT_TRANSLATE_NOOP("TypeOptions", "Right align text"),
}
# Вертикальний текст: ті самі кнопки вирівнюють угору / по центру / донизу (як у CS5)
VERTICAL_ALIGN_TITLES = {
    tx.ALIGN_LEFT: QT_TRANSLATE_NOOP("TypeOptions", "Top align text"),
    tx.ALIGN_CENTER: QT_TRANSLATE_NOOP("TypeOptions", "Center text"),
    tx.ALIGN_RIGHT: QT_TRANSLATE_NOOP("TypeOptions", "Bottom align text"),
}


def turned_icon(name: str) -> QIcon:
    """Значок, повернутий на 90° за годинниковою стрілкою (кнопки вертикального тексту)."""
    pixmap = icon(name).pixmap(24, 24)
    return QIcon(pixmap.transformed(QTransform().rotate(90)))


def align_look(key: str, name: str, vertical: bool, titles: dict, vertical_titles: dict,
               context: str) -> tuple[QIcon, str]:
    """Значок і підказка кнопки вирівнювання для горизонтального чи вертикального тексту."""
    if vertical:
        return turned_icon(name), QCoreApplication.translate(context, vertical_titles[key])
    return icon(name), QCoreApplication.translate(context, titles[key])


def size_text(points: float) -> str:
    """«12 пт», дробові — з десятковим знаком мови інтерфейсу («12,5 пт»)."""
    value = f"{points:.2f}".rstrip("0").rstrip(".")
    return (value.replace(".", QLocale().decimalPoint()) + " "
            + QCoreApplication.translate("TypeOptions", "pt"))


def parse_size(text: str) -> float | None:
    """Кегль із поля («14», «14 pt», «14,5»). None — не число."""
    cleaned = text.replace(QCoreApplication.translate("TypeOptions", "pt"), "")
    cleaned = cleaned.replace("pt", "").replace(",", ".").strip()
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if value > 0 else None


class TypeOptions(ToolOptions):
    """Параметри «Тексту». changed(kind, зміни): kind — "char", "paragraph" чи "antialias"."""

    changed = Signal(str, dict)
    commit_requested = Signal()
    cancel_requested = Signal()
    color_requested = Signal()
    panels_requested = Signal()
    orientation_requested = Signal()

    def build(self) -> None:
        # Джерело значень: функція вікна → TypeState
        self.state = None
        self._vertical = None
        self.orientation = QToolButton(self)
        self.orientation.setIcon(icon("type_vertical"))
        self.orientation.setToolTip(self.tr("Toggle text orientation"))
        self.orientation.setAutoRaise(True)
        self.orientation.clicked.connect(self.orientation_requested.emit)
        self.row.addWidget(self.orientation)
        self.family = QFontComboBox(self)
        self.family.setMaximumWidth(190)
        self.family.setToolTip(self.tr("Set the font family"))
        self.family.activated.connect(self._family_chosen)
        self.row.addWidget(self.family)
        self.style_box = QComboBox(self)
        self.style_box.setMinimumWidth(90)
        self.style_box.setToolTip(self.tr("Set the font style"))
        self.style_box.activated.connect(
            lambda _i: self._char(style=self.style_box.currentText()))
        self.row.addWidget(self.style_box)
        self.size = QComboBox(self)
        self.size.setEditable(True)
        self.size.setMinimumWidth(80)
        self.size.setToolTip(self.tr("Set the font size"))
        for value in SIZES:
            self.size.addItem(size_text(value), float(value))
        self.size.activated.connect(self._size_chosen)
        self.size.lineEdit().editingFinished.connect(self._size_typed)
        self.row.addWidget(self.size)
        self.antialias = QComboBox(self)
        self.antialias.setToolTip(self.tr("Set the anti-aliasing method"))
        for key in tx.ANTIALIAS:
            self.antialias.addItem(QCoreApplication.translate("TypeOptions",
                                                              ANTIALIAS_TITLES[key]), key)
        self.antialias.activated.connect(self._antialias_chosen)
        self.row.addWidget(self.antialias)
        self.align_buttons = {}
        for key in (tx.ALIGN_LEFT, tx.ALIGN_CENTER, tx.ALIGN_RIGHT):
            button = QToolButton(self)
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setIcon(icon(f"align_text_{key}"))
            button.setToolTip(QCoreApplication.translate("TypeOptions", ALIGN_TITLES[key]))
            button.clicked.connect(lambda _c=False, k=key: self._align(k))
            self.row.addWidget(button)
            self.align_buttons[key] = button
        self.color = QToolButton(self)
        self.color.setFixedSize(26, 18)
        self.color.setToolTip(self.tr("Set the text color"))
        self.color.clicked.connect(self.color_requested.emit)
        self.row.addWidget(self.color)
        self.warp = QToolButton(self)
        self.warp.setText("T⌒")
        self.warp.setAutoRaise(True)
        self.warp.setToolTip(self.tr("Create warped text"))
        self.warp.setEnabled(False)             # «Деформувати текст» — етап 14б
        self.row.addWidget(self.warp)
        self.panels = QToolButton(self)
        self.panels.setIcon(icon("text_panels"))
        self.panels.setAutoRaise(True)
        self.panels.setToolTip(self.tr("Toggle the Character and Paragraph panels"))
        self.panels.clicked.connect(self.panels_requested.emit)
        self.row.addWidget(self.panels)
        self.cancel = QToolButton(self)
        self.cancel.setIcon(icon("cancel"))
        self.cancel.setAutoRaise(True)
        self.cancel.setToolTip(self.tr("Cancel any current edits"))
        self.cancel.clicked.connect(self.cancel_requested.emit)
        self.commit = QToolButton(self)
        self.commit.setIcon(icon("check"))
        self.commit.setAutoRaise(True)
        self.commit.setToolTip(self.tr("Commit any current edits"))
        self.commit.clicked.connect(self.commit_requested.emit)
        self.row.addStretch(1)
        self.row.addWidget(self.cancel)
        self.row.addWidget(self.commit)

    # --- зміни ---------------------------------------------------------------

    def _current(self):
        """TypeState: що показувати (без вікна — стиль нового тексту з налаштувань)."""
        if self.state is None:
            from photonux.ui.type_tool import TypeState
            s = self.settings
            return TypeState([s.type_style], [s.type_paragraph], s.type_antialias, False, None,
                             s.type_style)
        return self.state()

    def _char(self, **changes) -> None:
        # Стиль нового тексту в tool_settings оновлює вікно (спільно з палітрами)
        self.changed.emit("char", changes)
        self.refresh()

    def _family_chosen(self, _index: int) -> None:
        family = self.family.currentFont().family()
        styles = QFontDatabase.styles(family)
        current = self._current().style.style
        style = current if current in styles else (
            tx.DEFAULT_STYLE if tx.DEFAULT_STYLE in styles else (styles[0] if styles else ""))
        self._char(family=family, style=style)

    def _size_chosen(self, index: int) -> None:
        value = self.size.itemData(index)
        if value is None:
            value = parse_size(self.size.itemText(index))
        if value is not None:
            self._char(size=float(value))

    def _size_typed(self) -> None:
        value = parse_size(self.size.currentText())
        if value is None:
            self.refresh()       # не число — повертаємо, що було
            return
        if abs(value - self._current().style.size) > 1e-9:
            self._char(size=value)

    def _antialias_chosen(self, index: int) -> None:
        value = self.antialias.itemData(index)
        self.changed.emit("antialias", {"antialias": value})
        self.refresh()

    def _align(self, key: str) -> None:
        self.changed.emit("paragraph", {"alignment": key})
        self.refresh()

    def set_color(self, color: tuple) -> None:
        self._char(color=tuple(int(c) for c in color))

    # --- показ ---------------------------------------------------------------

    def refresh(self) -> None:
        state = self._current()
        style, antialias, typing = state.style, state.antialias, state.typing
        alignment = state.paragraphs[0].alignment
        vertical = state.orientation == tx.VERTICAL
        if vertical != self._vertical:
            self._vertical = vertical
            # Кнопка орієнтації показує іншу орієнтацію (куди перемкне)
            self.orientation.setIcon(icon("type_horizontal" if vertical else "type_vertical"))
            for key, button in self.align_buttons.items():
                look = align_look(key, f"align_text_{key}", vertical, ALIGN_TITLES,
                                  VERTICAL_ALIGN_TITLES, "TypeOptions")
                button.setIcon(look[0])
                button.setToolTip(look[1])
        widgets = (self.family, self.style_box, self.size, self.antialias)
        for widget in widgets:
            widget.blockSignals(True)
        self.family.setCurrentFont(QFont(style.family))
        self.style_box.clear()
        styles = QFontDatabase.styles(self.family.currentFont().family()) or [style.style]
        self.style_box.addItems(styles)
        if style.style in styles:
            self.style_box.setCurrentText(style.style)
        self.size.setEditText(size_text(style.size))
        _set_combo(self.antialias, antialias)
        for widget in widgets:
            widget.blockSignals(False)
        for key, button in self.align_buttons.items():
            button.setChecked(key == alignment or (key == tx.ALIGN_LEFT
                                                   and alignment.startswith("justify")))
        r, g, b = style.color
        self.color.setStyleSheet(f"background: rgb({r}, {g}, {b}); border: 1px solid #555;")
        self.commit.setVisible(typing)
        self.cancel.setVisible(typing)
