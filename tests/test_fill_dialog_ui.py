"""«Редагування → Виконати заливку…» і «З урахуванням вмісту» в інтерфейсі (етап 9в)."""

import numpy as np
from PySide6.QtGui import QKeySequence

from photonux.core import fill as fl
from photonux.core.heal import CONTENT_AWARE
from photonux.core.selection import Selection
from test_menu_states_ui import menu_items
from test_painting_ui import new_canvas


def answer(window, use=None, setup=None, accept=True):
    """Підмінити показ вікна: вибрати use, далі setup(dialog), «Так» або «Скасувати»."""
    seen = {}

    def fake(dialog):
        seen["dialog"] = dialog
        if use is not None:
            index = dialog.use.findData(use)
            dialog.use.setCurrentIndex(index)
            dialog._use_chosen(index)
        if setup is not None:
            setup(dialog)
        return accept

    window.exec_dialog = fake
    return seen


def test_menu_item_and_shortcut(window):
    items = menu_items(window)
    assert not items["Редагування/Виконати заливку..."]
    new_canvas(window)
    items = menu_items(window)
    assert items["Редагування/Виконати заливку..."]
    assert not items["Редагування/Виконати обведення..."]
    assert window.menu_actions["fill_dialog"].shortcut() == QKeySequence("Shift+F5")


def test_fill_foreground_and_black_with_opacity(window):
    canvas = new_canvas(window, 40, 30)
    layer = canvas.document.layers[0]
    window.colors.set_foreground((255, 0, 0))
    answer(window, fl.FOREGROUND)
    window.fill_dialog()
    assert tuple(layer.pixels[5, 5]) == (255, 0, 0, 255)
    assert canvas.history.names()[-1] == "Заливка"

    def half(dialog):
        dialog.opacity.setValue(50)
    answer(window, fl.BLACK, half)
    window.fill_dialog()
    assert tuple(layer.pixels[5, 5, :3]) == (128, 0, 0)
    # Наступного разу вікно пам'ятає вибір
    seen = answer(window, accept=False)
    window.fill_dialog()
    assert seen["dialog"].use.currentData() == fl.BLACK
    assert seen["dialog"].opacity.value() == 50


def test_color_choice_opens_picker(window):
    canvas = new_canvas(window, 20, 20)
    window.ask_color = lambda color, title: (0, 128, 255)
    answer(window, fl.COLOR)
    window.fill_dialog()
    assert tuple(canvas.document.layers[0].pixels[3, 3, :3]) == (0, 128, 255)
    # Скасований вибір кольору повертає попередній пункт
    window.ask_color = lambda color, title: None
    seen = answer(window, fl.COLOR, accept=False)
    window.fill_dialog()
    assert seen["dialog"].use.currentData() == fl.COLOR   # попередній — теж «Колір…»


def test_content_aware_needs_selection_and_fills(window):
    canvas = new_canvas(window, 80, 60)
    doc = canvas.document
    layer = doc.layers[0]
    layer.pixels[..., :3] = (40, 120, 200)
    layer.pixels[20:30, 30:40, :3] = (255, 255, 0)
    layer.touch()
    seen = answer(window, accept=False)
    window.fill_dialog()
    dialog = seen["dialog"]
    item = dialog.use.model().item(dialog.use.findData(fl.CONTENT_AWARE))
    assert not item.isEnabled()
    assert not dialog.preserve.isEnabled()          # «Фон»: прозорості немає
    doc.selection = Selection.rect(28, 18, 14, 14, 80, 60)
    answer(window, fl.CONTENT_AWARE)
    window.fill_dialog()
    assert np.abs(layer.pixels[20:30, 30:40, :3].astype(int) - (40, 120, 200)).max() <= 2
    assert canvas.history.names()[-1] == "Заливка з урахуванням вмісту"
    assert window.menu_actions["fade"].isEnabled()


def test_spot_healing_content_aware_option_enabled(window):
    from photonux.ui.tool_options import SpotHealingOptions
    window.toolbox.select("spot_healing")
    widgets = window.findChildren(SpotHealingOptions)
    assert widgets and widgets[0].types[CONTENT_AWARE].isEnabled()
    widgets[0].types[CONTENT_AWARE].click()
    assert window.tool_settings.spot_type == CONTENT_AWARE
