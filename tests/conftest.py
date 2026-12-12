"""Спільні налаштування тестів інтерфейсу."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QSettings

from photonux.app import install_translator


@pytest.fixture(scope="session", autouse=True)
def _ukrainian(qapp):
    """Інтерфейс у тестах — українською, як у звичайному запуску."""
    install_translator(qapp, "uk")


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path):
    """Кожен тест має власні налаштування, щоб не чіпати справжні."""
    QCoreApplication.setOrganizationName("PhotonuxTests")
    QCoreApplication.setApplicationName("PhotonuxTests")
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path))
    yield tmp_path


@pytest.fixture
def window(qtbot):
    from photonux.ui.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    win.activateWindow()
    qtbot.waitExposed(win)
    return win
