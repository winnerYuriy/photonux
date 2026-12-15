"""Тести діалогів «Новий» і «Параметри JPG» та палітри «Історія»."""

from PySide6.QtCore import QLocale, Qt
from PySide6.QtTest import QTest

from photonux.core.commands import RotateCommand
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.ui.history_panel import HistoryPanel
from photonux.ui.jpeg_dialog import JpegDialog, quality_label
from photonux.ui.new_dialog import NewDocumentDialog


def test_new_dialog_defaults(qtbot):
    dlg = NewDocumentDialog(background_color=(10, 20, 30), default_name="Без назви-1")
    qtbot.addWidget(dlg)
    p = dlg.params()
    assert (p.name, p.width, p.height, p.resolution) == ("Без назви-1", 1920, 1080, 72)
    assert p.background == Background.WHITE


def test_new_dialog_centimeters(qtbot):
    dlg = NewDocumentDialog(background_color=(0, 0, 0), default_name="A")
    qtbot.addWidget(dlg)
    dlg.resolution.setValue(300)
    dlg.set_unit("cm")
    dlg.width.setValue(10)
    dlg.height.setValue(15)
    p = dlg.params()
    assert (p.width, p.height) == (1181, 1772)  # 10 см при 300 пікс./дюйм


def test_new_dialog_background_choices(qtbot):
    dlg = NewDocumentDialog(background_color=(1, 2, 3), default_name="A")
    qtbot.addWidget(dlg)
    dlg.set_background("background_color")
    assert dlg.params().background == (1, 2, 3)
    dlg.set_background("transparent")
    assert dlg.params().background == Background.TRANSPARENT


def test_new_dialog_remembers_last_values(qtbot):
    dlg = NewDocumentDialog(background_color=(0, 0, 0), default_name="A")
    qtbot.addWidget(dlg)
    dlg.width.setValue(800)
    dlg.set_background("transparent")
    dlg.accept()
    again = NewDocumentDialog(background_color=(0, 0, 0), default_name="B")
    qtbot.addWidget(again)
    assert again.params().width == 800
    assert again.params().background == Background.TRANSPARENT


def test_jpeg_dialog(qtbot):
    dlg = JpegDialog()
    qtbot.addWidget(dlg)
    assert dlg.quality() == 10
    dlg.slider.setValue(3)
    assert dlg.spin.value() == 3
    assert quality_label(3) == "Низька"
    assert quality_label(6) == "Середня"
    assert quality_label(9) == "Висока"
    assert quality_label(12) == "Максимальна"
    dlg.accept()
    again = JpegDialog()
    qtbot.addWidget(again)
    assert again.quality() == 3


def test_history_panel_rows_and_click(qtbot):
    doc = Document.new("A", 3, 2)
    history = History(doc, "Новий")
    history.push(RotateCommand(90))
    history.push(RotateCommand(90))
    panel = HistoryPanel()
    qtbot.addWidget(panel)
    panel.set_history(history)
    assert panel.count() == 3
    assert panel.item(1).text() == "Поворот 90° за год. стрілкою"
    assert panel.currentRow() == 2
    panel.itemClicked.emit(panel.item(0))
    assert history.position == 0
    assert panel.currentRow() == 0
    # кроки після поточного показано блідими
    assert panel.item(2).foreground().color() != panel.item(0).foreground().color()


def _type(spin, text):
    spin.lineEdit().selectAll()
    QTest.keyClicks(spin.lineEdit(), text)
    QTest.keyClick(spin.lineEdit(), Qt.Key.Key_Tab)


def test_new_dialog_accepts_comma_and_point_as_decimal(qtbot):
    """«20,5» і «20.5» — це 20,5 см у будь-якій мові системи (а не 205)."""
    for locale in (QLocale(QLocale.Language.English, QLocale.Country.UnitedStates),
                   QLocale(QLocale.Language.Ukrainian, QLocale.Country.Ukraine)):
        dlg = NewDocumentDialog(background_color=(0, 0, 0), default_name="A")
        qtbot.addWidget(dlg)
        dlg.show()
        dlg.width.setLocale(locale)
        dlg.height.setLocale(locale)
        dlg.set_unit("cm")
        _type(dlg.width, "20,5")
        _type(dlg.height, "10.25")
        assert dlg.width.value() == 20.5, locale.name()
        assert dlg.height.value() == 10.25, locale.name()


def test_resolution_suffix_is_not_broken_by_decimal_fix(qtbot):
    dlg = NewDocumentDialog(background_color=(0, 0, 0), default_name="A")
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.resolution.setLocale(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    _type(dlg.resolution, "300,5")
    assert dlg.resolution.value() == 300.5


def test_image_size_fields_accept_comma_and_point(qtbot):
    from photonux.ui.image_size_dialog import value_spin
    from PySide6.QtWidgets import QWidget

    parent = QWidget()
    qtbot.addWidget(parent)
    spin = value_spin(parent, "w")
    spin.setDecimals(2)
    spin.setLocale(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    parent.show()
    spin.lineEdit().selectAll()
    QTest.keyClicks(spin.lineEdit(), "20,5")
    QTest.keyClick(spin.lineEdit(), Qt.Key.Key_Return)  # без keyboardTracking значення приймається по Enter
    assert spin.value() == 20.5
