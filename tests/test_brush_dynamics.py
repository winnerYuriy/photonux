"""Параметри палітри «Пензель»: форма відбитка, динаміка, розсіювання, прапорці."""

import numpy as np

from photonux.core.brush import BrushSettings, Dynamic, Stroke, brush_tip
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core import layer_commands as lc

RED = (255, 0, 0)


def layer_doc(w=120, h=60):
    doc = Document.new("A", w, h, Background.WHITE)
    History(doc, "Новий").push(lc.NewLayerCommand())
    return doc


def stroke(doc, points, color=RED, seed=1, background=(0, 0, 255), **settings):
    s = Stroke(doc, doc.active, color, BrushSettings(**settings), background_color=background,
               seed=seed)
    for p in points:
        s.dab_to(*p)
    return s


def alpha(doc):
    return doc.layers[doc.active].pixels[..., 3]


def test_roundness_and_angle_make_ellipse():
    flat = brush_tip(21, 1.0, roundness=0.3)
    # Широкий по горизонталі, вузький по вертикалі
    assert flat[10, 0:21].sum() > 2.5 * flat[0:21, 10].sum()
    upright = brush_tip(21, 1.0, angle=90, roundness=0.3)
    assert upright[0:21, 10].sum() > 2.5 * upright[10, 0:21].sum()


def test_flip_mirrors_angle():
    from photonux.core.brush import effective_angle
    assert effective_angle(BrushSettings(angle=30, flip_x=True)) == -30
    assert effective_angle(BrushSettings(angle=30, flip_x=True, flip_y=True)) == 30


def test_spacing_controls_number_of_dabs():
    doc = layer_doc()
    s = stroke(doc, [(10, 30), (110, 30)], size=10, spacing=1.0)
    assert s._count == 11           # 100 пікселів кроком 10 + перший відбиток
    doc = layer_doc()
    s = stroke(doc, [(10, 30), (110, 30)], size=10, spacing=0.1)
    assert s._count == 101


def test_spacing_off_dabs_only_at_mouse_points():
    doc = layer_doc()
    s = stroke(doc, [(10, 30), (60, 30), (110, 30)], size=10, spacing_on=False)
    assert s._count == 3


def test_size_fade_shrinks_stroke():
    doc = layer_doc()
    stroke(doc, [(5, 30), (115, 30)], size=20, shape_dynamics=True,
           size_dynamic=Dynamic(control="fade", steps=10))
    a = alpha(doc)
    assert a[:, 5].max() > 0 and a[20:40, 5].sum() > a[20:40, 50].sum()
    assert a[:, 100:].max() == 0    # після 10 відбитків розмір згас до нуля


def test_size_jitter_is_random_but_repeatable():
    def run(seed):
        doc = layer_doc()
        stroke(doc, [(10, 30), (110, 30)], size=20, seed=seed, shape_dynamics=True,
               size_dynamic=Dynamic(jitter=1.0))
        return alpha(doc).copy()
    assert np.array_equal(run(3), run(3))
    assert not np.array_equal(run(3), run(4))


def test_scattering_spreads_dabs():
    doc = layer_doc()
    stroke(doc, [(10, 30), (110, 30)], size=4, scattering=True, scatter=5.0, count=3)
    rows = np.nonzero(alpha(doc).max(axis=1))[0]
    assert rows.max() - rows.min() > 12   # без розсіювання — лише ~5 рядків


def test_color_dynamics_varies_color():
    doc = layer_doc()
    stroke(doc, [(10, 30), (110, 30)], size=10, spacing=1.0, color_dynamics=True,
           fg_bg_jitter=1.0)
    px = doc.layers[doc.active].pixels
    painted = px[alpha(doc) == 255][:, :3]
    assert len({tuple(c) for c in painted}) > 3
    assert painted[:, 2].max() > 100      # частина фарби — до фонового (синього)


def test_other_dynamics_flow_fade():
    doc = layer_doc()
    stroke(doc, [(5, 30), (115, 30)], size=10, other_dynamics=True,
           flow_dynamic=Dynamic(control="fade", steps=20))
    a = alpha(doc)
    assert a[30, 8] > a[30, 40] > a[30, 70]


def test_wet_edges_lighter_inside():
    doc = layer_doc()
    stroke(doc, [(10, 30), (110, 30)], size=20, wet_edges=True)
    a = alpha(doc)
    assert a[30, 60] < 140 and a[22, 60] > a[30, 60]


def test_noise_changes_soft_edges_only():
    doc = layer_doc()
    stroke(doc, [(60, 30)], size=30, hardness=0.5, noise=True)
    a = alpha(doc)
    assert a[30, 60] == 255
    ring = a[30, 72:76]
    doc2 = layer_doc()
    stroke(doc2, [(60, 30)], size=30, hardness=0.5)
    assert not np.array_equal(ring, alpha(doc2)[30, 72:76])


def test_airbrush_builds_up():
    doc = layer_doc()
    s = stroke(doc, [(60, 30)], size=20, flow=0.1)
    before = int(alpha(doc)[30, 60])
    for _ in range(10):
        s.airbrush_tick()
    assert int(alpha(doc)[30, 60]) > before + 50


def test_smoothing_reaches_last_point_on_finish():
    doc = layer_doc()
    s = stroke(doc, [(10, 10), (60, 50), (110, 10)], size=6, smoothing=True)
    assert alpha(doc)[10, 110] == 0       # остання частина ще не намальована
    s.finish("Пензель")
    assert alpha(doc)[10, 109] > 0
    # Крива згладжена: середня точка (60, 50) не досягнута
    assert alpha(doc)[48:53, 58:63].max() == 0


def test_settings_round_trip():
    s = BrushSettings(size=40, angle=15, size_dynamic=Dynamic(jitter=0.5), wet_edges=True)
    again = BrushSettings.from_dict(s.to_dict())
    assert again == s
    assert BrushSettings.from_dict({"size": 5, "unknown": 1}).size == 5


def test_copy_from_keeps_mode_opacity_flow():
    tool = BrushSettings(mode="multiply", opacity=0.5, flow=0.3)
    tool.copy_from(BrushSettings(size=99, hardness=0.0, opacity=1.0))
    assert tool.size == 99 and tool.hardness == 0.0
    assert tool.mode == "multiply" and tool.opacity == 0.5 and tool.flow == 0.3
