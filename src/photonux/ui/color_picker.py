"""Діалог «Вибір кольору», як у CS5.

Кнопка «Додати до зразків» додає новий колір у палітру «Зразки».
Кнопка «Бібліотеки кольорів» перемикає діалог на сторінку книг кольорів
(список «Книга», смуга кольорів книги, список назв); «Палітра кольорів»
повертає назад. Набір літер у списку переходить до кольору з такою назвою.

Велике поле кольорів, вертикальна смуга, новий і поточний колір, поля
H, S, B, R, G, B, L, a, b і HEX. Перемикач біля поля вибирає, яку
складову показує смуга (за замовчуванням — відтінок H), а поле показує
дві інші складові тієї самої моделі.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QCoreApplication, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QPushButton, QRadioButton, QSpinBox, QVBoxLayout,
    QWidget,
)

from photonux.core.color_books import ColorBook, color_books
from photonux.core.color_models import (
    hex_to_rgb, hsb_to_rgb, lab_to_rgb, rgb_to_hex, rgb_to_hsb, rgb_to_lab,
)

FIELD = 256

# Складові: ключ → (модель, номер у моделі, мінімум, максимум)
COMPONENTS = {
    "h": ("hsb", 0, 0, 360), "s": ("hsb", 1, 0, 100), "v": ("hsb", 2, 0, 100),
    "r": ("rgb", 0, 0, 255), "g": ("rgb", 1, 0, 255), "b": ("rgb", 2, 0, 255),
    "L": ("lab", 0, 0, 100), "a": ("lab", 1, -128, 127), "lb": ("lab", 2, -128, 127),
}
# Яка складова йде по горизонталі й вертикалі поля для кожного режиму (як у CS5)
FIELD_AXES = {
    "h": ("s", "v"), "s": ("h", "v"), "v": ("h", "s"),
    "r": ("b", "g"), "g": ("b", "r"), "b": ("r", "g"),
    "L": ("a", "lb"), "a": ("lb", "L"), "lb": ("a", "L"),
}
TO_RGB = {"hsb": hsb_to_rgb, "rgb": lambda c: c, "lab": lab_to_rgb}


class ColorState:
    """Колір у трьох моделях одночасно (щоб не губити відтінок у сірих кольорах)."""

    def __init__(self, rgb) -> None:
        self.set_rgb(rgb)

    def set_rgb(self, rgb, keep_hue: bool = False) -> None:
        self.rgb = [float(c) for c in rgb]
        hsb = list(rgb_to_hsb(self.rgb))
        if keep_hue and hsb[1] == 0:
            hsb[0] = self.hsb[0]
        self.hsb = hsb
        self.lab = list(rgb_to_lab(self.rgb))

    def model(self, name: str) -> list[float]:
        return {"hsb": self.hsb, "rgb": self.rgb, "lab": self.lab}[name]

    def get(self, key: str) -> float:
        model, i, _lo, _hi = COMPONENTS[key]
        return self.model(model)[i]

    def set(self, **values) -> None:
        """Змінити складові однієї моделі й перерахувати інші."""
        models = {COMPONENTS[k][0] for k in values}
        if len(models) != 1:
            raise ValueError("set() змінює складові лише однієї моделі")
        model = models.pop()
        comps = list(self.model(model))
        for key, value in values.items():
            _m, i, lo, hi = COMPONENTS[key]
            comps[i] = min(hi, max(lo, value))
        rgb = [min(255.0, max(0.0, c)) for c in TO_RGB[model](tuple(comps))]
        if model == "hsb":
            self.rgb = rgb
            self.hsb = comps
            self.lab = list(rgb_to_lab(rgb))
        elif model == "lab":
            self.set_rgb(rgb, keep_hue=True)
            self.lab = comps
        else:
            self.set_rgb(rgb, keep_hue=True)

    def rgb8(self) -> tuple[int, int, int]:
        return tuple(int(round(c)) for c in self.rgb)


def _image(rgb: tuple) -> QImage:
    r, g, b = (np.clip(np.rint(c), 0, 255).astype(np.uint8) for c in rgb)
    arr = np.ascontiguousarray(np.stack([r, g, b, np.full_like(r, 255)], -1))
    h, w = arr.shape[:2]
    return QImage(arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()


def field_image(mode: str, state: ColorState, size: int = FIELD) -> QImage:
    """Поле: дві інші складові моделі по осях, третя — як у стані."""
    x_key, y_key = FIELD_AXES[mode]
    model = COMPONENTS[mode][0]
    comps = [np.full((size, size), v, np.float64) for v in state.model(model)]
    _m, xi, xlo, xhi = COMPONENTS[x_key]
    _m, yi, ylo, yhi = COMPONENTS[y_key]
    comps[xi] = np.broadcast_to(np.linspace(xlo, xhi, size)[None, :], (size, size))
    comps[yi] = np.broadcast_to(np.linspace(yhi, ylo, size)[:, None], (size, size))
    return _image(TO_RGB[model](tuple(comps)))


def strip_image(mode: str, state: ColorState, height: int = FIELD, width: int = 20) -> QImage:
    """Смуга: складова режиму згори (максимум) донизу (мінімум)."""
    model, i, lo, hi = COMPONENTS[mode]
    values = list(state.model(model))
    if mode == "h":
        values[1], values[2] = 100.0, 100.0  # смуга відтінків — завжди насичена, як у CS5
    comps = [np.full((height, width), v, np.float64) for v in values]
    comps[i] = np.broadcast_to(np.linspace(hi, lo, height)[:, None], (height, width))
    return _image(TO_RGB[model](tuple(comps)))


class ColorField(QWidget):
    """Велике поле: клік чи перетягування задає дві складові."""

    picked = Signal(float, float)  # частки 0..1 по x і y (y=0 — угорі)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(FIELD + 2, FIELD + 2)
        self.image: QImage | None = None
        self.marker = (0.0, 0.0)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        if self.image is not None:
            p.drawImage(1, 1, self.image)
        p.setPen(QColor("#111111"))
        p.drawRect(0, 0, FIELD + 1, FIELD + 1)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y = 1 + self.marker[0] * (FIELD - 1), 1 + self.marker[1] * (FIELD - 1)
        p.setPen(QPen(QColor("#000000"), 1))
        p.drawEllipse(QPointF(x, y), 6, 6)
        p.setPen(QPen(QColor("#ffffff"), 1))
        p.drawEllipse(QPointF(x, y), 5, 5)

    def _pick(self, event) -> None:
        pos = event.position()
        fx = min(1.0, max(0.0, (pos.x() - 1) / (FIELD - 1)))
        fy = min(1.0, max(0.0, (pos.y() - 1) / (FIELD - 1)))
        self.picked.emit(fx, fy)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pick(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event)


class ColorStrip(QWidget):
    """Вертикальна смуга зі стрілками з боків."""

    picked = Signal(float)  # частка 0..1 (0 — угорі)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(36, FIELD + 2)
        self.image: QImage | None = None
        self.marker = 0.0

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        if self.image is not None:
            p.drawImage(8, 1, self.image)
        p.setPen(QColor("#111111"))
        p.drawRect(7, 0, 21, FIELD + 1)
        y = 1 + self.marker * (FIELD - 1)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#d4d4d4"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(0, y - 5), QPointF(6, y), QPointF(0, y + 5)]))
        p.drawPolygon(QPolygonF([QPointF(36, y - 5), QPointF(30, y), QPointF(36, y + 5)]))

    def _pick(self, event) -> None:
        self.picked.emit(min(1.0, max(0.0, (event.position().y() - 1) / (FIELD - 1))))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pick(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event)


class Swatches(QWidget):
    """«Новий» колір згори, «поточний» знизу."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(64, 68)
        self.new = QColor()
        self.current = QColor()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(QRectF(0, 0, 64, 34), self.new)
        p.fillRect(QRectF(0, 34, 64, 34), self.current)
        p.setPen(QColor("#111111"))
        p.drawRect(0, 0, 63, 67)


class BookStrip(QWidget):
    """Смуга з усіма кольорами книги; клік вибирає колір, стрілки показують вибраний."""

    picked = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(36, FIELD + 2)
        self.book: ColorBook | None = None
        self.index = 0

    def set_book(self, book: ColorBook) -> None:
        self.book = book
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        if self.book is not None:
            n = len(self.book.colors)
            for i, color in enumerate(self.book.colors):
                y0 = 1 + i * FIELD / n
                p.fillRect(QRectF(8, y0, 20, FIELD / n + 1), QColor(*color.rgb))
        p.setPen(QColor("#111111"))
        p.drawRect(7, 0, 21, FIELD + 1)
        if self.book is not None:
            y = 1 + (self.index + 0.5) * FIELD / len(self.book.colors)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(QColor("#d4d4d4"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QPolygonF([QPointF(0, y - 5), QPointF(6, y), QPointF(0, y + 5)]))
            p.drawPolygon(QPolygonF([QPointF(36, y - 5), QPointF(30, y), QPointF(36, y + 5)]))

    def _pick(self, event) -> None:
        if self.book is None:
            return
        n = len(self.book.colors)
        f = min(0.999, max(0.0, (event.position().y() - 1) / FIELD))
        self.picked.emit(int(f * n))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pick(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event)


class ColorPickerDialog(QDialog):
    def __init__(self, color: tuple[int, int, int], title: str, parent=None,
                 swatches=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.swatch_list = swatches  # палітра «Зразки» (None — без неї)
        # Окрема функція, щоб тести могли підмінити вікно назви
        self.ask_name = self._ask_name
        self.state = ColorState(color)
        self.mode = "h"
        self._updating = False

        self.field = ColorField(self)
        self.field.picked.connect(self._field_picked)
        self.strip = ColorStrip(self)
        self.strip.picked.connect(self._strip_picked)
        self.swatches = Swatches(self)
        self.swatches.current = QColor(*color)

        labels = {"h": "H:", "s": "S:", "v": "B:", "r": "R:", "g": "G:", "b": "B:",
                  "L": "L:", "a": "a:", "lb": "b:"}
        units = {"h": "°", "s": "%", "v": "%", "r": "", "g": "", "b": "", "L": "",
                 "a": "", "lb": ""}
        self.radios: dict[str, QRadioButton] = {}
        self.spins: dict[str, QSpinBox] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(4)
        positions = {"h": (0, 0), "s": (1, 0), "v": (2, 0), "r": (4, 0), "g": (5, 0),
                     "b": (6, 0), "L": (0, 3), "a": (1, 3), "lb": (2, 3)}
        for key, (row, col) in positions.items():
            radio = QRadioButton(labels[key], self)
            radio.toggled.connect(lambda on, k=key: on and self._set_mode(k))
            spin = QSpinBox(self)
            _m, _i, lo, hi = COMPONENTS[key]
            spin.setRange(lo, hi)
            spin.setSuffix(units[key])
            spin.setKeyboardTracking(False)
            spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            spin.setFixedWidth(52)
            spin.valueChanged.connect(lambda v, k=key: self._typed(k, v))
            grid.addWidget(radio, row, col)
            grid.addWidget(spin, row, col + 1)
            self.radios[key] = radio
            self.spins[key] = spin
        grid.setColumnMinimumWidth(2, 16)
        self.hex = QLineEdit(self)
        self.hex.setFixedWidth(70)
        self.hex.setMaxLength(7)
        self.hex.editingFinished.connect(self._hex_typed)
        grid.addWidget(QLabel("#", self), 6, 3, Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.hex, 6, 4)

        self.web_only = QCheckBox(self.tr("Only Web Colors"), self)
        self.web_only.toggled.connect(lambda _on: self._snap_web())

        # Кнопки в порядку CS5: OK, Скасувати, Додати до зразків, Бібліотеки кольорів
        std = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)  # лише назви
        ok_button = QPushButton(std.button(QDialogButtonBox.StandardButton.Ok).text(), self)
        ok_button.setDefault(True)
        ok_button.clicked.connect(self.accept)
        cancel_button = QPushButton(std.button(QDialogButtonBox.StandardButton.Cancel).text(), self)
        cancel_button.clicked.connect(self.reject)
        std.deleteLater()
        self.add_swatch_button = QPushButton(self.tr("Add To Swatches"), self)
        self.add_swatch_button.setEnabled(swatches is not None)
        self.add_swatch_button.clicked.connect(self.add_to_swatches)
        self.libraries_button = QPushButton(self.tr("Color Libraries"), self)
        self.libraries_button.clicked.connect(self.toggle_libraries)
        buttons = QWidget(self)
        button_column = QVBoxLayout(buttons)
        button_column.setContentsMargins(0, 0, 0, 0)
        for button in (ok_button, cancel_button, self.add_swatch_button,
                       self.libraries_button):
            button.setAutoDefault(False)
            button_column.addWidget(button)
        ok_button.setAutoDefault(True)

        swatch_box = QVBoxLayout()
        swatch_box.addWidget(QLabel(self.tr("new"), self), 0, Qt.AlignmentFlag.AlignHCenter)
        swatch_box.addWidget(self.swatches, 0, Qt.AlignmentFlag.AlignHCenter)
        swatch_box.addWidget(QLabel(self.tr("current"), self), 0, Qt.AlignmentFlag.AlignHCenter)
        swatch_box.addStretch(1)
        right = QVBoxLayout()
        top_right = QHBoxLayout()
        top_right.addLayout(swatch_box)
        top_right.addStretch(1)
        top_right.addWidget(buttons, 0, Qt.AlignmentFlag.AlignTop)
        right.addLayout(top_right)
        self.grid_widget = QWidget(self)
        grid.setContentsMargins(0, 0, 0, 0)
        self.grid_widget.setLayout(grid)
        right.addWidget(self.grid_widget)
        self.picker_page = QWidget(self)
        left = QVBoxLayout(self.picker_page)
        left.setContentsMargins(0, 0, 0, 0)
        field_row = QHBoxLayout()
        field_row.addWidget(self.field)
        field_row.addWidget(self.strip)
        left.addLayout(field_row)
        left.addWidget(self.web_only)
        self.library_page = self._build_library_page()
        self.library_page.hide()
        layout = QHBoxLayout(self)
        layout.addWidget(self.picker_page)
        layout.addWidget(self.library_page)
        layout.addSpacing(8)
        layout.addLayout(right)

        self.radios["h"].setChecked(True)
        self.refresh()

    # --- бібліотеки кольорів ---------------------------------------------

    def _build_library_page(self) -> QWidget:
        page = QWidget(self)
        self.book_combo = QComboBox(page)
        for book in color_books():
            self.book_combo.addItem(QCoreApplication.translate("ColorBooks", book.title),
                                    book.key)
        self.book_combo.currentIndexChanged.connect(lambda _i: self._book_chosen())
        self.book_strip = BookStrip(page)
        self.book_strip.picked.connect(self._library_row_chosen)
        self.book_list = QListWidget(page)
        self.book_list.setIconSize(QSize(30, 16))
        self.book_list.setFixedSize(220, FIELD + 2)
        self.book_list.currentRowChanged.connect(self._library_row_chosen)
        book_row = QHBoxLayout()
        book_row.addWidget(QLabel(self.tr("Book:"), page))
        book_row.addWidget(self.book_combo, 1)
        lists = QHBoxLayout()
        lists.addWidget(self.book_strip)
        lists.addWidget(self.book_list)
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(book_row)
        column.addLayout(lists)
        column.addStretch(1)
        return page

    def current_book(self) -> ColorBook:
        return color_books()[max(0, self.book_combo.currentIndex())]

    def libraries_shown(self) -> bool:
        return not self.library_page.isHidden()

    def toggle_libraries(self) -> None:
        """«Бібліотеки кольорів» ↔ «Палітра кольорів»."""
        show = not self.libraries_shown()
        self.library_page.setVisible(show)
        self.picker_page.setVisible(not show)
        self.grid_widget.setVisible(not show)
        self.libraries_button.setText(self.tr("Picker") if show else self.tr("Color Libraries"))
        if show:
            self._book_chosen()
            self.book_list.setFocus()
        else:
            self.refresh()

    def _book_chosen(self) -> None:
        """Заповнити список кольорами книги й вибрати найближчий до поточного."""
        book = self.current_book()
        self.book_strip.set_book(book)
        self.book_list.blockSignals(True)
        self.book_list.clear()
        for color in book.colors:
            pixmap = QPixmap(30, 16)
            pixmap.fill(QColor(*color.rgb))
            self.book_list.addItem(QListWidgetItem(QIcon(pixmap), color.name))
        self.book_list.blockSignals(False)
        self._library_row_chosen(book.nearest(self.state.rgb8()))

    def _library_row_chosen(self, row: int) -> None:
        book = self.current_book()
        if not 0 <= row < len(book.colors):
            return
        self.book_strip.index = row
        self.book_strip.update()
        if self.book_list.currentRow() != row:
            self.book_list.blockSignals(True)
            self.book_list.setCurrentRow(row)
            self.book_list.blockSignals(False)
        self.book_list.scrollToItem(self.book_list.item(row), QListWidget.ScrollHint.PositionAtCenter)
        self.state.set_rgb(book.colors[row].rgb)
        self.refresh()

    # --- зразки -----------------------------------------------------------

    def _ask_name(self, name: str):
        from photonux.ui.swatches_panel import ask_swatch_name
        return ask_swatch_name(self, name)

    def add_to_swatches(self) -> None:
        """«Додати до зразків»: новий колір — у палітру «Зразки»."""
        if self.swatch_list is None:
            return
        from photonux.ui.swatches_panel import new_swatch_name
        name = self.ask_name(new_swatch_name(self.swatch_list))
        if name is not None:
            self.swatch_list.add(name, self.state.rgb8())

    # --- доступ -----------------------------------------------------------

    def color(self) -> tuple[int, int, int]:
        return self.state.rgb8()

    # --- зміни --------------------------------------------------------------

    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        self.refresh()

    def _field_picked(self, fx: float, fy: float) -> None:
        x_key, y_key = FIELD_AXES[self.mode]
        _m, _i, xlo, xhi = COMPONENTS[x_key]
        _m, _i, ylo, yhi = COMPONENTS[y_key]
        self.state.set(**{x_key: xlo + fx * (xhi - xlo), y_key: yhi - fy * (yhi - ylo)})
        self._after_change()

    def _strip_picked(self, f: float) -> None:
        _m, _i, lo, hi = COMPONENTS[self.mode]
        self.state.set(**{self.mode: hi - f * (hi - lo)})
        self._after_change()

    def _typed(self, key: str, value: int) -> None:
        if not self._updating:
            self.state.set(**{key: float(value)})
            self._after_change()

    def _hex_typed(self) -> None:
        rgb = hex_to_rgb(self.hex.text())
        if rgb is not None:
            self.state.set_rgb(rgb)
        self._after_change()

    def _snap_web(self) -> None:
        if self.web_only.isChecked():
            self.state.set_rgb([round(c / 51) * 51 for c in self.state.rgb], keep_hue=True)
        self.refresh()

    def _after_change(self) -> None:
        if self.web_only.isChecked():
            self.state.set_rgb([round(c / 51) * 51 for c in self.state.rgb], keep_hue=True)
        self.refresh()

    def refresh(self) -> None:
        self._updating = True
        for key, spin in self.spins.items():
            spin.blockSignals(True)
            spin.setValue(int(round(self.state.get(key))))
            spin.blockSignals(False)
        self.hex.setText(rgb_to_hex(self.state.rgb8()))
        self.field.image = field_image(self.mode, self.state)
        self.strip.image = strip_image(self.mode, self.state)
        x_key, y_key = FIELD_AXES[self.mode]
        _m, _i, xlo, xhi = COMPONENTS[x_key]
        _m, _i, ylo, yhi = COMPONENTS[y_key]
        self.field.marker = ((self.state.get(x_key) - xlo) / (xhi - xlo),
                             (yhi - self.state.get(y_key)) / (yhi - ylo))
        _m, _i, lo, hi = COMPONENTS[self.mode]
        self.strip.marker = (hi - self.state.get(self.mode)) / (hi - lo)
        self.swatches.new = QColor(*self.state.rgb8())
        self.field.update()
        self.strip.update()
        self.swatches.update()
        self._updating = False
