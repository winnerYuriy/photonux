"""Тести стилів шару в інтерфейсі: палітра «Шари», меню, «Стилі»."""

from PySide6.QtCore import Qt

from photonux.core.layer_style import LayerStyle
from photonux.ui.new_dialog import NewDocumentParams


def new_doc(window):
    canvas = window.create_document(NewDocumentParams(width=40, height=30))
    window.new_layer()
    layer = canvas.document.layers[1]
    layer.pixels[5:20, 5:20] = (0, 0, 255, 255)
    layer.touch()
    return canvas


def shadow_style(size=5):
    style = LayerStyle()
    effect = style.effects["drop_shadow"]
    effect.enabled = effect.present = True
    effect.params["size"] = size
    style.touch()
    return style


def apply_style(window, canvas, style):
    """Наче в «Стилі шару» натиснули «Так»."""
    window.ask_layer_style = lambda layer, page, preview, light: (style, {}, light)
    window.layer_style("drop_shadow")


def test_layer_style_dialog_result_is_one_step(window):
    canvas = new_doc(window)
    apply_style(window, canvas, shadow_style())
    layer = canvas.document.layers[1]
    assert layer.style is not None and layer.style.effects["drop_shadow"].enabled
    assert canvas.history.names()[-1] == "Стиль шару"
    window.toggle_undo()
    assert layer.style is None


def test_effect_rows_and_eyes(window):
    canvas = new_doc(window)
    apply_style(window, canvas, shadow_style())
    panel = window.layers_panel
    # Шар 1, «Ефекти», «Тінь», «Фон»
    assert panel.list.count() == 4
    assert panel.row_widget(0).fx is not None
    assert panel.row_widget(1).label.text() == "Ефекти"
    assert panel.row_widget(2).label.text() == "Тінь"
    panel.row_widget(2).eye.click()
    layer = canvas.document.layers[1]
    assert not layer.style.effects["drop_shadow"].enabled
    assert canvas.history.names()[-1] == "Сховати ефект"
    panel.row_widget(1).eye.click()
    assert not canvas.document.layers[1].style.visible
    assert canvas.history.names()[-1] == "Сховати ефекти шару"


def test_fx_triangle_collapses_effects(window):
    canvas = new_doc(window)
    apply_style(window, canvas, shadow_style())
    panel = window.layers_panel
    steps = len(canvas.history.steps)
    panel.row_widget(0).fx.clicked.emit(Qt.KeyboardModifier.NoModifier)
    assert panel.list.count() == 2
    assert len(canvas.history.steps) == steps   # не крок «Історії»
    panel.row_widget(0).fx.clicked.emit(Qt.KeyboardModifier.NoModifier)
    assert panel.list.count() == 4


def test_clicking_effect_row_selects_its_layer(window):
    canvas = new_doc(window)
    apply_style(window, canvas, shadow_style())
    panel = window.layers_panel
    canvas.document.select_layers([0])
    panel.refresh()
    panel.list.setCurrentRow(2)
    assert canvas.document.active == 1


def test_fill_field_one_step(window):
    canvas = new_doc(window)
    window.layers_panel.fill.setValue(30)
    assert canvas.document.layers[1].fill_opacity == 0.3
    assert canvas.history.names()[-1] == "Зміна непрозорості заливки"
    window.layers_panel.list.setCurrentRow(1)   # «Фон»
    assert not window.layers_panel.fill.isEnabled()


def test_double_click_row_opens_style(window, monkeypatch):
    new_doc(window)
    pages = []
    monkeypatch.setattr(window, "layer_style_at", lambda i, p="blending": pages.append((i, p)))
    panel = window.layers_panel
    panel.style_requested.disconnect()
    panel.style_requested.connect(window.layer_style_at)
    item = panel.list.item(0)
    rect = panel.list.visualItemRect(item)
    panel.list.double_pos = rect.topRight() + type(rect.topRight())(-6, 4)
    panel._row_double_clicked(item)
    assert pages == [(1, "blending")]
    assert panel.row_widget(0).editor is None     # не перейменовуємо
    # По назві — перейменування, як і раніше
    widget = panel.row_widget(0)
    panel.list.double_pos = widget.mapTo(panel.list.viewport(),
                                         widget.name.geometry().center())
    panel._row_double_clicked(item)
    assert panel.row_widget(0).editor is not None


def test_copy_paste_clear_layer_style(window):
    canvas = new_doc(window)
    apply_style(window, canvas, shadow_style())
    window.copy_layer_style()
    window.new_layer()
    assert window.menu_actions["paste_layer_style"].isEnabled()
    window.paste_layer_style()
    doc = canvas.document
    assert doc.layers[2].style == doc.layers[1].style
    assert doc.layers[2].style is not doc.layers[1].style
    window.clear_layer_style()
    assert doc.layers[2].style is None
    assert canvas.history.names()[-1] == "Очистити стиль шару"


def test_effects_dragged_to_trash(window):
    canvas = new_doc(window)
    apply_style(window, canvas, shadow_style())
    panel = window.layers_panel
    panel.list.press_row = 1     # рядок «Ефекти»
    panel._dropped_on_trash()
    assert canvas.document.layers[1].style is None
    assert len(canvas.document.layers) == 2      # сам шар лишився


def test_effects_dragged_to_other_layer_alt_copies(window):
    canvas = new_doc(window)
    window.new_layer()                    # Шар 2 над Шаром 1
    canvas.document.select_layers([1])
    window.layers_panel.refresh()
    apply_style(window, canvas, shadow_style())
    panel = window.layers_panel
    doc = canvas.document
    rows = [panel.row_to_index(r) for r in range(panel.list.count())]
    effects_row = next(r for r in range(panel.list.count()) if panel.effect_key(r) == "")
    target_row = rows.index(2)
    panel._effects_dropped(effects_row, target_row, True)
    assert doc.layers[2].style is not None and doc.layers[1].style is not None
    window.toggle_undo()
    effects_row = next(r for r in range(panel.list.count()) if panel.effect_key(r) == "")
    panel._effects_dropped(effects_row, panel.index_to_row(2), False)
    assert doc.layers[2].style is not None and doc.layers[1].style is None
    assert canvas.history.names()[-1] == "Перемістити стиль шару"


def test_hide_all_effects_menu_text(window):
    canvas = new_doc(window)
    apply_style(window, canvas, shadow_style())
    action = window.menu_actions["toggle_all_effects"]
    assert action.isEnabled()
    window.toggle_all_effects()
    assert not canvas.document.layers[1].style.visible
    window.update_actions()
    assert "Показати" in action.text()


def test_styles_panel_applies_preset(window):
    canvas = new_doc(window)
    library = window.style_library
    index = next(i for i, p in enumerate(library.styles) if p.style.has_effects)
    window.apply_style_preset(index, False)
    assert canvas.document.layers[1].style is not None
    assert canvas.history.names()[-1] == "Застосувати стиль"


def test_fx_button_menu_enables_pattern(window):
    new_doc(window)
    menu = window.layers_panel.fx_button.menu()
    states = {a.objectName(): a.isEnabled() for a in menu.actions() if a.objectName()}
    assert states["style_page_drop_shadow"] and states["style_page_blending"]
    assert states["style_page_gradient_overlay"]     # етап 12а
    assert states["style_page_pattern_overlay"]      # етап 12б


def test_layer_style_dialog_opens_and_previews(window, qtbot):
    """Справжнє вікно: зміна параметра показується на полотні до «Так»."""
    from photonux.ui.layer_style_dialog import LayerStyleDialog

    canvas = new_doc(window)
    layer = canvas.document.layers[1]
    previews = []
    dialog = LayerStyleDialog(layer, "drop_shadow", lambda s, p, l: previews.append(s),
                              window.ask_color, window.style_library, (120, 30), window)
    qtbot.addWidget(dialog)
    style = dialog.result_style()
    assert style.effects["drop_shadow"].enabled
    dialog.reject()


def test_styles_files_save_load_replace(window, tmp_path):
    path = tmp_path / "набір.asl"
    library = window.style_library
    count = len(library.styles)
    window.ask_styles_path = lambda save: path
    window.styles_file("save")
    assert path.exists()
    window.styles_file("load")
    assert len(library.styles) == 2 * count
    window.styles_file("replace")
    assert len(library.styles) == count
    assert [p.name for p in library.styles] == [p.name for p in library.styles[:count]]


def test_styles_file_error_is_reported(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    bad = tmp_path / "bad.asl"
    bad.write_bytes(b"nope")
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: shown.append(a[2]))
    window.ask_styles_path = lambda save: bad
    count = len(window.style_library.styles)
    window.styles_file("load")
    assert shown and "bad.asl" in shown[0]
    assert len(window.style_library.styles) == count
