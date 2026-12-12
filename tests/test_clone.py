"""Тести штампа (без інтерфейсу): джерело, «Вирівн.», «Зразок», зсув, масштаб, кут."""

import numpy as np

from photonux.core import clone as cl
from photonux.core import layer_commands as lc
from photonux.core import mask as mk
from photonux.core.brush import BrushSettings
from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.selection import Selection

HARD = dict(size=6, hardness=1.0)


def photo_doc(w=60, h=40):
    """«Фон»: ліва половина червона, права синя; посередині лівої — зелена точка."""
    pixels = np.zeros((h, w, 4), np.uint8)
    pixels[..., 3] = 255
    pixels[:, :w // 2] = (255, 0, 0, 255)
    pixels[:, w // 2:] = (0, 0, 255, 255)
    pixels[10, 10] = (0, 255, 0, 255)
    doc = Document.from_pixels("p", pixels)
    return doc, History(doc, "Відкрити")


def stamp(doc, source, points, aligned=True, sample=cl.SAMPLE_CURRENT, index=None, **brush):
    index = doc.active if index is None else index
    image = cl.sample_image(source, sample, doc, index)
    stroke = cl.CloneStroke(doc, index, BrushSettings(**(brush or HARD)), source, points[0],
                            aligned, image)
    for x, y in points:
        stroke.dab_to(x, y)
    return stroke.finish("Clone Stamp")


def source_at(doc, x, y, layer=0):
    src = cl.CloneSource()
    src.set_point(doc, layer, x, y)
    return src


def test_clone_copies_pixels_from_source():
    doc, hist = photo_doc()
    src = source_at(doc, 10.5, 10.5)
    hist.push(stamp(doc, src, [(45.5, 20.5)]))
    px = doc.layers[0].pixels
    assert tuple(px[20, 45]) == (0, 255, 0, 255)       # зелена точка перенесена
    assert tuple(px[19, 45]) == (255, 0, 0, 255)       # навколо — червоне з джерела
    hist.undo()
    assert tuple(doc.layers[0].pixels[20, 45]) == (0, 0, 255, 255)


def test_aligned_keeps_offset_between_strokes():
    doc, hist = photo_doc()
    src = source_at(doc, 10.5, 10.5)
    hist.push(stamp(doc, src, [(45.5, 20.5)]))
    assert src.offset == (35.0, 10.0)
    hist.push(stamp(doc, src, [(40.5, 30.5)]))        # бере з (5.5, 20.5) — червоне
    assert tuple(doc.layers[0].pixels[30, 40]) == (255, 0, 0, 255)


def test_not_aligned_restarts_from_source_point():
    doc, hist = photo_doc()
    src = source_at(doc, 10.5, 10.5)
    hist.push(stamp(doc, src, [(45.5, 20.5)], aligned=False))
    hist.push(stamp(doc, src, [(40.5, 30.5)], aligned=False))
    assert tuple(doc.layers[0].pixels[30, 40]) == (0, 255, 0, 255)
    assert src.offset is None


def test_new_source_resets_offset():
    doc, hist = photo_doc()
    src = source_at(doc, 10.5, 10.5)
    hist.push(stamp(doc, src, [(45.5, 20.5)]))
    src.set_point(doc, 0, 12.5, 12.5)
    assert src.offset is None


def test_stroke_does_not_sample_itself():
    doc, hist = photo_doc()
    src = source_at(doc, 25.5, 20.5)
    # Мазок з джерелом впритул: бере пікселі, якими вони були до мазка
    hist.push(stamp(doc, src, [(28.5, 20.5), (40.5, 20.5)]))
    px = doc.layers[0].pixels
    assert tuple(px[20, 40]) == (0, 0, 255, 255)       # з (37, 20) — синє, без повторів


def test_opacity_and_soft_edges():
    doc, hist = photo_doc()
    src = source_at(doc, 10.5, 30.5)
    hist.push(stamp(doc, src, [(45.5, 20.5)], size=6, hardness=1.0, opacity=0.5))
    r, g, b, a = doc.layers[0].pixels[20, 45]
    assert abs(int(r) - 128) <= 1 and abs(int(b) - 127) <= 1


def test_sample_current_layer_vs_all_layers():
    doc, hist = photo_doc()
    hist.push(lc.NewLayerCommand())                    # порожній «Шар 1»
    src = source_at(doc, 10.5, 30.5, layer=1)
    hist.push(stamp(doc, src, [(45.5, 20.5)], sample=cl.SAMPLE_CURRENT))
    assert doc.layers[1].pixels[20, 45, 3] == 0        # порожній шар — нічого
    src.offset = None
    hist.push(stamp(doc, src, [(45.5, 20.5)], sample=cl.SAMPLE_ALL))
    assert tuple(doc.layers[1].pixels[20, 45]) == (255, 0, 0, 255)
    src.offset = None
    hist.push(stamp(doc, src, [(45.5, 5.5)], sample=cl.SAMPLE_CURRENT_BELOW))
    assert tuple(doc.layers[1].pixels[5, 45]) == (255, 0, 0, 255)


def test_clone_from_other_document():
    doc, hist = photo_doc()
    other, _ = photo_doc()
    other.layers[0].pixels[:] = (0, 200, 0, 255)
    src = source_at(other, 5.5, 5.5)
    hist.push(stamp(doc, src, [(45.5, 20.5)]))
    assert tuple(doc.layers[0].pixels[20, 45]) == (0, 200, 0, 255)


def test_outside_source_paints_nothing():
    doc, hist = photo_doc()
    src = source_at(doc, 1.5, 1.5)
    command = stamp(doc, src, [(45.5, 20.5), (45.5, 35.5)])
    # Над точкою джерела (1.5, 1.5) − 3 пікселі — поза зображенням
    hist.push(command)
    assert tuple(doc.layers[0].pixels[17, 45]) == (0, 0, 255, 255)


def test_selection_limits_stamp():
    doc, hist = photo_doc()
    doc.selection = Selection.rect(44, 0, 16, 20, 60, 40)
    src = source_at(doc, 10.5, 10.5)
    image = cl.sample_image(src, cl.SAMPLE_CURRENT, doc, 0)
    stroke = cl.CloneStroke(doc, 0, BrushSettings(**HARD), src, (45.5, 20.5), True, image,
                            selection=doc.selection)
    stroke.dab_to(45.5, 20.5)
    hist.push(stroke.finish("Clone Stamp"))
    px = doc.layers[0].pixels
    assert tuple(px[19, 45]) == (255, 0, 0, 255) and tuple(px[20, 45]) == (0, 0, 255, 255)


def test_scale_half_makes_clone_smaller():
    doc, hist = photo_doc()
    doc.layers[0].pixels[:, :] = (0, 0, 255, 255)
    doc.layers[0].pixels[8:16, 8:16] = (255, 0, 0, 255)   # червоний квадрат 8×8
    src = source_at(doc, 12.0, 12.0)
    src.scale_w = src.scale_h = 0.5
    hist.push(stamp(doc, src, [(45.0, 25.0)], size=20, hardness=1.0))
    red = (doc.layers[0].pixels[15:36, 35:56, 0] > 128).sum()
    assert 10 <= red <= 22    # приблизно 4×4 замість 8×8


def test_angle_rotates_clone():
    doc, hist = photo_doc()
    doc.layers[0].pixels[:, :] = (0, 0, 255, 255)
    doc.layers[0].pixels[12, 12:20] = (255, 0, 0, 255)   # горизонтальна риска праворуч
    src = source_at(doc, 12.5, 12.5)
    src.angle = 90.0     # проти годинникової: риска піде вгору
    hist.push(stamp(doc, src, [(40.5, 25.5)], size=24, hardness=1.0))
    px = doc.layers[0].pixels
    assert px[20, 40, 0] > 200 and px[25, 45, 0] < 60


def test_clone_on_mask_uses_gray():
    doc, hist = photo_doc()
    hist.push(lc.NewLayerCommand())
    hist.push(mk.AddMaskCommand(mk.REVEAL_ALL))
    layer = doc.layers[1]
    layer.mask[:, :20] = 0
    src = source_at(doc, 5.5, 20.5, layer=1)
    image = cl.sample_image(src, cl.SAMPLE_CURRENT, doc, 1)
    stroke = mk.MaskStroke(doc, 1, (0, 0, 0), BrushSettings(**HARD), make_stroke=lambda proxy:
                           cl.CloneStroke(proxy, 0, BrushSettings(**HARD), src, (45.5, 20.5),
                                          True, cl.gray_image(image)))
    stroke.dab_to(45.5, 20.5)
    hist.push(stroke.finish("Clone Stamp"))
    assert layer.mask[20, 45] == 0 and layer.mask[20, 30] == 255


def test_history_name():
    doc, hist = photo_doc()
    src = source_at(doc, 10.5, 10.5)
    hist.push(stamp(doc, src, [(45.5, 20.5)]))
    assert hist.names()[-1] in ("Штамп", "Clone Stamp")
