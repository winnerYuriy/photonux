"""Пункти меню вмикаються й вимикаються за станом, як у CS5."""

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from photonux.core.availability import EditorState, action_states

from test_painting_ui import new_canvas


def menu_items(window):
    """Усі пункти меню (крім «Вікно»): шлях «Меню/Пункт» → активний."""
    result = {}

    def walk(menu, prefix):
        for action in menu.actions():
            if action.isSeparator():
                continue
            path = prefix + "/" + action.text().replace("&", "")
            result[path] = action.isEnabled()
            if action.menu() is not None and action.menu() is not window.recent_menu:
                walk(action.menu(), path)

    for top in window.menuBar().actions():
        title = top.text().replace("&", "")
        if title != "Вікно":
            walk(top.menu(), title)
    return result


def enabled_items(window):
    return {path for path, on in menu_items(window).items() if on}


def test_no_document_only_file_new_open_recent_exit_and_help(window):
    # Як на скріншоті меню «Файл» CS5 без відкритого файлу
    assert enabled_items(window) == {
        "Файл/Новий...", "Файл/Відкрити...", "Файл/Останні файли", "Файл/Вихід",
        "Редагування/Налаштування", "Редагування/Налаштування/Основні...",
        "Редагування/Налаштування/Обробка файлів...", "Редагування/Налаштування/Продуктивність...",
        "Редагування/Налаштування/Одиниці й лінійки...",
        "Редагування/Налаштування/Напрямні, сітка й фрагменти...",
        "Редагування/Налаштування/Друк і перегляд...",
        "Довідка/Про Photonux...",
    }


def test_window_menu_always_active(window):
    menu = next(a.menu() for a in window.menuBar().actions()
                if a.text().replace("&", "") == "Вікно")
    assert all(a.isEnabled() for a in menu.actions() if not a.isSeparator())


def test_every_menu_action_has_rule(window):
    # Кожен пункт меню з дією має правило в availability.py
    states = action_states(EditorState())
    missing = [name for name in window.menu_actions if name not in states]
    assert missing == []


def test_new_document_enables_and_close_disables_again(window):
    canvas = new_canvas(window)
    items = menu_items(window)
    for path in ("Файл/Закрити", "Файл/Зберегти", "Зображення/Корекція",
                 "Зображення/Корекція/Криві...", "Шар/Новий/Шар", "Виділення/Усе",
                 "Перегляд/Збільшити"):
        assert items[path], path
    for path in ("Редагування/Вирізати", "Редагування/Копіювати", "Виділення/Інвертувати",
                 "Шар/Видалити шар"):
        assert not items[path], path
    window._close_tab(window.tabs.indexOf(canvas))
    assert window.tabs.count() == 0
    assert not window.menu_actions["close_document"].isEnabled()
    assert not window.menu_actions["levels"].isEnabled()


def test_selection_enables_copy_cut_clear(window):
    new_canvas(window)
    window.select_all()
    for name in ("cut", "copy", "copy_merged", "clear_selection", "deselect",
                 "select_inverse"):
        assert window.menu_actions[name].isEnabled(), name
    window.deselect()
    assert not window.menu_actions["copy"].isEnabled()
    assert window.menu_actions["reselect"].isEnabled()


def test_disabled_shortcut_does_nothing(window, qtbot):
    canvas = new_canvas(window)
    QApplication.clipboard().clear()
    canvas.setFocus()
    QTest.keyClick(window, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)   # копіювати без виділення
    QTest.keyClick(window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)   # виділити все — працює
    assert canvas.document.selection is not None
    assert canvas.history.names()[-1] == "Виділити все"


def put_image_in_clipboard():
    image = QImage(4, 3, QImage.Format.Format_RGBA8888)
    image.fill(0xFF00FF00)
    mime = QMimeData()
    mime.setImageData(image)
    QApplication.clipboard().setMimeData(mime)


def test_paste_follows_clipboard(window, qtbot):
    new_canvas(window)
    QApplication.clipboard().clear()
    window.update_actions()
    assert not window.menu_actions["paste"].isEnabled()
    assert not menu_items(window)["Редагування/Спеціальне вставлення"]   # підменю теж сіре
    put_image_in_clipboard()
    qtbot.waitUntil(lambda: window.menu_actions["paste"].isEnabled())
    assert window.menu_actions["paste_in_place"].isEnabled()


def test_paste_without_document_stays_off(window, qtbot):
    put_image_in_clipboard()
    window.update_actions()
    assert not window.menu_actions["paste"].isEnabled()


def test_undo_text_and_state(window):
    canvas = new_canvas(window)
    undo = window.menu_actions["toggle_undo"]
    assert not undo.isEnabled()
    assert undo.text().replace("&", "") == "Неможливо скасувати"
    window.select_all()
    assert undo.isEnabled()
    assert undo.text().replace("&", "") == "Скасувати: Виділити все"
    window.toggle_undo()
    assert undo.text().replace("&", "") == "Повторити: Виділити все"
    assert window.menu_actions["step_forward"].isEnabled()
    assert not window.menu_actions["step_backward"].isEnabled()
    assert canvas.document.selection is None


def test_save_greyed_after_save_until_change(window, tmp_path):
    canvas = new_canvas(window)
    assert window.menu_actions["save_document"].isEnabled()
    assert window.save_document_as(tmp_path / "a.pnx")
    assert not window.menu_actions["save_document"].isEnabled()
    window.select_all()
    assert window.menu_actions["save_document"].isEnabled()
    assert canvas.history.dirty


def test_free_transform_greyed_on_background_without_selection(window):
    new_canvas(window)
    assert not window.menu_actions["free_transform"].isEnabled()
    window.select_all()
    assert window.menu_actions["free_transform"].isEnabled()


def test_menus_greyed_while_transforming(window):
    canvas = new_canvas(window)
    window.new_layer()
    canvas.document.layers[1].pixels[:] = (255, 0, 0, 255)
    window.free_transform()
    assert window.tool_controller.transforming.active()
    for name in ("levels", "new_layer", "select_all", "save_document_as", "new_document"):
        assert not window.menu_actions[name].isEnabled(), name
    assert window.menu_actions["toggle_undo"].isEnabled()
    assert window.menu_actions["zoom_in"].isEnabled()
    window.toggle_undo()   # Ctrl+Z скасовує трансформування
    assert not window.tool_controller.transforming.active()
    assert window.menu_actions["levels"].isEnabled()


def test_layer_via_cut_needs_selection(window):
    new_canvas(window)
    window.new_layer()
    assert not window.menu_actions["layer_via_cut"].isEnabled()
    assert window.menu_actions["layer_via_copy"].isEnabled()
    window.select_all()
    assert window.menu_actions["layer_via_cut"].isEnabled()


def test_layers_panel_buttons_off_without_document(window):
    panel = window.layers_panel
    assert not panel.delete_button.isEnabled()
    assert not panel.mask_button.isEnabled()


def test_open_has_its_own_icon_and_other_items_none(window):
    """Файл → Відкрити має іконку з resources/icons; інші пункти поки без іконок."""
    from photonux.ui.icons import ICON_DIR
    from photonux.ui.menus import MENU_ICONS
    for name in MENU_ICONS.values():
        assert (ICON_DIR / f"{name}.svg").is_file()
    assert not window.menu_actions["open_document"].icon().isNull()
    with_icons = {name for name, action in window.menu_actions.items()
                  if not action.icon().isNull()}
    assert with_icons == set(MENU_ICONS)
