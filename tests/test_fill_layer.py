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
    assert names["new_fill_pattern"].isEnabled()             # етап 12б
    called = []
    monkeypatch.setattr(window, "new_fill_layer", lambda kind, ask=True: called.append((kind, ask)))
    names["new_fill_gradient"].trigger()
    assert called == [("gradient", False)]


# --- PSD ---------------------------------------------------------------------------


def test_psd_round_trip_fill_layers(tmp_path):
    from psd_tools import PSDImage
    from psd_tools.constants import Tag

    from photonux.io import psd

    doc = make_doc()
    content = gradient_content()
    content.style, content.angle, content.scale = gr.RADIAL, 30.0, 0.5
    content.reverse, content.dither, content.offset = True, True, (0.1, -0.2)
    fl.NewFillLayerCommand(content).do(doc)
    fl.NewFillLayerCommand(fl.FillContent(fl.SOLID, (1, 2, 3))).do(doc)
    path = tmp_path / "fill.psd"
    psd.save(doc, path)
    again = psd.load(path)
    assert again.layers[1].fill == content and again.layers[2].fill.color == (1, 2, 3)
    assert again.layers[1].edit_mask and not again.import_notes
    layers = list(PSDImage.open(path))
    assert type(layers[1]).__name__ == "GradientFill"
    assert type(layers[2]).__name__ == "SolidColorFill"
    block = layers[1].tagged_blocks.get_data(Tag.GRADIENT_FILL_SETTING)
    assert block[b"Scl "].value == 50.0 and block[b"Rvrs"] and block[b"Dthr"]


def test_psd_default_gradient_fill_written_short(tmp_path):
    """Як у CS5: значення за замовчуванням у «GdFl» не пишуться."""
    from psd_tools import PSDImage
    from psd_tools.constants import Tag

    from photonux.io import psd

    doc = make_doc()
    fl.NewFillLayerCommand(gradient_content()).do(doc)
    path = tmp_path / "f.psd"
    psd.save(doc, path)
    block = list(PSDImage.open(path))[1].tagged_blocks.get_data(Tag.GRADIENT_FILL_SETTING)
    assert list(block.keys()) == [b"Angl", b"Type", b"Grad"]


def test_psd_gradient_map_layer(tmp_path):
    from psd_tools import PSDImage
    from psd_tools.constants import Tag

    from photonux.core import adjust_layer as al
    from photonux.core.gradient_map import GradientMap
    from photonux.io import psd

    doc = make_doc()
    settings = GradientMap(gr.two_color("Карта", (10, 20, 30), (200, 210, 220)), True, True)
    settings.gradient.colors[0].midpoint = 0.3
    al.NewAdjustmentLayerCommand(al.GRADIENT_MAP, settings=settings).do(doc)
    path = tmp_path / "m.psd"
    psd.save(doc, path)
    again = psd.load(path)
    assert again.layers[1].adjustment.settings == settings
    block = list(PSDImage.open(path))[1].tagged_blocks.get_data(Tag.GRADIENT_MAP)
    assert block.version == 1 and block.is_reversed and block.is_dithered
    assert [s.location for s in block.color_stops] == [0, 4096]
    assert block.color_stops[0].midpoint == 30
    assert tuple(block.color_stops[1].color[:3]) == (200 * 257, 210 * 257, 220 * 257)


def test_psd_noise_gradient_fill_note(tmp_path):
    from photonux.io import psd

    doc = make_doc()
    fl.NewFillLayerCommand(fl.FillContent(fl.GRADIENT, gradient=gr.Gradient("Ш", gr.NOISE))).do(doc)
    path = tmp_path / "n.psd"
    psd.save(doc, path)
    again = psd.load(path)
    assert again.layers[1].fill.gradient.kind == gr.NOISE
    assert any("noise" in n.lower() or "шум" in n.lower() for n in again.import_notes)
