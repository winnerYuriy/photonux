"""Тести пензля, олівця й гумки (без інтерфейсу)."""

import numpy as np
import pytest

from photonux.core.brush import BrushSettings, Stroke, brush_tip
from photonux.core.document import Background, Document
from photonux.core.history import History

RED = (255, 0, 0)


def layer_doc(w=40, h=20):
    """Документ: білий «Фон» + прозорий «Шар 1» (вибраний)."""
    from photonux.core import layer_commands as lc
    doc = Document.new("A", w, h, Background.WHITE)
    hist = History(doc, "Новий")
    hist.push(lc.NewLayerCommand())
    return doc, hist


def paint(doc, points, color=RED, erase=False, **settings):
    stroke = Stroke(doc, doc.active, color, BrushSettings(**settings), erase=erase)
    for x, y in points:
        stroke.dab_to(x, y)
    return stroke


def test_hard_tip_is_full_inside_and_empty_outside():
    tip = brush_tip(9, 1.0)
    assert tip.shape == (9, 9)
    assert tip[4, 4] == pytest.approx(1.0)
    assert tip[0, 0] == 0.0


def test_soft_tip_falls_off():
    tip = brush_tip(21, 0.0)
    assert tip[10, 10] == pytest.approx(1.0, abs=0.02)
    assert 0 < tip[10, 15] < tip[10, 12] < 1


def test_pencil_tip_has_no_soft_edge():
    tip = brush_tip(9, 1.0, pencil=True)
    assert set(np.unique(tip)) <= {0.0, 1.0}


def test_single_dab_paints_color():
    doc, _ = layer_doc()
    paint(doc, [(10, 10)], size=5)
    assert tuple(doc.layers[1].pixels[10, 10]) == (255, 0, 0, 255)
    assert doc.layers[1].pixels[10, 16, 3] == 0


def test_opacity_caps_overlapping_dabs_in_one_stroke():
    doc, _ = layer_doc()
    paint(doc, [(10, 10), (10, 10), (10, 10)], size=5, opacity=0.5)
    assert doc.layers[1].pixels[10, 10, 3] == pytest.approx(128, abs=1)


def test_flow_accumulates_up_to_opacity():
    doc, _ = layer_doc()
    stroke = paint(doc, [(10, 10)], size=5, flow=0.5)
    one = doc.layers[1].pixels[10, 10, 3]
    stroke.dab_to(10, 10)
    two = doc.layers[1].pixels[10, 10, 3]
    assert one == pytest.approx(128, abs=1)
    assert two == pytest.approx(191, abs=1)


def test_line_between_points_is_continuous():
    doc, _ = layer_doc()
    paint(doc, [(5, 10), (35, 10)], size=3)
    assert (doc.layers[1].pixels[10, 5:36, 3] == 255).all()


def test_lock_transparency_paints_only_existing_pixels():
    doc, _ = layer_doc()
    layer = doc.layers[1]
    layer.pixels[:, :20] = (0, 0, 255, 255)
    layer.lock_transparency = True
    paint(doc, [(15, 10), (25, 10)], size=5)
    assert tuple(layer.pixels[10, 15]) == (255, 0, 0, 255)
    assert layer.pixels[10, 25, 3] == 0


def test_eraser_makes_transparent():
    doc, _ = layer_doc()
    doc.layers[1].pixels[:] = (0, 0, 255, 255)
    paint(doc, [(10, 10)], erase=True, size=5)
    assert doc.layers[1].pixels[10, 10, 3] == 0


def test_eraser_on_background_paints_background_color():
    doc = Document.new("A", 20, 20, Background.WHITE)
    doc.layers[0].pixels[:] = (0, 0, 0, 255)
    stroke = Stroke(doc, 0, (9, 9, 9), BrushSettings(size=5), erase=True,
                    background_color=(0, 200, 0))
    stroke.dab_to(10, 10)
    assert tuple(doc.layers[0].pixels[10, 10]) == (0, 200, 0, 255)


def test_multiply_mode_brush():
    doc = Document.new("A", 20, 20, (128, 128, 128))
    stroke = Stroke(doc, 0, (128, 255, 255), BrushSettings(size=5, mode="multiply"))
    stroke.dab_to(10, 10)
    assert tuple(doc.layers[0].pixels[10, 10]) == (64, 128, 128, 255)


def test_finish_gives_patch_command_and_undo_restores():
    doc, hist = layer_doc()
    stroke = paint(doc, [(5, 5), (30, 12)], size=7)
    command = stroke.finish("Пензель")
    hist.push(command)
    assert doc.layers[1].pixels[12, 30, 3] == 255
    assert command.memory_bytes() < 2 * doc.layers[1].pixels.nbytes  # лише змінений прямокутник
    hist.undo()
    assert (doc.layers[1].pixels[..., 3] == 0).all()
    hist.redo()
    assert doc.layers[1].pixels[12, 30, 3] == 255


def test_empty_stroke_gives_no_command():
    doc, _ = layer_doc()
    stroke = Stroke(doc, 1, RED, BrushSettings())
    assert stroke.finish("Пензель") is None


def test_dab_outside_document_is_clipped():
    doc, _ = layer_doc()
    paint(doc, [(-50, -50), (0, 0)], size=9)
    assert doc.layers[1].pixels[0, 0, 3] == 255


def test_changed_rect_reported_for_redraw():
    doc, _ = layer_doc()
    stroke = Stroke(doc, 1, RED, BrushSettings(size=5))
    rect = stroke.dab_to(10, 10)
    x, y, w, h = rect
    assert x <= 8 and y <= 8 and x + w >= 13 and y + h >= 13


def test_cannot_paint_locked_or_hidden_layer():
    doc, _ = layer_doc()
    doc.layers[1].lock_all = True
    assert Stroke.blocked_reason(doc, 1) == "locked"
    doc.layers[1].lock_all = False
    doc.layers[1].visible = False
    assert Stroke.blocked_reason(doc, 1) == "hidden"
    doc.layers[1].visible = True
    assert Stroke.blocked_reason(doc, 1) is None


def test_behind_mode_paints_only_transparent_places():
    doc, _ = layer_doc()
    layer = doc.layers[1]
    layer.pixels[:, :20] = (0, 0, 255, 255)
    paint(doc, [(15, 10), (25, 10)], size=5, mode="behind")
    assert tuple(layer.pixels[10, 15]) == (0, 0, 255, 255)
    assert tuple(layer.pixels[10, 25]) == (255, 0, 0, 255)


def test_clear_mode_erases():
    doc, _ = layer_doc()
    doc.layers[1].pixels[:] = (0, 0, 255, 255)
    paint(doc, [(10, 10)], size=5, mode="clear")
    assert doc.layers[1].pixels[10, 10, 3] == 0


def test_pencil_tool_in_brush_group():
    from photonux.core.tools import ToolBox
    box = ToolBox()
    box.handle_key("B")
    box.handle_key("B", shift=True)
    assert box.current.id == "pencil"


def test_brush_paints_only_inside_selection():
    from photonux.core.selection import Selection
    doc, _ = layer_doc()
    sel = Selection.rect(0, 0, 20, 20, 40, 20)
    stroke = Stroke(doc, 1, RED, BrushSettings(size=5), selection=sel)
    stroke.dab_to(5, 10)
    stroke.dab_to(35, 10)
    assert doc.layers[1].pixels[10, 15, 3] == 255
    assert doc.layers[1].pixels[10, 25, 3] == 0
