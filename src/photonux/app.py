"""Створення застосунку: тема, переклади, головне вікно."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication

I18N_DIR = Path(__file__).parent / "i18n"

# Мова за замовчуванням. Щоб додати нову мову, достатньо покласти
# файл i18n/photonux_<код>.qm (див. scripts/update_translations.sh).
DEFAULT_LANGUAGE = "uk"


def install_translator(app: QApplication, language: str = DEFAULT_LANGUAGE) -> None:
    """Підключити переклад інтерфейсу Photonux і стандартних діалогів Qt."""
    own = QTranslator(app)
    if own.load(f"photonux_{language}", str(I18N_DIR)):
        app.installTranslator(own)

    qt_base = QTranslator(app)
    qt_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if qt_base.load(QLocale(language), "qtbase", "_", qt_dir):
        app.installTranslator(qt_base)


def smoke_print(window, pdf: Path) -> None:
    """Надрукувати новий документ у PDF без діалогів (для перевірки збірки)."""
    from PySide6.QtPrintSupport import QPrinterInfo

    from photonux.core import print_layout as pl
    from photonux.ui.new_dialog import NewDocumentParams

    print("Принтери:", QPrinterInfo.availablePrinterNames(), flush=True)
    canvas = window.create_document(NewDocumentParams())
    canvas.document.print_settings = pl.PrintSettings(printer=pl.PDF_PRINTER,
                                                         fit_media=True)
    window._ask_pdf_path = lambda document: pdf
    window.print_one_copy()


def _install_error_handler(app: QApplication, version: str) -> None:
    """Журнал і вікно для непередбачених помилок (див. ui/crash.py)."""
    import logging

    from photonux.ui import crash

    log_path = crash.default_log_path()
    try:
        crash.setup_logging(log_path)
    except OSError:
        pass   # тека даних недоступна — помилки все одно покажемо у вікні
    logging.getLogger("photonux").info("Photonux %s запущено", version)

    def show(text: str, details: str) -> None:
        crash.make_error_box(app.activeWindow(), text, details).exec()

    crash.install(show, log_path)


def main() -> int:
    from photonux import __version__

    if "--version" in sys.argv[1:]:
        print(f"Photonux {__version__}")
        return 0

    from PySide6.QtCore import QTimer

    from photonux.ui.icons import app_icon
    from photonux.ui.main_window import MainWindow
    from photonux.ui.theme import apply_dark_theme

    app = QApplication(sys.argv)
    app.setOrganizationName("Photonux")
    app.setApplicationName("Photonux")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("photonux")  # щоб KDE зв'язав вікно з ярликом і іконкою
    app.setWindowIcon(app_icon())
    install_translator(app)
    apply_dark_theme(app)
    _install_error_handler(app, __version__)

    window = MainWindow()
    window.show()
    if os.environ.get("PHOTONUX_SMOKE_TEST") != "1":
        window.offer_recovery()   # якщо минулого разу програма впала — відновити документи

    # Відкрити файли, передані в командному рядку (наприклад, «Відкрити за допомогою…»)
    for arg in sys.argv[1:]:
        if not arg.startswith("-") and Path(arg).is_file():
            window.open_path(Path(arg))

    if os.environ.get("PHOTONUX_SMOKE_TEST") == "1":
        # Швидка перевірка, що програма запускається (використовується при збірці AppImage)
        def finish() -> None:
            pdf = os.environ.get("PHOTONUX_SMOKE_PDF")
            if pdf:
                # Перевірка друку в зібраній програмі: модуль друку Qt і «Друк у PDF»
                smoke_print(window, Path(pdf))
            print("Photonux smoke test OK", flush=True)
            app.quit()

        QTimer.singleShot(500, finish)
    return app.exec()
