"""Тести показу документа плитками з зменшеними копіями (для великих фото)."""

import numpy as np

from photonux.core import layer_commands as lc
from photonux.core.compositor import composite
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core.render import TILE, TileRenderer, downsample, level_for_zoom


def make(w=600, h=300, n=2):
    rng = np.random.default_rng(3)
    doc = Document.new("A", w, h, Background.WHITE)
    hist = History(doc, "Новий")
    for mode in ["multiply", "screen"][:n]:
        hist.push(lc.NewLayerCommand())
        layer = doc.layers[doc.active]
        layer.pixels[:] = rng.integers(0, 256, layer.pixels.shape, dtype=np.uint8)
        layer.blend_mode = mode
    return doc, hist


def assemble(renderer, level, doc):
    """Скласти всі плитки рівня в одне зображення."""
    s = 2 ** level
    w, h = -(-doc.width // s), -(-doc.height // s)
    out = np.zeros((h, w, 4), np.uint8)
    for ty in range(-(-h // TILE)):
        for tx in range(-(-w // TILE)):
            t = renderer.tile(level, tx, ty)
            out[ty * TILE:ty * TILE + t.shape[0], tx * TILE:tx * TILE + t.shape[1]] = t
    return out


def test_level_for_zoom():
    assert level_for_zoom(1.0) == 0
    assert level_for_zoom(2.0) == 0
    assert level_for_zoom(0.5) == 1
    assert level_for_zoom(0.3) == 1
    assert level_for_zoom(0.25) == 2
    assert level_for_zoom(0.01) == 5  # не дрібніше 1/32


def test_downsample_averages_and_handles_odd_size():
    a = np.zeros((3, 5, 4), np.uint8)
    a[0, 0] = 200
    a[0, 1] = 100
    small = downsample(a)
    assert small.shape == (2, 3, 4)
    assert small[0, 0, 0] == 75  # (200 + 100 + 0 + 0) / 4


def test_level_0_tiles_equal_full_composite():
    doc, _ = make()
    r = TileRenderer(doc)
    assert (assemble(r, 0, doc) == composite(doc)).all()


def test_tiles_are_cached_and_refreshed_after_change():
    doc, hist = make()
    r = TileRenderer(doc)
    first = r.tile(0, 0, 0)
    assert r.tile(0, 0, 0) is first
    hist.push(lc.SetLayerPropsCommand(2, opacity=0.5))
    second = r.tile(0, 0, 0)
    assert second is not first
    assert (assemble(r, 0, doc) == composite(doc)).all()


def test_pixels_changed_in_place_are_seen_after_touch():
    doc, _ = make(n=1)
    r = TileRenderer(doc)
    r.tile(1, 0, 0)
    doc.layers[1].pixels[:] = (0, 0, 0, 255)
    doc.layers[1].blend_mode = "normal"
    doc.layers[1].touch()
    assert tuple(r.tile(1, 0, 0)[0, 0]) == (0, 0, 0, 255)


def test_downscaled_level_close_to_downscaled_composite():
    doc, _ = make()
    r = TileRenderer(doc)
    expected = downsample(downsample(composite(doc)))
    got = assemble(r, 2, doc)
    assert got.shape == expected.shape
    # Зменшені шари зводяться трохи інакше, ніж зменшене зведення, — допуск невеликий
    assert np.abs(got.astype(int) - expected).mean() < 20


def test_dirty_rect_updates_only_touched_tiles_and_levels():
    doc, _ = make(w=600, h=300, n=1)
    r = TileRenderer(doc)
    far = r.tile(0, 2, 1)
    near = r.tile(0, 0, 0)
    r.tile(2, 0, 0)
    doc.layers[1].pixels[10:20, 10:20] = (0, 0, 0, 255)
    doc.layers[1].blend_mode = "normal"
    doc.active = 1
    r.clear()
    far = r.tile(0, 2, 1)
    near = r.tile(0, 0, 0)
    small = r.tile(2, 0, 0)
    doc.layers[1].pixels[10:20, 10:20] = (255, 255, 255, 255)
    doc.layers[1].touch((10, 10, 10, 10))
    assert r.tile(0, 2, 1) is far           # далека плитка не перераховується
    assert r.tile(0, 0, 0) is not near
    assert tuple(r.tile(0, 0, 0)[15, 15]) == (255, 255, 255, 255)
    assert r.tile(2, 0, 0) is not small
    assert tuple(r.tile(2, 0, 0)[4, 4]) == (255, 255, 255, 255)
    assert (assemble(r, 0, doc) == composite(doc)).all()
