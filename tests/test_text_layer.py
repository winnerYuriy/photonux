"""Тести текстових шарів у документі (етап 14, core/text_layer.py):
команди, «Історія», геометрія полотна, переміщення, трансформування, PNX."""

import numpy as np
import pytest

from photonux.core import layer_commands as lc
from photonux.core import text as tx
from photonux.core import text_layer as tl
from photonux.core.commands import FlipCommand, RotateCommand
from photonux.core.crop import CropCommand
from photonux.core.document import Background, Document
from photonux.core.group_commands import MergeLayersCommand
from photonux.core.history import History
from photonux.core.mask import REVEAL_ALL, AddMaskCommand
from photonux.core.mask_tools import move_blocked, new_mover, new_transformer
from photonux.core.move import auto_select_layer
from photonux.core.resize import CanvasSizeCommand, ImageSizeCommand
from photonux.io import pnx


@pytest.fixture(autouse=True)
def _gui(qapp):
    """Розкладці тексту потрібен QGuiApplication."""


def content(text="HH", x=20.0, y=40.0, size=30.0) -> tx.TextContent:
    result = tx.TextContent(matrix=(1.0, 0.0, 0.0, 1.0, x, y))
    result.set_char_style(0, 0, size=size, color=(10, 20, 200))
    result.insert(0, text)
    return result


def doc_with_text(text="HH", x=20.0, y=40.0, w=200, h=100):
    doc = Document.new("T", w, h, Background.WHITE)
    hist = History(doc, "Новий")
    hist.push(tl.NewTextLayerCommand(content(text, x, y)))
    return doc, hist


def ink_box(pixels):
    ys, xs = np.nonzero(pixels[..., 3] > 128)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def anchor(doc, index=1):
    return doc.layers[index].text.matrix[4:]


# --- створення й правка ------------------------------------------------------

def test_new_text_layer_and_undo():
    doc, hist = doc_with_text("Hello")
    layer = doc.layers[1]
    assert doc.active == 1 and layer.is_text and not layer.has_pixels
    assert layer.name == "Hello"
    assert layer.pixels[..., 3].any()
    hist.undo()
    assert len(doc.layers) == 1
    hist.redo()
    assert doc.layers[1].is_text


def test_modify_text_follows_name_until_renamed():
    doc, hist = doc_with_text("One")
    layer = doc.layers[1]
    after = layer.text.copy()
    after.insert(3, " two")
    hist.push(tl.ModifyTextCommand(1, layer.text, after))
    assert layer.name == "One two" and layer.text.text == "One two"
    hist.undo()
    assert layer.name == "One" and layer.text.text == "One"
    hist.redo()
    layer.name = "Мій напис"                       # перейменовано вручну
    renamed = layer.text.copy()
    renamed.insert(0, "Zero ")
    hist.push(tl.ModifyTextCommand(1, layer.text, renamed))
    assert layer.name == "Мій напис"


def test_modify_does_not_share_description_with_history():
    doc, hist = doc_with_text("Ab")
    layer = doc.layers[1]
    before = layer.text
    after = before.copy()
    after.set_char_style(0, 2, size=60)
    command = tl.ModifyTextCommand(1, before, after)
    hist.push(command)
    layer.text.insert(0, "zz")                      # зміна на місці не псує крок
    assert command.after.text == "Ab"
    hist.undo()
    assert layer.text.text == "Ab" and layer.text.char_styles()[0].size == 30


def test_copy_of_text_layer_is_independent():
    doc, _ = doc_with_text("Ab")
    layer = doc.layers[1]
    copy = layer.copy()
    copy.text.insert(0, "X")
    assert layer.text.text == "Ab" and copy.is_text and not copy.has_pixels


def test_brush_does_not_paint_on_text_until_rasterized():
    from photonux.core.brush import Stroke
    doc, hist = doc_with_text()
    assert Stroke.blocked_reason(doc, 1) == "not_editable"
    hist.push(tl.RasterizeTextCommand(1))
    assert Stroke.blocked_reason(doc, 1) is None


# --- растрування -------------------------------------------------------------

def test_rasterize_keeps_part_outside_canvas():
    doc, hist = doc_with_text("HHHH", x=-40.0)
    layer = doc.layers[1]
    hist.push(tl.RasterizeTextCommand(1))
    assert not layer.is_text and layer.has_pixels
    assert layer.outside is not None                # те, що лівіше полотна, не загубилось
    full, ox, _ = tl.offcanvas.layer_full(layer)
    assert ox < 0 and full[..., 3].any()
    hist.undo()
    assert layer.is_text and layer.outside is None


def test_merge_down_rasterizes_lower_text_and_undo_restores():
    doc, hist = doc_with_text()
    hist.push(lc.NewLayerCommand())
    doc.layers[2].pixels[0:5, 0:5] = (255, 0, 0, 255)
    hist.push(lc.MergeDownCommand())
    assert not doc.layers[1].is_text and doc.layers[1].has_pixels
    hist.undo()
    assert doc.layers[1].is_text


def test_merge_layers_with_text_allowed():
    doc, hist = doc_with_text()
    hist.push(tl.NewTextLayerCommand(content("X", 100, 80)))
    assert MergeLayersCommand.allowed(doc, [1, 2])
    hist.push(MergeLayersCommand([1, 2]))
    assert len(doc.layers) == 2 and not doc.layers[1].is_text


# --- полотно ------------------------------------------------------------------

def test_rotate_canvas_moves_text_and_undo():
    doc, hist = doc_with_text()
    before = doc.layers[1].text.matrix
    box = ink_box(doc.layers[1].pixels)
    hist.push(RotateCommand(90))
    assert (doc.width, doc.height) == (100, 200)
    xx, xy, yx, yy, x, y = doc.layers[1].text.matrix
    assert (round(xx, 6), round(xy, 6), round(yx, 6), round(yy, 6)) == (0, 1, -1, 0)
    assert (x, y) == pytest.approx((100 - 40, 20))
    rotated = ink_box(doc.layers[1].pixels)
    assert rotated[3] - rotated[1] == pytest.approx(box[2] - box[0], abs=2)
    hist.undo()
    assert doc.layers[1].text.matrix == pytest.approx(before)


def test_flip_canvas_mirrors_text():
    doc, hist = doc_with_text()
    hist.push(FlipCommand(horizontal=True))
    xx, *_rest, x, _y = doc.layers[1].text.matrix
    assert xx == -1 and x == 200 - 20
    hist.undo()
    assert doc.layers[1].text.matrix[0] == 1


def test_canvas_size_shifts_text_without_clipping():
    doc, hist = doc_with_text("HHHH")
    full_before = ink_box(doc.layers[1].pixels)
    hist.push(CanvasSizeCommand(60, 100, anchor=(0, 0)))   # менше полотно, текст обрізано
    assert anchor(doc) == (20, 40)
    hist.push(CanvasSizeCommand(200, 100, anchor=(0, 0)))  # знову більше — текст увесь
    assert ink_box(doc.layers[1].pixels) == full_before
    hist.undo()
    hist.undo()
    assert ink_box(doc.layers[1].pixels) == full_before


def test_canvas_size_centered_moves_anchor():
    doc, hist = doc_with_text()
    hist.push(CanvasSizeCommand(300, 100))                 # +50 ліворуч і праворуч
    assert anchor(doc) == pytest.approx((70, 40))
    hist.undo()
    assert anchor(doc) == (20, 40)


def test_crop_shifts_text_and_undo():
    doc, hist = doc_with_text(x=20.0, y=40.0)
    hist.push(CropCommand((10, 5, 150, 90)))
    assert anchor(doc) == pytest.approx((10, 35))
    hist.undo()
    assert anchor(doc) == (20, 40)


def test_image_size_scales_text():
    doc, hist = doc_with_text()
    small = ink_box(doc.layers[1].pixels)
    hist.push(ImageSizeCommand(400, 200, 72.0))
    big = ink_box(doc.layers[1].pixels)
    assert (big[2] - big[0]) == pytest.approx(2 * (small[2] - small[0]), abs=3)
    assert anchor(doc) == pytest.approx((40, 80))
    hist.undo()
    assert ink_box(doc.layers[1].pixels) == small


def test_resolution_change_without_resample_keeps_text_pixels():
    doc, hist = doc_with_text()
    before = ink_box(doc.layers[1].pixels)
    hist.push(ImageSizeCommand(200, 100, 144.0))
    assert doc.layers[1].text.char_styles()[0].size == 30      # кегль у пт той самий
    assert ink_box(doc.layers[1].pixels) == pytest.approx(before, abs=1)


# --- переміщення й трансформування -------------------------------------------

def test_move_text_off_canvas_and_back_is_lossless():
    doc, hist = doc_with_text("HHHH")
    original = doc.layers[1].pixels.copy()
    mover = new_mover(doc, 1, None)
    mover.move_to(-150, 0)
    hist.push(mover.finish())
    assert anchor(doc) == (-130, 40)
    assert doc.layers[1].outside is None                   # нічого не обрізано: є опис
    mover = new_mover(doc, 1, None)
    mover.move_to(150, 0)
    hist.push(mover.finish())
    assert (doc.layers[1].pixels == original).all()
    hist.undo()
    hist.undo()
    assert anchor(doc) == (20, 40)


def test_move_cancel_and_zero_move():
    doc, _ = doc_with_text()
    mover = new_mover(doc, 1, None)
    mover.move_to(30, 10)
    assert anchor(doc) == (50, 50)
    mover.cancel()
    assert anchor(doc) == (20, 40)
    mover = new_mover(doc, 1, None)
    assert mover.finish() is None


def test_move_with_selection_moves_whole_text_and_keeps_selection():
    from photonux.core.selection import Selection
    doc, hist = doc_with_text()
    selection = Selection.rect(0, 0, 10, 10, doc.width, doc.height)
    mover = new_mover(doc, 1, selection)
    mover.move_to(5, 0)
    assert mover.moved_selection() is selection
    hist.push(mover.finish())
    assert anchor(doc) == (25, 40)


def test_linked_mask_moves_with_text():
    doc, hist = doc_with_text()
    hist.push(AddMaskCommand(REVEAL_ALL))
    layer = doc.layers[1]
    layer.mask[:, :50] = 0
    mover = new_mover(doc, 1, None)
    mover.move_to(10, 0)
    hist.push(mover.finish())
    assert anchor(doc) == (30, 40)
    assert layer.mask[0, 55] == 0 and layer.mask[0, 65] == 255


def test_locked_or_hidden_text_does_not_move():
    doc, _ = doc_with_text()
    doc.layers[1].lock_all = True
    assert move_blocked(doc, 1, None) == "locked"
    doc.layers[1].lock_all = False
    doc.layers[1].visible = False
    assert move_blocked(doc, 1, None) == "hidden"


def test_free_transform_changes_matrix_and_keeps_text():
    doc, hist = doc_with_text()
    transformer = new_transformer(doc, 1, None)
    assert transformer.floating[..., 3].any()
    assert not doc.layers[1].pixels.any()                   # під час рамки шар схований
    transformer.box.kx = transformer.box.ky = 2.0
    hist.push(transformer.finish())
    layer = doc.layers[1]
    assert layer.is_text and layer.text.text == "HH"
    assert layer.text.matrix[0] == pytest.approx(2) and layer.text.matrix[3] == pytest.approx(2)
    hist.undo()
    assert layer.text.matrix[0] == 1


def test_free_transform_cancel_restores():
    doc, _ = doc_with_text()
    pixels = doc.layers[1].pixels
    transformer = new_transformer(doc, 1, None)
    transformer.box.angle = 30
    transformer.cancel()
    assert doc.layers[1].pixels is pixels and doc.layers[1].text.matrix[0] == 1


def test_text_rejects_perspective():
    with pytest.raises(ValueError):
        content().transformed([[1, 0, 0], [0, 1, 0], [0.001, 0, 1]])


def test_click_selects_text_layer():
    doc, _ = doc_with_text()
    x0, y0, x1, y1 = ink_box(doc.layers[1].pixels)
    ys, xs = np.nonzero(doc.layers[1].pixels[..., 3] > 200)
    assert auto_select_layer(doc, int(xs[0]), int(ys[0])) == 1


# --- PNX ---------------------------------------------------------------------

def test_pnx_round_trip_keeps_description_and_pixels(tmp_path):
    doc, hist = doc_with_text("Привіт\nсвіт", x=-10.0)
    layer = doc.layers[1]
    path = tmp_path / "t.pnx"
    pnx.save(doc, path)
    loaded = pnx.load(path)
    other = loaded.layers[1]
    assert other.is_text and other.text == layer.text and other.name == layer.name
    assert (other.pixels == layer.pixels).all()


def test_pnx_text_without_pixels_file_is_rendered(tmp_path):
    import json
    import zipfile
    doc, _ = doc_with_text("Ab")
    path = tmp_path / "t.pnx"
    pnx.save(doc, path)
    with zipfile.ZipFile(path) as z:
        meta = json.loads(z.read("document.json"))
        files = {n: z.read(n) for n in z.namelist()}
    del meta["layers"][1]["file"]
    files["document.json"] = json.dumps(meta).encode()
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    loaded = pnx.load(path)
    assert loaded.layers[1].is_text and loaded.layers[1].pixels[..., 3].any()


def test_pnx_damaged_text_is_format_error(tmp_path):
    import json
    import zipfile
    doc, _ = doc_with_text("Ab")
    path = tmp_path / "t.pnx"
    pnx.save(doc, path)
    with zipfile.ZipFile(path) as z:
        meta = json.loads(z.read("document.json"))
        files = {n: z.read(n) for n in z.namelist()}
    meta["layers"][1]["text"]["runs"] = [[5, {}]]
    files["document.json"] = json.dumps(meta).encode()
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    with pytest.raises(pnx.FormatError):
        pnx.load(path)


def test_pnx_version_is_8():
    assert pnx.FORMAT_VERSION == 8
