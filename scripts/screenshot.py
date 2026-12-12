"""Зробити знімок головного вікна без екрана (для PR).

Запуск: QT_QPA_PLATFORM=offscreen python scripts/screenshot.py вихід.png
"""

import sys
import tempfile

from PySide6.QtCore import QCoreApplication, QSettings, QTimer
from PySide6.QtWidgets import QApplication

from photonux.app import install_translator
from photonux.ui.main_window import MainWindow
from photonux.ui.theme import apply_dark_theme


def main(path: str) -> None:
    app = QApplication(sys.argv)
    QCoreApplication.setOrganizationName("PhotonuxScreenshot")
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tempfile.mkdtemp())
    install_translator(app)
    apply_dark_theme(app)
    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    win.new_document()
    win.toolbox.select("brush")

    def shoot() -> None:
        win.fit_on_screen()
        app.processEvents()
        win.grab().save(path)
        app.quit()

    QTimer.singleShot(300, shoot)
    app.exec()


if __name__ == "__main__":
    main(sys.argv[1])
