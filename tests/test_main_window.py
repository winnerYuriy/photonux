"""Тести головного вікна: меню, інструменти, кольори, панелі."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from photonux.core.colors import BLACK, WHITE

MENU_TITLES = ["Файл", "Редагування", "Зображення", "Шар", "Виділення",
               "Фільтр", "Перегляд", "Вікно", "Довідка"]


def menu_titles(win):
    return [a.text().replace("&", "") for a in win.menuBar().actions()]


def test_menus_in_order(window):
    assert menu_titles(window) == MENU_TITLES


def test_title(window):
    assert window.windowTitle() == "Photonux"


def test_key_selects_tool_and_updates_options_bar(window, qtbot):
    QTest.keyClick(window, Qt.Key.Key_B)
    assert window.toolbox.current.id == "brush"
    assert window.options_bar.tool_name() == "Пензель"


def test_shift_key_cycles_group(window):
    QTest.keyClick(window, Qt.Key.Key_M)
    QTest.keyClick(window, Qt.Key.Key_M, Qt.KeyboardModifier.ShiftModifier)
    assert window.toolbox.current.id == "elliptical_marquee"


def test_click_on_tool_button(window, qtbot):
    button = window.toolbox_widget.button_for("eraser")
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert window.toolbox.current.id == "eraser"
    assert button.isChecked()


def test_tool_button_tooltip_has_key(window):
    assert window.toolbox_widget.button_for("clone_stamp").toolTip() == "Штамп (S)"


def test_colors_swap_and_reset(window):
    QTest.keyClick(window, Qt.Key.Key_X)
    assert window.colors.foreground == WHITE
    QTest.keyClick(window, Qt.Key.Key_D)
    assert window.colors.foreground == BLACK


def test_toolbox_columns_toggle(window):
    assert window.toolbox_widget.columns == 1
    window.toolbox_widget.toggle_columns()
    assert window.toolbox_widget.columns == 2


def test_right_panels_exist(window):
    titles = [d.windowTitle() for d in window.right_docks()]
    assert titles == ["Колір", "Зразки", "Стилі", "Історія", "Пензель", "Набори пензлів",
                      "Джерело клонування", "Коригування", "Маски",
                      "Шари"]


def test_layout_saved_and_reset(window, qtbot):
    from photonux.ui.main_window import MainWindow

    window.layers_dock.hide()
    window.toolbox_widget.toggle_columns()
    window.close()

    again = MainWindow()
    qtbot.addWidget(again)
    again.show()
    qtbot.waitExposed(again)
    assert again.layers_dock.isHidden()
    assert again.toolbox_widget.columns == 2

    again.reset_workspace()
    assert not again.layers_dock.isHidden()
    assert again.toolbox_widget.columns == 1


def test_window_menu_toggles_panel(window):
    window.layers_dock.toggleViewAction().trigger()
    assert window.layers_dock.isHidden()
