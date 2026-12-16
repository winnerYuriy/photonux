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


# --- Кеш плиток: мазок не зводить нижні шари, лише змінена ділянка, бюджет пам'яті ---

def _entry(r, level, tx, ty):
    return r._tiles[r._cache_key(level, tx, ty)]


def _paint_doc(w=600, h=300, n=3):
    """Документ із кількома шарами й порожнім верхнім шаром, на якому «малюємо»."""
    doc, hist = make(w, h, n=2)
    hist.push(lc.NewLayerCommand())
    doc.active = len(doc.layers) - 1
    return doc, hist


def test_dab_on_top_layer_keeps_below_and_redraws_only_its_area():
    doc, _ = _paint_doc()
    r = TileRenderer(doc)
    first = r.tile(0, 0, 0)
    below = _entry(r, 0, 0, 0)["below"]
    assert below is not None
    top = doc.layers[doc.active]
    top.pixels[40:60, 50:70] = (10, 200, 30, 255)
    top.touch((50, 40, 20, 20))
    r.sync()
    assert _entry(r, 0, 0, 0)["patch"] == (50, 40, 20, 20)   # лише ділянка мазка
    second = r.tile(0, 0, 0)
    assert second is not first                    # стару плитку не змінено на місці
    assert _entry(r, 0, 0, 0)["below"] is below   # нижні шари не зводилися наново
    assert (assemble(r, 0, doc) == composite(doc)).all()


def test_change_of_layer_below_active_recomposes_below():
    doc, _ = _paint_doc()
    r = TileRenderer(doc)
    r.tile(0, 0, 0)
    below = _entry(r, 0, 0, 0)["below"]
    doc.layers[1].pixels[0:30, 0:30] = (0, 0, 0, 255)
    doc.layers[1].touch((0, 0, 30, 30))
    assert (assemble(r, 0, doc) == composite(doc)).all()
    assert _entry(r, 0, 0, 0)["below"] is not below


def test_whole_layer_change_above_keeps_below():
    doc, _ = _paint_doc()
    r = TileRenderer(doc)
    r.tile(0, 1, 0)
    below = _entry(r, 0, 1, 0)["below"]
    top = doc.layers[doc.active]
    top.pixels[:] = (90, 10, 10, 128)
    top.touch()                                   # увесь шар
    assert (assemble(r, 0, doc) == composite(doc)).all()
    assert _entry(r, 0, 1, 0)["below"] is below


def test_patch_on_downscaled_level_matches_fresh_renderer():
    doc, _ = _paint_doc(w=900, h=700)
    r = TileRenderer(doc)
    for level in (1, 2):
        assemble(r, level, doc)
    top = doc.layers[doc.active]
    top.pixels[301:333, 255:290] = (250, 250, 0, 200)
    top.touch((255, 301, 35, 32))
    for level in (1, 2):
        assert (assemble(r, level, doc) == assemble(TileRenderer(doc), level, doc)).all()


def test_feathered_mask_edit_updates_pixels_around_the_rect():
    doc, _ = _paint_doc()
    top = doc.layers[doc.active]
    top.pixels[:] = (0, 0, 255, 255)
    top.mask = np.full((doc.height, doc.width), 255, np.uint8)
    top.mask_feather = 4.0
    top.touch()
    r = TileRenderer(doc)
    assemble(r, 0, doc)
    # Ділянка лише в плитці 0, але розтушовка (3 радіуси) сягає й плитки 1
    top.mask[100:110, 240:250] = 0
    top.touch_mask((240, 100, 10, 10))
    assert (assemble(r, 0, doc) == composite(doc)).all()


def test_cache_keeps_to_memory_budget():
    doc, _ = make(w=1100, h=600)
    r = TileRenderer(doc)
    one = TILE * TILE * 4
    r.set_budget(3 * one)
    assemble(r, 0, doc)
    assert 0 < r.cached_bytes <= 3 * one
    assert (assemble(r, 0, doc) == composite(doc)).all()
    r.set_budget(0)
    assert r.cached_bytes <= one                  # лишається хіба остання показана
    r.clear()
    assert r.cached_bytes == 0


def test_parallel_tiles_equal_tiles_one_by_one():
    doc, _ = make(w=1100, h=600)
    coords = [(tx, ty) for ty in range(3) for tx in range(5)]
    together = TileRenderer(doc).tiles(0, coords)
    single = TileRenderer(doc)
    for (tx, ty), tile in zip(coords, together, strict=True):
        assert (tile == single.tile(0, tx, ty)).all()
