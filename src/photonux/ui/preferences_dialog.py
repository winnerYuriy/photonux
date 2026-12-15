"""Вікно «Установки» (Редагування → Установки, Ctrl+K), як у CS5.

Ліворуч — список розділів, посередині — сторінка вибраного розділу,
праворуч — «Гаразд», «Скасувати», «Назад», «Далі». Зміни записуються
й набувають чинності лише після «Гаразд».
"""

from __future__ import annotations

from PySide6.QtPrintSupport import QPrinterInfo
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QListWidget, QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from photonux.core import preferences as pf
from photonux.core import print_layout as pl
from photonux.core import resize as rs
from photonux.ui import app_preferences
from photonux.ui.image_size_dialog import unit_combo

# Розділи в порядку списку (ключ використовують пункти меню «Установки»)
GENERAL = "general"
FILE_HANDLING = "file_handling"
PERFORMANCE = "performance"
PRINT = "print"
SECTIONS = (GENERAL, FILE_HANDLING, PERFORMANCE, PRINT)


class PreferencesDialog(QDialog):
    """Установки. Після «Гаразд» вибране повертає preferences()."""

    def __init__(self, prefs: pf.Preferences, section: str = GENERAL,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("preferences_dialog")
        self.setWindowTitle(self.tr("Preferences"))
        self._prefs = prefs.normalized()

        self.list = QListWidget(self)
        self.list.setObjectName("sections")
        self.list.setFixedWidth(170)
        self.pages = QStackedWidget(self)
        titles = {GENERAL: self.tr("General"), FILE_HANDLING: self.tr("File Handling"),
                  PERFORMANCE: self.tr("Performance"), PRINT: self.tr("Print & Preview")}
        builders = {GENERAL: self._general_page, FILE_HANDLING: self._file_page,
                    PERFORMANCE: self._performance_page, PRINT: self._print_page}
        for key in SECTIONS:
            self.list.addItem(titles[key])
            self.pages.addWidget(builders[key]())
        self.list.currentRowChanged.connect(self._show_row)

        self.ok_button = QPushButton(self.tr("OK"), self)
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.cancel_button.clicked.connect(self.reject)
        self.prev_button = QPushButton(self.tr("Prev"), self)
        self.prev_button.clicked.connect(lambda: self.list.setCurrentRow(self.list.currentRow() - 1))
        self.next_button = QPushButton(self.tr("Next"), self)
        self.next_button.clicked.connect(lambda: self.list.setCurrentRow(self.list.currentRow() + 1))
        side = QVBoxLayout()
        side.addWidget(self.ok_button)
        side.addWidget(self.cancel_button)
        side.addSpacing(12)
        side.addWidget(self.prev_button)
        side.addWidget(self.next_button)
        side.addStretch(1)

        layout = QHBoxLayout(self)
        layout.addWidget(self.list)
        layout.addWidget(self.pages, 1)
        layout.addLayout(side)
        self.setMinimumSize(800, 420)

        self.show_section(section)

    # --- навігація -------------------------------------------------------------

    def show_section(self, section: str) -> None:
        self.list.setCurrentRow(SECTIONS.index(section) if section in SECTIONS else 0)

    def current_section(self) -> str:
        return SECTIONS[self.pages.currentIndex()]

    def _show_row(self, row: int) -> None:
        if row < 0:
            return
        self.pages.setCurrentIndex(row)
        self.prev_button.setEnabled(row > 0)
        self.next_button.setEnabled(row < len(SECTIONS) - 1)

    # --- сторінки --------------------------------------------------------------

    @staticmethod
    def _page(*groups: QWidget) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 0, 8, 0)
        for group in groups:
            layout.addWidget(group)
        layout.addStretch(1)
        return page

    def _combo(self, name: str, items, current) -> QComboBox:
        combo = QComboBox(self)
        combo.setObjectName(name)
        for key, text in items:
            combo.addItem(text, key)
        index = combo.findData(current)
        combo.setCurrentIndex(index if index >= 0 else 0)
        return combo

    def _check(self, name: str, text: str, checked: bool) -> QCheckBox:
        box = QCheckBox(text, self)
        box.setObjectName(name)
        box.setChecked(checked)
        return box

    def _spin(self, name: str, bounds: tuple[int, int], value: int) -> QSpinBox:
        spin = QSpinBox(self)
        spin.setObjectName(name)
        spin.setRange(*bounds)
        spin.setValue(value)
        return spin

    def _general_page(self) -> QWidget:
        p = self._prefs
        self.interpolation = self._combo(
            "interpolation",
            [(key, QApplication.translate("Resize", name)) for key, name in rs.METHODS],
            p.interpolation)
        self.shift_tool_switch = self._check(
            "shift_tool_switch", self.tr("Use Shift Key for Tool Switch"), p.shift_tool_switch)
        self.zoom_with_wheel = self._check(
            "zoom_with_wheel", self.tr("Zoom with Scroll Wheel"), p.zoom_with_wheel)

        top = QWidget(self)
        grid = QGridLayout(top)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(QLabel(self.tr("Image Interpolation:"), self), 0, 0)
        grid.addWidget(self.interpolation, 0, 1)
        grid.setColumnStretch(2, 1)
        options = QGroupBox(self.tr("Options"), self)
        box = QVBoxLayout(options)
        box.addWidget(self.shift_tool_switch)
        box.addWidget(self.zoom_with_wheel)
        return self._page(top, options)

    def _file_page(self) -> QWidget:
        p = self._prefs
        self.autosave = self._check(
            "autosave", self.tr("Automatically Save Recovery Information Every:"), p.autosave)
        self.autosave_minutes = self._combo(
            "autosave_minutes",
            [(m, self.tr("1 Hour") if m == 60 else self.tr("%1 Minutes").replace("%1", str(m)))
             for m in pf.AUTOSAVE_CHOICES],
            p.autosave_minutes)
        self.autosave_minutes.setEnabled(p.autosave)
        self.autosave.toggled.connect(self.autosave_minutes.setEnabled)
        saving = QGroupBox(self.tr("File Saving Options"), self)
        row = QHBoxLayout(saving)
        row.addWidget(self.autosave)
        row.addWidget(self.autosave_minutes)
        row.addStretch(1)

        self.psd_compatibility = self._combo(
            "psd_compatibility",
            [(pf.PSD_NEVER, self.tr("Never")), (pf.PSD_ALWAYS, self.tr("Always")),
             (pf.PSD_ASK, self.tr("Ask"))],
            p.psd_compatibility)
        compat = QGroupBox(self.tr("File Compatibility"), self)
        grid = QGridLayout(compat)
        grid.addWidget(QLabel(self.tr("Maximize PSD File Compatibility:"), self), 0, 0)
        grid.addWidget(self.psd_compatibility, 0, 1)
        grid.setColumnStretch(2, 1)

        self.recent_files = self._spin("recent_files", pf.RECENT_RANGE, p.recent_files)
        recent = QWidget(self)
        row = QHBoxLayout(recent)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(self.tr("Recent File List Contains:"), self))
        row.addWidget(self.recent_files)
        row.addWidget(QLabel(self.tr("files"), self))
        row.addStretch(1)
        return self._page(saving, compat, recent)

    def _performance_page(self) -> QWidget:
        p = self._prefs
        self.history_states = self._spin("history_states", pf.HISTORY_RANGE, p.history_states)
        group = QGroupBox(self.tr("History && Cache"), self)
        grid = QGridLayout(group)
        grid.addWidget(QLabel(self.tr("History States:"), self), 0, 0)
        grid.addWidget(self.history_states, 0, 1)
        grid.setColumnStretch(2, 1)
        note = QLabel(self.tr("Older steps are dropped from the History panel when a document "
                              "has more steps than this."), self)
        note.setWordWrap(True)
        note.setEnabled(False)   # приглушений текст підказки
        grid.addWidget(note, 1, 0, 1, 3)
        return self._page(group)

    def _print_page(self) -> QWidget:
        p = self._prefs
        printers = [("", self.tr("System Default Printer"))]
        printers += [(name, name) for name in QPrinterInfo.availablePrinterNames()]
        printers.append((pl.PDF_PRINTER, self.tr("Print to PDF")))
        if p.print_printer and p.print_printer not in [key for key, _t in printers]:
            # Принтер, якого зараз немає в системі, не губимо: його й покажемо
            printers.insert(1, (p.print_printer, p.print_printer))
        self.print_printer = self._combo("print_printer", printers, p.print_printer)
        self.print_units = unit_combo(self, list(pf.PRINT_UNITS), "print_units")
        self.print_units.setCurrentIndex(max(0, self.print_units.findData(p.print_units)))
        self.print_layout = self._combo(
            "print_layout", [(False, self.tr("Portrait")), (True, self.tr("Landscape"))],
            p.print_landscape)
        self.print_center = self._check("print_center", self.tr("Center Image"), p.print_center)
        self.print_fit_media = self._check(
            "print_fit_media", self.tr("Scale to Fit Media"), p.print_fit_media)
        self.print_bounding_box = self._check(
            "print_bounding_box", self.tr("Bounding Box"), p.print_bounding_box)

        print_group = QGroupBox(self.tr("Print"), self)
        grid = QGridLayout(print_group)
        grid.addWidget(QLabel(self.tr("Printer:"), self), 0, 0)
        grid.addWidget(self.print_printer, 0, 1)
        grid.addWidget(QLabel(self.tr("Units:"), self), 1, 0)
        grid.addWidget(self.print_units, 1, 1)
        grid.addWidget(QLabel(self.tr("Layout:"), self), 2, 0)
        grid.addWidget(self.print_layout, 2, 1)
        grid.addWidget(self.print_center, 3, 0, 1, 2)
        grid.addWidget(self.print_fit_media, 4, 0, 1, 2)
        grid.addWidget(self.print_bounding_box, 5, 0, 1, 2)
        grid.setColumnStretch(2, 1)
        note = QLabel(self.tr("These settings are used the first time a document is printed. "
                              "After that the Print dialog remembers its own settings "
                              "for each document."), self)
        note.setWordWrap(True)
        note.setEnabled(False)
        grid.addWidget(note, 6, 0, 1, 3)

        self.preview = self._check(
            "preview", self.tr("Turn on Preview when adjustment, filter and layer style "
                               "dialogs open"), p.preview)
        preview_group = QGroupBox(self.tr("Preview"), self)
        box = QVBoxLayout(preview_group)
        box.addWidget(self.preview)
        return self._page(print_group, preview_group)

    # --- результат -------------------------------------------------------------

    def preferences(self) -> pf.Preferences:
        """Установки з полів вікна."""
        return pf.Preferences(
            interpolation=self.interpolation.currentData(),
            shift_tool_switch=self.shift_tool_switch.isChecked(),
            zoom_with_wheel=self.zoom_with_wheel.isChecked(),
            psd_compatibility=self.psd_compatibility.currentData(),
            recent_files=self.recent_files.value(),
            autosave=self.autosave.isChecked(),
            autosave_minutes=self.autosave_minutes.currentData(),
            history_states=self.history_states.value(),
            print_printer=self.print_printer.currentData(),
            print_units=self.print_units.currentData(),
            print_landscape=bool(self.print_layout.currentData()),
            print_center=self.print_center.isChecked(),
            print_fit_media=self.print_fit_media.isChecked(),
            print_bounding_box=self.print_bounding_box.isChecked(),
            preview=self.preview.isChecked(),
        ).normalized()


def apply_to_window(window, prefs: pf.Preferences) -> None:
    """Застосувати установки до вже відкритого вікна й документів.

    Решта (список останніх файлів, інтерполяція, друк, «Перегляд», коліщатко)
    читається з установок у момент дії, тож діє й так."""
    window.autosaver.apply_settings()
    window.toolbox.shift_switch = prefs.shift_tool_switch
    for i in range(window.tabs.count()):
        # Зайві старі кроки відкинуться з наступною дією, як у CS5
        window.tabs.widget(i).history.limit = prefs.history_states


def show_preferences(window, section: str = GENERAL) -> bool:
    """Показати «Установки»; True, якщо їх змінено («Гаразд»)."""
    dialog = PreferencesDialog(app_preferences.stored(), section, window)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return False
    prefs = dialog.preferences()
    app_preferences.store(prefs)
    apply_to_window(window, prefs)
    return True

