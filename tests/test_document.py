"""Тести документа й шарів."""

import numpy as np
import pytest

from photonux.core.document import Background, Document


def test_new_white():
    doc = Document.new("A", 4, 3, Background.WHITE)
    assert doc.size() == (4, 3)
    assert len(doc.layers) == 1
    assert doc.layers[0].pixels.shape == (3, 4, 4)
    assert doc.layers[0].pixels.dtype == np.uint8
    assert (doc.composite() == 255).all()


def test_new_transparent():
    doc = Document.new("A", 2, 2, Background.TRANSPARENT)
    assert (doc.composite()[..., 3] == 0).all()


def test_new_custom_color():
    doc = Document.new("A", 2, 2, (10, 20, 30))
    assert tuple(doc.composite()[0, 0]) == (10, 20, 30, 255)


def test_from_pixels_keeps_copy():
    rgba = np.zeros((2, 3, 4), np.uint8)
    doc = Document.from_pixels("photo.jpg", rgba, resolution=300)
    rgba[:] = 9
    assert doc.size() == (3, 2)
    assert doc.resolution == 300
    assert (doc.layers[0].pixels == 0).all()


def test_composite_two_layers_normal():
    doc = Document.new("A", 1, 1, Background.WHITE)
    top = np.array([[[255, 0, 0, 128]]], np.uint8)
    doc.add_layer("Шар 1", top)
    r, g, b, a = doc.composite()[0, 0]
    assert a == 255
    assert r == 255 and g == pytest.approx(127, abs=1) and b == pytest.approx(127, abs=1)


def test_hidden_layer_and_opacity():
    doc = Document.new("A", 1, 1, Background.WHITE)
    doc.add_layer("Шар 1", np.array([[[0, 0, 0, 255]]], np.uint8))
    doc.layers[1].visible = False
    assert tuple(doc.composite()[0, 0]) == (255, 255, 255, 255)
    doc.layers[1].visible = True
    doc.layers[1].opacity = 0.5
    assert doc.composite()[0, 0, 0] == pytest.approx(128, abs=1)
