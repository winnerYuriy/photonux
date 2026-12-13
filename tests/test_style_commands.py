"""Тести дій зі стилями шару (етап 11): «Історія», файл .pnx, «Створити шари»,
вставлення й очищення стилю, «Масштабувати ефекти», «Глобальне освітлення»."""

import numpy as np

from photonux.core import style_commands as sc
from photonux.core.compositor import composite
from photonux.core.history import History
from photonux.core.layer_commands import MergeDownCommand, SetLayerPropsCommand
from photonux.core.layer_style import LayerStyle
from photonux.io import pnx

from test_layer_style import make_doc, rgb, square_layer, with_effect, W, H


def styled_doc():
    layer = with_effect(square_layer(), "stroke", size=3)
    with_effect(layer, "drop_shadow")
    return make_doc(layer)


def test_set_style_is_one_undoable_step():
    doc = make_doc(square_layer())
    history = History(doc, "Відкрити")
    plain = composite(doc).copy()
    style = LayerStyle()
    style.effects["stroke"].enabled = style.effects["stroke"].present = True
    history.push(sc.style_change(doc, 1, style))
    assert doc.layers[1].style is not None
    assert not np.array_equal(composite(doc), plain)
    history.undo()
    assert doc.layers[1].style is None
    assert np.array_equal(composite(doc), plain)
    history.redo()
    assert rgb(composite(doc), 18, 25) == (255, 0, 0)


def test_empty_style_is_not_kept():
    doc = make_doc(square_layer())
    sc.style_change(doc, 1, LayerStyle()).do(doc)
    assert doc.layers[1].style is None


def test_fill_opacity_is_a_layer_property_step():
    doc = make_doc(square_layer())
    history = History(doc, "Відкрити")
    history.push(SetLayerPropsCommand(1, fill_opacity=0.4))
    assert doc.layers[1].fill_opacity == 0.4
    history.undo()
    assert doc.layers[1].fill_opacity == 1.0


def test_toggle_effect_and_all_effects():
    doc = styled_doc()
    sc.toggle_effect(doc, 1, "stroke").do(doc)
    assert not doc.layers[1].style.effects["stroke"].enabled
    assert "stroke" in doc.layers[1].style.present_keys()
    sc.toggle_effects(doc, 1).do(doc)
    assert not doc.layers[1].style.visible
    assert sc.all_effects_hidden(doc)
    sc.show_all_effects(doc, True).do(doc)
    assert doc.layers[1].style.visible


def test_copy_paste_and_clear_style():
    doc = styled_doc()
    doc.layers[1].fill_opacity = 0.5
    other = square_layer(1, 1, 8, 8, name="Шар 2")
    doc.layers.append(other)
    copied = sc.copied_style(doc.layers[1])
    command = sc.paste_style(doc, [2], copied)
    command.do(doc)
    assert doc.layers[2].style == doc.layers[1].style
    assert doc.layers[2].style is not doc.layers[1].style
    assert doc.layers[2].fill_opacity == 0.5
    sc.clear_style(doc, [2]).do(doc)
    assert doc.layers[2].style is None and doc.layers[2].fill_opacity == 1.0


def test_background_cannot_have_style():
    doc = styled_doc()
    assert not sc.can_have_style(doc.layers[0])
    command = sc.paste_style(doc, [0], sc.copied_style(doc.layers[1]))
    assert 0 not in command.changes


def test_scale_effects():
    doc = styled_doc()
    sc.scale_effects(doc, [1], 2.0).do(doc)
    assert doc.layers[1].style.effects["stroke"].params["size"] == 6


def test_global_light_step():
    doc = styled_doc()
    command = sc.GlobalLightCommand(45, 60)
    command.do(doc)
    assert (doc.global_angle, doc.global_altitude) == (45, 60)
    command.undo(doc)
    assert (doc.global_angle, doc.global_altitude) == (120, 30)


def test_create_layers_keeps_the_look():
    doc = styled_doc()
    before = composite(doc).copy()
    command = sc.CreateLayersCommand()
    assert command.allowed(doc)
    command.do(doc)
    names = [layer.name for layer in doc.layers]
    assert len(doc.layers) == 4                      # фон, тінь, шар, обведення
    assert doc.layers[doc.active].style is None
    assert "Шар 1" in names[2]
    after = composite(doc)
    assert np.abs(after.astype(int) - before.astype(int)).max() <= 2
    command.undo(doc)
    assert len(doc.layers) == 2 and doc.layers[1].style is not None


def test_merge_down_bakes_style():
    doc = styled_doc()
    lower = square_layer(0, 0, 10, 10, name="Нижній")
    doc.layers.insert(1, lower)
    doc.active = 2
    before = composite(doc).copy()
    command = MergeDownCommand()
    command.do(doc)
    assert doc.layers[1].style is None
    assert np.abs(composite(doc).astype(int) - before.astype(int)).max() <= 1
    command.undo(doc)
    assert doc.layers[2].style is not None


def test_pnx_round_trip_with_style_fill_and_light(tmp_path):
    doc = styled_doc()
    doc.layers[1].fill_opacity = 0.3
    doc.layers[1].style.knockout = "deep"
    doc.global_angle, doc.global_altitude = 90, 45
    path = tmp_path / "a.pnx"
    pnx.save(doc, path)
    again = pnx.load(path)
    assert again.layers[1].style == doc.layers[1].style
    assert again.layers[1].fill_opacity == 0.3
    assert (again.global_angle, again.global_altitude) == (90, 45)
    assert np.array_equal(composite(again), composite(doc))
