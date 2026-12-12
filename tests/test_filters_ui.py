"""Меню «Фільтр», вікна фільтрів, Ctrl+F і «Ослабити…» (етап 9б)."""

import numpy as np
from PySide6.QtGui import QKeySequence

from photonux.core import filters as fl
from photonux.core.selection import Selection
from test_menu_states_ui import menu_items
from test_painting_ui import new_canvas


def noisy(window, w=80, h=50):
    canvas = new_canvas(window, w, h)
    layer = canvas.document.layers[0]
    rng = np.random.default_rng(3)
    layer.pixels[..., :3] = rng.integers(0, 256, (h, w, 3))
    layer.touch()
    return canvas, layer


def test_filter_menu_like_cs5(window):
    items = menu_items(window)
    for path in ("Фільтр/Розмиття/Розмиття за Гаусом...", "Фільтр/Різкість/Контурна різкість...",
                 "Фільтр/Шум/Медіана...", "Фільтр/Шум/Пил і подряпини...",
                 "Фільтр/Шум/Додати шум...", "Редагування/Ослабити..."):
        assert path in items and not items[path], path
    new_canvas(window)
    items = menu_items(window)
    for path in ("Фільтр/Розмиття/Розмиття", "Фільтр/Розмиття/Розмиття +",
                 "Фільтр/Різкість/Різкість", "Фільтр/Різкість/Різкість +",
                 "Фільтр/Різкість/Різкість країв"):
        assert items[path], path
    # Ще не зроблені — сірі, як і категорії без фільтрів
    for path in ("Фільтр/Останній фільтр", "Фільтр/Розмиття/Середнє",
                 "Фільтр/Шум/Зменшити шум...", "Фільтр/Пластика...", "Фільтр/Імітація",
                 "Редагування/Ослабити..."):
        assert not items[path], path
    assert window.menu_actions["fade"].shortcut() == QKeySequence("Shift+Ctrl+F")
    assert window.menu_actions["last_filter_again"].shortcut() == QKeySequence("Ctrl+F")


def test_blur_without_dialog_then_ctrl_f_and_undo(window):
    canvas, layer = noisy(window)
    before = layer.pixels.copy()
    assert window.apply_filter(fl.BLUR) is None
    once = layer.pixels.copy()
    assert once.std() < before.std()
    assert canvas.history.names()[-1] == "Розмиття"
    action = window.menu_actions["last_filter_again"]
    assert action.isEnabled() and action.text() == "Розмиття"
    action.trigger()
    assert layer.pixels.std() < once.std()
    window.step_backward()
    window.step_backward()
    assert (layer.pixels == before).all()


def test_gaussian_dialog_preview_cancel_and_ok(window):
    canvas, layer = noisy(window)
    before = layer.pixels.copy()
    dialog = window.apply_filter(fl.GAUSSIAN_BLUR)
    assert dialog.windowTitle() == "Розмиття за Гаусом"
    assert dialog.radius_field.spin.minimum() == 0.1
    assert dialog.radius_field.spin.maximum() == 250
    dialog.radius_field.set_value(3.0)
    dialog.update_canvas()            # «Перегляд» на полотні (без очікування таймера)
    assert not (layer.pixels == before).all()
    assert len(canvas.history.names()) == 1   # ще не крок «Історії»
    assert dialog.preview_box.pixmap() is not None
    dialog.reject()
    assert (layer.pixels == before).all()

    dialog = window.apply_filter(fl.GAUSSIAN_BLUR)
    assert dialog.radius_field.value() == 1.0
    dialog.radius_field.set_value(2.5)
    dialog.accept()
    expected = fl.apply_filter(fl.GAUSSIAN_BLUR, before, {"radius": 2.5})
    assert np.abs(layer.pixels.astype(int) - expected).max() <= 1
    assert canvas.history.names()[-1] == "Розмиття за Гаусом"
    # Наступне відкриття — з останніми значеннями; Ctrl+F — без вікна
    dialog = window.apply_filter(fl.GAUSSIAN_BLUR)
    assert dialog.radius_field.value() == 2.5
    dialog.reject()
    assert window.last_filter_again() is None
    assert len(canvas.history.names()) == 3


def test_alt_ctrl_f_opens_last_filter_dialog(window):
    noisy(window)
    dialog = window.apply_filter(fl.UNSHARP_MASK)
    dialog.amount_field.set_value(120)
    dialog.threshold_field.set_value(4)
    dialog.accept()
    again = window.last_filter_again(dialog=True)
    assert again.amount_field.value() == 120 and again.threshold_field.value() == 4
    again.reject()


def test_median_dialog_respects_selection(window):
    canvas, layer = noisy(window)
    before = layer.pixels.copy()
    canvas.document.selection = Selection.rect(10, 10, 30, 20, 80, 50)
    dialog = window.apply_filter(fl.MEDIAN)
    assert dialog.radius_field.spin.maximum() == 100
    dialog.radius_field.set_value(2)
    dialog.accept()
    assert (layer.pixels[:10] == before[:10]).all()
    assert not (layer.pixels[12:28, 12:38] == before[12:28, 12:38]).all()


def test_add_noise_dialog(window):
    canvas, layer = new_canvas(window), None
    layer = canvas.document.layers[0]
    dialog = window.apply_filter(fl.ADD_NOISE)
    dialog.gaussian.setChecked(True)
    dialog.monochromatic.setChecked(True)
    dialog.amount_field.set_value(20)
    dialog.accept()
    px = layer.pixels
    assert px[..., 0].std() > 3 and (px[..., 0] == px[..., 2]).all()
    assert window.last_filter[1]["distribution"] == fl.GAUSSIAN


def test_fade_dialog(window):
    canvas, layer = noisy(window)
    before = layer.pixels.copy()
    window.apply_filter(fl.BLUR_MORE)
    blurred = layer.pixels.copy()
    assert window.menu_actions["fade"].isEnabled()
    dialog = window.fade()
    dialog.opacity.set_value(50)
    mid = np.rint((before.astype(np.float32) + blurred) / 2)
    assert np.abs(layer.pixels - mid).max() <= 1       # «Перегляд» на полотні
    dialog.reject()
    assert (layer.pixels == blurred).all()
    dialog = window.fade()
    dialog.opacity.set_value(0)
    dialog.accept()
    assert (layer.pixels == before).all()
    assert canvas.history.names()[-1] == "Ослабити: Розмиття +"
    assert window.menu_actions["toggle_undo"].text() == "&Скасувати: Ослабити: Розмиття +"
    assert not window.menu_actions["fade"].isEnabled()


def test_filter_on_locked_layer_shows_message(window):
    canvas, layer = noisy(window)
    layer.lock_all = True
    errors = []
    window.show_error = errors.append
    assert window.apply_filter(fl.GAUSSIAN_BLUR) is None
    assert errors
