"""Пікселі шару за межами полотна (як у CS5): не губляться при переміщенні,
трансформуванні, зміні полотна, збереженні в PSD і PNX."""

import numpy as np

from photonux.core import layer_commands as lc
from photonux.core import outside as out
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core.mask import AddMaskCommand, REVEAL_ALL
from photonux.core.mask_tools import new_mover, new_transformer
from photonux.core.move import Mover
from photonux.core.selection import Selection

RED = (255, 0, 0, 255)


def doc_with_square():
    """Полотно 40 × 30, «Шар 1» з червоним квадратом 10 × 10 у (10, 10)."""
    doc = Document.new("A", 40, 30, Background.WHITE)
    hist = History(doc, "Новий")
    hist.push(lc.NewLayerCommand())
    doc.layers[1].pixels[10:20, 10:20] = RED
    return doc, hist


def move(doc, hist, dx, dy, index=1, selection=None):
    m = Mover(doc, index, selection)
    m.move_to(dx, dy)
    hist.push(m.finish())


def opaque(doc, index=1) -> int:
    return int((doc.layers[index].pixels[..., 3] > 0).sum())


# --- core.outside -------------------------------------------------------------

def test_split_and_full_round_trip():
    arr = np.zeros((10, 20, 4), np.uint8)
    arr[2:5, 0:3] = RED          # за лівим краєм
    arr[2:5, 8:12] = RED         # на полотні
    inner, outside = out.split(arr, -5, 0, 10, 10)
    assert inner.shape == (10, 10, 4)
    assert outside is not None and outside.x == -5 and outside.y == 0
    back, x, y = out.full(inner, outside)
    assert (x, y) == (-5, 0)
    assert np.array_equal(back[:, :15], arr[:, :15])


def test_split_without_content_outside_gives_none():
    arr = np.zeros((10, 20, 4), np.uint8)
    arr[2:5, 6:12] = RED
    _, outside = out.split(arr, -5, 0, 10, 10)
    assert outside is None


def test_mask_outside_keeps_default():
    arr = np.full((10, 20), 255, np.uint8)
    arr[0:3, 0:2] = 40
    inner, outside = out.split(arr, -5, 0, 10, 10, fill=255)
    assert outside is not None
    back, x, y = out.full(inner, outside, 255)
    assert back[0, 0] == 40 and back[5, 0] == 255


# --- «Переміщення» -----------------------------------------------------------

def test_move_out_and_back_keeps_pixels():
    doc, hist = doc_with_square()
    move(doc, hist, -15, 0)                    # половина квадрата за лівим краєм
    assert opaque(doc) == 5 * 10
    assert doc.layers[1].outside is not None
    move(doc, hist, 15, 0)                     # окремим переміщенням назад
    assert opaque(doc) == 100
    assert tuple(doc.layers[1].pixels[10, 10]) == RED
    assert doc.layers[1].outside is None


def test_move_far_off_canvas_and_back():
    doc, hist = doc_with_square()
    move(doc, hist, 0, 100)                    # зовсім за нижнім краєм
    assert opaque(doc) == 0
    move(doc, hist, 0, -100)
    assert opaque(doc) == 100


def test_move_undo_redo_restores_outside():
    doc, hist = doc_with_square()
    move(doc, hist, 25, 0)
    assert doc.layers[1].outside is not None
    hist.undo()
    assert doc.layers[1].outside is None and opaque(doc) == 100
    hist.redo()
    assert doc.layers[1].outside is not None and opaque(doc) == 50
    move(doc, hist, -25, 0)
    assert opaque(doc) == 100


def test_duplicate_moved_out_and_back():
    """Випадок зі скриншота: дублікат шару пересунули за край і назад."""
    doc, hist = doc_with_square()
    hist.push(lc.DuplicateLayerCommand())
    move(doc, hist, 0, 15, index=2)
    move(doc, hist, 0, -15, index=2)
    assert opaque(doc, 2) == 100
    assert tuple(doc.layers[2].pixels[19, 19]) == RED


def test_duplicate_shares_outside():
    doc, hist = doc_with_square()
    move(doc, hist, -15, 0)
    hist.push(lc.DuplicateLayerCommand())
    move(doc, hist, 15, 0, index=2)
    assert opaque(doc, 2) == 100
    assert opaque(doc, 1) == 50              # оригінал не змінився


def test_move_selection_out_of_canvas_keeps_part():
    doc, hist = doc_with_square()
    sel = Selection.rect(10, 10, 10, 10, doc.width, doc.height)
    doc.selection = sel
    move(doc, hist, 25, 0, selection=sel)    # виділене — наполовину за правим краєм
    doc.selection = None
    assert opaque(doc) == 50
    move(doc, hist, -25, 0)
    assert opaque(doc) == 100
    assert tuple(doc.layers[1].pixels[10, 10]) == RED


def test_background_keeps_nothing_outside():
    doc = Document.new("A", 20, 20, Background.WHITE)
    hist = History(doc, "Новий")
    sel = Selection.rect(0, 0, 10, 10, 20, 20)
    move(doc, hist, 15, 0, index=0, selection=sel)
    assert doc.layers[0].outside is None


def test_linked_mask_moves_out_and_back():
    doc, hist = doc_with_square()
    hist.push(AddMaskCommand(REVEAL_ALL))
    layer = doc.layers[1]
    layer.mask[10:20, 10:15] = 0             # ліву половину квадрата приховано
    m = new_mover(doc, 1, None)
    m.move_to(-15, 0)
    hist.push(m.finish())
    assert layer.mask_outside is not None
    m = new_mover(doc, 1, None)
    m.move_to(15, 0)
    hist.push(m.finish())
    assert layer.mask[12, 12] == 0 and layer.mask[12, 17] == 255
    assert opaque(doc) == 100


# --- «Вільне трансформування» ------------------------------------------------

def test_transform_takes_pixels_from_outside():
    doc, hist = doc_with_square()
    move(doc, hist, -15, 0)
    t = new_transformer(doc, 1, None)
    assert t.floating.shape[:2] == (10, 10)     # увесь квадрат, і з-за краю
    assert t.origin == (-5, 10)
    t.box.cx += 15
    hist.push(t.finish())
    assert opaque(doc) == 100


def test_transform_out_of_canvas_keeps_pixels():
    doc, hist = doc_with_square()
    t = new_transformer(doc, 1, None)
    t.box.cx -= 15
    hist.push(t.finish())
    assert doc.layers[1].outside is not None
    move(doc, hist, 15, 0)
    assert opaque(doc) == 100


# --- полотно цілком ----------------------------------------------------------

def test_canvas_size_reveals_hidden_pixels():
    from photonux.core.resize import CanvasSizeCommand

    doc, hist = doc_with_square()
    move(doc, hist, -15, 0)                       # x від −5 до 5
    hist.push(CanvasSizeCommand(60, 30, anchor=(2, 1)))   # +20 зліва
    assert doc.width == 60
    assert opaque(doc) == 100
    assert doc.layers[1].outside is None
    hist.undo()
    assert opaque(doc) == 50 and doc.layers[1].outside is not None


def test_canvas_size_shrink_hides_instead_of_deleting():
    from photonux.core.resize import CanvasSizeCommand

    doc, hist = doc_with_square()
    hist.push(CanvasSizeCommand(15, 30, anchor=(0, 1)))   # праву частину обрізано
    assert opaque(doc) == 5 * 10
    hist.push(CanvasSizeCommand(40, 30, anchor=(0, 1)))
    assert opaque(doc) == 100


def test_rotate_and_flip_canvas_move_outside_too():
    from photonux.core.commands import FlipCommand, RotateCommand
    from photonux.core.resize import CanvasSizeCommand

    doc, hist = doc_with_square()
    move(doc, hist, -15, 0)
    for command in (RotateCommand(90), FlipCommand(True), RotateCommand(-90),
                    FlipCommand(True)):
        hist.push(command)
    assert opaque(doc) == 50
    # Разом це поворот на 180°: прихована частина тепер за правим краєм
    hist.push(CanvasSizeCommand(60, 30, anchor=(0, 1)))
    assert opaque(doc) == 100
    hist.undo()
    hist.undo()
    hist.undo()            # лише перший поворот
    assert doc.width == 30 and doc.height == 40
    # Після повороту за годинниковою лівий край став верхнім: +20 згори
    hist.push(CanvasSizeCommand(30, 60, anchor=(1, 2)))
    assert opaque(doc) == 100


def test_image_size_scales_outside():
    from photonux.core.resize import NEAREST, CanvasSizeCommand, ImageSizeCommand

    doc, hist = doc_with_square()
    move(doc, hist, -15, 0)
    hist.push(ImageSizeCommand(80, 60, 72, NEAREST))
    assert opaque(doc) == 400 / 2
    hist.push(CanvasSizeCommand(120, 60, anchor=(2, 1)))
    assert opaque(doc) == 400


def test_crop_takes_pixels_from_outside_and_drops_the_rest():
    from photonux.core.crop import CropCommand

    doc, hist = doc_with_square()
    move(doc, hist, -15, 0)                       # квадрат: x від −5 до 5
    hist.push(CropCommand((-5, 0, 20, 30)))
    assert opaque(doc) == 100
    assert doc.layers[1].outside is None
    hist.undo()
    assert doc.layers[1].outside is not None


def test_merge_down_keeps_outside():
    doc, hist = doc_with_square()
    hist.push(lc.NewLayerCommand())
    doc.layers[2].pixels[0:5, 0:5] = (0, 0, 255, 255)
    move(doc, hist, -15, 0, index=1)
    doc.active = 2
    hist.push(lc.MergeDownCommand())
    assert doc.layers[1].outside is not None
    move(doc, hist, 15, 0, index=1)
    assert opaque(doc) == 100 + 25 - 0
    hist.undo()
    hist.undo()
    assert opaque(doc, 1) == 50 and doc.layers[1].outside is not None


def test_apply_mask_also_masks_outside():
    from photonux.core.mask import ApplyMaskCommand, HIDE_ALL

    doc, hist = doc_with_square()
    move(doc, hist, -15, 0)
    hist.push(AddMaskCommand(HIDE_ALL))          # за межами маски — 0
    hist.push(ApplyMaskCommand())
    assert doc.layers[1].outside is None
    hist.undo()
    assert doc.layers[1].outside is not None


# --- файли --------------------------------------------------------------------

def _doc_with_outside():
    doc, hist = doc_with_square()
    hist.push(AddMaskCommand(REVEAL_ALL))
    doc.layers[1].mask[10:20, 10:12] = 0           # ліві дві колонки квадрата приховано
    m = new_mover(doc, 1, None)
    m.move_to(-15, -5)                              # квадрат: x −5…5, y 5…15
    hist.push(m.finish())
    assert doc.layers[1].outside is not None and doc.layers[1].mask_outside is not None
    return doc, hist


def _check_round_trip(doc):
    layer = doc.layers[1]
    assert layer.outside is not None
    hist = History(doc, "Відкрити")
    m = new_mover(doc, 1, None)
    m.move_to(15, 5)
    hist.push(m.finish())
    assert opaque(doc) == 100
    assert tuple(layer.pixels[10, 10]) == RED
    assert layer.mask[12, 10] == 0 and layer.mask[12, 12] == 255


def test_pnx_keeps_outside(tmp_path):
    from photonux.io import pnx

    doc, _ = _doc_with_outside()
    path = tmp_path / "a.pnx"
    pnx.save(doc, path)
    _check_round_trip(pnx.load(path))


def test_psd_keeps_outside(tmp_path):
    from psd_tools import PSDImage

    from photonux.io import psd as psdio

    doc, _ = _doc_with_outside()
    path = tmp_path / "a.psd"
    psdio.save(doc, path)
    record = list(PSDImage.open(path))[1]
    assert record.bbox == (-5, 5, 5, 15)            # межі шару виходять за полотно, як у CS5
    _check_round_trip(psdio.load(path))
