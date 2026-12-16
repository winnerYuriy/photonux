"""Тести інструментів тонування й фокусу (етап 13а): освітлювач, затемнювач,
губка, розмиття, різкість, палець. Без інтерфейсу."""

import numpy as np
import pytest

from photonux.core import retouch as rt
from photonux.core.brush import BrushSettings
from photonux.core.document import Document
from photonux.core.layer import Layer
from photonux.core.selection import Selection


# --- формули освітлювача й затемнювача ---------------------------------------

def _rgb(*values):
    return np.array([values], np.float32)


def test_tone_curve_keeps_black_and_white_for_midtones():
    for burn in (False, True):
        v = rt.tone_curve(np.array([0.0, 1.0], np.float32), 0.5, rt.MIDTONES, burn)
        assert np.allclose(v, [0.0, 1.0])


def test_dodge_lightens_and_burn_darkens_midtones():
    gray = np.array([0.5], np.float32)
    assert rt.tone_curve(gray, 0.5, rt.MIDTONES, burn=False)[0] > 0.5
    assert rt.tone_curve(gray, 0.5, rt.MIDTONES, burn=True)[0] < 0.5


def test_ranges_touch_their_own_tones_most():
    dark, light = np.array([0.15], np.float32), np.array([0.85], np.float32)
    shadows = rt.tone_curve(dark, 0.5, rt.SHADOWS, False)[0] - 0.15
    highlights_on_dark = rt.tone_curve(dark, 0.5, rt.HIGHLIGHTS, False)[0] - 0.15
    assert shadows > highlights_on_dark
    burn_hi = 0.85 - rt.tone_curve(light, 0.5, rt.HIGHLIGHTS, True)[0]
    burn_sh = 0.85 - rt.tone_curve(light, 0.5, rt.SHADOWS, True)[0]
    assert burn_hi > burn_sh


def test_exposure_zero_changes_nothing():
    rgb = _rgb(0.2, 0.5, 0.8)
    for burn in (False, True):
        out = rt.dodge_burn(rgb, 0.0, rt.MIDTONES, burn, protect_tones=True)
        assert np.allclose(out, rgb)


def test_protect_tones_keeps_hue():
    rgb = _rgb(0.6, 0.3, 0.2)
    out = rt.dodge_burn(rgb, 0.5, rt.MIDTONES, False, protect_tones=True)[0]
    ratio_in = (0.3 - 0.2) / (0.6 - 0.2)
    ratio_out = (out[1] - out[2]) / (out[0] - out[2])
    assert abs(ratio_in - ratio_out) < 0.02
    assert out.max() <= 1.0 and out.min() >= 0.0


def test_protect_tones_never_clips_out_of_range():
    rgb = _rgb(1.0, 0.9, 0.1)
    out = rt.dodge_burn(rgb, 1.0, rt.HIGHLIGHTS, False, protect_tones=True)
    assert out.max() <= 1.0 + 1e-6 and out.min() >= -1e-6


# --- формули губки ------------------------------------------------------------

def test_sponge_on_gray_does_nothing():
    gray = _rgb(0.4, 0.4, 0.4)
    for saturate in (False, True):
        for vibrance in (False, True):
            out = rt.sponge_rgb(gray, np.ones(1, np.float32), 0.25, saturate, vibrance)
            assert np.allclose(out, gray)


def _chroma(c):
    return c.max() - c.min()


def test_sponge_desaturate_and_saturate():
    rgb = _rgb(0.6, 0.4, 0.3)
    for vibrance in (False, True):
        less = rt.sponge_rgb(rgb, np.full(1, 0.5, np.float32), 0.25, False, vibrance)[0]
        more = rt.sponge_rgb(rgb, np.full(1, 0.5, np.float32), 0.25, True, vibrance)[0]
        assert _chroma(less) < _chroma(rgb[0]) < _chroma(more)
        assert more.max() <= 1.0 and more.min() >= 0.0


def test_sponge_saturate_does_not_leave_range():
    rgb = _rgb(0.95, 0.5, 0.05)
    out = rt.sponge_rgb(rgb, np.ones(1, np.float32), 0.25, True, False)
    assert out.max() <= 1.0 + 1e-6 and out.min() >= -1e-6


def test_sponge_zero_coverage_does_nothing():
    rgb = _rgb(0.6, 0.4, 0.3)
    out = rt.sponge_rgb(rgb, np.zeros(1, np.float32), 0.25, True, True)
    assert np.allclose(out, rgb)


def test_gray_sponge_on_mask_moves_toward_middle_gray_when_desaturating():
    v = np.array([0.1, 0.9], np.float32)
    out = rt.sponge_gray(v, np.full(2, 0.5, np.float32), saturate=False)
    assert out[0] > 0.1 and out[1] < 0.9


# --- мазки ---------------------------------------------------------------------

def _doc(color=(128, 128, 128), size=64, background=True):
    doc = Document("t", size, size)
    pixels = np.zeros((size, size, 4), np.uint8)
    pixels[..., :3] = color
    pixels[..., 3] = 255
    doc.layers.append(Layer("Фон" if background else "Шар", pixels, is_background=background))
    doc.active = 0
    return doc


def _brush(size=21, hardness=1.0):
    return BrushSettings(size=size, hardness=hardness)


def _stroke(doc, kind, options=None, brush=None, selection=None, points=((32, 32),)):
    stroke = rt.RetouchStroke(doc, 0, brush or _brush(), kind,
                              options or rt.RetouchOptions(), selection=selection)
    for x, y in points:
        stroke.dab_to(x, y)
    return stroke


def test_dodge_stroke_lightens_only_under_brush():
    doc = _doc()
    stroke = _stroke(doc, rt.DODGE)
    px = doc.layers[0].pixels
    assert px[32, 32, 0] > 128
    assert px[2, 2, 0] == 128
    command = stroke.finish("Dodge Tool")
    assert command is not None


def test_dodge_does_not_burn_through_on_repeated_dabs_in_one_stroke():
    """Освітлювач рахує піксель від стану перед мазком: повторні проходи в межах
    мазка не підсилюють ефект понад «Експонування» (без «Аерографа»)."""
    one = _doc()
    _stroke(one, rt.DODGE)
    many = _doc()
    _stroke(many, rt.DODGE, points=[(32, 32), (33, 32), (32, 32), (31, 32), (32, 32)])
    assert abs(int(one.layers[0].pixels[32, 32, 0]) - int(many.layers[0].pixels[32, 32, 0])) <= 1


def test_burn_darkens_and_keeps_alpha():
    doc = _doc(background=False)
    doc.layers[0].pixels[..., 3] = 200
    _stroke(doc, rt.BURN)
    px = doc.layers[0].pixels
    assert px[32, 32, 0] < 128
    assert px[32, 32, 3] == 200


def test_undo_restores_pixels():
    doc = _doc()
    before = doc.layers[0].pixels.copy()
    stroke = _stroke(doc, rt.DODGE)
    command = stroke.finish("Dodge Tool")
    command.undo(doc)
    assert np.array_equal(doc.layers[0].pixels, before)


def test_selection_limits_the_stroke():
    doc = _doc()
    mask = np.zeros((64, 64), np.uint8)
    mask[:, :32] = 255
    selection = Selection(0, 0, mask, (64, 64))
    _stroke(doc, rt.DODGE, selection=selection)
    px = doc.layers[0].pixels
    assert px[32, 28, 0] > 128
    assert px[32, 36, 0] == 128


def test_sponge_stroke_desaturates():
    doc = _doc(color=(200, 100, 60))
    _stroke(doc, rt.SPONGE, rt.RetouchOptions(sponge_mode=rt.DESATURATE),
            brush=BrushSettings(size=21, flow=0.5))
    r, g, b = (int(v) for v in doc.layers[0].pixels[32, 32, :3])
    assert max(r, g, b) - min(r, g, b) < 140


def test_blur_and_sharpen_do_nothing_on_flat_color():
    for kind in (rt.BLUR, rt.SHARPEN, rt.SMUDGE):
        doc = _doc(color=(90, 140, 200))
        before = doc.layers[0].pixels.copy()
        _stroke(doc, kind, points=[(20, 32), (44, 32)])
        assert np.abs(doc.layers[0].pixels.astype(int) - before).max() <= 1, kind


def _edge_doc():
    doc = _doc()
    doc.layers[0].pixels[:, :32, :3] = 40
    doc.layers[0].pixels[:, 32:, :3] = 220
    return doc


def test_blur_softens_an_edge_and_sharpen_strengthens_it():
    blurred = _edge_doc()
    _stroke(blurred, rt.BLUR, rt.RetouchOptions(strength=1.0), points=[(32, 20), (32, 44)])
    row = blurred.layers[0].pixels[32, :, 0].astype(int)
    assert 40 < row[31] < 220 and 40 < row[32] < 220

    sharp = _edge_doc()
    _stroke(sharp, rt.SHARPEN, rt.RetouchOptions(strength=1.0, protect_detail=False),
            points=[(32, 20), (32, 44)])
    row = sharp.layers[0].pixels[32, :, 0].astype(int)
    assert row[31] < 40 and row[32] > 220


def test_protect_detail_limits_sharpening():
    plain = _edge_doc()
    _stroke(plain, rt.SHARPEN, rt.RetouchOptions(strength=1.0, protect_detail=False),
            points=[(32, 20), (32, 44)])
    protected = _edge_doc()
    _stroke(protected, rt.SHARPEN, rt.RetouchOptions(strength=1.0, protect_detail=True),
            points=[(32, 20), (32, 44)])
    jump_plain = 40 - int(plain.layers[0].pixels[32, 31, 0])
    jump_protected = 40 - int(protected.layers[0].pixels[32, 31, 0])
    assert 0 <= jump_protected < jump_plain


def test_zero_strength_changes_nothing():
    for kind in (rt.BLUR, rt.SHARPEN, rt.SMUDGE):
        doc = _edge_doc()
        before = doc.layers[0].pixels.copy()
        _stroke(doc, kind, rt.RetouchOptions(strength=0.0), points=[(32, 20), (32, 44)])
        assert np.array_equal(doc.layers[0].pixels, before), kind


def test_smudge_drags_color_along_the_stroke():
    doc = _edge_doc()
    _stroke(doc, rt.SMUDGE, rt.RetouchOptions(strength=0.9),
            points=[(20, 32), (26, 32), (32, 32), (38, 32), (44, 32)])
    # Темна фарба з лівої половини затягнута на світлу праву
    assert doc.layers[0].pixels[32, 38, 0] < 200


def test_finger_painting_starts_with_foreground_color():
    doc = _doc(color=(255, 255, 255))
    _stroke(doc, rt.SMUDGE, rt.RetouchOptions(strength=0.9, finger_painting=True,
                                              foreground=(255, 0, 0)),
            points=[(20, 32), (24, 32)])
    r, g, b = (int(v) for v in doc.layers[0].pixels[32, 20, :3])
    assert r > 200 and g < 200 and b < 200


def test_luminosity_mode_keeps_color():
    doc = _doc(color=(200, 60, 60))
    doc.layers[0].pixels[:, 32:, :3] = (60, 60, 200)
    brush = BrushSettings(size=21, mode="color")
    before = doc.layers[0].pixels.copy()
    _stroke(doc, rt.BLUR, rt.RetouchOptions(strength=1.0), brush=brush,
            points=[(32, 20), (32, 44)])
    # Режим «Колір» міняє лише колір, яскравість лишається від початкового пікселя
    def luma(p):
        p = p.astype(np.float32)
        return 0.3 * p[..., 0] + 0.59 * p[..., 1] + 0.11 * p[..., 2]
    diff = np.abs(luma(doc.layers[0].pixels[32, 28:36]) - luma(before[32, 28:36]))
    assert diff.max() <= 3


def test_blur_on_transparent_layer_keeps_locked_alpha():
    doc = _doc(background=False)
    layer = doc.layers[0]
    layer.pixels[:, :32, 3] = 0
    layer.lock_transparency = True
    _stroke(doc, rt.BLUR, rt.RetouchOptions(strength=1.0), points=[(32, 20), (32, 44)])
    assert np.array_equal(layer.pixels[:, :32, 3], np.zeros((64, 32), np.uint8))


def test_blur_spreads_alpha_on_unlocked_layer():
    doc = _doc(background=False)
    layer = doc.layers[0]
    layer.pixels[:, :32, 3] = 0
    _stroke(doc, rt.BLUR, rt.RetouchOptions(strength=1.0), points=[(32, 20), (32, 44)])
    assert 0 < layer.pixels[32, 31, 3] < 255


def test_sample_all_layers_blurs_the_merged_image_onto_empty_layer():
    doc = _edge_doc()
    doc.layers.append(Layer("Шар 1", np.zeros((64, 64, 4), np.uint8)))
    doc.active = 1
    stroke = rt.RetouchStroke(doc, 1, _brush(), rt.BLUR,
                              rt.RetouchOptions(strength=1.0, sample_all=True))
    for x, y in [(32, 20), (32, 44)]:
        stroke.dab_to(x, y)
    top = doc.layers[1].pixels
    assert top[32, 32, 3] > 0
    assert 40 < top[32, 31, 0] < 220
    # Нижній шар не змінився
    assert doc.layers[0].pixels[32, 31, 0] == 40


@pytest.mark.parametrize("kind", [rt.DODGE, rt.BURN, rt.SPONGE, rt.BLUR, rt.SHARPEN,
                                  rt.SMUDGE])
def test_every_tool_has_history_name(kind):
    assert rt.STEP_NAMES[kind]


def test_alt_partner_swaps_dodge_burn_and_blur_sharpen():
    assert rt.alt_partner(rt.DODGE) == rt.BURN
    assert rt.alt_partner(rt.BURN) == rt.DODGE
    assert rt.alt_partner(rt.BLUR) == rt.SHARPEN
    assert rt.alt_partner(rt.SHARPEN) == rt.BLUR
    assert rt.alt_partner(rt.SPONGE) == rt.SPONGE
    assert rt.alt_partner(rt.SMUDGE) == rt.SMUDGE


# --- спільне ядро освітлювача, затемнювача й губки (швидкість без зміни результату) ---

def _texture_doc(size=160, alpha=None, seed=3):
    rng = np.random.default_rng(seed)
    pixels = np.empty((size, size, 4), np.uint8)
    pixels[..., :3] = rng.integers(0, 256, (size, size, 3), dtype=np.uint8)
    pixels[..., 3] = 255 if alpha is None else alpha
    doc = Document("t", size, size)
    doc.layers.append(Layer("Шар", pixels, is_background=False))
    doc.active = 0
    return doc


_TEXTURE_PATH = [(30 + 12 * i, 40 + 7 * i) for i in range(9)]


def test_channel_min_max_and_clamp_match_numpy():
    rgb = np.random.default_rng(1).random((50, 7, 3), dtype=np.float32) * 3 - 1
    assert np.array_equal(rt._channel_min(rgb), rgb.min(axis=-1))
    assert np.array_equal(rt._channel_max(rgb), rgb.max(axis=-1))
    assert np.array_equal(rt._clamp(rgb, 0.0, 1.0), np.clip(rgb, 0.0, 1.0))
    every = np.arange(256, dtype=np.uint8)
    assert np.array_equal(rt._to_straight(every), every.astype(np.float32) / 255.0)


@pytest.mark.parametrize("kind", [rt.DODGE, rt.BURN])
@pytest.mark.parametrize("tone_range", [rt.SHADOWS, rt.MIDTONES, rt.HIGHLIGHTS])
@pytest.mark.parametrize("protect", [True, False])
def test_dodge_burn_stroke_equals_mixing_the_full_effect_by_coverage(kind, tone_range, protect):
    """Відбиток змінює лише свої пікселі, а повний ефект береться з кешу, — але
    результат такий самий, як перерахунок усього зображення з покриття мазка."""
    doc = _texture_doc()
    options = rt.RetouchOptions(tone_range=tone_range, protect_tones=protect, exposure=0.7)
    stroke = _stroke(doc, kind, options, BrushSettings(size=45, hardness=0.4),
                     points=_TEXTURE_PATH)
    rgb = stroke.original[..., :3].astype(np.float32) / 255.0
    full = rt.dodge_burn(rgb, 0.7, tone_range, kind == rt.BURN, protect)
    k = stroke.coverage[..., None]
    expected = np.clip(np.rint((rgb + (full - rgb) * k) * 255.0), 0, 255).astype(np.uint8)
    px = doc.layers[0].pixels
    assert np.array_equal(px[..., :3], expected)
    assert np.array_equal(px[..., 3], stroke.original[..., 3])


def _parallel(monkeypatch, on: bool):
    monkeypatch.setattr(rt, "_pool", None)
    monkeypatch.setattr(rt, "_WORKERS", 4 if on else 1)
    monkeypatch.setattr(rt, "PARALLEL_MIN_PIXELS", 1 if on else 10 ** 9)
    monkeypatch.setattr(rt, "PARALLEL_MIN_ROWS", 1 if on else 10 ** 9)


@pytest.mark.parametrize("kind", [rt.DODGE, rt.BURN, rt.SPONGE])
def test_toning_in_threads_gives_the_same_pixels(monkeypatch, kind):
    results = []
    for on in (False, True):
        _parallel(monkeypatch, on)
        doc = _texture_doc(alpha=200)
        _stroke(doc, kind, rt.RetouchOptions(sponge_mode=rt.SATURATE),
                BrushSettings(size=90, hardness=0.3, flow=0.6), points=_TEXTURE_PATH)
        results.append(doc.layers[0].pixels.copy())
    assert np.array_equal(results[0], results[1])
    assert rt._pool is not None   # другий прохід справді йшов у потоках


def test_full_effect_is_computed_once_per_tile(monkeypatch):
    """Відбитки на тому самому місці не рахують повний ефект знову."""
    computed = []
    original = rt.RetouchStroke._full_effect

    def spy(self, rgb):
        computed.append(rgb.shape[0] * rgb.shape[1])
        return original(self, rgb)

    monkeypatch.setattr(rt.RetouchStroke, "_full_effect", spy)
    doc = _doc()
    stroke = _stroke(doc, rt.DODGE, points=[(32, 32)] * 10)
    assert stroke._count == 10
    assert sum(computed) == 64 * 64   # одна плитка, один раз
    assert doc.layers[0].pixels[32, 32, 0] > 128


def test_sponge_touches_only_the_brush_and_keeps_alpha():
    rng = np.random.default_rng(4)
    alpha = rng.integers(0, 256, (160, 160), dtype=np.uint8)
    doc = _texture_doc(alpha=alpha)
    before = doc.layers[0].pixels.copy()
    stroke = rt.RetouchStroke(doc, 0, BrushSettings(size=45, hardness=0.4, flow=0.5),
                              rt.SPONGE, rt.RetouchOptions())
    covered = np.zeros((160, 160), bool)
    for x, y in _TEXTURE_PATH:
        stroke.dab_to(x, y)
    for x, y in _TEXTURE_PATH:   # де пензель не міг дістати: далі за радіус від кожної точки
        yy, xx = np.ogrid[:160, :160]
        covered |= (xx + 0.5 - x) ** 2 + (yy + 0.5 - y) ** 2 < (45 / 2 + 1) ** 2
    px = doc.layers[0].pixels
    assert np.array_equal(px[..., 3], before[..., 3])
    assert np.array_equal(px[~covered], before[~covered])
    assert not np.array_equal(px[covered], before[covered])


def test_finish_frees_the_stroke_caches():
    doc = _doc()
    stroke = _stroke(doc, rt.BURN)
    assert stroke.finish("Burn Tool") is not None
    assert stroke._tiles is None


def test_tile_cache_stays_within_its_limit_and_gives_the_same_pixels(monkeypatch):
    """Викинуті плитки рахуються знову, тож обмеження пам'яті не змінює результат."""
    results = []
    for limit in (10 ** 9, 1):
        monkeypatch.setattr(rt, "TILE_CACHE_BYTES", limit)
        monkeypatch.setattr(rt, "TILE", 32)
        doc = _texture_doc()
        stroke = _stroke(doc, rt.DODGE, brush=BrushSettings(size=45, hardness=0.4),
                         points=_TEXTURE_PATH + _TEXTURE_PATH[::-1])
        results.append(doc.layers[0].pixels.copy())
        if limit == 1:
            # Лишаються тільки плитки останнього відбитка (45 px — не більше 3 × 3)
            assert len(stroke._tiles) <= 9
    assert np.array_equal(results[0], results[1])
