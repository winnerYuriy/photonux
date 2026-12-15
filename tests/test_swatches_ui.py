"""Палітра «Зразки» у вікні."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from photonux.core.swatches import Swatch


def _click(window, row, modifiers=Qt.KeyboardModifier.NoModifier):
    view = window.swatches_panel.list
    rect = view.visualItemRect(view.item(row))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, modifiers, rect.center())


def _show(window):
    window.swatches_dock.show()
    window.swatches_dock.raise_()
    QTest.qWait(10)


def test_swatches_tab_next_to_color(window):
    assert window.swatches_dock.windowTitle() == "Зразки"
    assert window.swatches_dock in window.tabifiedDockWidgets(window.color_dock)
    assert len(window.swatch_list) == 77
    assert window.swatches_panel.list.item(0).toolTip() == "Червоний RGB"


def test_click_sets_foreground_ctrl_background(window):
    _show(window)
    _click(window, 0)
    assert window.colors.foreground == (255, 0, 0)
    _click(window, 4, Qt.KeyboardModifier.ControlModifier)
    assert window.colors.background == (0, 0, 255)


def test_alt_click_deletes(window):
    _show(window)
    n = len(window.swatch_list)
    _click(window, 0, Qt.KeyboardModifier.AltModifier)
    assert len(window.swatch_list) == n - 1
    assert window.swatch_list[0].name == "RGB Yellow"


def test_click_empty_adds_foreground(window):
    _show(window)
    panel = window.swatches_panel
    panel.ask_name = lambda name: name
    window.colors.set_foreground((1, 2, 3))
    view = panel.list
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(view.viewport().width() - 3, view.viewport().height() - 3))
    assert window.swatch_list[-1] == Swatch("Зразок 1", (1, 2, 3))
    panel.new_button.click()
    assert window.swatch_list[-1].name == "Зразок 2"


def test_trash_deletes_selected(window):
    _show(window)
    _click(window, 2)
    window.swatches_panel.trash.click()
    assert window.swatch_list[2].name == "RGB Cyan"


def test_rename_and_views(window):
    panel = window.swatches_panel
    panel.ask_name = lambda name: "Новий"
    panel.rename_swatch(0)
    assert panel.list.item(0).toolTip() == "Новий"
    panel.set_view("large_list")
    assert panel.list.item(0).text() == "Новий"
    assert panel.list.iconSize().width() == 32
    panel.set_view("small_thumbnail")
    assert panel.list.item(0).text() == ""


def test_reset_save_load(window, tmp_path):
    panel = window.swatches_panel
    window.swatch_list.remove(0)
    panel.ask_confirm = lambda text: "replace"
    panel.reset_swatches()
    assert len(window.swatch_list) == 77
    path = str(tmp_path / "my.pnxswatch")
    panel.ask_save_path = lambda: path
    panel.save_swatches()
    panel.ask_open_path = lambda: path
    panel.load_swatches(append=True)
    assert len(window.swatch_list) == 154
    panel.load_swatches(append=False)
    assert len(window.swatch_list) == 77


def test_swatches_kept_between_runs(window, qtbot):
    from photonux.ui.main_window import MainWindow

    window.swatch_list.add("Збережений", (9, 9, 9))
    again = MainWindow()
    qtbot.addWidget(again)
    assert again.swatch_list[-1] == Swatch("Збережений", (9, 9, 9))
