"""«Карта градієнта» (етап 12а): корекція й коригувальний шар."""

import numpy as np

from photonux.core import adjust_layer as al
from photonux.core import gradient as gr
from photonux.core.gradient_map import GradientMap
from tests.test_painting_ui import new_canvas


def test_maps_luminance_to_gradient():
    g = gr.two_color("x", (255, 0, 0), (0, 0, 255))
    g.smoothness = 0
    px = np.zeros((1, 3, 4), np.uint8)
    px[0, 0] = (0, 0, 0, 255)
    px[0, 1] = (255, 255, 255, 128)
    px[0, 2] = (128, 128, 128, 255)
    out = GradientMap(g).apply(px)
    assert tuple(out[0, 0]) == (255, 0, 0, 255)
    assert tuple(out[0, 1]) == (0, 0, 255, 128)
    assert abs(int(out[0, 2, 0]) - 127) <= 1
    rev = GradientMap(g, reverse=True).apply(px)
    assert tuple(rev[0, 0, :3]) == (0, 0, 255)


def test_dither_keeps_mean():
    g = gr.two_color("x", (0, 0, 0), (255, 255, 255))
    px = np.full((64, 64, 4), 100, np.uint8)
    plain = GradientMap(g).apply(px)[..., 0].astype(float)
    dith = GradientMap(g, dither=True).apply(px)[..., 0].astype(float)
    assert abs(plain.mean() - dith.mean()) < 0.6
    assert np.abs(plain - dith).max() <= 1


def test_adjustment_roundtrip():
    adj = al.Adjustment.new(al.GRADIENT_MAP)
    adj.settings.dither = True
    again = al.Adjustment.from_dict(adj.to_dict())
    assert again.settings == adj.settings
    assert adj.luts() is None


def test_gradient_map_layer_and_dialog(window):
    canvas = new_canvas(window, 20, 10)
    window.colors.set_foreground((255, 0, 0))
    window.colors.set_background((0, 0, 255))
    window.new_adjustment_layer(al.GRADIENT_MAP, ask=False)
    layer = canvas.document.layers[-1]
    assert layer.adjustment.kind == al.GRADIENT_MAP
    stops = layer.adjustment.settings.gradient.colors
    assert [s.kind for s in stops] == [gr.USER, gr.USER]
    assert stops[0].color == (255, 0, 0) and stops[1].color == (0, 0, 255)
    # біле тло → правий край (фоновий колір)
    from photonux.core.compositor import composite
    out = composite(canvas.document)
    assert tuple(out[5, 5, :3]) == (0, 0, 255)


def test_destructive_dialog(window):
    canvas = new_canvas(window, 20, 10)
    dialog = window.gradient_map()
    dialog.settings.gradient = gr.two_color("x", (0, 255, 0), (0, 255, 0))
    dialog.accept()
    assert tuple(canvas.document.layers[0].pixels[3, 3, :3]) == (0, 255, 0)
