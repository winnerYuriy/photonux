"""Частина головного вікна: документи й файли.

Створення, відкриття, збереження й закриття документів, автозбереження і
відновлення, друк, останні файли, перетягування файлів у вікно. MainWindow
успадковує цей клас; тут лише методи, стан тримає саме вікно.

Що і коли питати при відкритті, збереженні й закритті, вирішує
FileController (file_controller.py, без віджетів); тут — вкладки й діалоги.

Тексти перекладаються в контексті "MainWindow" (так їх шукає Qt під час роботи,
бо self.tr() бере назву класу вікна), тому тут QCoreApplication.translate
з явним контекстом, а не self.tr().
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from photonux.core import print_layout as pl
from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.i18n import fill
from photonux.io import formats, images, pnx, recovery
from photonux.ui import app_preferences
from photonux.ui.background import busy_cursor, run_in_background
from photonux.ui.canvas_view import CanvasView
from photonux.ui.jpeg_dialog import JpegDialog
from photonux.ui.new_dialog import NewDocumentDialog, NewDocumentParams
from photonux.ui.profile_dialog import ask_profile_mismatch
from photonux.ui.save_options_dialog import ask_save_options
from photonux.ui.print_dialog import (PrintDialog, clipping_warning, make_printer, render,
                                      placement as print_placement,
                                      settings_for as print_settings_for)


def open_filters() -> list[str]:
    """Фільтри вікна «Відкрити», як у CS5: «Усі формати», потім кожен формат окремо."""
    def tr(text: str) -> str:
        return QCoreApplication.translate("Formats", text)
    every = " ".join(fmt.pattern() for fmt in formats.FORMATS)
    return [f"{tr(formats.ALL_FORMATS)} ({every})",
            *(f"{tr(fmt.label)} ({fmt.pattern()})" for fmt in formats.FORMATS)]


def default_save_format(document: Document) -> formats.FileFormat:
    """Тип у «Зберегти як» за замовчуванням, як у CS5: документ із шарами — «рідний»
    формат (.pnx), плаский — формат, з якого його відкрито, якщо в нього можна зберегти."""
    native = formats.FORMATS[0]
    if document.path is None or images.loses_layers(document):
        return native
    fmt = formats.format_for(document.path)
    return fmt if fmt is not None and fmt.can_save else native


def recent_limit() -> int:
    """Скільки останніх файлів пам'ятати (Налаштування → Обробка файлів)."""
    return app_preferences.stored().recent_files


class FilesMixin:
    """Методи MainWindow для роботи з документами й файлами."""

    def run_task(self, label: str, func, *args):
        """Довга робота з файлом у фоновому потоці; вікно тим часом не зависає."""
        self._busy = True
        try:
            return run_in_background(self, label, func, *args)
        finally:
            self._busy = False

    # --- документи --------------------------------------------------------

    def _add_canvas(self, document: Document, snapshot_name: str) -> CanvasView:
        history = History(document, snapshot_name,
                          limit=app_preferences.stored().history_states)
        canvas = CanvasView(document, history, self.tabs)
        canvas.controller = self.tool_controller
        canvas.set_tool(self.toolbox.current.id)
        canvas.zoom_changed.connect(lambda _z, c=canvas: self._update_tab_title(c))
        history.add_listener(lambda c=canvas: self._history_changed(c))
        self.autosaver.watch(canvas)
        index = self.tabs.addTab(canvas, "")
        self.tabs.setCurrentIndex(index)
        # Як у CS5: велике фото відкривається цілим у вікні, мале — у 100%
        if self._too_big(document):
            canvas.fit_on_screen()
        else:
            canvas.set_zoom(1.0)
        self._update_tab_title(canvas)
        canvas.setFocus()
        return canvas

    def _too_big(self, document: Document) -> bool:
        view = self.tabs.size()
        return document.width > view.width() or document.height > view.height()

    def new_document(self) -> None:
        """Файл → Новий: показати діалог і створити документ."""
        dialog = NewDocumentDialog(self.colors.background,
                                   self._next_untitled_name(peek=True), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.create_document(dialog.params())

    def _next_untitled_name(self, peek: bool = False) -> str:
        number = self._untitled_counter + 1
        if not peek:
            self._untitled_counter = number
        return QCoreApplication.translate("MainWindow", "Untitled-%1").replace("%1", str(number))

    def create_document(self, params: NewDocumentParams) -> CanvasView:
        default = self._next_untitled_name()
        document = Document.new(params.name or default, params.width, params.height,
                                params.background, params.resolution)
        return self._add_canvas(document, QCoreApplication.translate("MainWindow", "New"))

    def open_document(self) -> None:
        """Файл → Відкрити."""
        start_dir = QSettings().value("files/last_dir", str(Path.home()))
        paths, _ = QFileDialog.getOpenFileNames(
            self, QCoreApplication.translate("MainWindow", "Open"), start_dir,
            ";;".join(open_filters()))
        for path in paths:
            self.open_path(Path(path))

    def open_path(self, path: Path) -> None:
        """Відкрити файл (або перейти на вкладку, якщо він уже відкритий)."""
        path = Path(path).resolve()
        for i in range(self.tabs.count()):
            canvas = self.tabs.widget(i)
            if canvas.document.path and canvas.document.path.resolve() == path:
                self.tabs.setCurrentIndex(i)
                return
        document = self.files.open(path)
        if document is None:
            return
        self._add_canvas(document, QCoreApplication.translate("MainWindow", "Open"))
        if document.import_notes:
            self.show_import_notes(document)

    def offer_recovery(self) -> None:
        """Після збою: запропонувати відновити документи з автозбереження."""
        orphans = recovery.find_orphans(self.autosaver.root)
        if not orphans:
            return
        restore = self.ask_restore([item.name for item in orphans])
        failed = set()
        if restore:
            for item in orphans:
                try:
                    label = QCoreApplication.translate("MainWindow", "Opening “%1”…")
                    document = self.run_task(label.replace("%1", item.name),
                                                   pnx.load, item.document_path)
                except Exception as error:
                    failed.add(item.session_dir)   # теку лишаємо: файл можна спробувати вручну
                    text = QCoreApplication.translate(
                        "MainWindow", "Could not recover “%1”:\n%2\n\nThe file stays in %3")
                    self.show_error(fill(text, item.name, error, item.session_dir))
                    continue
                document.name = item.name
                document.path = item.original_path
                canvas = self._add_canvas(document,
                                          QCoreApplication.translate("MainWindow", "Open"))
                canvas.history.mark_unsaved()
        for directory in {item.session_dir for item in orphans} - failed:
            recovery.discard(directory)

    def ask_restore(self, names: list[str]) -> bool:
        """Спитати, чи відновлювати документи після збою."""
        lines = "\n".join("• " + name for name in names)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Photonux")
        box.setText(QCoreApplication.translate("MainWindow",
                                               "Photonux did not close properly last time."))
        box.setInformativeText(QCoreApplication.translate(
            "MainWindow", "Recover unsaved documents?\n\n%1").replace("%1", lines))
        restore = box.addButton(QCoreApplication.translate("MainWindow", "Recover"),
                                QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QCoreApplication.translate("MainWindow", "Discard"),
                      QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(restore)
        box.exec()
        return box.clickedButton() is restore

    def show_import_notes(self, document: Document) -> None:
        """Після відкриття: що з файлу Photonux поки не підтримує і що змінено."""
        lines = "\n".join("• " + QApplication.translate("PsdImport", note)
                          for note in document.import_notes)
        QMessageBox.information(
            self, "Photonux",
            fill(QCoreApplication.translate(
                     "MainWindow",
                     "Some features of “%1” are not supported yet and were changed:\n\n%2"),
                 document.name, lines))

    def save_document(self) -> bool:
        """Файл → Зберегти. Повертає False, якщо збереження скасовано."""
        canvas = self.current_canvas()
        if canvas is None:
            return False
        return self.files.save(canvas.document, canvas.history)

    def save_document_as(self, path: Path | None = None) -> bool:
        """Файл → Зберегти як. Повертає False, якщо збереження скасовано."""
        canvas = self.current_canvas()
        if canvas is None:
            return False
        return self.files.save_as(canvas.document, canvas.history, path)

    # --- друк -------------------------------------------------------------

    def print_document(self) -> None:
        """Файл → Друк… (Ctrl+P): вікно «Друк» з переглядом аркуша, як у CS5."""
        canvas = self.current_canvas()
        if canvas is None:
            return
        document = canvas.document
        dialog = PrintDialog(document, print_settings_for(document), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        # «Готово» і «Друк» запам'ятовують налаштування, «Скасувати» — ні
        document.print_settings = dialog.settings
        if dialog.action == "print":
            self._print(document, dialog.settings)

    def print_one_copy(self) -> None:
        """Файл → Друк однієї копії (Alt+Shift+Ctrl+P): одразу, з останніми налаштуваннями."""
        canvas = self.current_canvas()
        if canvas is None:
            return
        settings = pl.PrintSettings(**vars(print_settings_for(canvas.document)))
        settings.copies = 1
        self._print(canvas.document, settings)

    def _print(self, document: Document, settings) -> bool:
        printer = make_printer(settings)
        if printer.outputFormat() == QPrinter.OutputFormat.PdfFormat:
            path = self._ask_pdf_path(document)
            if path is None:
                return False
            printer.setOutputFileName(str(path))
        if not print_placement(printer, document, settings).fits and not clipping_warning(self):
            return False
        with busy_cursor():
            ok = render(printer, document, settings)
        if not ok:
            self.show_error(QCoreApplication.translate("MainWindow", "Could not print “%1”.")
                            .replace("%1", document.name))
        return ok

    def _ask_pdf_path(self, document: Document) -> Path | None:
        """Куди зберегти PDF при «Друк у PDF»."""
        start_dir = Path(QSettings().value("files/last_dir", str(Path.home())))
        if document.path is not None:
            start_dir = document.path.parent
        path, _ = QFileDialog.getSaveFileName(
            self, QCoreApplication.translate("MainWindow", "Print to PDF"),
            str(start_dir / (Path(document.name).stem + ".pdf")),
            QCoreApplication.translate("MainWindow", "PDF (*.pdf)"))
        if not path:
            return None
        path = Path(path)
        return path if path.suffix.lower() == ".pdf" else path.with_suffix(".pdf")

    def ask_save_path(self, document: Document) -> Path | None:
        """«Зберегти як»: куди і в якому форматі. None — скасовано."""
        def tr(text: str) -> str:
            return QCoreApplication.translate("Formats", text)
        filters = {f"{tr(fmt.label)} ({fmt.pattern()})": fmt for fmt in formats.save_formats()}
        start_dir = Path(QSettings().value("files/last_dir", str(Path.home())))
        stem = Path(document.name).stem
        default = default_save_format(document)
        chosen_filter = next(text for text, fmt in filters.items() if fmt is default)
        path, chosen = QFileDialog.getSaveFileName(
            self, QCoreApplication.translate("MainWindow", "Save As"),
            str(start_dir / (stem + default.extensions[0])), ";;".join(filters), chosen_filter)
        if not path:
            return None
        path = Path(path)
        if not formats.can_save(path):   # розширення не вписано — за вибраним типом
            fmt = filters.get(chosen, default)
            path = path.with_name(path.name + fmt.extensions[0])
        return path

    def ask_save_options(self, key: str) -> images.SaveOptions | None:
        return ask_save_options(key, self)

    def ask_profile_mismatch(self, file: str, profile: str) -> str | None:
        """Профіль файлу не sRGB. Як у CS5: питати лише, якщо так задано в налаштуваннях."""
        if not app_preferences.stored().ask_profile_mismatch:
            return images.PROFILE_CONVERT
        return ask_profile_mismatch(file, profile, self)

    def close_document(self) -> None:
        if self.tabs.count():
            self._close_tab(self.tabs.currentIndex())

    def _close_tab(self, index: int) -> bool:
        """Закрити вкладку. Повертає False, якщо користувач передумав."""
        canvas = self.tabs.widget(index)
        if not self._maybe_save(canvas):
            return False
        self.tabs.removeTab(index)
        self.autosaver.forget(canvas)
        canvas.deleteLater()
        self._current_tab_changed()
        return True

    def _maybe_save(self, canvas: CanvasView) -> bool:
        """Якщо є незбережені зміни — спитати. False означає «Скасувати»."""
        if canvas.history.dirty:
            self.tabs.setCurrentWidget(canvas)   # щоб було видно, про який документ питання
        return self.files.may_close(canvas.document, canvas.history)

    # --- питання користувачу (окремі методи, щоб їх можна було підмінити в тестах) ---

    def ask_close_without_layers(self, name: str, file: str) -> str:
        """Після збереження в PNG/JPEG при закритті. Повертає "save", "discard" або "cancel"."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Photonux")
        box.setText(QCoreApplication.translate(
            "MainWindow", "“%1” was saved without layers.").replace("%1", file))
        box.setInformativeText(QCoreApplication.translate(
            "MainWindow", "Close “%1” and lose its layers?").replace("%1", name))
        save = box.addButton(QCoreApplication.translate("MainWindow", "Save with Layers…"),
                             QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton(QCoreApplication.translate("MainWindow", "Close"),
                                QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QCoreApplication.translate("MainWindow", "Cancel"),
                      QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            return "save"
        if clicked is discard:
            return "discard"
        return "cancel"

    def ask_save_changes(self, name: str) -> str:
        """Повертає "save", "discard" або "cancel"."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Photonux")
        box.setText(QCoreApplication.translate(
            "MainWindow", "Save changes to the document “%1” before closing?").replace("%1", name))
        save = box.addButton(QCoreApplication.translate("MainWindow", "Save"),
                             QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton(QCoreApplication.translate("MainWindow", "Don't Save"),
                                QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QCoreApplication.translate("MainWindow", "Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            return "save"
        if clicked is discard:
            return "discard"
        return "cancel"

    def ask_maximize_compatibility(self) -> bool | None:
        """«Максимальна сумісність» для PSD; None — скасовано."""
        from photonux.ui.psd_dialog import MaximizeCompatibilityDialog, remembered_choice
        choice = remembered_choice()
        if choice is not None:
            return choice
        dialog = MaximizeCompatibilityDialog(self)
        return dialog.maximize.isChecked() if dialog.exec() == QDialog.DialogCode.Accepted else None

    def confirm_lossy_save(self, name: str) -> bool:
        """Перезапис файлу, з якого під час відкриття дещо прибрано (групи, текст, 16 біт…)."""
        answer = QMessageBox.warning(
            self, "Photonux",
            QCoreApplication.translate(
                "MainWindow",
                "When “%1” was opened, some of its features were changed or removed. "
                "Saving over the original file will lose them for good.\n\n"
                "Save anyway?").replace("%1", name),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        return answer == QMessageBox.StandardButton.Save

    def ask_jpeg_quality(self) -> int | None:
        dialog = JpegDialog(self)
        return dialog.quality() if dialog.exec() == QDialog.DialogCode.Accepted else None

    def show_error(self, text: str) -> None:
        QMessageBox.warning(self, "Photonux", text)

    # --- останні файли ----------------------------------------------------

    def recent_files(self) -> list[str]:
        value = QSettings().value("files/recent", [])
        if isinstance(value, str):  # один запис Qt повертає рядком
            value = [value]
        return list(value or [])

    def remember_file(self, path: Path) -> None:
        path_str = str(Path(path).resolve())
        files = [f for f in self.recent_files() if f != path_str]
        files.insert(0, path_str)
        settings = QSettings()
        settings.setValue("files/recent", files[:recent_limit()])
        settings.setValue("files/last_dir", str(Path(path).resolve().parent))

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        files = self.recent_files()[:recent_limit()]
        if not files:
            empty = self.recent_menu.addAction(QCoreApplication.translate("MainWindow", "(empty)"))
            empty.setEnabled(False)
            return
        for f in files:
            action = self.recent_menu.addAction(Path(f).name)
            action.setToolTip(f)
            action.triggered.connect(lambda _=False, p=f: self.open_path(Path(p)))

    # --- перетягування файлів у вікно ------------------------------------

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        # Як у CS5: файли, яких Photonux не відкриває, вікно не приймає
        if any(url.isLocalFile() and formats.can_open(url.toLocalFile())
               for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.open_path(Path(url.toLocalFile()))
        event.acceptProposedAction()

