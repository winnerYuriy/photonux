"""Тести «Яскравість/контраст», «Відтінок/насиченість» і простих корекцій (ядро)."""

import numpy as np
import pytest

from photonux.core import adjust as aj
from photonux.core import hue_sat as hs
from photonux.core.document import Document
from photonux.core.history import History


def solid(color, w=8, h=4):
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., :3] = color
    rgba[..., 3] = 255
    return rgba


# --- яскравість/контраст ----------------------------------------------------------

def test_brightness_contrast_identity():
    assert (aj.brightness_contrast_lut(0, 0, False) == np.arange(256)).all()
    assert (aj.brightness_contrast_lut(0, 0, True) == np.arange(256)).all()


def test_brightness_keeps_black_and_white_in_new_mode():
    lut = aj.brightness_contrast_lut(80, 0, False)
    assert lut[0] == 0 and lut[255] == 255 and lut[128] > 150
    lut = aj.brightness_contrast_lut(-80, 0, False)
    assert lut[0] == 0 and lut[255] == 255 and lut[128] < 105


def test_legacy_brightness_shifts_and_clips():
    lut = aj.brightness_contrast_lut(50, 0, True)
    assert lut[0] == 50 and lut[255] == 255 and lut[100] == 150


def test_contrast():
    lut = aj.brightness_contrast_lut(0, 60, False)
    assert lut[64] < 64 and lut[192] > 192 and lut[0] == 0 and lut[255] == 255
    # Як в еталоні: менший контраст стискає середні тони, чорне й біле лишаються
    lut = aj.brightness_contrast_lut(0, -50, False)
    assert lut[64] > 64 and lut[192] < 192 and lut[0] == 0 and lut[255] == 255
    lut = aj.brightness_contrast_lut(0, 100, True)
    assert lut[100] == 0 and lut[160] == 255


# --- прості корекції --------------------------------------------------------------

def test_invert_lut():
    assert (aj.invert_luts()[1] == 255 - np.arange(256)).all()


def test_desaturate():
    px = solid((200, 100, 50))
    out = aj.desaturate(px)
    assert out[0, 0, 0] == out[0, 0, 1] == out[0, 0, 2] == 125   # (max + min) / 2
    assert out[0, 0, 3] == 255


def test_auto_commands():
    rgba = np.zeros((10, 100, 4), np.uint8)
    rgba[..., 0] = np.linspace(50, 150, 100).astype(np.uint8)
    rgba[..., 1] = np.linspace(40, 200, 100).astype(np.uint8)
    rgba[..., 2] = 120
    rgba[..., 3] = 255
    doc = Document.from_pixels("a.jpg", rgba)
    hist = History(doc, "Open")
    hist.push(aj.auto_command(doc, aj.AUTO_TONE))
    px = doc.layers[0].pixels
    assert px[0, 0, 0] < 5 and px[0, 99, 0] > 250
    assert hist.names()[-1] == "Auto Tone" or hist.names()[-1] == "Автотон"


# --- відтінок/насиченість -------------------------------------------------------

def test_rgb_hsl_round_trip():
    rng = np.random.default_rng(0)
    rgb = rng.random((50, 3)).astype(np.float32)
    h, s, l = hs.rgb_to_hsl(rgb)
    back = hs.hsl_to_rgb(h, s, l)
    assert np.abs(back - rgb).max() < 1e-4


def test_identity():
    px = solid((200, 100, 50))
    assert hs.HueSaturation().is_identity()
    assert (hs.apply(px, hs.HueSaturation()) == px).all()


def test_master_hue_shift():
    hsat = hs.HueSaturation()
    hsat.master.hue = 120
    out = hs.apply(solid((255, 0, 0)), hsat)
    assert tuple(out[0, 0, :3]) == (0, 255, 0)


def test_saturation_and_lightness():
    hsat = hs.HueSaturation()
    hsat.master.saturation = -100
    out = hs.apply(solid((200, 100, 50)), hsat)
    assert out[0, 0, 0] == out[0, 0, 1] == out[0, 0, 2]
    hsat = hs.HueSaturation()
    hsat.master.lightness = 100
    assert tuple(hs.apply(solid((200, 100, 50)), hsat)[0, 0, :3]) == (255, 255, 255)
    hsat.master.lightness = -100
    assert tuple(hs.apply(solid((200, 100, 50)), hsat)[0, 0, :3]) == (0, 0, 0)
    hsat.master.lightness = 50
    assert hs.apply(solid((0, 0, 0)), hsat)[0, 0, 0] in (127, 128)


def test_range_only_affects_its_hues():
    hsat = hs.HueSaturation()
    hsat.ranges[hs.REDS].saturation = -100
    red = hs.apply(solid((220, 30, 30)), hsat)
    blue = hs.apply(solid((30, 30, 220)), hsat)
    assert red[0, 0, 0] == red[0, 0, 1]
    assert tuple(blue[0, 0, :3]) == (30, 30, 220)


def test_range_weights_ramp():
    r = hs.HueRange(15, 45, 75, 105)       # жовті
    w = r.weights(np.array([0, 30, 60, 90, 120], np.float32))
    assert list(np.round(w, 2)) == [0, 0.5, 1, 0.5, 0]
    reds = hs.default_range(hs.REDS)
    assert reds.weights(np.array([0.0], np.float32))[0] == 1
    assert reds.weights(np.array([330.0], np.float32))[0] == 0.5


def test_range_from_sample():
    r = hs.range_around(200.0)
    assert r.weights(np.array([200.0], np.float32))[0] == 1
    added = hs.extend_range(r, 260.0)
    assert added.weights(np.array([260.0], np.float32))[0] == 1
    assert hs.range_index_for_hue(10.0) == hs.REDS
    assert hs.range_index_for_hue(230.0) == hs.BLUES


def test_colorize():
    hsat = hs.HueSaturation(colorize=True)
    hsat.colorize_hue, hsat.colorize_saturation = 0, 100
    out = hs.apply(solid((128, 128, 128)), hsat)
    assert out[0, 0, 0] > out[0, 0, 1] and out[0, 0, 1] == out[0, 0, 2]


def test_command_and_undo():
    doc = Document.from_pixels("a.jpg", solid((255, 0, 0)))
    hist = History(doc, "Open")
    hsat = hs.HueSaturation()
    hsat.master.hue = 120
    hist.push(aj.pixel_command(doc, lambda px: hs.apply(px, hsat), hs.HUE_SAT_NAME))
    assert tuple(doc.layers[0].pixels[0, 0, :3]) == (0, 255, 0)
    hist.undo()
    assert tuple(doc.layers[0].pixels[0, 0, :3]) == (255, 0, 0)
    hist.redo()
    assert tuple(doc.layers[0].pixels[0, 0, :3]) == (0, 255, 0)


def test_preset_file_round_trip(tmp_path):
    hsat = hs.HueSaturation()
    hsat.master.hue = 20
    hsat.ranges[hs.GREENS].saturation = 30
    hsat.ranges[hs.GREENS].range = hs.HueRange(80, 100, 140, 160)
    path = tmp_path / "x.phs"
    hs.save_preset(hsat, path)
    loaded = hs.load_preset(path)
    assert loaded.master.hue == 20
    assert loaded.ranges[hs.GREENS].saturation == 30
    assert loaded.ranges[hs.GREENS].range == hs.HueRange(80, 100, 140, 160)


def test_preset_save_failure_keeps_old_preset(tmp_path, monkeypatch):
    # IO-L6 аудиту (T-41): збій посеред запису не псує наявний пресет
    path = tmp_path / "x.phs"
    old = hs.HueSaturation()
    old.master.hue = 20
    hs.save_preset(old, path)

    def broken_dump(data, f, **kwargs):
        f.write('{"format": "photonux-hue')
        raise OSError("disk full")

    monkeypatch.setattr(hs.json, "dump", broken_dump)
    new = hs.HueSaturation()
    new.master.hue = 50
    with pytest.raises(OSError):
        hs.save_preset(new, path)
    monkeypatch.undo()
    assert hs.load_preset(path).master.hue == 20
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.phs"]
