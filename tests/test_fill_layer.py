"""Тести шарів-заливок (етап 12а): «Шар → Новий шар-заливка → Колір / Градієнт»."""

import numpy as np

from photonux.core import fill_layer as fl
from photonux.core import gradient as gr
from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.resize import CanvasSizeCommand, ImageSizeCommand
from photonux.core.selection import Selection
from photonux.io import pnx
from test_painting_ui import new_canvas


def make_doc(w=40, h=20):
    return Document.new("Тест", w, h)


def gradient_content():
    return fl.FillContent(fl.GRADIENT, gradient=gr.two_color("BW", (0, 0, 0), (255, 255, 255)),
                          style=gr.LINEAR, angle=0.0)


def test_solid_fill_layer_has_white_mask_and_color():
    doc = make_doc()
    history = History(doc, "Новий")
    history.push(fl.NewFillLayerCommand(fl.FillContent(fl.SOLID, (10, 20, 30))))
    layer = doc.layers[doc.active]
    assert layer.is_fill and not layer.has_pixels and layer.edit_mask
    assert (layer.pixels[..., :3] == (10, 20, 30)).all()
    assert (layer.mask == 255).all()
    history.undo()
    assert len(doc.layers) == 1


def test_fill_layer_mask_from_selection_drops_selection():
    doc = make_doc()
    doc.selection = Selection.rect(0, 0, 10, 10, doc.width, doc.height)
    command = fl.NewFillLayerCommand(fl.FillContent(fl.SOLID, (1, 2, 3)))
    command.do(doc)
    layer = doc.layers[doc.active]
    assert layer.mask[5, 5] == 255 and layer.mask[15, 30] == 0
    assert doc.selection is None
    command.undo(doc)
    assert doc.selection is not None


def test_linear_gradient_fill_goes_left_to_right():
    pixels = gradient_content().render(40, 20)
    assert pixels[10, 0, 0] < 20 and pixels[10, -1, 0] > 235
    assert (np.diff(pixels[10, :, 0].astype(int)) >= 0).all()


def test_modify_fill_and_undo():
    doc = make_doc()
    history = History(doc, "Новий")
    history.push(fl.NewFillLayerCommand(gradient_content()))
    layer = doc.layers[doc.active]
    before = layer.fill.copy()
    after = before.copy()
    after.reverse = True
    history.push(fl.ModifyFillCommand(doc.active, before, after))
    assert layer.pixels[10, 0, 0] > 235
    history.undo()
    assert doc.layers[doc.active].pixels[10, 0, 0] < 20


def test_canvas_size_renders_fill_again():
    doc = make_doc()
    command = fl.NewFillLayerCommand(gradient_content())
    command.do(doc)
    CanvasSizeCommand(80, 30).do(doc)
    layer = doc.layers[doc.active]
    assert layer.pixels.shape == (30, 80, 4)
    assert layer.pixels[15, 0, 0] < 20 and layer.pixels[15, -1, 0] > 235


def test_image_size_renders_fill_again():
    doc = make_doc()
    fl.NewFillLayerCommand(gradient_content()).do(doc)
    ImageSizeCommand(20, 10, doc.resolution).do(doc)
    layer = doc.layers[doc.active]
    assert layer.pixels.shape == (10, 20, 4)
    assert layer.pixels[5, -1, 0] > 230


def test_pnx_roundtrip(tmp_path):
    doc = make_doc()
    content = gradient_content()
    content.style, content.angle, content.scale, content.dither = gr.RADIAL, 30.0, 0.5, True
    fl.NewFillLayerCommand(content).do(doc)
    path = tmp_path / "fill.pnx"
    pnx.save(doc, path)
    loaded = pnx.load(path)
    layer = loaded.layers[-1]
    assert layer.is_fill and layer.edit_mask
    assert layer.fill == content
    assert np.array_equal(layer.pixels, doc.layers[-1].pixels)


def test_default_names_count_by_kind():
    doc = make_doc()
    fl.NewFillLayerCommand(fl.FillContent(fl.SOLID)).do(doc)
    fl.NewFillLayerCommand(fl.FillContent(fl.SOLID)).do(doc)
    assert doc.layers[-1].name.endswith("2")
    assert fl.default_name(doc, fl.GRADIENT).endswith("1")


# --- вікно програми ---------------------------------------------------------------


def test_menu_solid_fill_asks_color(window, monkeypatch):
    canvas = new_canvas(window)
    monkeypatch.setattr(window, "ask_new_layer", lambda name: (name, "normal", 1.0, {}))
    monkeypatch.setattr(window, "ask_color", lambda color, title: (200, 0, 0))
    window.menu_actions["new_fill_layer:solid"].trigger()
    layer = canvas.document.layers[canvas.document.active]
    assert layer.is_fill and layer.fill.color == (200, 0, 0)
    assert layer.name == "Заливка кольором 1"


def test_cancel_color_creates_nothing(window, monkeypatch):
    canvas = new_canvas(window)
    monkeypatch.setattr(window, "ask_color", lambda color, title: None)
    window.new_fill_layer("solid", ask=False)
    assert len(canvas.document.layers) == 1
    assert len(canvas.history.names()) == 1


def test_gradient_fill_dialog_ok_and_cancel(window, monkeypatch):
    canvas = new_canvas(window)
    seen = []

    def ask(content, apply, canvas_):
        changed = content.copy()
        changed.angle = 0.0
        apply(changed)   # показ наживо: тимчасовий шар у документі
        seen.append(len(canvas.document.layers))
        return changed

    monkeypatch.setattr(window, "ask_gradient_fill", ask)
    window.new_fill_layer("gradient", ask=False)
    doc = canvas.document
    assert seen == [2] and len(doc.layers) == 2
    assert doc.layers[1].fill.angle == 0.0
    assert len(canvas.history.names()) == 2
    monkeypatch.setattr(window, "ask_gradient_fill", lambda *a: None)
    window.new_fill_layer("gradient", ask=False)
    assert len(doc.layers) == 2 and len(canvas.history.names()) == 2


def test_edit_fill_layer_via_content_options(window, monkeypatch):
    canvas = new_canvas(window)
    monkeypatch.setattr(window, "ask_color", lambda color, title: (0, 0, 255))
    window.new_fill_layer("solid", ask=False)
    monkeypatch.setattr(window, "ask_color", lambda color, title: (0, 255, 0))
    window.layer_content_options()
    layer = canvas.document.layers[1]
    assert layer.fill.color == (0, 255, 0)
    assert (layer.pixels[0, 0, :3] == (0, 255, 0)).all()
    assert canvas.history.names()[-1] == "Змінити шар-заливку кольором"


def test_layers_panel_menu_has_fill_items(window, monkeypatch):
    new_canvas(window)
    menu = window.layers_panel.adjustment_button.menu()
    names = {a.objectName(): a for a in menu.actions()}
    assert names["new_fill_solid"].isEnabled() and names["new_fill_gradient"].isEnabled()
    assert not names["new_fill_pattern"].isEnabled()
    called = []
    monkeypatch.setattr(window, "new_fill_layer", lambda kind, ask=True: called.append((kind, ask)))
    names["new_fill_gradient"].trigger()
    assert called == [("gradient", False)]
