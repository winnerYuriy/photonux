"""Паралельне зведення шматками (знахідка 3б аудиту): той самий результат, що й послідовне."""

import numpy as np
import pytest

from photonux.core import compositor
from photonux.core.blend import IMPLEMENTED
from photonux.core.document import Document
from photonux.core.layer import Layer
from photonux.core.layer_style import LayerStyle

W, H = 300, 700   # висота — кілька шматків по 64 рядки


def _random_layer(rng, name, mode):
    pixels = rng.integers(0, 256, (H, W, 4), dtype=np.uint8)
    pixels[..., 3] = rng.integers(0, 256, (H, W), dtype=np.uint8)
    return Layer(name, pixels, opacity=0.8, blend_mode=mode)


def _styled_doc():
    rng = np.random.default_rng(7)
    doc = Document.new("A", W, H, (255, 255, 255))
    for i, mode in enumerate(IMPLEMENTED):
        layer = _random_layer(rng, f"L{i}", mode)
        if i % 5 == 0:
            layer.mask = rng.integers(0, 256, (H, W), dtype=np.uint8)
        doc.layers.append(layer)
    top = Layer("styled", np.zeros((H, W, 4), np.uint8))
    top.pixels[100:600, 50:250] = (0, 120, 255, 255)
    top.style = LayerStyle()
    for key in ("drop_shadow", "stroke", "outer_glow"):
        effect = top.style.effects[key]
        effect.enabled = effect.present = True
    top.style.touch()
    doc.layers.append(top)
    doc.active = len(doc.layers) - 1
    return doc


@pytest.mark.parametrize("workers", [2, 4])
def test_parallel_equals_serial(workers):
    doc = _styled_doc()
    serial = compositor.composite_list(doc.layers, W, H, workers=1)
    parallel = compositor.composite_list(doc.layers, W, H, workers=workers)
    assert np.array_equal(serial, parallel)


def test_document_composite_uses_workers(monkeypatch):
    doc = _styled_doc()
    serial = compositor.composite(doc, workers=1).copy()
    doc._below_cache = None
    assert np.array_equal(compositor.composite(doc), serial)


def test_default_workers_is_cpu_count(monkeypatch):
    monkeypatch.setattr(compositor.os, "cpu_count", lambda: 6)
    assert compositor.default_workers() == 6
    monkeypatch.setattr(compositor.os, "cpu_count", lambda: None)
    assert compositor.default_workers() == 1
