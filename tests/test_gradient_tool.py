"""Інструмент «Градієнт» (етап 12а)."""

import numpy as np

from photonux.core import gradient as gr
from photonux.core.document import Background, Document
from photonux.core.gradient_tool import GradientToolSettings, gradient_patch
from photonux.core.history import History
from photonux.core.layer import Layer
from photonux.core.selection import Selection


def doc_white(w=100, h=10):
    return Document.new("A", w, h, Background.WHITE)


def settings(**kw):
    s = GradientToolSettings(dither=False)
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def test_foreground_to_background_on_background_layer():
    doc = doc_white()
    patch = gradient_patch(doc, 0, (0, 0), (100, 0), settings(), (0, 0, 0), (255, 255, 255))
    History(doc, "Новий").push(patch)
    row = doc.layers[0].pixels[5, :, 0].astype(int)
    assert row[0] <= 2 and row[-1] >= 253
    assert np.all(np.diff(row) >= 0)
    assert (doc.layers[0].pixels[..., 3] == 255).all()


def test_undo_restores():
    doc = doc_white()
    history = History(doc, "Новий")
    history.push(gradient_patch(doc, 0, (0, 0), (100, 0), settings()))
    history.undo()
    assert (doc.layers[0].pixels == 255).all()


def test_selection_limits_gradient():
    doc = doc_white()
    doc.selection = Selection.rect(10, 0, 20, 10, doc.width, doc.height)
    History(doc, "Новий").push(gradient_patch(doc, 0, (0, 0), (100, 0), settings()))
    px = doc.layers[0].pixels
    assert (px[:, :10] == 255).all() and (px[:, 30:] == 255).all()
    assert (px[:, 10:30, 0] < 255).all()


def test_transparency_on_empty_layer_and_lock():
    doc = doc_white()
    doc.layers.append(Layer("L", np.zeros((10, 100, 4), np.uint8)))
    g = gr.foreground_to_background()
    g.opacities = [gr.OpacityStop(0.0, 1.0), gr.OpacityStop(1.0, 0.0)]
    History(doc, "Новий").push(gradient_patch(doc, 1, (0, 0), (100, 0), settings(gradient=g)))
    a = doc.layers[1].pixels[0, :, 3].astype(int)
    assert a[0] >= 250 and a[-1] <= 5
    # «Прозорість» вимкнена — непрозорий
    doc.layers[1].pixels[:] = 0
    History(doc, "Новий").push(gradient_patch(doc, 1, (0, 0), (100, 0),
                                     settings(gradient=g, transparency=False)))
    assert (doc.layers[1].pixels[..., 3] == 255).all()
    # «Блокування прозорих пікселів»: прозорі лишаються прозорими
    doc.layers[1].pixels[:] = 0
    doc.layers[1].lock_transparency = True
    patch = gradient_patch(doc, 1, (0, 0), (100, 0), settings())
    History(doc, "Новий").push(patch)
    assert (doc.layers[1].pixels[..., 3] == 0).all()


def test_opacity_and_mode():
    doc = doc_white()
    History(doc, "Новий").push(gradient_patch(doc, 0, (0, 0), (100, 0),
                                     settings(opacity=0.5, gradient=gr.two_color("k", (0, 0, 0), (0, 0, 0)))))
    assert abs(int(doc.layers[0].pixels[0, 50, 0]) - 128) <= 1
    doc = doc_white()
    History(doc, "Новий").push(gradient_patch(doc, 0, (0, 0), (100, 0),
                                     settings(mode="multiply", gradient=gr.two_color("r", (255, 0, 0), (255, 0, 0)))))
    assert tuple(doc.layers[0].pixels[0, 50, :3]) == (255, 0, 0)


def test_gray_for_masks():
    doc = doc_white()
    g = gr.two_color("r", (255, 0, 0), (255, 0, 0))
    History(doc, "Новий").push(gradient_patch(doc, 0, (0, 0), (100, 0), settings(gradient=g), gray=True))
    v = doc.layers[0].pixels[0, 50, :3]
    assert v[0] == v[1] == v[2] == 76


def test_dither_breaks_bands():
    doc = doc_white(400, 40)
    g = gr.two_color("d", (100, 100, 100), (104, 104, 104))
    History(doc, "Новий").push(gradient_patch(doc, 0, (0, 0), (400, 0), settings(gradient=g, dither=True)))
    column = doc.layers[0].pixels[:, 50, 0]
    assert len(set(column.tolist())) > 1        # у стовпчику не одне значення
    assert abs(float(doc.layers[0].pixels[..., 0].mean()) - 102) < 0.3
