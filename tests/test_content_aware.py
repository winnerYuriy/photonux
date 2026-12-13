"""Заливка «З урахуванням вмісту» без вікон (етап 9в)."""

import numpy as np

from photonux.core import content_aware as ca


def test_flat_background_spot_disappears():
    img = np.full((60, 80, 4), (120, 150, 90, 255), np.uint8)
    hole = np.zeros((60, 80), bool)
    hole[20:35, 30:50] = True
    img[hole] = (250, 0, 0, 255)
    out = ca.content_aware(img, hole, seed=1)
    assert np.abs(out[hole].astype(int) - (120, 150, 90, 255)).max() <= 2
    assert (out[~hole] == img[~hole]).all()


def test_stripes_continue_through_hole():
    # Вертикальні смуги шириною 6: після заливки смуги тягнуться крізь дірку
    x = np.arange(120)
    row = np.where((x // 6) % 2 == 0, 40, 220).astype(np.uint8)
    gray = np.tile(row, (90, 1))
    hole = np.zeros(gray.shape, bool)
    hole[30:60, 40:80] = True
    damaged = gray.copy()
    damaged[hole] = 128
    out = ca.content_aware(damaged, hole, seed=2)
    error = np.abs(out[hole].astype(int) - gray[hole]).mean()
    blurred = np.abs(128 - gray[hole].astype(int)).mean()   # просто замити — помилка ~90
    assert error < blurred / 3


def test_repeatable_with_seed_and_different_without():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, (50, 50, 4), dtype=np.uint8)
    img[..., 3] = 255
    hole = np.zeros((50, 50), bool)
    hole[20:30, 20:30] = True
    a = ca.content_aware(img, hole, seed=5)
    b = ca.content_aware(img, hole, seed=5)
    c = ca.content_aware(img, hole, seed=6)
    assert (a == b).all() and not (a == c).all()


def test_source_window_grows_when_not_enough_clean_pixels():
    hole = np.zeros((400, 400), bool)
    hole[150:250, 150:250] = True
    x, y, w, h = ca.source_window(hole)
    assert x < 150 and y < 150 and x + w > 250 and y + h > 250
    assert w * h - hole.sum() >= ca.MIN_SOURCE_RATIO * hole.sum()
    huge = np.ones((50, 50), bool)
    huge[0, 0] = False
    assert ca.source_window(huge) == (0, 0, 50, 50)


def test_whole_image_hole_does_not_crash():
    img = np.full((20, 20, 4), 9, np.uint8)
    out = ca.content_aware(img, np.ones((20, 20), bool))
    assert out.shape == img.shape


# --- «Виконати заливку…» --------------------------------------------------------

from photonux.core import fill as fl  # noqa: E402
from photonux.core.document import Document  # noqa: E402
from photonux.core.history import History  # noqa: E402
from photonux.core.selection import Selection  # noqa: E402


def doc_with(rgba):
    doc = Document.from_pixels("A", rgba)
    return doc, History(doc, "Відкрити")


def test_fill_colors_opacity_and_mode():
    doc, hist = doc_with(np.full((20, 30, 4), (100, 100, 100, 255), np.uint8))
    doc.selection = Selection.rect(5, 5, 10, 10, 30, 20)
    hist.push(fl.fill_command(doc, fl.WHITE, opacity=0.5))
    px = doc.layers[0].pixels
    assert tuple(px[8, 8]) == (178, 178, 178, 255) and tuple(px[0, 0]) == (100, 100, 100, 255)
    hist.push(fl.fill_command(doc, fl.COLOR, color=(0, 0, 255), mode="multiply"))
    assert tuple(px[8, 8, :3]) == (0, 0, 178)
    assert fl.fill_command(doc, fl.FOREGROUND, color=None) is None
    hist.undo()
    hist.undo()
    assert (px == 100).sum() == px[..., :3].size


def test_fill_preserve_transparency():
    rgba = np.zeros((10, 10, 4), np.uint8)
    rgba[:5, :, 3] = 255
    doc, hist = doc_with(rgba)
    doc.layers[0].is_background = False
    hist.push(fl.fill_command(doc, fl.BLACK, preserve=True))
    px = doc.layers[0].pixels
    assert (px[5:, :, 3] == 0).all() and (px[:5, :, 3] == 255).all()
    hist.undo()
    hist.push(fl.fill_command(doc, fl.GRAY))
    assert (doc.layers[0].pixels[..., 3] == 255).all()


def test_content_aware_fill_command_and_name():
    rgba = np.full((60, 80, 4), (40, 120, 200, 255), np.uint8)
    rgba[20:30, 30:40] = (255, 255, 0, 255)
    doc, hist = doc_with(rgba)
    assert fl.fill_command(doc, fl.CONTENT_AWARE) is None      # без виділення — нічого
    doc.selection = Selection.rect(28, 18, 14, 14, 80, 60)
    command = fl.fill_command(doc, fl.CONTENT_AWARE, seed=3)
    assert command.name == fl.CONTENT_AWARE_FILL_NAME
    hist.push(command)
    px = doc.layers[0].pixels
    assert np.abs(px[18:32, 28:42].astype(int) - (40, 120, 200, 255)).max() <= 2
    assert (px[:18] == rgba[:18]).all()


def test_content_aware_on_mask():
    rgba = np.full((40, 40, 4), 255, np.uint8)
    doc, hist = doc_with(rgba)
    layer = doc.layers[0]
    layer.is_background = False
    layer.mask = np.full((40, 40), 200, np.uint8)
    layer.mask[15:25, 15:25] = 0
    layer.edit_mask = True
    doc.selection = Selection.rect(13, 13, 14, 14, 40, 40)
    hist.push(fl.fill_command(doc, fl.CONTENT_AWARE, seed=1))
    assert np.abs(layer.mask[15:25, 15:25].astype(int) - 200).max() <= 2
    assert (layer.pixels == 255).all()
