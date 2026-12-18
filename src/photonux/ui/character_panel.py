"""Палітра «Символ» («Вікно → Символ»), як у CS5 (етап 14а).

Зверху вниз: гарнітура й накреслення; кегль і інтерліньяж; кернінг і
трекінг; вертикальний і горизонтальний масштаб; зсув базової лінії й колір;
вісім кнопок («Напівжирний», «Курсив», «Усі прописні», «Капітель»,
«Верхній індекс», «Нижній індекс», «Підкреслений», «Закреслений»); мова й
метод згладжування.

Поле порожнє, якщо у виділенні кілька різних значень (як у CS5). Зміна
поля діє на виділений текст, на весь вибраний текстовий шар або на стиль
нового тексту — це вирішує вікно (сигнал changed).

Відхилення від CS5: значки полів — власні короткі позначки замість значків
Adobe; «перетягування по значку» для зміни числа не зроблено.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QLocale, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QComboBox, QFontComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QToolButton,
    QVBoxLayout, QWidget,
)

from photonux.core import text as tx
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.ui.type_options import ANTIALIAS_TITLES, SIZES, parse_size, size_text

MIXED = object()        # у виділенні кілька різних значень — поле порожнє

LEADINGS = SIZES
KERNINGS = (-100, -75, -50, -25, -10, -5, 0, 5, 10, 25, 50, 75, 100, 200)
TRACKINGS = KERNINGS

# Мови («Мова» у CS5 — для словників; поки лише зберігається)
LANGUAGES = {
    "uk": QT_TRANSLATE_NOOP("CharacterPanel", "Ukrainian"),
    "en_US": QT_TRANSLATE_NOOP("CharacterPanel", "English: USA"),
    "en_GB": QT_TRANSLATE_NOOP("CharacterPanel", "English: UK"),
    "de": QT_TRANSLATE_NOOP("CharacterPanel", "German"),
    "fr": QT_TRANSLATE_NOOP("CharacterPanel", "French"),
    "pl": QT_TRANSLATE_NOOP("CharacterPanel", "Polish"),
    "ru": QT_TRANSLATE_NOOP("CharacterPanel", "Russian"),
}

# Кнопки стилю: (поле, позначка, підказка, як намалювати позначку)
TOGGLES = (
    ("faux_bold", "T", QT_TRANSLATE_NOOP("CharacterPanel", "Faux Bold"), "bold"),
    ("faux_italic", "T", QT_TRANSLATE_NOOP("CharacterPanel", "Faux Italic"), "italic"),
    ("all_caps", "TT", QT_TRANSLATE_NOOP("CharacterPanel", "All Caps"), ""),
    ("small_caps", "Tт", QT_TRANSLATE_NOOP("CharacterPanel", "Small Caps"), ""),
    (tx.POSITION_SUPER, "T¹", QT_TRANSLATE_NOOP("CharacterPanel", "Superscript"), ""),
    (tx.POSITION_SUB, "T₁", QT_TRANSLATE_NOOP("CharacterPanel", "Subscript"), ""),
    ("underline", "T", QT_TRANSLATE_NOOP("CharacterPanel", "Underline"), "underline"),
    ("strikethrough", "T", QT_TRANSLATE_NOOP("CharacterPanel", "Strikethrough"), "strike"),
)


def common(values):
    """Одне значення для поля або MIXED, якщо значення різні."""
    values = list(values)
    first = values[0]
    return first if all(v == first for v in values[1:]) else MIXED


def number_text(value: float, suffix: str = "") -> str:
    """Число з десятковим знаком мови інтерфейсу, без зайвих нулів."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    if text == "-0":
        text = "0"
    text = text.replace(".", QLocale().decimalPoint())
    return f"{text} {suffix}" if suffix else text


def parse_number(text: str, suffix: str = "") -> float | None:
    """Число з поля («12», «12,5 пт», «-3 %»). None — не число."""
    cleaned = text.replace(suffix, "") if suffix else text
    cleaned = cleaned.replace("%", "").replace("pt", "").replace(",", ".").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def points() -> str:
    return QCoreApplication.translate("TypeOptions", "pt")


class NumberField(QLineEdit):
    """Поле числа з одиницею (пт або %): Enter чи вихід із поля — нове значення."""

    edited = Signal(float)

    def __init__(self, suffix: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.suffix = suffix
        self._value = MIXED
        self.setMaximumWidth(80)
        self.editingFinished.connect(self._finished)

    def set_value(self, value) -> None:
        self._value = value
        self.setText("" if value is MIXED else number_text(value, self.suffix))

    def _finished(self) -> None:
        value = parse_number(self.text(), self.suffix)
        if value is None:
            self.set_value(self._value)       # не число — повертаємо, що було
            return
        if self._value is MIXED or abs(value - self._value) > 1e-9:
            self._value = value
            self.edited.emit(value)
            return
        self.set_value(self._value)


def _labeled(text: str, tip: str, widget: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    label = QLabel(text)
    label.setToolTip(tip)
    label.setMinimumWidth(22)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    widget.setToolTip(tip)
    row.addWidget(label)
    row.addWidget(widget, 1)
    return row


def _set_combo_text(combo: QComboBox, text: str) -> None:
    combo.blockSignals(True)
    combo.setEditText(text)
    combo.blockSignals(False)


class CharacterPanel(QWidget):
    """Поля стилю символів. changed(kind, зміни): kind — "char" або "antialias"."""

    changed = Signal(str, dict)
    color_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = None           # функція вікна → TypeState
        self._kerning = MIXED
        self._tracking = MIXED
        self._size = MIXED
        self._leading = MIXED
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        grid = QGridLayout()
        layout.addLayout(grid)

        self.family = QFontComboBox(self)
        self.family.setToolTip(self.tr("Set the font family"))
        self.family.activated.connect(self._family_chosen)
        self.style_box = QComboBox(self)
        self.style_box.setToolTip(self.tr("Set the font style"))
        self.style_box.activated.connect(
            lambda _i: self._emit(style=self.style_box.currentText()))
        grid.addWidget(self.family, 0, 0, 1, 2)
        grid.addWidget(self.style_box, 1, 0, 1, 2)

        self.size = self._combo([size_text(v) for v in SIZES], list(map(float, SIZES)))
        self.size.activated.connect(self._size_chosen)
        self.size.lineEdit().editingFinished.connect(self._size_typed)
        self.leading = self._combo([self.tr("(Auto)")] + [size_text(v) for v in LEADINGS],
                                   [None] + list(map(float, LEADINGS)))
        self.leading.activated.connect(self._leading_chosen)
        self.leading.lineEdit().editingFinished.connect(self._leading_typed)
        grid.addLayout(_labeled("tT", self.tr("Set the font size"), self.size), 2, 0)
        grid.addLayout(_labeled("A↕", self.tr("Set the leading"), self.leading), 2, 1)

        self.kerning = self._combo(
            [self.tr("Metrics"), self.tr("Optical")] + [str(v) for v in KERNINGS],
            [tx.KERN_METRICS, tx.KERN_OPTICAL] + list(KERNINGS))
        self.kerning.activated.connect(self._kerning_chosen)
        self.kerning.lineEdit().editingFinished.connect(self._kerning_typed)
        self.tracking = self._combo([str(v) for v in TRACKINGS], list(TRACKINGS))
        self.tracking.activated.connect(self._tracking_chosen)
        self.tracking.lineEdit().editingFinished.connect(self._tracking_typed)
        grid.addLayout(_labeled("V/A", self.tr(
            "Set the kerning between two characters"), self.kerning), 3, 0)
        grid.addLayout(_labeled("VA", self.tr(
            "Set the tracking for the selected characters"), self.tracking), 3, 1)

        self.v_scale = NumberField("%", self)
        self.v_scale.edited.connect(lambda v: self._emit(v_scale=v))
        self.h_scale = NumberField("%", self)
        self.h_scale.edited.connect(lambda v: self._emit(h_scale=v))
        grid.addLayout(_labeled("↕T", self.tr("Vertically scale"), self.v_scale), 4, 0)
        grid.addLayout(_labeled("↔T", self.tr("Horizontally scale"), self.h_scale), 4, 1)

        self.baseline = NumberField(points(), self)
        self.baseline.edited.connect(lambda v: self._emit(baseline_shift=v))
        grid.addLayout(_labeled("Aª", self.tr("Set the baseline shift"), self.baseline), 5, 0)
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel(self.tr("Color:")))
        self.color = QToolButton(self)
        self.color.setFixedSize(40, 18)
        self.color.setToolTip(self.tr("Set the text color"))
        self.color.clicked.connect(self.color_requested.emit)
        color_row.addWidget(self.color)
        color_row.addStretch(1)
        grid.addLayout(color_row, 5, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(1)
        self.toggles: dict[str, QToolButton] = {}
        for name, mark, tip, look in TOGGLES:
            button = QToolButton(self)
            button.setText(mark)
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setToolTip(QCoreApplication.translate("CharacterPanel", tip))
            font = button.font()
            font.setBold(look == "bold")
            font.setItalic(look == "italic")
            font.setUnderline(look == "underline")
            font.setStrikeOut(look == "strike")
            button.setFont(font)
            button.clicked.connect(lambda _c=False, n=name: self._toggle(n))
            buttons.addWidget(button)
            self.toggles[name] = button
        buttons.addStretch(1)
        layout.addLayout(buttons)

        bottom = QHBoxLayout()
        self.language = QComboBox(self)
        self.language.setToolTip(self.tr("Set the language on selected characters for "
                                         "hyphenation and spelling"))
        for key, title in LANGUAGES.items():
            self.language.addItem(QCoreApplication.translate("CharacterPanel", title), key)
        self.language.activated.connect(
            lambda i: self._emit(language=self.language.itemData(i)))
        bottom.addWidget(self.language, 1)
        aa = QLabel("aa")
        bottom.addWidget(aa)
        self.antialias = QComboBox(self)
        self.antialias.setToolTip(self.tr("Set the anti-aliasing method"))
        aa.setToolTip(self.antialias.toolTip())
        for key in tx.ANTIALIAS:
            self.antialias.addItem(QCoreApplication.translate("TypeOptions",
                                                              ANTIALIAS_TITLES[key]), key)
        self.antialias.activated.connect(
            lambda i: self.changed.emit("antialias",
                                        {"antialias": self.antialias.itemData(i)}))
        bottom.addWidget(self.antialias, 1)
        layout.addLayout(bottom)
        layout.addStretch(1)

    def _combo(self, titles: list, values: list) -> QComboBox:
        combo = QComboBox(self)
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        combo.setMinimumWidth(70)
        for title, value in zip(titles, values, strict=True):
            combo.addItem(title, value)
        return combo

    # --- зміни ---------------------------------------------------------------

    def _emit(self, **changes) -> None:
        self.changed.emit("char", changes)

    def _family_chosen(self, _index: int) -> None:
        family = self.family.currentFont().family()
        styles = QFontDatabase.styles(family)
        current = self.style_box.currentText()
        style = current if current in styles else (
            tx.DEFAULT_STYLE if tx.DEFAULT_STYLE in styles else (styles[0] if styles else ""))
        self._emit(family=family, style=style)

    def _size_chosen(self, index: int) -> None:
        self._emit(size=float(self.size.itemData(index)))

    def _size_typed(self) -> None:
        value = parse_size(self.size.currentText())
        if value is None:
            self.refresh()
        elif self._size is MIXED or abs(value - self._size) > 1e-9:
            self._emit(size=value)

    def _leading_chosen(self, index: int) -> None:
        self._emit(leading=self.leading.itemData(index))

    def _leading_typed(self) -> None:
        text = self.leading.currentText()
        if text == self.leading.itemText(0):
            if self._leading is not None:
                self._emit(leading=None)
            return
        value = parse_size(text)
        if value is None:
            self.refresh()
        elif self._leading in (MIXED, None) or abs(value - self._leading) > 1e-9:
            self._emit(leading=value)

    def _kerning_chosen(self, index: int) -> None:
        self._emit(kerning=self.kerning.itemData(index))

    def _kerning_typed(self) -> None:
        text = self.kerning.currentText()
        for i in (0, 1):
            if text == self.kerning.itemText(i):
                if self._kerning != self.kerning.itemData(i):
                    self._emit(kerning=self.kerning.itemData(i))
                return
        value = parse_number(text)
        if value is None:
            self.refresh()
        elif self._kerning != int(round(value)):
            self._emit(kerning=int(round(value)))

    def _tracking_chosen(self, index: int) -> None:
        self._emit(tracking=self.tracking.itemData(index))

    def _tracking_typed(self) -> None:
        value = parse_number(self.tracking.currentText())
        if value is None:
            self.refresh()
        elif self._tracking != int(round(value)):
            self._emit(tracking=int(round(value)))

    def _toggle(self, name: str) -> None:
        on = self.toggles[name].isChecked()
        if name in (tx.POSITION_SUPER, tx.POSITION_SUB):
            self._emit(position=name if on else tx.POSITION_NORMAL)
        else:
            self._emit(**{name: on})

    # --- показ -------------------------------------------------------------

    def refresh(self) -> None:
        if self.state is None:
            return
        state = self.state()
        chars = state.chars
        family = common(st.family for st in chars)
        style = common(st.style for st in chars)
        self._size = common(st.size for st in chars)
        self._leading = common(st.leading for st in chars)
        self._kerning = common(st.kerning for st in chars)
        self._tracking = common(st.tracking for st in chars)
        widgets = (self.family, self.style_box, self.language, self.antialias)
        for widget in widgets:
            widget.blockSignals(True)
        if family is MIXED:
            self.family.setEditText("")
            self.style_box.clear()
        else:
            self.family.setCurrentFont(QFont(family))
            self.style_box.clear()
            styles = QFontDatabase.styles(self.family.currentFont().family()) or [chars[0].style]
            self.style_box.addItems(styles)
            if style is MIXED or style not in styles:
                self.style_box.setCurrentIndex(-1)
            else:
                self.style_box.setCurrentText(style)
        language = common(st.language for st in chars)
        self.language.setCurrentIndex(-1 if language is MIXED else self.language.findData(language))
        self.antialias.setCurrentIndex(self.antialias.findData(state.antialias))
        for widget in widgets:
            widget.blockSignals(False)
        _set_combo_text(self.size, "" if self._size is MIXED else size_text(self._size))
        if self._leading is MIXED:
            _set_combo_text(self.leading, "")
        elif self._leading is None:
            _set_combo_text(self.leading, self.leading.itemText(0))
        else:
            _set_combo_text(self.leading, size_text(self._leading))
        if self._kerning is MIXED:
            _set_combo_text(self.kerning, "")
        elif isinstance(self._kerning, str):
            _set_combo_text(self.kerning, self.kerning.itemText(self.kerning.findData(
                self._kerning)))
        else:
            _set_combo_text(self.kerning, str(self._kerning))
        _set_combo_text(self.tracking, "" if self._tracking is MIXED else str(self._tracking))
        self.v_scale.set_value(common(st.v_scale for st in chars))
        self.h_scale.set_value(common(st.h_scale for st in chars))
        self.baseline.set_value(common(st.baseline_shift for st in chars))
        color = common(st.color for st in chars)
        if color is MIXED:
            self.color.setStyleSheet("border: 1px solid #555;")
        else:
            r, g, b = color
            self.color.setStyleSheet(f"background: rgb({r}, {g}, {b}); border: 1px solid #555;")
        for name, button in self.toggles.items():
            if name in (tx.POSITION_SUPER, tx.POSITION_SUB):
                on = all(st.position == name for st in chars)
            else:
                on = all(getattr(st, name) for st in chars)
            button.blockSignals(True)
            button.setChecked(on)
            button.blockSignals(False)
