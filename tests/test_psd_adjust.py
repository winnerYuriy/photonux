"""Тести коригувальних шарів у PSD (етап 8б).

Збережений файл читаємо нашим читачем, psd-tools (як коригувальні шари)
і Pillow (злите зображення).
"""

import struct

import numpy as np
import pytest
from PIL import Image
from psd_tools import PSDImage
from psd_tools.constants import ChannelID

from photonux.core import adjust as aj
from photonux.core import adjust_layer as al
from photonux.core import hue_sat as hs
from photonux.core.compositor import composite
from photonux.core.document import Document
from photonux.core.history import History
from photonux.io import open_file, psd_adjust, save_file
from photonux.io import psd as psdio


def photo_doc():
    rng = np.random.default_rng(1)
    px = rng.integers(0, 256, (20, 30, 4), dtype=np.uint8)
    px[..., 3] = 255
    return Document.from_pixels("a.jpg", px)


def add_adjustment(doc, kind, settings=None, opacity=1.0, mode="normal"):
    history = History(doc, "x")
    history.push(al.NewAdjustmentLayerCommand(kind, None, opacity, mode, settings))
    return doc.layers[doc.active]


def curves_settings():
    c = aj.Curves()
    c.points["rgb"] = [(0, 10), (64, 40), (190, 220), (255, 250)]
    c.points["b"] = [(0, 0), (128, 100), (255, 255)]
    return c


def levels_settings():
    lv = aj.Levels()
    lv.channels["rgb"] = aj.LevelsChannel(10, 240, 1.25, 5, 250)
    lv.channels["g"] = aj.LevelsChannel(0, 200, 0.8, 0, 255)
    return lv


def hue_settings():
    s = hs.HueSaturation()
    s.master = hs.HueAdjust(-27, 15, 10)
    s.ranges[1] = hs.HueAdjust(20, -30, 5, hs.HueRange(330, 359, 29, 59))
    return s


SETTINGS = {
    al.CURVES: curves_settings,
    al.LEVELS: levels_settings,
    al.HUE_SATURATION: hue_settings,
    al.BRIGHTNESS_CONTRAST: lambda: aj.BrightnessContrast(-31, 47, False),
    al.INVERT: lambda: None,
}


@pytest.mark.parametrize("kind", list(SETTINGS))
def test_round_trip_each_kind(tmp_path, kind):
    doc = photo_doc()
    layer = add_adjustment(doc, kind, SETTINGS[kind](), opacity=0.6, mode="multiply")
    layer.mask[:, :10] = 0
    path = tmp_path / "a.psd"
    save_file(doc, path)
    got = open_file(path)
    assert got.import_notes == []
    back = got.layers[1]
    assert back.is_adjustment and back.adjustment.kind == kind
    assert back.adjustment.to_dict() == layer.adjustment.to_dict()
    assert back.edit_mask
    np.testing.assert_array_equal(back.mask, layer.mask)
    assert back.opacity == pytest.approx(0.6, abs=1 / 255)
    assert back.blend_mode == "multiply"
    assert back.pixels.strides[:2] == (0, 0)          # без пікселів, як і створений
    np.testing.assert_array_equal(composite(got), composite(doc))


def test_layer_record_like_cs5(tmp_path):
    doc = photo_doc()
    add_adjustment(doc, al.CURVES, curves_settings())
    path = tmp_path / "a.psd"
    save_file(doc, path)
    record = PSDImage.open(path)[1]._record
    assert (record.left, record.top, record.right, record.bottom) == (0, 0, 0, 0)
    assert [(c.id, c.length) for c in record.channel_info][:4] == [
        (ChannelID.TRANSPARENCY_MASK, 2), (ChannelID.CHANNEL_0, 2), (ChannelID.CHANNEL_1, 2),
        (ChannelID.CHANNEL_2, 2)]
    assert record.channel_info[4].id == ChannelID.USER_LAYER_MASK


def test_psd_tools_reads_adjustment_layers(tmp_path):
    doc = photo_doc()
    add_adjustment(doc, al.BRIGHTNESS_CONTRAST, aj.BrightnessContrast(-31, 47, False))
    add_adjustment(doc, al.LEVELS, levels_settings())
    add_adjustment(doc, al.CURVES, curves_settings())
    add_adjustment(doc, al.HUE_SATURATION, hue_settings())
    add_adjustment(doc, al.INVERT)
    path = tmp_path / "a.psd"
    save_file(doc, path)
    layers = list(PSDImage.open(path))
    assert [layer.kind for layer in layers[1:]] == [
        "brightnesscontrast", "levels", "curves", "huesaturation", "invert"]
    bc = layers[1]
    assert (bc.brightness, bc.contrast, bc.use_legacy) == (-31, 47, False)
    curv = layers[3]._record.tagged_blocks.get_data(b"curv")
    assert bin(curv.count_map) == "0b1001"            # лише змінені: RGB і синій
    assert curv.data[0] == [(10, 0), (40, 64), (220, 190), (250, 255)]   # (вихід, вхід)
    levl = layers[2]._record.tagged_blocks.get_data(b"levl")
    assert len(levl) == psd_adjust.LEVELS_TOTAL
    rec = list(levl)[0]
    assert (rec.input_floor, rec.input_ceiling, rec.output_floor, rec.output_ceiling,
            rec.gamma) == (10, 240, 5, 250, 125)
    hue = layers[4]._record.tagged_blocks.get_data(b"hue2")
    assert tuple(hue.master) == (-27, 15, 10)
    assert list(hue.items[1][0]) == [330, 359, 29, 59]


def test_merged_image_includes_adjustments(tmp_path):
    doc = photo_doc()
    add_adjustment(doc, al.INVERT)
    path = tmp_path / "a.psd"
    save_file(doc, path)
    merged = np.asarray(Image.open(path).convert("RGB"))
    np.testing.assert_array_equal(merged, composite(doc)[..., :3])


def test_legacy_brightness_uses_brit_only(tmp_path):
    doc = photo_doc()
    add_adjustment(doc, al.BRIGHTNESS_CONTRAST, aj.BrightnessContrast(20, 57, True))
    path = tmp_path / "a.psd"
    save_file(doc, path)
    blocks = PSDImage.open(path)[1]._record.tagged_blocks
    assert b"CgEd" not in [getattr(k, "value", k) for k in blocks.keys()]
    brit = blocks.get_data(b"brit")
    assert (brit.brightness, brit.contrast, brit.mean) == (20, 57, 127)
    got = open_file(path).layers[1].adjustment.settings
    assert (got.brightness, got.contrast, got.legacy) == (20, 57, True)


def test_pencil_curve_saved_as_map(tmp_path):
    doc = photo_doc()
    c = aj.Curves()
    c.pencil["r"] = np.linspace(255, 0, 256)
    add_adjustment(doc, al.CURVES, c)
    path = tmp_path / "a.psd"
    save_file(doc, path)
    curv = PSDImage.open(path)[1]._record.tagged_blocks.get_data(b"curv")
    assert curv.is_map
    got = open_file(path).layers[1].adjustment.settings
    np.testing.assert_array_equal(got.luts(), c.luts())


def test_colorize_hue_written_signed(tmp_path):
    doc = photo_doc()
    s = hs.HueSaturation()
    s.colorize, s.colorize_hue, s.colorize_saturation, s.colorize_lightness = True, 242, 45, 14
    add_adjustment(doc, al.HUE_SATURATION, s)
    path = tmp_path / "a.psd"
    save_file(doc, path)
    hue = PSDImage.open(path)[1]._record.tagged_blocks.get_data(b"hue2")
    assert hue.enable == 1 and tuple(hue.colorization) == (-118, 45, 14)
    got = open_file(path).layers[1].adjustment.settings
    assert (got.colorize, got.colorize_hue) == (True, 242)


def test_unsupported_adjustment_skipped_with_note(tmp_path, monkeypatch):
    doc = photo_doc()
    add_adjustment(doc, al.INVERT)
    # «Постеризація» (4 рівні) — її в Photonux ще немає
    monkeypatch.setattr(psd_adjust, "blocks", lambda adj: [(b"post", struct.pack(">H", 4))])
    path = tmp_path / "a.psd"
    save_file(doc, path)
    got = open_file(path)
    assert len(got.layers) == 1
    assert got.import_notes == [psdio.NOTE_ADJUSTMENTS]


def test_adjustment_without_mask(tmp_path):
    doc = photo_doc()
    layer = add_adjustment(doc, al.INVERT)
    layer.mask = None
    path = tmp_path / "a.psd"
    save_file(doc, path)
    back = open_file(path).layers[1]
    assert back.is_adjustment and back.mask is None and not back.edit_mask
    np.testing.assert_array_equal(composite(open_file(path)), composite(doc))


def test_not_rgb_file_skips_adjustments(tmp_path):
    """У CMYK чи сірих PSD канали корекцій інші — такі шари пропускаємо з приміткою."""
    doc = photo_doc()
    add_adjustment(doc, al.CURVES, curves_settings())
    path = tmp_path / "a.psd"
    save_file(doc, path)
    record = PSDImage.open(path)[1]
    notes = []
    assert psdio._convert(record, doc.width, doc.height, notes, rgb=False) is None
    assert notes == [psdio.NOTE_ADJUSTMENTS]


# --- сумісність із CS5: як пише сама програма-еталон ------------------------------

@pytest.mark.parametrize("kind", list(SETTINGS))
def test_blocks_padded_to_four_bytes(kind):
    """Блоки коригувань у файлах Photoshop завжди кратні 4 байтам (levl — 632)."""
    layer = add_adjustment(photo_doc(), kind, SETTINGS[kind]())
    for key, data in psd_adjust.blocks(layer.adjustment):
        assert len(data) % 4 == 0, key


def test_levels_block_size_as_photoshop():
    layer = add_adjustment(photo_doc(), al.LEVELS, levels_settings())
    [(key, data)] = psd_adjust.blocks(layer.adjustment)
    assert key == b"levl" and len(data) == 632


def test_adjustment_layer_flags_pixel_data_irrelevant(tmp_path):
    """Прапорці шару: біт 4 «пікселі не впливають на вигляд» (0x18), як у Photoshop."""
    doc = photo_doc()
    add_adjustment(doc, al.INVERT)
    path = tmp_path / "a.psd"
    save_file(doc, path)
    records = PSDImage.open(path)._record.layer_and_mask_information.layer_info.layer_records
    assert not records[0].flags.pixel_data_irrelevant                       # фон
    assert records[1].flags.photoshop_v5_later and records[1].flags.pixel_data_irrelevant
