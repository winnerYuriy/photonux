"""Тести шарів: шар «Фон», зведення з режимами, дії з шарами та їх скасування."""

import numpy as np
import pytest

from photonux.core import layer_commands as lc
from photonux.core.compositor import composite
from photonux.core.document import Background, Document
from photonux.core.history import History


def solid(w, h, rgba):
    p = np.zeros((h, w, 4), np.uint8)
    p[:] = rgba
    return p


def doc_with_layers(n=2, w=4, h=3):
    """Білий «Фон» і n звичайних шарів поверх."""
    doc = Document.new("A", w, h, Background.WHITE)
    hist = History(doc, "Новий")
    for _ in range(n):
        hist.push(lc.NewLayerCommand())
    return doc, hist


# --- шар «Фон» -----------------------------------------------------------

def test_white_document_has_locked_background():
    doc = Document.new("A", 2, 2, Background.WHITE)
    assert doc.layers[0].is_background
    assert doc.layers[0].name == "Фон"


def test_transparent_document_has_regular_layer():
    doc = Document.new("A", 2, 2, Background.TRANSPARENT)
    assert not doc.layers[0].is_background
    assert doc.layers[0].name == "Шар 1"


def test_photo_with_alpha_is_layer_0_opaque_is_background():
    opaque = solid(2, 2, (1, 2, 3, 255))
    assert Document.from_pixels("a.jpg", opaque).layers[0].is_background
    alpha = solid(2, 2, (1, 2, 3, 100))
    layer = Document.from_pixels("a.png", alpha).layers[0]
    assert not layer.is_background and layer.name == "Шар 0"


def test_background_to_layer_and_undo():
    doc, hist = doc_with_layers(0)
    hist.push(lc.BackgroundToLayerCommand())
    assert not doc.layers[0].is_background
    assert doc.layers[0].name == "Шар 0"
    hist.undo()
    assert doc.layers[0].is_background and doc.layers[0].name == "Фон"


def test_background_cannot_move_and_nothing_goes_below_it():
    doc, hist = doc_with_layers(1)
    assert not lc.MoveLayerCommand.allowed(doc, 0, 1)
    assert not lc.MoveLayerCommand.allowed(doc, 1, 0)


# --- нові шари, назви, вибір ---------------------------------------------

def test_new_layer_goes_above_active_and_becomes_active():
    doc, hist = doc_with_layers(2)
    assert [l.name for l in doc.layers] == ["Фон", "Шар 1", "Шар 2"]
    assert doc.active == 2
    doc.active = 1
    hist.push(lc.NewLayerCommand())
    assert [l.name for l in doc.layers] == ["Фон", "Шар 1", "Шар 3", "Шар 2"]
    assert doc.active == 2
    assert (doc.layers[2].pixels[..., 3] == 0).all()
    hist.undo()
    assert [l.name for l in doc.layers] == ["Фон", "Шар 1", "Шар 2"]
    assert doc.active == 1


def test_duplicate_layer_names_copy_and_of_background_is_regular():
    doc, hist = doc_with_layers(0)
    hist.push(lc.DuplicateLayerCommand())
    assert [l.name for l in doc.layers] == ["Фон", "Фон копія"]
    assert not doc.layers[1].is_background
    assert doc.active == 1
    doc.layers[1].pixels[0, 0] = (1, 2, 3, 255)
    assert tuple(doc.layers[0].pixels[0, 0]) == (255, 255, 255, 255)  # не спільний масив


def test_delete_layer_and_undo_keeps_pixels():
    doc, hist = doc_with_layers(2)
    doc.layers[1].pixels[:] = (9, 9, 9, 255)
    doc.active = 1
    hist.push(lc.DeleteLayerCommand())
    assert [l.name for l in doc.layers] == ["Фон", "Шар 2"]
    assert doc.active == 0
    hist.undo()
    assert doc.layers[1].name == "Шар 1" and doc.layers[1].pixels[0, 0, 0] == 9
    assert doc.active == 1


def test_cannot_delete_last_layer():
    doc = Document.new("A", 2, 2)
    assert not lc.DeleteLayerCommand.allowed(doc)


def test_move_layer_up_down_and_undo():
    doc, hist = doc_with_layers(3)
    doc.active = 1
    hist.push(lc.MoveLayerCommand(1, 3))
    assert [l.name for l in doc.layers] == ["Фон", "Шар 2", "Шар 3", "Шар 1"]
    assert doc.active == 3
    hist.undo()
    assert [l.name for l in doc.layers] == ["Фон", "Шар 1", "Шар 2", "Шар 3"]
    assert doc.active == 1


def test_set_props_one_step_and_undo():
    doc, hist = doc_with_layers(1)
    hist.push(lc.SetLayerPropsCommand(1, opacity=0.4, blend_mode="multiply"))
    assert doc.layers[1].opacity == 0.4 and doc.layers[1].blend_mode == "multiply"
    assert len(hist.steps) == 2
    hist.undo()
    assert doc.layers[1].opacity == 1.0 and doc.layers[1].blend_mode == "normal"


def test_background_props_are_locked():
    doc = Document.new("A", 2, 2)
    assert not lc.SetLayerPropsCommand.allowed(doc, 0, opacity=0.5)
    assert lc.SetLayerPropsCommand.allowed(doc, 0, visible=False)


def test_lock_all_blocks_opacity_and_blend():
    doc, hist = doc_with_layers(1)
    hist.push(lc.SetLayerPropsCommand(1, lock_all=True))
    assert not lc.SetLayerPropsCommand.allowed(doc, 1, opacity=0.5)
    assert lc.SetLayerPropsCommand.allowed(doc, 1, visible=False)
    assert lc.SetLayerPropsCommand.allowed(doc, 1, lock_all=False)


def test_active_layer_restored_by_history_jump():
    doc, hist = doc_with_layers(2)
    hist.jump_to(0)
    assert len(doc.layers) == 1 and doc.active == 0


# --- об'єднання й зведення -----------------------------------------------

def test_merge_down_keeps_lower_props_and_undo():
    doc, hist = doc_with_layers(2)
    doc.layers[1].pixels[:] = (0, 0, 255, 255)
    doc.layers[1].blend_mode = "multiply"  # над білим не змінює вигляду
    doc.layers[2].pixels[:] = (255, 0, 0, 128)
    expected = composite(doc)
    hist.push(lc.MergeDownCommand())
    assert [l.name for l in doc.layers] == ["Фон", "Шар 1"]
    assert doc.layers[1].blend_mode == "multiply"
    assert doc.active == 1
    assert np.abs(composite(doc).astype(int) - expected).max() <= 1
    hist.undo()
    assert len(doc.layers) == 3 and doc.layers[2].pixels[0, 0, 3] == 128


def test_merge_down_not_allowed_on_bottom_or_hidden():
    doc, hist = doc_with_layers(1)
    doc.active = 0
    assert not lc.MergeDownCommand.allowed(doc)
    doc.active = 1
    doc.layers[1].visible = False
    assert not lc.MergeDownCommand.allowed(doc)


def test_merge_visible_keeps_hidden_layers():
    doc, hist = doc_with_layers(3)
    doc.layers[1].pixels[:] = (255, 0, 0, 255)
    doc.layers[2].visible = False
    doc.layers[3].pixels[:] = (0, 255, 0, 100)
    expected = composite(doc)
    hist.push(lc.MergeVisibleCommand())
    assert [l.name for l in doc.layers] == ["Фон", "Шар 2"]
    assert doc.layers[0].is_background
    assert np.abs(composite(doc).astype(int) - expected).max() <= 1
    hist.undo()
    assert len(doc.layers) == 4


def test_flatten_discards_hidden_and_fills_white():
    doc = Document.new("A", 2, 1, Background.TRANSPARENT)
    hist = History(doc, "Новий")
    doc.layers[0].pixels[0, 0] = (255, 0, 0, 255)
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[:] = (0, 0, 0, 255)
    doc.layers[1].visible = False
    hist.push(lc.FlattenCommand())
    assert len(doc.layers) == 1 and doc.layers[0].is_background
    assert tuple(doc.layers[0].pixels[0, 0]) == (255, 0, 0, 255)
    assert tuple(doc.layers[0].pixels[0, 1]) == (255, 255, 255, 255)
    hist.undo()
    assert len(doc.layers) == 2 and not doc.layers[0].is_background


# --- зведення (compositor) -----------------------------------------------

def test_multiply_layer_over_white_shows_layer_color():
    doc, _ = doc_with_layers(1, 1, 1)
    doc.layers[1].pixels[:] = (100, 50, 200, 255)
    doc.layers[1].blend_mode = "multiply"
    assert tuple(composite(doc)[0, 0]) == (100, 50, 200, 255)


def test_blend_mode_over_transparent_acts_as_normal():
    doc = Document.new("A", 1, 1, Background.TRANSPARENT)
    doc.layers[0].pixels[:] = (100, 50, 200, 255)
    doc.layers[0].blend_mode = "screen"
    assert tuple(composite(doc)[0, 0]) == (100, 50, 200, 255)


def test_chunked_equals_whole():
    rng = np.random.default_rng(1)
    doc, _ = doc_with_layers(3, 7, 50)
    modes = ["multiply", "screen", "overlay"]
    for layer, mode in zip(doc.layers[1:], modes):
        layer.pixels[:] = rng.integers(0, 256, layer.pixels.shape, dtype=np.uint8)
        layer.blend_mode = mode
        layer.opacity = 0.7
    a = composite(doc, chunk_rows=4)
    b = composite(doc, chunk_rows=1000)
    assert (a == b).all()


def test_cache_under_active_is_invalidated_on_change():
    doc, _ = doc_with_layers(2, 2, 2)
    doc.active = 2
    doc.layers[1].pixels[:] = (255, 0, 0, 255)
    first = composite(doc).copy()
    doc.layers[1].pixels[:] = (0, 255, 0, 255)
    doc.layers[1].touch()
    assert tuple(composite(doc)[0, 0]) == (0, 255, 0, 255)
    assert tuple(first[0, 0]) == (255, 0, 0, 255)
    doc.layers[1].visible = False
    assert tuple(composite(doc)[0, 0]) == (255, 255, 255, 255)


def test_single_layer_fast_path_returns_pixels():
    doc = Document.new("A", 2, 2)
    assert composite(doc) is doc.layers[0].pixels
