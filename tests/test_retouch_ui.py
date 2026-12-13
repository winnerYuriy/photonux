"""Тести інструментів тонування й фокусу в інтерфейсі (етап 13а)."""

from PySide6.QtCore import Qt

from test_painting_ui import drag, new_canvas


def _gray_canvas(window, value=128):
    canvas = new_canvas(window)
    canvas.document.layers[0].pixels[..., :3] = value
    canvas.document.layers[0].touch()
    return canvas


def test_dodge_stroke_is_one_history_step(window):
    canvas = _gray_canvas(window)
    window.toolbox.select("dodge")
    drag(canvas, [(20.5, 30.5), (50.5, 30.5)])
    assert canvas.document.layers[0].pixels[30, 30, 0] > 128
    assert canvas.history.names()[-1] == "Освітлювач"
    window.toggle_undo()
    assert canvas.document.layers[0].pixels[30, 30, 0] == 128


def test_alt_swaps_dodge_to_burn(window):
    canvas = _gray_canvas(window)
    window.toolbox.select("dodge")
    drag(canvas, [(20.5, 30.5), (50.5, 30.5)], Qt.AltModifier)
    assert canvas.document.layers[0].pixels[30, 30, 0] < 128
    assert canvas.history.names()[-1] == "Затемнювач"
    # Alt не вмикає піпетку, як у пензля
    assert window.toolbox.current.id == "dodge"


def test_alt_swaps_blur_to_sharpen(window):
    canvas = new_canvas(window)
    px = canvas.document.layers[0].pixels
    px[:, :50, :3] = 40
    px[:, 50:, :3] = 220
    canvas.document.layers[0].touch()
    window.toolbox.select("blur")
    window.tool_settings.sharpen_options.protect_detail = False
    drag(canvas, [(50.5, 10.5), (50.5, 50.5)], Qt.AltModifier)
    assert canvas.history.names()[-1] == "Різкість"


def test_sponge_desaturates(window):
    canvas = new_canvas(window)
    canvas.document.layers[0].pixels[..., :3] = (200, 100, 60)
    canvas.document.layers[0].touch()
    window.toolbox.select("sponge")
    drag(canvas, [(20.5, 30.5), (60.5, 30.5)])
    r, g, b = (int(v) for v in canvas.document.layers[0].pixels[30, 40, :3])
    assert max(r, g, b) - min(r, g, b) < 140
    assert canvas.history.names()[-1] == "Губка"


def test_digits_set_exposure_and_strength(window):
    new_canvas(window)
    window.toolbox.select("dodge")
    window.tool_settings.set_opacity("dodge", 0.3)
    assert window.tool_settings.dodge_options.exposure == 0.3
    window.tool_settings.set_opacity("smudge", 0.7)
    assert window.tool_settings.smudge_options.strength == 0.7
    window.tool_settings.set_opacity("sponge", 0.2)
    assert window.tool_settings.sponge.flow == 0.2


def test_options_bar_pages(window):
    bar = window.options_bar
    for tool in ("dodge", "burn", "sponge", "blur", "sharpen", "smudge"):
        assert tool in bar.panels
    toning = bar.panels["dodge"]
    assert toning.range.currentData() == "midtones"
    assert toning.exposure.value() == 50
    assert toning.protect.isChecked()
    sponge = bar.panels["sponge"]
    assert sponge.mode.currentData() == "desaturate"
    assert sponge.flow.value() == 50
    # «Природна насиченість» — понад CS5, тому вимкнена
    assert not sponge.vibrance.isChecked()
    sharpen = bar.panels["sharpen"]
    assert sharpen.strength.value() == 50
    assert not sharpen.extra.isChecked()      # «Захист деталей» — понад CS5
    assert not bar.panels["smudge"].extra.isChecked()   # «Малювання пальцем»
    modes = [bar.panels["blur"].mode.itemData(i) for i in range(bar.panels["blur"].mode.count())]
    assert modes == ["normal", "darken", "lighten", "hue", "saturation", "color", "luminosity"]


def test_burn_on_layer_mask_paints_mask(window):
    canvas = new_canvas(window)
    window.new_layer()
    layer = canvas.document.layers[1]
    layer.pixels[:] = (255, 0, 0, 255)
    layer.touch()
    window.mask_reveal_all()
    assert layer.edit_mask
    layer.mask[...] = 128
    layer.touch_mask()
    window.toolbox.select("burn")
    drag(canvas, [(20.5, 30.5), (60.5, 30.5)])
    assert layer.mask[30, 40] < 128
    assert tuple(layer.pixels[30, 40, :3]) == (255, 0, 0)
    assert canvas.history.names()[-1] == "Затемнювач"


def test_locked_layer_blocks_retouch(window, monkeypatch):
    canvas = new_canvas(window)
    window.new_layer()
    canvas.document.layers[1].lock_all = True
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    window.toolbox.select("smudge")
    drag(canvas, [(10.5, 10.5), (30.5, 10.5)])
    assert errors and "заблоковано" in errors[0]


def test_blur_group_button_has_no_key_in_tooltip(window):
    button = window.toolbox_widget.button_for("blur")
    assert "(" not in button.toolTip()
    assert button.toolTip() == "Розмиття"
