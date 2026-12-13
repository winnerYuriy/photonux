"""Відновлення (група J, етап 9а): мембрана, зшивання, відновлювальний пензель."""

import numpy as np

from photonux.core import heal as hl
from photonux.core.brush import BrushSettings
from photonux.core.clone import CloneSource
from photonux.core.document import Document


def test_membrane_fills_plane_exactly():
    """Рівняння Лапласа: площину, задану на межі, мембрана відтворює всередині."""
    ys, xs = np.mgrid[0:40, 0:50].astype(np.float32)
    plane = (3 * xs + 2 * ys + 7)[..., None]
    known = np.zeros((40, 50), bool)
    known[:2] = known[-2:] = True
    known[:, :2] = known[:, -2:] = True
    out = hl.membrane(np.where(known[..., None], plane, 0), known)
    assert np.abs(out - plane).max() < 0.5


def test_membrane_keeps_known_values():
    rng = np.random.default_rng(0)
    values = rng.random((30, 30, 3), dtype=np.float32) * 255
    known = rng.random((30, 30)) > 0.5
    out = hl.membrane(values, known)
    assert np.array_equal(out[known], values[known])


def test_heal_takes_texture_from_source_and_color_from_target():
    rng = np.random.default_rng(1)
    texture = rng.normal(0, 10, (60, 60, 3)).astype(np.float32)
    target = np.full((60, 60, 3), 80, np.float32)
    source = 200 + texture
    region = np.zeros((60, 60), bool)
    region[10:50, 10:50] = True
    out = hl.heal(target, source, region)
    inside = out[20:40, 20:40]
    assert abs(inside.mean() - 80) < 4                     # колір — з цілі
    detail = inside - inside.mean(axis=(0, 1))
    assert np.corrcoef(detail.ravel(), texture[20:40, 20:40].ravel())[0, 1] > 0.9
    assert np.array_equal(out[~region], target[~region])   # поза ділянкою без змін


def test_heal_has_no_seam():
    target = np.full((40, 40, 3), 50, np.float32)
    source = np.full((40, 40, 3), 220, np.float32)
    region = np.zeros((40, 40), bool)
    region[5:35, 5:35] = True
    out = hl.heal(target, source, region)
    assert np.abs(out - 50).max() < 1.5                     # однотонне на однотонному — зникає


def doc_with_spot():
    rng = np.random.default_rng(2)
    px = np.zeros((80, 120, 4), np.uint8)
    base = 120 + rng.integers(-15, 16, (80, 120, 1))
    px[..., :3] = np.clip(base, 0, 255)
    px[..., 3] = 255
    px[30:40, 80:90, :3] = (250, 20, 20)                    # пляма
    return Document.from_pixels("a.jpg", px)


def test_heal_stroke_removes_spot_and_keeps_outside():
    doc = doc_with_spot()
    before = doc.layers[0].pixels.copy()
    src = CloneSource()
    src.set_point(doc, 0, 25, 35)                         # чиста ділянка ліворуч
    brush = BrushSettings(size=24, hardness=1.0)
    stroke = hl.HealStroke(doc, 0, brush, src, (85, 35))
    stroke.dab_to(85, 35)
    command = stroke.finish("Heal")
    after = doc.layers[0].pixels
    spot = after[32:38, 82:88, :3].astype(int)
    assert np.abs(spot - 120).max() < 40                  # плями немає
    assert command is not None
    changed = np.any(after != before, axis=2)
    ys, xs = np.nonzero(changed)
    assert xs.min() >= 85 - 12 - hl.MARGIN and xs.max() <= 85 + 12 + hl.MARGIN


# --- точковий відновлювальний пензель ------------------------------------------------

def spot_stroke(doc, kind, x=85, y=35, size=20):
    brush = BrushSettings(size=size, hardness=1.0)
    stroke = hl.SpotHealStroke(doc, 0, brush, kind=kind)
    stroke.dab_to(x, y)
    return stroke.finish("Spot")


def test_spot_heal_proximity_removes_spot():
    doc = doc_with_spot()
    before = doc.layers[0].pixels.copy()
    command = spot_stroke(doc, hl.PROXIMITY)
    after = doc.layers[0].pixels
    assert command is not None
    assert np.abs(after[32:38, 82:88, :3].astype(int) - 120).max() < 40
    changed = np.any(after != before, axis=2)
    ys, xs = np.nonzero(changed)
    assert xs.min() >= 85 - 10 - hl.MARGIN and xs.max() <= 85 + 10 + hl.MARGIN


def test_spot_heal_texture_removes_spot():
    doc = doc_with_spot()
    spot_stroke(doc, hl.TEXTURE)
    spot = doc.layers[0].pixels[32:38, 82:88, :3].astype(int)
    assert np.abs(spot - 120).max() < 40


def test_spot_heal_content_aware_removes_spot():
    doc = doc_with_spot()
    before = doc.layers[0].pixels.copy()
    spot_stroke(doc, hl.CONTENT_AWARE)
    after = doc.layers[0].pixels
    assert np.abs(after[32:38, 82:88, :3].astype(int) - 120).max() < 40
    changed = np.any(after != before, axis=2)
    ys, xs = np.nonzero(changed)
    assert xs.min() >= 85 - 10 - hl.MARGIN and xs.max() <= 85 + 10 + hl.MARGIN


def test_spot_heal_undo_restores():
    doc = doc_with_spot()
    before = doc.layers[0].pixels.copy()
    command = spot_stroke(doc, hl.PROXIMITY)
    command.undo(doc)
    assert np.array_equal(doc.layers[0].pixels, before)


# --- латка -------------------------------------------------------------------------

def test_patch_source_mode_fixes_selected_area():
    doc = doc_with_spot()
    mask = np.zeros((doc.height, doc.width), np.float32)
    mask[28:42, 78:92] = 1.0
    command = hl.patch_command(doc, 0, mask, -50, 0, hl.PATCH_SOURCE, False)
    assert command is not None
    command.do(doc)
    spot = doc.layers[0].pixels[32:38, 82:88, :3].astype(int)
    assert np.abs(spot - 120).max() < 40


def test_patch_destination_mode_copies_to_new_place():
    doc = doc_with_spot()
    before = doc.layers[0].pixels.copy()
    mask = np.zeros((doc.height, doc.width), np.float32)
    mask[28:42, 78:92] = 1.0
    command = hl.patch_command(doc, 0, mask, -50, 0, hl.PATCH_DESTINATION, False)
    command.do(doc)
    px = doc.layers[0].pixels
    assert px[35, 35, 0] > 170 and px[35, 35, 1] < 110      # пляма тепер і там
    assert np.array_equal(px[30:40, 80:90], before[30:40, 80:90])   # оригінал лишився


# --- червоні очі -------------------------------------------------------------------

def red_eye_doc():
    px = np.zeros((60, 60, 4), np.uint8)
    px[..., :3] = (200, 170, 150)                           # шкіра
    px[..., 3] = 255
    ys, xs = np.mgrid[0:60, 0:60]
    iris = np.hypot(xs - 30, ys - 30) < 10
    px[iris, :3] = (90, 70, 60)
    pupil = np.hypot(xs - 30, ys - 30) < 5
    px[pupil, :3] = (220, 30, 30)                           # червона зіниця
    return Document.from_pixels("eye.jpg", px), pupil


def test_red_eye_darkens_red_pupil_only():
    doc, pupil = red_eye_doc()
    before = doc.layers[0].pixels.copy()
    command = hl.red_eye_command(doc, 0, 31, 29, pupil_size=50, darken=50)
    assert command is not None
    command.do(doc)
    px = doc.layers[0].pixels.astype(int)
    r, g = px[30, 30, 0], px[30, 30, 1]
    assert r < 90 and abs(r - g) < 30                       # не червоне й темне
    assert np.array_equal(px[0, 0], before[0, 0])           # шкіра без змін
    assert np.array_equal(px[30, 15], before[30, 15])       # райдужка без змін


def test_red_eye_without_red_does_nothing():
    doc, _ = red_eye_doc()
    assert hl.red_eye_command(doc, 0, 2, 2, pupil_size=50, darken=50) is None
