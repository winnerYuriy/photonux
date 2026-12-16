"""Вікно «Друк» (Ctrl+P), як у CS5: перегляд аркуша ліворуч, налаштування праворуч.

Розрахунки розміщення — у photonux.core.print_layout; тут лише вікно, принтер
і малювання на папері через QPainter.
"""

from __future__ import annotations

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPen
from PySide6.QtPrintSupport import QPageSetupDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QPushButton, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core import print_layout as pl
from photonux.ui import app_preferences
from photonux.ui.image_size_dialog import unit_combo, value_spin

# Найбільша сторона картинки для перегляду (щоб великі фото не гальмували вікно)
PREVIEW_MAX = 1200


def settings_for(document) -> pl.PrintSettings:
    """Налаштування друку документа; при першому друці — з «Налаштувань»."""
    if document.print_settings is None:
        document.print_settings = app_preferences.stored().print_settings()
    return document.print_settings


def has_printers() -> bool:
    return bool(QPrinterInfo.availablePrinterNames())


def make_printer(settings: pl.PrintSettings) -> QPrinter:
    """Принтер Qt з налаштувань: назва, папір, орієнтація, копії."""
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    if settings.printer == pl.PDF_PRINTER or (not settings.printer and not has_printers()):
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    elif settings.printer:
        printer.setPrinterName(settings.printer)
    if settings.page_layout is not None:
        printer.setPageLayout(settings.page_layout)
    elif printer.outputFormat() == QPrinter.OutputFormat.PdfFormat:
        # Для PDF — A4 з невеликими полями, як у звичайного принтера
        printer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                          QMarginsF(6.35, 6.35, 6.35, 6.35),
                                          QPageLayout.Unit.Millimeter))
    printer.setPageOrientation(QPageLayout.Orientation.Landscape if settings.landscape
                               else QPageLayout.Orientation.Portrait)
    printer.setCopyCount(max(1, settings.copies))
    return printer


def paper_geometry(printer: QPrinter) -> tuple[QRectF, QRectF]:
    """(аркуш, друкована область) у дюймах; область — відносно кута аркуша."""
    layout = printer.pageLayout()
    full = layout.fullRect(QPageLayout.Unit.Inch)
    paint = layout.paintRect(QPageLayout.Unit.Inch)
    return QRectF(0, 0, full.width(), full.height()), paint


def placement(printer: QPrinter, document, settings: pl.PrintSettings) -> pl.Placement:
    """Де стоятиме зображення в друкованій області цього принтера."""
    _x, _y, w, h = pl.source_rect(document, settings.selected_area)
    _paper, area = paper_geometry(printer)
    return pl.layout(settings, w, h, document.resolution, area.width(), area.height())


def to_qimage(rgb) -> QImage:
    h, w = rgb.shape[:2]
    image = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888)
    return image.copy()  # власна копія пікселів: масив numpy може зникнути


def render(printer: QPrinter, document, settings: pl.PrintSettings) -> bool:
    """Надрукувати зведене зображення. Повертає False, якщо принтер не почав друк."""
    rect = pl.source_rect(document, settings.selected_area)
    place = placement(printer, document, settings)
    image = to_qimage(pl.print_pixels(document, rect))
    painter = QPainter()
    if not painter.begin(printer):
        return False
    # Початок координат QPainter — кут друкованої області; одиниці — точки принтера
    dpi = printer.resolution()
    target = QRectF(place.left * dpi, place.top * dpi, place.width * dpi, place.height * dpi)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawImage(target, image)
    painter.end()
    return True


class PrintPreview(QWidget):
    """Аркуш паперу з зображенням. Перетягування зображення знімає «По центру»."""

    moved = Signal(float, float)  # нові left, top (дюйми)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("print_preview")
        self.setMinimumSize(320, 400)
        self.image: QImage | None = None
        self.paper = QRectF(0, 0, 8.27, 11.69)
        self.area = QRectF(0.25, 0.25, 7.77, 11.19)
        self.place: pl.Placement | None = None
        self.bounding_box = False
        self._drag: tuple[QPointF, float, float] | None = None

    def set_state(self, image: QImage, paper: QRectF, area: QRectF, place: pl.Placement,
                  bounding_box: bool) -> None:
        self.image, self.paper, self.area = image, paper, area
        self.place, self.bounding_box = place, bounding_box
        self.update()

    def _scale(self) -> tuple[float, QPointF]:
        """Пікселів віджета на дюйм і положення кута аркуша."""
        margin = 16
        k = min((self.width() - 2 * margin) / self.paper.width(),
                (self.height() - 2 * margin) / self.paper.height())
        origin = QPointF((self.width() - self.paper.width() * k) / 2,
                         (self.height() - self.paper.height() * k) / 2)
        return k, origin

    def image_rect(self) -> QRectF:
        """Прямокутник зображення у координатах віджета."""
        k, o = self._scale()
        p = self.place
        return QRectF(o.x() + (self.area.x() + p.left) * k, o.y() + (self.area.y() + p.top) * k,
                      p.width * k, p.height * k)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(80, 80, 80))
        k, o = self._scale()
        paper = QRectF(o.x(), o.y(), self.paper.width() * k, self.paper.height() * k)
        painter.fillRect(paper, Qt.GlobalColor.white)
        if self.image is not None and self.place is not None:
            painter.save()
            painter.setClipRect(paper)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(self.image_rect(), self.image)
            painter.restore()
        # Межа друкованої області (поля, які принтер не друкує)
        area = QRectF(o.x() + self.area.x() * k, o.y() + self.area.y() * k,
                      self.area.width() * k, self.area.height() * k)
        painter.setPen(QPen(QColor(160, 160, 160), 1, Qt.PenStyle.DashLine))
        painter.drawRect(area)
        if self.bounding_box and self.place is not None:
            box = self.image_rect()
            painter.setPen(QPen(QColor(0, 0, 0), 1))
            painter.drawRect(box)
            for pt in (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight(),
                       QPointF(box.center().x(), box.top()),
                       QPointF(box.center().x(), box.bottom()),
                       QPointF(box.left(), box.center().y()),
                       QPointF(box.right(), box.center().y())):
                painter.fillRect(QRectF(pt.x() - 3, pt.y() - 3, 6, 6), Qt.GlobalColor.white)
                painter.drawRect(QRectF(pt.x() - 3, pt.y() - 3, 6, 6))
        painter.end()

    def mousePressEvent(self, event) -> None:
        if (event.button() == Qt.MouseButton.LeftButton and self.place is not None
                and self.image_rect().contains(event.position())):
            self._drag = (event.position(), self.place.left, self.place.top)

    def mouseMoveEvent(self, event) -> None:
        if self._drag is None:
            return
        start, left, top = self._drag
        k, _o = self._scale()
        delta = event.position() - start
        self.moved.emit(left + delta.x() / k, top + delta.y() / k)

    def mouseReleaseEvent(self, _event) -> None:
        self._drag = None


class PrintDialog(QDialog):
    """«Друк»: принтер, копії, «Параметри друку…», орієнтація, «Положення»,
    «Масштабований розмір друку». Кнопки «Скасувати», «Готово», «Друк»."""

    def __init__(self, document, settings: pl.PrintSettings,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Print"))
        self.document = document
        # Працюємо з копією: «Скасувати» не повинно змінювати налаштування документа
        self.settings = pl.PrintSettings(**vars(settings))
        self.action = "cancel"
        self._updating = False
        self._preview_cache: tuple | None = None

        self.preview = PrintPreview(self)
        self.preview.moved.connect(self._dragged)

        # --- Принтер -------------------------------------------------------
        self.printer_combo = QComboBox(self)
        self.printer_combo.setObjectName("printer")
        default = QPrinterInfo.defaultPrinterName()
        for name in QPrinterInfo.availablePrinterNames():
            self.printer_combo.addItem(name, name)
        self.printer_combo.addItem(self.tr("Print to PDF"), pl.PDF_PRINTER)
        wanted = self.settings.printer or default or pl.PDF_PRINTER
        index = self.printer_combo.findData(wanted)
        self.printer_combo.setCurrentIndex(index if index >= 0 else 0)
        self.settings.printer = self.printer_combo.currentData()

        self.copies = QSpinBox(self)
        self.copies.setObjectName("copies")
        self.copies.setRange(1, 999)
        self.copies.setValue(self.settings.copies)
        self.print_settings_button = QPushButton(self.tr("Print Settings..."), self)
        self.portrait = QToolButton(self)
        self.portrait.setObjectName("portrait")
        self.landscape = QToolButton(self)
        self.landscape.setObjectName("landscape")
        for button, text in ((self.portrait, self.tr("Portrait")),
                             (self.landscape, self.tr("Landscape"))):
            button.setText(text)
            button.setToolTip(text)
            button.setCheckable(True)
            button.setAutoExclusive(True)
        (self.landscape if self.settings.landscape else self.portrait).setChecked(True)

        printer_box = QGroupBox(self.tr("Printer Setup"), self)
        grid = QGridLayout(printer_box)
        grid.addWidget(QLabel(self.tr("Printer:"), self), 0, 0)
        grid.addWidget(self.printer_combo, 0, 1, 1, 3)
        grid.addWidget(QLabel(self.tr("Copies:"), self), 1, 0)
        grid.addWidget(self.copies, 1, 1)
        grid.addWidget(self.print_settings_button, 1, 2, 1, 2)
        grid.addWidget(QLabel(self.tr("Layout:"), self), 2, 0)
        grid.addWidget(self.portrait, 2, 1)
        grid.addWidget(self.landscape, 2, 2)

        # --- Положення -----------------------------------------------------
        self.center = QCheckBox(self.tr("Center Image"), self)
        self.center.setObjectName("center")
        self.top = value_spin(self, "top")
        self.left = value_spin(self, "left")
        for spin in (self.top, self.left):
            spin.setRange(-1000, 1000)
        self.units = unit_combo(self, ["in", "cm", "mm", "pt", "pica"], "units")
        self.units.setCurrentIndex(max(0, self.units.findData(self.settings.units)))
        position_box = QGroupBox(self.tr("Position"), self)
        grid = QGridLayout(position_box)
        grid.addWidget(self.center, 0, 0, 1, 3)
        grid.addWidget(QLabel(self.tr("Top:"), self), 1, 0)
        grid.addWidget(self.top, 1, 1)
        grid.addWidget(QLabel(self.tr("Left:"), self), 2, 0)
        grid.addWidget(self.left, 2, 1)
        grid.addWidget(self.units, 1, 2)

        # --- Масштабований розмір друку ---------------------------------------
        self.fit_media = QCheckBox(self.tr("Scale to Fit Media"), self)
        self.fit_media.setObjectName("fit_media")
        self.scale = value_spin(self, "scale")
        self.scale.setRange(pl.MIN_SCALE, pl.MAX_SCALE)
        self.scale.setSuffix(" %")
        self.height_spin = value_spin(self, "height")
        self.width_spin = value_spin(self, "width")
        for spin in (self.height_spin, self.width_spin):
            spin.setRange(0.01, 100000)
        self.resolution_label = QLabel(self)
        self.resolution_label.setObjectName("print_resolution")
        self.selected_area = QCheckBox(self.tr("Print Selected Area"), self)
        self.selected_area.setObjectName("selected_area")
        self.selected_area.setEnabled(document.selection is not None)
        self.bounding_box = QCheckBox(self.tr("Bounding Box"), self)
        self.bounding_box.setObjectName("bounding_box")
        size_box = QGroupBox(self.tr("Scaled Print Size"), self)
        grid = QGridLayout(size_box)
        grid.addWidget(self.fit_media, 0, 0, 1, 2)
        grid.addWidget(QLabel(self.tr("Scale:"), self), 1, 0)
        grid.addWidget(self.scale, 1, 1)
        grid.addWidget(QLabel(self.tr("Height:"), self), 2, 0)
        grid.addWidget(self.height_spin, 2, 1)
        grid.addWidget(QLabel(self.tr("Width:"), self), 3, 0)
        grid.addWidget(self.width_spin, 3, 1)
        grid.addWidget(self.resolution_label, 4, 0, 1, 2)
        grid.addWidget(self.selected_area, 5, 0, 1, 2)
        grid.addWidget(self.bounding_box, 6, 0, 1, 2)

        # --- Кнопки (як у CS5: «Скасувати», «Готово», «Друк») --------------------
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.done_button = QPushButton(self.tr("Done"), self)
        self.print_button = QPushButton(self.tr("Print"), self)
        self.print_button.setDefault(True)
        self.cancel_button.clicked.connect(self.reject)
        self.done_button.clicked.connect(lambda: self._finish("done"))
        self.print_button.clicked.connect(lambda: self._finish("print"))
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        for button in (self.cancel_button, self.done_button, self.print_button):
            buttons.addWidget(button)

        right = QVBoxLayout()
        right.addWidget(printer_box)
        right.addWidget(position_box)
        right.addWidget(size_box)
        right.addStretch(1)
        main = QHBoxLayout()
        main.addWidget(self.preview, 1)
        main.addLayout(right)
        layout = QVBoxLayout(self)
        layout.addLayout(main, 1)
        layout.addLayout(buttons)

        # Значення з налаштувань, потім — сигнали
        self.center.setChecked(self.settings.center)
        self.fit_media.setChecked(self.settings.fit_media)
        self.selected_area.setChecked(self.settings.selected_area and self.selected_area.isEnabled())
        self.bounding_box.setChecked(self.settings.bounding_box)

        self.printer_combo.currentIndexChanged.connect(self._printer_changed)
        self.copies.valueChanged.connect(lambda v: self._set(copies=v))
        self.print_settings_button.clicked.connect(self.page_setup)
        self.portrait.toggled.connect(lambda on: self._set(landscape=not on))
        self.center.toggled.connect(lambda on: self._set(center=on))
        self.fit_media.toggled.connect(lambda on: self._set(fit_media=on))
        self.selected_area.toggled.connect(lambda on: self._set(selected_area=on))
        self.bounding_box.toggled.connect(lambda on: self._set(bounding_box=on))
        self.units.currentIndexChanged.connect(lambda _i: self._set(units=self.units.currentData()))
        self.top.valueChanged.connect(self._position_edited)
        self.left.valueChanged.connect(self._position_edited)
        self.scale.valueChanged.connect(lambda v: self._set(scale=v))
        self.width_spin.valueChanged.connect(lambda v: self._size_edited("width", v))
        self.height_spin.valueChanged.connect(lambda v: self._size_edited("height", v))
        self.refresh()

    # --- стан ----------------------------------------------------------------

    def printer(self) -> QPrinter:
        return make_printer(self.settings)

    def placement(self) -> pl.Placement:
        return placement(self.printer(), self.document, self.settings)

    def _set(self, **values) -> None:
        if self._updating:
            return
        for key, value in values.items():
            setattr(self.settings, key, value)
        self.refresh()

    def _printer_changed(self) -> None:
        # Інший принтер — інший папір: беремо його власні налаштування паперу
        self.settings.page_layout = None
        self._set(printer=self.printer_combo.currentData())

    def _position_edited(self) -> None:
        if self._updating:
            return
        unit = self.settings.units
        self._set(left=pl.from_unit(self.left.value(), unit),
                  top=pl.from_unit(self.top.value(), unit))

    def _size_edited(self, which: str, value: float) -> None:
        if self._updating:
            return
        _x, _y, w, h = pl.source_rect(self.document, self.settings.selected_area)
        inches = pl.from_unit(value, self.settings.units)
        res = self.document.resolution
        scale = (pl.scale_for_width(w, res, inches) if which == "width"
                 else pl.scale_for_height(h, res, inches))
        self._set(scale=max(pl.MIN_SCALE, min(pl.MAX_SCALE, scale)))

    def _dragged(self, left: float, top: float) -> None:
        if self.settings.fit_media:
            return  # під розмір носія зображення завжди по центру
        self._set(center=False, left=left, top=top)

    def page_setup(self) -> None:
        """«Параметри друку…»: розмір паперу, поля, орієнтація (системний діалог Qt)."""
        printer = self.printer()
        dialog = QPageSetupDialog(printer, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.settings.page_layout = QPageLayout(printer.pageLayout())
            self.settings.landscape = printer.pageLayout().orientation() == QPageLayout.Orientation.Landscape
            self.refresh()

    def refresh(self) -> None:
        """Оновити поля й перегляд за self.settings."""
        s = self.settings
        printer = self.printer()
        paper, area = paper_geometry(printer)
        place = placement(printer, self.document, s)
        if s.fit_media:
            s.scale = place.scale
        if s.center or s.fit_media:
            s.left, s.top = place.left, place.top
        self._updating = True
        try:
            unit = s.units
            decimals = 1 if unit in ("mm", "pt") else 3 if unit == "in" else 2
            for spin, inches in ((self.top, place.top), (self.left, place.left),
                                 (self.width_spin, place.width),
                                 (self.height_spin, place.height)):
                spin.setDecimals(decimals)
                spin.setValue(pl.to_unit(inches, unit))
            self.scale.setDecimals(2)
            self.scale.setValue(place.scale)
            self.landscape.setChecked(s.landscape)
            self.portrait.setChecked(not s.landscape)
            self.center.setChecked(s.center)
            self.center.setEnabled(not s.fit_media)
            positioned = not (s.center or s.fit_media)
            self.top.setEnabled(positioned)
            self.left.setEnabled(positioned)
            for widget in (self.scale, self.width_spin, self.height_spin):
                widget.setEnabled(not s.fit_media)
        finally:
            self._updating = False
        self.resolution_label.setText(
            self.tr("Print Resolution: %1 PPI").replace("%1", f"{place.print_ppi:.0f}"))
        self.preview.set_state(self._preview_image(), paper,
                               QRectF(area.topLeft(), QSizeF(area.width(), area.height())),
                               place, s.bounding_box)

    def _preview_image(self) -> QImage:
        rect = pl.source_rect(self.document, self.settings.selected_area)
        if self._preview_cache is None or self._preview_cache[0] != rect:
            image = to_qimage(pl.print_pixels(self.document, rect))
            if max(image.width(), image.height()) > PREVIEW_MAX:
                image = image.scaled(PREVIEW_MAX, PREVIEW_MAX, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            self._preview_cache = (rect, image)
        return self._preview_cache[1]

    def _finish(self, action: str) -> None:
        self.action = action
        self.accept()


def clipping_warning(parent: QWidget) -> bool:
    """Як у CS5: зображення більше за друковану область — спитати, чи друкувати."""
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(QMessageBox.Icon.Warning, "Photonux",
                      QApplication.translate(
                          "PrintDialog",
                          "The image is larger than the paper’s printable area; "
                          "some clipping will occur."), parent=parent)
    proceed = box.addButton(QApplication.translate("PrintDialog", "Proceed"),
                            QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QApplication.translate("PrintDialog", "Cancel"), QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is proceed
