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
def isolated_settings(tmp_path, monkeypatch):
    """Кожен тест має власні налаштування й дані (автозбереження), щоб не чіпати справжні."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    QCoreApplication.setOrganizationName("PhotonuxTests")
    QCoreApplication.setApplicationName("PhotonuxTests")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    from photonux.ui.pattern_widgets import reset_shared
    reset_shared()    # набір візерунків — з теки даних цього тесту
    yield tmp_path


@pytest.fixture
def window(qtbot):
    from PySide6.QtCore import QEvent

    from photonux.io.images import SaveOptions
    from photonux.ui.main_window import MainWindow

    # Вікна попередніх тестів закрито з deleteLater(): видаляємо їх зараз, інакше
    # це станеться посеред тесту, в першому ж очікуванні, і забере кілька секунд
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    win = MainWindow()
    # У тестах ніколи не показуємо модальні вікна: вони б зупинили тест
    win.ask_save_changes = lambda name: "discard"
    win.ask_jpeg_quality = lambda: 10
    win.ask_save_options = lambda key: SaveOptions()
    win.ask_maximize_compatibility = lambda: True
    win.confirm_lossy_save = lambda name: True
    win.show_error = lambda text: None
    win.ask_color = lambda color, title: None
    qtbot.addWidget(win)
    win.show()
    win.activateWindow()
    qtbot.waitExposed(win)
    return win
