"""Градієнти (етап 12а): таблиця кольорів, середні точки, типи, дизеринг."""

import numpy as np
import pytest

from photonux.core import gradient as gr


def bw(smooth=0.0):
    g = gr.two_color("bw", (0, 0, 0), (255, 255, 255))
    g.smoothness = smooth
    return g


def test_edges_and_stops_exact():
    g = gr.Gradient("x", smoothness=1.0, colors=[
        gr.ColorStop(0.0, (255, 0, 0)), gr.ColorStop(0.5, (0, 255, 0)), gr.ColorStop(1.0, (0, 0, 255))],
        opacities=[gr.OpacityStop(0.0, 1.0), gr.OpacityStop(1.0, 1.0)])
    rgb, alpha = gr.table(g)
    assert np.allclose(rgb[0], (1, 0, 0))
    assert np.allclose(rgb[-1], (0, 0, 1))
    mid = round(0.5 * (gr.TABLE_SIZE - 1))
    assert np.allclose(rgb[mid], (0, 1, 0), atol=2e-3)
    assert np.allclose(alpha, 1.0)


def test_linear_without_smoothness():
    rgb, _ = gr.table(bw(0.0), size=101)
    assert np.allclose(rgb[:, 0], np.linspace(0, 1, 101), atol=1e-6)


def test_midpoint_puts_half_where_it_stands():
    g = bw(0.0)
    g.colors[0].midpoint = 0.25
    rgb, _ = gr.table(g, size=401)
    assert rgb[100, 0] == pytest.approx(0.5, abs=1e-6)


def test_smoothness_stays_inside_segment():
    g = gr.Gradient("x", smoothness=1.0, colors=[
        gr.ColorStop(0.0, (0, 0, 0)), gr.ColorStop(0.1, (255, 255, 255)), gr.ColorStop(1.0, (0, 0, 0))],
        opacities=[gr.OpacityStop(0.0, 1.0)])
    rgb, _ = gr.table(g)
    assert rgb.min() >= 0 and rgb.max() <= 1


def test_foreground_background_stops():
    g = gr.foreground_to_background()
    rgb, _ = gr.table(g, (10, 20, 30), (200, 100, 50))
    assert np.allclose(rgb[0] * 255, (10, 20, 30), atol=1e-3)
    assert np.allclose(rgb[-1] * 255, (200, 100, 50), atol=1e-3)
    assert g.uses_colors()


def test_opacity_stops():
    g = bw(0.0)
    g.opacities = [gr.OpacityStop(0.0, 1.0), gr.OpacityStop(1.0, 0.0)]
    _, alpha = gr.table(g, size=11)
    assert np.allclose(alpha, np.linspace(1, 0, 11))


def test_unsorted_stops():
    g = gr.Gradient("x", smoothness=0, colors=[gr.ColorStop(1.0, (255, 255, 255)),
                                               gr.ColorStop(0.0, (0, 0, 0))],
                    opacities=[gr.OpacityStop(0.0, 1.0)])
    rgb, _ = gr.table(g, size=3)
    assert np.allclose(rgb[:, 0], (0, 0.5, 1))


def test_reverse():
    rgb_t, a_t = gr.table(bw(0.0))
    rgb, _ = gr.lookup(rgb_t, a_t, np.array([0.0, 1.0]), reverse=True)
    assert np.allclose(rgb[:, 0], (1, 0))


def test_linear_positions():
    t = gr.positions(gr.LINEAR, (0, 0), (10, 0), 0, 0, 10, 2)
    assert np.allclose(t[0], (np.arange(10) + 0.5) / 10)
    assert np.allclose(t[0], t[1])


def test_reflected_radial_diamond_angle():
    t = gr.positions(gr.REFLECTED, (5, 0), (10, 0), 0, 0, 10, 1)[0]
    assert t[4] == pytest.approx(0.1) and t[5] == pytest.approx(0.1)
    r = gr.positions(gr.RADIAL, (5, 5), (10, 5), 0, 0, 10, 10)
    assert r[5, 5] == pytest.approx(np.hypot(0.5, 0.5) / 5)
    assert r[5, 9] == pytest.approx(r[9, 5])         # коло
    d = gr.positions(gr.DIAMOND, (5, 5), (10, 5), 0, 0, 10, 10)
    assert d[5, 7] == pytest.approx(d[7, 5])          # ромб: |x| + |y|
    assert d[7, 7] == pytest.approx((2.5 + 2.5) / 5)
    a = gr.positions(gr.ANGLE, (5, 5), (10, 5), 0, 0, 10, 10)
    assert a[5, 9] < 0.05                             # уздовж напрямку — початок
    # за годинниковою стрілкою на екрані: униз від центру — чверть
    assert a[9, 5] == pytest.approx(0.25, abs=0.03)


def test_positions_clamped():
    t = gr.positions(gr.LINEAR, (5, 0), (6, 0), 0, 0, 20, 1)
    assert t.min() == 0 and t.max() == 1


def test_dither_keeps_mean_and_is_stable():
    n = gr.dither_noise(0, 0, 256, 256)
    assert abs(float(n.mean())) < 0.01
    assert n.min() >= -0.5 and n.max() < 0.5
    assert np.array_equal(n[10:20, 30:40], gr.dither_noise(30, 10, 10, 10))


def test_render_dither_and_transparency():
    g = bw(0.0)
    g.opacities = [gr.OpacityStop(0.0, 0.0), gr.OpacityStop(1.0, 0.0)]
    t = gr.positions(gr.LINEAR, (0, 0), (100, 0), 0, 0, 100, 50)
    rgb, alpha = gr.render(g, t, 0, 0, dither=True, transparency=False)
    assert np.allclose(alpha, 1.0)
    plain, _ = gr.render(g, t, 0, 0)
    assert np.abs(rgb - plain).max() <= 0.5 / 255 + 1e-6
    _, alpha = gr.render(g, t, 0, 0)
    assert np.allclose(alpha, 0.0)


def test_frame_positions_linear_vertical():
    # кут 90°: знизу вгору, як «Накладання градієнта» за замовчуванням
    t = gr.frame_positions(gr.LINEAR, 90, 1.0, (0, 0, 10, 10), 0, 0, 10, 10)
    assert t[0, 0] > t[9, 0]
    assert np.allclose(t[:, 0], t[:, 9])
    assert t[9, 0] < 0.1 and t[0, 0] > 0.9


def test_frame_positions_radial_center():
    t = gr.frame_positions(gr.RADIAL, 90, 1.0, (0, 0, 20, 20), 0, 0, 20, 20)
    assert t[10, 10] < 0.1
    assert t[0, 10] == pytest.approx(t[10, 0], abs=1e-6)


def test_noise_deterministic_and_seed():
    n = gr.NoiseSettings(seed=5)
    g = gr.Gradient("n", kind=gr.NOISE, noise=n)
    a, _ = gr.table(g)
    b, _ = gr.table(g.copy())
    assert np.array_equal(a, b)
    g2 = g.copy()
    g2.noise.seed = 6
    c, _ = gr.table(g2)
    assert not np.array_equal(a, c)


def test_noise_limits_and_transparency():
    n = gr.NoiseSettings(minimum=(20, 0, 0, 0), maximum=(40, 0, 0, 100), transparency=False)
    rgb, alpha = gr.noise_table(n)
    assert rgb[:, 0].min() >= 0.2 - 1e-6 and rgb[:, 0].max() <= 0.4 + 1e-6
    assert np.allclose(rgb[:, 1:], 0)
    assert np.allclose(alpha, 1)
    n.transparency = True
    _, alpha = gr.noise_table(n)
    assert alpha.min() < 1


@pytest.mark.parametrize("model", [gr.MODEL_RGB, gr.MODEL_HSB, gr.MODEL_LAB])
def test_noise_models_and_restrict(model):
    n = gr.NoiseSettings(model=model, restrict=True, roughness=1.0)
    rgb, _ = gr.noise_table(n)
    assert rgb.min() >= 0 and rgb.max() <= 1
    mx, mn = rgb.max(axis=1), rgb.min(axis=1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-9), 0)
    assert sat.max() <= 0.8 + 1e-4


def test_dict_roundtrip():
    g = gr.foreground_to_background("FG")
    g.colors[0].midpoint = 0.3
    g.opacities[1].opacity = 0.25
    g.kind = gr.NOISE
    g.noise.model = gr.MODEL_LAB
    again = gr.Gradient.from_dict(g.to_dict())
    assert again == g


def test_grd_roundtrip(tmp_path):
    from photonux.core.gradient_presets import default_gradients
    from photonux.io import grd
    items = default_gradients()
    items[3].colors[1].midpoint = 0.3
    items[3].smoothness = 0.5
    noise = gr.Gradient("Noise", gr.NOISE, noise=gr.NoiseSettings(0.5, gr.MODEL_HSB, (10, 0, 0, 0),
                                                                    (90, 100, 50, 100), True, True, 42))
    noise.noise.roughness = 2048 / 4096
    items.append(noise)
    path = tmp_path / "set.grd"
    grd.save(path, items)
    assert path.read_bytes()[:6] == b"8BGR\x00\x05"
    again = grd.load(path)
    assert [g.name for g in again] == [g.name for g in items]
    for a, b in zip(again, items, strict=True):
        assert a.kind == b.kind
        if a.kind == gr.SOLID:
            assert a.smoothness == pytest.approx(b.smoothness)
            assert [(round(s.location, 3), s.color if s.kind == gr.USER else None, s.kind,
                     round(s.midpoint, 2)) for s in a.colors[:-1]] == \
                [(round(s.location, 3), s.color if s.kind == gr.USER else None, s.kind,
                  round(s.midpoint, 2)) for s in sorted(b.colors, key=lambda s: s.location)[:-1]]
            assert [round(s.opacity, 2) for s in a.opacities] == \
                [round(s.opacity, 2) for s in b.opacities]
        else:
            assert a.noise == b.noise


def test_grd_rejects_other_files(tmp_path):
    from photonux.io import grd
    path = tmp_path / "x.grd"
    path.write_bytes(b"8BGR\x00\x03" + b"\0" * 10)
    with pytest.raises(grd.GrdError):
        grd.load(path)
    path.write_bytes(b"nonsense")
    with pytest.raises(grd.GrdError):
        grd.load(path)


def test_library_json_and_ops():
    from photonux.core.gradient_presets import GradientLibrary
    lib = GradientLibrary()
    calls = []
    lib.add_listener(lambda: calls.append(1))
    n = len(lib.gradients)
    lib.add(gr.two_color("x", (1, 2, 3), (4, 5, 6)))
    lib.rename(n, "y")
    again = GradientLibrary.from_json(lib.to_json())
    assert again.gradients == lib.gradients
    lib.remove(n)
    lib.reset()
    assert len(lib.gradients) == n and len(calls) == 4
    assert lib.gradients[0].colors[0].kind == gr.FOREGROUND
