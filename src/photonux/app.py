"""Створення застосунку: тема, переклади, головне вікно."""

from __future__ import annotations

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


def main() -> int:
    from photonux.ui.main_window import MainWindow
    from photonux.ui.theme import apply_dark_theme

    app = QApplication(sys.argv)
    app.setOrganizationName("Photonux")
    app.setApplicationName("Photonux")
    install_translator(app)
    apply_dark_theme(app)

    window = MainWindow()
    window.show()
    return app.exec()
