"""Візерунки в інтерфейсі (етап 12б): «Визначити візерунок…», «Виконати заливку…»,
відро, візерунковий штамп, відновлювальний пензель і латка, шар-заливка, стиль шару."""

import numpy as np
from test_fill_dialog_ui import answer
from test_menu_states_ui import menu_items
from test_painting_ui import drag, new_canvas

from photonux.core import fill as fi
from photonux.core import fill_layer as fl
from photonux.core.selection import Selection
from photonux.ui.pattern_widgets import shared_library


def test_define_pattern_adds_to_library(window, monkeypatch):
    items = menu_items(window)
    assert not items["Редагування/Визначити візерунок..."]
    canvas = new_canvas(window, 40, 30)
    doc = canvas.document
    doc.layers[0].pixels[2:6, 2:6, :3] = (255, 0, 0)
    doc.layers[0].touch()
    doc.selection = Selection.rect(2, 2, 4, 4, doc.width, doc.height)
    canvas.selection_changed()
    window.update_actions()
    assert menu_items(window)["Редагування/Визначити візерунок..."]
    monkeypatch.setattr(window, "ask_pattern_name", lambda pattern, name: "Червоний")
    count = len(shared_library().patterns)
    window.menu_actions["define_pattern"].trigger()
    library = shared_library()
    assert len(library.patterns) == count + 1
    added = library.patterns[-1]
    assert added.name == "Червоний" and added.width == 4 and added.height == 4
    assert (added.pixels[..., :3] == (255, 0, 0)).all()


def test_define_pattern_grey_for_ellipse(window):
    canvas = new_canvas(window, 40, 30)
    doc = canvas.document
    doc.selection = Selection.ellipse(2, 2, 20, 20, doc.width, doc.height)
    canvas.selection_changed()
    window.update_actions()
    assert not menu_items(window)["Редагування/Визначити візерунок..."]


def test_fill_dialog_uses_pattern(window):
    canvas = new_canvas(window, 20, 10)
    pattern = shared_library().patterns[0]

    def setup(dialog):
        assert dialog.pattern.isEnabled()
        dialog.pattern.set_pattern(pattern)

    answer(window, use=fi.PATTERN, setup=setup)
    window.fill_dialog()
    rows = np.arange(10) % pattern.height
    cols = np.arange(20) % pattern.width
    expected = pattern.pixels[rows[:, None], cols[None, :], :3]
    assert (canvas.document.layers[0].pixels[..., :3] == expected).all()


def test_pattern_stamp_tool_paints(window):
    canvas = new_canvas(window, 60, 40)
    window.toolbox.handle_key("S")
    window.toolbox.handle_key("S", shift=True)
    assert window.toolbox.current.id == "pattern_stamp"
    window.tool_settings.pattern_stamp.size = 10
    window.tool_settings.pattern_stamp.hardness = 1.0
    drag(canvas, [(20.5, 20.5), (40.5, 20.5)])
    layer = canvas.document.layers[0]
    assert (layer.pixels[20, 25:35, :3] != 255).any()
    assert canvas.history.names()[-1] == "Візерунковий штамп"


def test_healing_brush_with_pattern_source(window):
    canvas = new_canvas(window, 60, 40)
    window.toolbox.select("healing_brush")
    panel = window.options_bar.panels["healing_brush"]
    panel.pattern.setChecked(True)
    assert window.tool_settings.healing_source == "pattern"
    window.tool_settings.healing_brush.size = 12
    drag(canvas, [(30.5, 20.5)])
    assert canvas.history.names()[-1] == "Відновлювальний пензель"


def test_patch_use_pattern(window):
    canvas = new_canvas(window, 60, 40)
    doc = canvas.document
    window.toolbox.select("patch")
    panel = window.options_bar.panels["patch"]
    window.update_actions()
    assert not panel.use_pattern.isEnabled()
    doc.selection = Selection.rect(10, 10, 20, 15, doc.width, doc.height)
    canvas.selection_changed()
    window.update_actions()
    assert panel.use_pattern.isEnabled()
    before = doc.layers[0].pixels.copy()
    window.patch_use_pattern()
    assert canvas.history.names()[-1] == "Латка"
    assert (doc.layers[0].pixels[12:22, 12:28] != before[12:22, 12:28]).any()
    assert (doc.layers[0].pixels[0:5, 0:5] == before[0:5, 0:5]).all()


def test_new_pattern_fill_layer(window, monkeypatch):
    canvas = new_canvas(window, 20, 10)
    seen = []

    def fake(content, apply=None, canvas=None):
        seen.append(content.kind)
        content = content.copy()
        content.phase = (1.0, 0.0)
        return content

    monkeypatch.setattr(window, "ask_pattern_fill", fake)
    window.new_fill_layer(fl.PATTERN, ask=False)
    layer = canvas.document.layers[canvas.document.active]
    assert seen == [fl.PATTERN] and layer.is_fill and layer.fill.kind == fl.PATTERN
    assert layer.fill.phase == (1.0, 0.0)
    assert canvas.history.names()[-1] == "Новий шар-заливка"


def test_pattern_fill_dialog_controls(window, qtbot):
    from photonux.ui.fill_layer_dialog import PatternFillDialog

    canvas = new_canvas(window, 20, 10)
    content = fl.FillContent(fl.PATTERN, pattern=shared_library().patterns[1].copy(),
                             phase=(3.0, 2.0))
    previews = []
    dialog = PatternFillDialog(window, content, previews.append, canvas)
    qtbot.addWidget(dialog)
    dialog.scale.setValue(50)
    assert dialog.content.pattern_scale == 0.5 and previews
    dialog.snap.click()
    assert dialog.content.phase == (0.0, 0.0)
    dialog.link.setChecked(False)
    assert not dialog.content.link
    dialog.reject()


def test_layer_style_pattern_overlay_page(window, qtbot):
    from photonux.ui.layer_style_dialog import LayerStyleDialog

    canvas = new_canvas(window, 40, 30)
    dialog = LayerStyleDialog(canvas.document.layers[0], "pattern_overlay", None,
                              window.ask_color, None, (120, 30), window)
    qtbot.addWidget(dialog)
    picker = dialog.findChild(object, "pattern_overlay_pattern")
    pattern = shared_library().patterns[2]
    picker.set_pattern(pattern)
    picker.changed.emit()
    effect = dialog.result_style().effects["pattern_overlay"]
    assert effect.enabled and effect.params["pattern"] == pattern
    dialog.show_page("bevel")
    dialog.show_page("bevel_texture")
    assert dialog.result_style().effects["bevel"].params["texture_enabled"]
    dialog.reject()
