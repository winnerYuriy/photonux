"""Тести «Розмір зображення» і «Розмір полотна» (ядро)."""

import numpy as np
import pytest

from photonux.core import layer_commands as lc
from photonux.core import mask as mk
from photonux.core import resize as rs
from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.selection import Selection


def doc_with_layer(w=40, h=20):
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., 0] = 200
    rgba[..., 3] = 255
    doc = Document.from_pixels("a.jpg", rgba)
    hist = History(doc, "Open")
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[5:10, 5:10] = (0, 0, 255, 255)
    doc.layers[1].touch()
    return doc, hist


@pytest.mark.parametrize("method", [m for m, _ in rs.METHODS])
def test_image_size_all_methods(method):
    doc, hist = doc_with_layer()
    hist.push(rs.ImageSizeCommand(80, 40, 150.0, method))
    assert (doc.width, doc.height, doc.resolution) == (80, 40, 150.0)
    assert all(layer.pixels.shape == (40, 80, 4) for layer in doc.layers)
    assert tuple(doc.layers[0].pixels[20, 40, :3]) == (200, 0, 0)
    hist.undo()
    assert (doc.width, doc.height) == (40, 20) and doc.layers[1].pixels.shape == (20, 40, 4)
    assert doc.resolution == 72.0
    hist.redo()
    assert doc.width == 80


def test_image_size_keeps_transparent_edges_clean():
    doc, hist = doc_with_layer()
    hist.push(rs.ImageSizeCommand(20, 10, 72.0, rs.BICUBIC))
    px = doc.layers[1].pixels
    visible = px[..., 3] > 40
    # Без темних облямівок: видимі пікселі лишаються синіми
    assert (px[visible][:, 2] > 200).all() and (px[visible][:, 0] < 30).all()


def test_image_size_resolution_only():
    doc, hist = doc_with_layer()
    before = doc.layers[0].pixels
    hist.push(rs.ImageSizeCommand(40, 20, 300.0))
    assert doc.resolution == 300.0 and doc.layers[0].pixels is before


def test_image_size_scales_masks_and_selection():
    doc, hist = doc_with_layer()
    hist.push(mk.AddMaskCommand(mk.REVEAL_ALL))
    doc.selection = Selection.rect(0, 0, 20, 20, 40, 20)
    hist.push(rs.ImageSizeCommand(20, 10, 72.0, rs.NEAREST))
    assert doc.layers[1].mask.shape == (10, 20)
    assert doc.selection is not None and doc.selection.bounds()[2] in (10, 11)
    hist.undo()
    assert doc.layers[1].mask.shape == (20, 40) and doc.selection.bounds()[2] == 20


def test_nearest_keeps_hard_edges():
    doc, hist = doc_with_layer()
    hist.push(rs.ImageSizeCommand(80, 40, 72.0, rs.NEAREST))
    values = np.unique(doc.layers[1].pixels[..., 3])
    assert set(values.tolist()) <= {0, 255}


def test_canvas_size_anchor_and_colors():
    doc, hist = doc_with_layer()
    hist.push(rs.CanvasSizeCommand(60, 30, (0, 0), (10, 20, 30)))
    bg, top = doc.layers[0].pixels, doc.layers[1].pixels
    assert (doc.width, doc.height) == (60, 30)
    assert tuple(bg[0, 0, :3]) == (200, 0, 0)            # старе зображення вгорі ліворуч
    assert tuple(bg[29, 59]) == (10, 20, 30, 255)         # розширення «Фону» — колір
    assert top[29, 59, 3] == 0                             # на шарі — прозоро
    assert tuple(top[7, 7, :3]) == (0, 0, 255)
    hist.undo()
    assert (doc.width, doc.height) == (40, 20)


def test_canvas_size_center_and_crop():
    doc, hist = doc_with_layer()
    doc.layers[1].pixels[8, 15] = (0, 255, 0, 255)
    hist.push(rs.CanvasSizeCommand(20, 10))   # менше — обрізає по центру
    assert (doc.width, doc.height) == (20, 10)
    # усе зсунулося на (−10, −5)
    assert tuple(doc.layers[1].pixels[3, 5]) == (0, 255, 0, 255)


def test_canvas_size_moves_selection_and_extends_mask():
    doc, hist = doc_with_layer()
    hist.push(mk.AddMaskCommand(mk.HIDE_ALL))
    doc.selection = Selection.rect(0, 0, 10, 10, 40, 20)
    hist.push(rs.CanvasSizeCommand(60, 40, (2, 2)))
    assert doc.selection.bounds()[:2] == (20, 20)
    assert (doc.layers[1].mask == 0).all()


def test_anchor_offset():
    assert rs.anchor_offset(40, 60, 0) == 0
    assert rs.anchor_offset(40, 60, 1) == 10
    assert rs.anchor_offset(40, 60, 2) == 20


def _styled(doc):
    from photonux.core.layer_style import LayerStyle
    style = LayerStyle()
    shadow = style.effects["drop_shadow"]
    shadow.enabled = shadow.present = True
    shadow.params["distance"] = 10
    shadow.params["size"] = 6
    style.touch()
    doc.layers[1].style = style
    return style


def test_image_size_scales_styles():
    """«Масштабувати стилі» (як у CS5): ефекти ростуть разом із зображенням."""
    doc, hist = doc_with_layer()
    original = _styled(doc)
    hist.push(rs.ImageSizeCommand(80, 40, 72.0, scale_styles=True))
    params = doc.layers[1].style.effects["drop_shadow"].params
    assert (params["distance"], params["size"]) == (20, 12)
    hist.undo()
    assert doc.layers[1].style == original
    assert doc.layers[1].style.effects["drop_shadow"].params["distance"] == 10


def test_image_size_without_scale_styles_keeps_effects():
    doc, hist = doc_with_layer()
    _styled(doc)
    hist.push(rs.ImageSizeCommand(80, 40, 72.0, scale_styles=False))
    assert doc.layers[1].style.effects["drop_shadow"].params["distance"] == 10
