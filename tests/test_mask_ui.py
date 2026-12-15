"""Тести масок в інтерфейсі: палітра «Шари», меню «Маска шару», клавіші, малювання."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from photonux.core.selection import Selection
from test_painting_ui import drag, mouse, new_canvas


def masked(window, w=100, h=60):
    """Документ: білий «Фон», червоний «Шар 1» з білою маскою (маску вибрано)."""
    canvas = new_canvas(window, w, h)
    window.new_layer()
    layer = canvas.document.layers[1]
    layer.pixels[:] = (255, 0, 0, 255)
    layer.touch()
    window.layers_panel.mask_button.click()
    return canvas, canvas.document.layers[1]


def test_add_mask_button_adds_white_mask_and_targets_it(window):
    canvas, layer = masked(window)
    assert layer.mask is not None and (layer.mask == 255).all()
    assert canvas.history.names()[-1] == "Додати маску шару"
    row = window.layers_panel.row_widget(0)
    assert row.mask_thumb is not None and row.link is not None
    assert layer.edit_mask
    # Як у CS5: для маски D дає білий основний і чорний фоновий
    window.colors.reset()
    assert window.colors.foreground == (255, 255, 255)
    assert window.colors.background == (0, 0, 0)


def test_add_mask_with_selection_reveals_selection(window):
    canvas = new_canvas(window)
    window.new_layer()
    canvas.document.selection = Selection.rect(0, 0, 10, 10, 100, 60)
    window.layers_panel.mask_button.click()
    layer = canvas.document.layers[1]
    assert layer.mask[5, 5] == 255 and layer.mask[30, 50] == 0
    assert canvas.document.selection is None


def test_mask_button_disabled_on_background(window):
    new_canvas(window)
    assert not window.layers_panel.mask_button.isEnabled()


def test_colors_become_gray_on_mask(window):
    window.colors.set_foreground((255, 0, 0))
    canvas, layer = masked(window)
    assert window.colors.foreground == (76, 76, 76)
    window.target_mask(False)  # Ctrl+2
    assert not layer.edit_mask and not window.colors.mask_mode
    window.colors.set_foreground((255, 0, 0))
    assert window.colors.foreground == (255, 0, 0)


def test_brush_paints_on_mask(window):
    canvas, layer = masked(window)
    window.toolbox.select("brush")
    window.colors.set_foreground((0, 0, 0))
    drag(canvas, [(10.5, 30.5), (50.5, 30.5), (90.5, 30.5)])
    assert layer.mask[30, 50] == 0
    assert (layer.pixels[30, 50] == (255, 0, 0, 255)).all()
    assert canvas.history.names()[-1] == "Пензель"
    window.toggle_undo()
    assert canvas.document.layers[1].mask[30, 50] == 255


def test_paint_bucket_on_mask(window):
    canvas, layer = masked(window)
    window.toolbox.select("paint_bucket")
    window.colors.set_foreground((0, 0, 0))
    mouse(canvas, "press", 20, 20)
    mouse(canvas, "release", 20, 20)
    assert (canvas.document.layers[1].mask == 0).all()


def test_delete_on_mask_fills_background_color(window):
    canvas, layer = masked(window)
    window.colors.reset()  # фоновий — чорний
    canvas.document.selection = Selection.rect(0, 0, 10, 10, 100, 60)
    window.clear_selection()
    layer = canvas.document.layers[1]
    assert layer.mask[5, 5] == 0 and layer.mask[30, 50] == 255
    assert layer.pixels[5, 5, 3] == 255


def test_shift_click_mask_thumb_disables(window):
    canvas, layer = masked(window)
    panel = window.layers_panel
    panel._mask_clicked(1, Qt.KeyboardModifier.ShiftModifier)
    assert not canvas.document.layers[1].mask_enabled
    assert canvas.history.names()[-1] == "Вимкнути маску шару"


def test_alt_click_shows_mask_and_layer_click_returns(window):
    canvas, layer = masked(window)
    panel = window.layers_panel
    panel._mask_clicked(1, Qt.KeyboardModifier.AltModifier)
    assert canvas.mask_view == "mask"
    panel._thumb_clicked(1, Qt.KeyboardModifier.NoModifier)
    assert canvas.mask_view is None and not canvas.document.layers[1].edit_mask


def test_ctrl_click_mask_loads_selection(window):
    canvas, layer = masked(window)
    layer.mask[:] = 0
    layer.mask[10:20, 30:40] = 255
    window.layers_panel._mask_clicked(1, Qt.KeyboardModifier.ControlModifier)
    assert canvas.document.selection.bounds() == (30, 10, 10, 10)
    assert canvas.history.names()[-1] == "Завантажити виділення"


def test_backslash_toggles_overlay(window):
    canvas, layer = masked(window)
    window.toggle_mask_overlay()
    assert canvas.mask_view == "overlay"
    window.toggle_mask_overlay()
    assert canvas.mask_view is None


def test_link_button_unlinks(window):
    canvas, layer = masked(window)
    window.layers_panel.row_widget(0).link.click()
    assert not canvas.document.layers[1].mask_linked
    assert canvas.history.names()[-1] == "Розв'язати маску шару"


def test_layer_menu_mask_items(window):
    canvas, layer = masked(window)
    window.update_actions()
    actions = window.menu_actions
    assert not actions["mask_reveal_all"].isEnabled()   # маска вже є
    assert actions["mask_apply"].isEnabled()
    assert actions["mask_toggle_enabled"].text() == "&Вимкнути"
    window.mask_toggle_enabled()
    window.update_actions()
    assert actions["mask_toggle_enabled"].text() == "&Увімкнути"
    window.mask_apply()
    assert canvas.document.layers[1].mask is None
    assert canvas.history.names()[-1] == "Застосувати маску шару"


def test_move_tool_moves_linked_mask(window):
    canvas, layer = masked(window)
    layer.mask[:, 50:] = 0
    layer.touch_mask()
    window.target_mask(False)
    window.toolbox.select("move")
    drag(canvas, [(20.5, 20.5), (25.5, 20.5), (30.5, 20.5)])
    layer = canvas.document.layers[1]
    assert layer.mask[20, 55] == 255 and layer.mask[20, 65] == 0
    assert canvas.history.names()[-1] == "Переміщення"


def test_paste_into_shown_mask(window):
    canvas, layer = masked(window)
    canvas.document.selection = Selection.rect(0, 0, 10, 10, 100, 60)
    window.colors.reset()
    window.copy()                          # біла ділянка маски
    canvas.document.layers[1].mask[:] = 0
    window.layers_panel._mask_clicked(1, Qt.KeyboardModifier.AltModifier)
    window.paste_in_place()
    layer = canvas.document.layers[1]
    assert len(canvas.document.layers) == 2   # нового шару немає
    assert layer.mask[5, 5] == 255 and layer.mask[30, 50] == 0
    QApplication.clipboard().clear()


# --- «Швидка маска» і палітра «Маски» -------------------------------------------

def test_q_toggles_quick_mask_and_paints_selection(window):
    canvas = new_canvas(window)
    window.new_layer()
    window.toggle_quick_mask()
    doc = canvas.document
    assert doc.quick_mask is not None
    assert window.colors.mask_mode
    assert "Швидка маска/8" in window.tabs.tabText(window.tabs.indexOf(canvas))
    doc.quick_mask.mask[:] = 0
    window.toolbox.select("brush")
    window.colors.set_foreground((255, 255, 255))
    drag(canvas, [(10.5, 30.5), (50.5, 30.5), (90.5, 30.5)])
    assert doc.layers[1].pixels[30, 50, 3] == 0      # шар не змінено
    window.toggle_quick_mask()
    assert doc.quick_mask is None and doc.selection.contains(50, 30)
    assert not doc.selection.contains(50, 5)
    assert not window.colors.mask_mode


def test_quick_mask_button_shows_state(window):
    new_canvas(window)
    button = window.toolbox_widget.quick_mask
    button.click()
    assert "стандартному" in button.toolTip()
    button.click()
    assert "швидкої маски" in button.toolTip()


def test_masks_panel_density_and_feather(window):
    canvas, layer = masked(window)
    panel = window.masks_panel
    assert panel.density.isEnabled()
    panel.density.setValue(40)
    assert canvas.document.layers[1].mask_density == 0.4
    assert canvas.history.names()[-1] == "Щільність маски"
    panel.feather.setValue(3.0)
    assert canvas.document.layers[1].mask_feather == 3.0
    assert canvas.history.names()[-1] == "Розтушовка маски"


def test_masks_panel_buttons(window):
    canvas, layer = masked(window)
    panel = window.masks_panel
    panel.invert.click()
    assert (canvas.document.layers[1].mask == 0).all()
    panel.disable.click()
    assert not canvas.document.layers[1].mask_enabled
    panel.delete.click()
    assert canvas.document.layers[1].mask is None
    assert not panel.density.isEnabled()
    assert panel.add_pixel.isEnabled()
    panel.add_pixel.click()
    assert canvas.document.layers[1].mask is not None


def test_mask_saved_in_pnx(window, tmp_path):
    from photonux.io import pnx
    canvas, layer = masked(window)
    layer.mask[:, :10] = 0
    pnx.save(canvas.document, tmp_path / "m.pnx")
    loaded = pnx.load(tmp_path / "m.pnx")
    assert (loaded.layers[1].mask == layer.mask).all()
