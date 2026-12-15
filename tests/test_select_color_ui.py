"""Чарівна паличка й меню «Виділення» в інтерфейсі (етап 13б)."""

from PySide6.QtCore import Qt

from test_painting_ui import mouse, new_canvas


def _two_halves(window):
    canvas = new_canvas(window)
    px = canvas.document.layers[0].pixels
    px[..., :3] = 200
    px[:, 50:, :3] = 30
    canvas.document.layers[0].touch()
    return canvas


def _click(canvas, x, y, modifiers=Qt.KeyboardModifier.NoModifier):
    mouse(canvas, "press", x, y, modifiers)
    mouse(canvas, "release", x, y, modifiers)


def test_w_selects_wand_and_quick_selection_is_grey(window):
    window.toolbox.handle_key("W")
    assert window.toolbox.current.id == "magic_wand"
    window.toolbox.handle_key("W", shift=True)      # «Швидке виділення» сіре — лишаємось
    assert window.toolbox.current.id == "magic_wand"
    window.toolbox.select("quick_selection")
    assert window.toolbox.current.id == "magic_wand"
    menu = window.toolbox_widget.button_for("magic_wand").menu()
    states = [a.isEnabled() for a in menu.actions()]
    assert states == [False, True]


def test_wand_click_selects_area_and_is_one_step(window):
    canvas = _two_halves(window)
    window.toolbox.select("magic_wand")
    _click(canvas, 10.5, 10.5)
    sel = canvas.document.selection
    assert sel is not None and sel.bounds()[2] in (50, 51)
    assert canvas.history.names()[-1] == "Чарівна паличка"
    # Shift — додати другу половину
    _click(canvas, 80.5, 10.5, Qt.KeyboardModifier.ShiftModifier)
    assert canvas.document.selection.bounds() == (0, 0, 100, 60)
    window.toggle_undo()
    assert canvas.document.selection.bounds()[2] in (50, 51)


def test_wand_options_defaults(window):
    panel = window.options_bar.panels["magic_wand"]
    assert panel.tolerance.value() == 32
    assert panel.anti_alias.isChecked() and panel.contiguous.isChecked()
    assert not panel.sample_all.isChecked()


def _select_menu_texts(window):
    for top in window.menuBar().actions():
        if top.text().replace("&", "") == "Виділення":
            return [a.text().replace("&", "") for a in top.menu().actions()]
    raise AssertionError("немає меню «Виділення»")


def test_select_menu_order_like_cs5(window):
    texts = [t for t in _select_menu_texts(window) if t]
    assert len(texts) == 16
    actions = window.menu_actions
    for name in ("color_range", "modify_selection:border", "modify_selection:feather",
                 "grow_selection", "similar_selection", "quick_mask_menu"):
        assert name in actions
    assert actions["modify_selection:feather"].shortcut().toString() == "Shift+F6"


def test_select_menu_states(window):
    actions = window.menu_actions
    assert not actions["color_range"].isEnabled()
    canvas = _two_halves(window)
    window.update_actions()
    assert actions["color_range"].isEnabled()
    assert not actions["grow_selection"].isEnabled()
    assert not actions["modify_selection:expand"].isEnabled()
    window.select_all()
    window.update_actions()
    assert actions["grow_selection"].isEnabled()
    assert actions["modify_selection:expand"].isEnabled()
    assert canvas.document.selection is not None


def test_modify_expand_and_undo(window):
    canvas = _two_halves(window)
    window.toolbox.select("magic_wand")
    window.tool_settings.wand.anti_alias = False
    _click(canvas, 10.5, 10.5)
    window.modify_selection("expand", 5)
    assert canvas.document.selection.bounds() == (0, 0, 55, 60)
    assert canvas.history.names()[-1] == "Розширити"
    window.toggle_undo()
    assert canvas.document.selection.bounds() == (0, 0, 50, 60)


def test_grow_and_similar(window):
    canvas = _two_halves(window)
    px = canvas.document.layers[0].pixels
    px[:, 20:25, :3] = 0                 # чорна смуга розділяє світлу половину
    canvas.document.layers[0].touch()
    window.toolbox.select("rect_marquee")
    from photonux.core.selection import SelectCommand, Selection
    canvas.history.push(SelectCommand("t", Selection.rect(2, 2, 4, 4, 100, 60)))
    window.grow_selection()
    assert canvas.document.selection.bounds() == (0, 0, 20, 60)
    assert canvas.history.names()[-1] == "Суміжні пікселі"
    window.toggle_undo()
    window.similar_selection()
    mask = canvas.document.selection.full_mask(100, 60)
    assert mask[:, :20].all() and mask[:, 25:50].all() and not mask[:, 20:25].any()
    assert canvas.history.names()[-1] == "Подібні відтінки"


def test_color_range_dialog(window):
    from photonux.ui.color_range_dialog import ColorRangeDialog, PREVIEW_GRAY
    canvas = _two_halves(window)
    dialog = ColorRangeDialog(canvas, window.color_range_state, window)
    dialog.sample_at(80, 10)
    mask = dialog.mask()
    assert mask[:, 50:].all() and not mask[:, :50].any()
    dialog.canvas_preview.setCurrentIndex(dialog.canvas_preview.findData(PREVIEW_GRAY))
    dialog._update_canvas()
    assert canvas.preview_overlay is not None
    dialog.reject()
    assert canvas.preview_overlay is None
    # «За межами гами» сіре
    model = dialog.select.model()
    assert not model.item(dialog.select.findData("out_of_gamut")).isEnabled()


def test_quick_mask_menu_item_is_checked(window):
    canvas = _two_halves(window)
    window.quick_mask_menu()
    window.update_actions()
    assert canvas.document.quick_mask is not None
    assert window.menu_actions["quick_mask_menu"].isChecked()
    window.quick_mask_menu()
    window.update_actions()
    assert not window.menu_actions["quick_mask_menu"].isChecked()
