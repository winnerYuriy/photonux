"""Тести корекцій «Криві» і «Рівні» (ядро, без вікон)."""

import numpy as np
import pytest

from photonux.core import adjust as aj
from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.selection import Selection


def gradient_doc(w=256, h=4):
    """«Фон» — горизонтальний сірий градієнт 0…255."""
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., :3] = np.linspace(0, 255, w).round().astype(np.uint8)[None, :, None]
    rgba[..., 3] = 255
    doc = Document.from_pixels("g.jpg", rgba)
    return doc, History(doc, "Open")


# --- криві ------------------------------------------------------------------

def test_identity_curve():
    assert (aj.curve_lut([(0, 0), (255, 255)]) == np.arange(256)).all()
    assert aj.Curves().is_identity()


def test_curve_passes_through_points_and_is_flat_outside():
    lut = aj.curve_lut([(40, 0), (128, 180), (220, 255)])
    assert lut[128] == 180
    assert lut[40] == 0 and lut[0] == 0          # до першої точки — як перша точка
    assert lut[220] == 255 and lut[255] == 255   # після останньої — як остання
    assert lut[100] > 100                         # плавно, без зламів


def test_curve_is_clipped():
    lut = aj.curve_lut([(0, 0), (60, 250), (120, 0), (255, 255)])
    assert lut.min() >= 0 and lut.max() <= 255


def test_negative_curve():
    lut = aj.curve_lut([(0, 255), (255, 0)])
    assert lut[0] == 255 and lut[255] == 0 and lut[100] == 155


def test_channel_then_composite():
    c = aj.Curves()
    c.points["r"] = [(0, 0), (128, 200), (255, 255)]
    c.points["rgb"] = [(0, 255), (255, 0)]   # негатив
    luts = c.luts()
    r = aj.curve_lut(c.points["r"])
    assert luts[0][128] == 255 - r[128]
    assert luts[1][128] == 127


def test_pencil_curve_and_smooth():
    c = aj.Curves()
    raw = np.arange(256, dtype=np.float64)
    raw[100:110] = 0
    c.pencil["rgb"] = raw
    assert c.luts()[0][105] == 0
    smooth = aj.smooth_pencil(raw)
    assert 0 < smooth[101] < 101 and smooth[105] < 105


def test_max_points():
    assert aj.MAX_POINTS == 14


# --- рівні ------------------------------------------------------------------

def test_levels_input_and_output():
    lv = aj.Levels()
    lv.channels["rgb"] = aj.LevelsChannel(in_black=50, in_white=200)
    lut = lv.luts()[0]
    assert lut[50] == 0 and lut[200] == 255 and lut[10] == 0 and lut[240] == 255
    assert lut[125] == 128 or lut[125] == 127
    lv.channels["rgb"] = aj.LevelsChannel(out_black=20, out_white=230)
    lut = lv.luts()[0]
    assert lut[0] == 20 and lut[255] == 230


def test_levels_gamma():
    lv = aj.Levels()
    lv.channels["g"] = aj.LevelsChannel(gamma=2.0)
    luts = lv.luts()
    assert luts[1][128] > 170 and (luts[0] == np.arange(256)).all()
    assert lv.channels["g"].mid_input() == pytest.approx(255 * 0.5 ** 2.0, abs=1)


def test_levels_as_curves_points():
    lv = aj.Levels()
    lv.channels["rgb"] = aj.LevelsChannel(in_black=30, in_white=220)
    assert (lv.luts()[0][[30, 220]] == [0, 255]).all()


# --- гістограма, авто, піпетки ------------------------------------------------

def test_histogram_counts_selection_only():
    doc, _ = gradient_doc()
    pixels = doc.layers[0].pixels
    hist = aj.histogram(pixels)
    assert hist["r"].sum() == 256 * 4 and hist["rgb"].sum() == 256 * 4 * 3
    sel = Selection.rect(0, 0, 10, 4, 256, 4)
    hist = aj.histogram(pixels, sel)
    assert hist["r"].sum() == 40 and hist["r"][200] == 0


def test_auto_per_channel_contrast():
    rgba = np.zeros((10, 100, 4), np.uint8)
    rgba[..., 0] = np.linspace(50, 150, 100).astype(np.uint8)
    rgba[..., 1] = np.linspace(20, 230, 100).astype(np.uint8)
    rgba[..., 2] = 100
    rgba[..., 3] = 255
    hist = aj.histogram(rgba)
    lv = aj.auto_levels(hist, aj.AutoOptions(algorithm=aj.AUTO_PER_CHANNEL, clip_shadows=0,
                                              clip_highlights=0))
    assert lv.channels["r"].in_black == 50 and lv.channels["r"].in_white == 150
    assert lv.channels["g"].in_black == 20 and lv.channels["g"].in_white == 230
    mono = aj.auto_levels(hist, aj.AutoOptions(algorithm=aj.AUTO_MONOCHROMATIC,
                                                clip_shadows=0, clip_highlights=0))
    assert mono.channels["rgb"].in_black == 20 and mono.channels["rgb"].in_white == 230
    assert mono.channels["r"].in_black == 0


def test_auto_clip_percent():
    doc, _ = gradient_doc(1000, 10)
    hist = aj.histogram(doc.layers[0].pixels)
    lv = aj.auto_levels(hist, aj.AutoOptions(algorithm=aj.AUTO_PER_CHANNEL, clip_shadows=1.0,
                                              clip_highlights=1.0))
    assert 1 <= lv.channels["r"].in_black <= 4
    assert 251 <= lv.channels["r"].in_white <= 254


def test_black_and_white_point_eyedroppers():
    lv = aj.Levels()
    aj.levels_set_black(lv, (30, 40, 50))
    aj.levels_set_white(lv, (200, 210, 220))
    luts = lv.luts()
    assert [luts[i][v] for i, v in enumerate((30, 40, 50))] == [0, 0, 0]
    assert [luts[i][v] for i, v in enumerate((200, 210, 220))] == [255, 255, 255]
    c = aj.Curves()
    aj.curves_set_black(c, (30, 40, 50))
    aj.curves_set_white(c, (200, 210, 220))
    luts = c.luts()
    assert [luts[i][v] for i, v in enumerate((30, 40, 50))] == [0, 0, 0]
    assert [luts[i][v] for i, v in enumerate((200, 210, 220))] == [255, 255, 255]


def test_gray_point_makes_sample_neutral():
    sample = (150, 120, 90)
    lv = aj.Levels()
    aj.levels_set_gray(lv, sample)
    out = [lv.luts()[i][v] for i, v in enumerate(sample)]
    assert max(out) - min(out) <= 2
    c = aj.Curves()
    aj.curves_set_gray(c, sample)
    out = [c.luts()[i][v] for i, v in enumerate(sample)]
    assert max(out) - min(out) <= 2


# --- застосування --------------------------------------------------------------

def test_apply_to_layer_and_undo():
    doc, hist = gradient_doc()
    before = doc.layers[0].pixels.copy()
    c = aj.Curves()
    c.points["rgb"] = [(0, 255), (255, 0)]
    hist.push(aj.adjust_command(doc, c.luts(), aj.CURVES_NAME))
    assert doc.layers[0].pixels[0, 0, 0] == 255 and doc.layers[0].pixels[0, 255, 0] == 0
    assert (doc.layers[0].pixels[..., 3] == 255).all()
    hist.undo()
    assert (doc.layers[0].pixels == before).all()
    hist.redo()
    assert doc.layers[0].pixels[0, 0, 0] == 255


def test_apply_in_selection_only():
    doc, hist = gradient_doc()
    doc.selection = Selection.rect(0, 0, 10, 4, 256, 4)
    c = aj.Curves()
    c.points["rgb"] = [(0, 255), (255, 0)]
    hist.push(aj.adjust_command(doc, c.luts(), aj.CURVES_NAME))
    px = doc.layers[0].pixels
    assert px[0, 0, 0] == 255 and px[0, 100, 0] == 100


def test_apply_to_mask():
    doc, hist = gradient_doc()
    from photonux.core import layer_commands as lc
    from photonux.core import mask as mk
    hist.push(lc.NewLayerCommand())
    hist.push(mk.AddMaskCommand(mk.REVEAL_ALL))
    layer = doc.layers[1]
    assert layer.edit_mask
    c = aj.Curves()
    c.points["rgb"] = [(0, 0), (255, 100)]
    hist.push(aj.adjust_command(doc, c.luts(), aj.CURVES_NAME))
    assert (layer.mask == 100).all()
    hist.undo()
    assert (layer.mask == 255).all()


def test_identity_gives_no_command():
    doc, _ = gradient_doc()
    assert aj.adjust_command(doc, aj.Curves().luts(), aj.CURVES_NAME) is None


# --- набори -------------------------------------------------------------------

def test_acv_round_trip(tmp_path):
    c = aj.Curves()
    c.points["rgb"] = [(0, 0), (64, 50), (192, 210), (255, 255)]
    c.points["b"] = [(0, 20), (255, 255)]
    path = tmp_path / "x.acv"
    aj.save_acv(c, path)
    loaded = aj.load_acv(path)
    assert loaded.points["rgb"] == c.points["rgb"] and loaded.points["b"] == c.points["b"]
    assert loaded.points["r"] == [(0, 0), (255, 255)]


def test_alv_round_trip(tmp_path):
    lv = aj.Levels()
    lv.channels["rgb"] = aj.LevelsChannel(10, 240, 1.3, 5, 250)
    lv.channels["g"] = aj.LevelsChannel(0, 200, 0.8, 0, 255)
    path = tmp_path / "x.alv"
    aj.save_alv(lv, path)
    loaded = aj.load_alv(path)
    assert loaded.channels["rgb"] == lv.channels["rgb"]
    assert loaded.channels["g"] == lv.channels["g"]


def test_builtin_presets_exist():
    names = [name for name, _ in aj.CURVES_PRESETS]
    assert "Negative (RGB)" in names
    for _, curves in aj.CURVES_PRESETS:
        assert curves.luts().shape == (3, 256)


# --- перегляд на екрані ----------------------------------------------------------

def test_preview_changes_only_tiles_not_layer():
    from photonux.core.render import Preview, TileRenderer
    doc, _ = gradient_doc()
    renderer = TileRenderer(doc)
    plain = renderer.tile(0, 0, 0).copy()
    luts = aj.curve_lut([(0, 255), (255, 0)])
    renderer.preview = Preview(lambda px: aj.apply_luts(px, np.stack([luts] * 3)))
    shown = renderer.tile(0, 0, 0)
    assert shown[0, 0, 0] == 255 and doc.layers[0].pixels[0, 0, 0] == 0
    renderer.preview = None
    assert (renderer.tile(0, 0, 0) == plain).all()


def test_preview_respects_selection():
    from photonux.core.render import Preview, TileRenderer
    doc, _ = gradient_doc()
    renderer = TileRenderer(doc)
    luts = np.stack([aj.curve_lut([(0, 255), (255, 0)])] * 3)
    sel = Selection.rect(0, 0, 10, 4, 256, 4)
    renderer.preview = Preview(lambda px: aj.apply_luts(px, luts), selection=sel)
    shown = renderer.tile(0, 0, 0)
    assert shown[0, 0, 0] == 255 and shown[0, 100, 0] == 100
    shown = renderer.tile(1, 0, 0)          # зменшена копія
    assert shown[0, 0, 0] > 200 and abs(int(shown[0, 50, 0]) - 100) < 3
