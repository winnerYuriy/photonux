"""«Зберегти як» у TIFF, BMP, GIF, Targa і WebP: запис, параметри, вікна, тип за замовчуванням."""

import struct

import numpy as np
import pytest
from PIL import Image

from photonux.core.document import Document
from photonux.core.history import History
from photonux.io import formats, images, open_file, save_file
from photonux.io.images import SaveOptions
from photonux.ui.file_controller import FileController

RED = (200, 30, 40)


def _doc(alpha=255, layers=1):
    pixels = np.zeros((8, 12, 4), np.uint8)
    pixels[...] = RED + (255,)
    pixels[:, 6:, 3] = alpha            # права половина — з заданою непрозорістю
    doc = Document.from_pixels("Тест", pixels)
    for i in range(1, layers):
        doc.add_layer(f"Шар {i}", np.zeros((8, 12, 4), np.uint8))
    return doc


@pytest.mark.parametrize("ext", [".tif", ".bmp", ".gif", ".tga", ".webp", ".png", ".jpg"])
def test_every_save_format_round_trips(tmp_path, ext):
    path = tmp_path / f"out{ext}"
    save_file(_doc(), path, options=SaveOptions(webp_lossless=True))
    pixels = open_file(path).composite()
    assert pixels.shape == (8, 12, 4)
    assert np.abs(pixels[4, 2, :3].astype(int) - RED).max() <= 3


def test_psb_is_open_only():
    assert not formats.can_save("big.psb")
    assert [fmt.key for fmt in formats.save_formats()] == [
        "pnx", "psd", "bmp", "gif", "jpeg", "png", "tga", "tiff", "webp"]


# --- TIFF -------------------------------------------------------------------

@pytest.mark.parametrize("name, pillow", [("none", "raw"), ("lzw", "tiff_lzw"),
                                          ("zip", "tiff_adobe_deflate"), ("jpeg", "jpeg")])
def test_tiff_compression(tmp_path, name, pillow):
    path = tmp_path / "out.tif"
    images.save(_doc(), path, options=SaveOptions(tiff_compression=name))
    with Image.open(path) as image:
        assert image.info["compression"] == pillow


def test_tiff_transparency_option(tmp_path):
    clear = tmp_path / "clear.tif"
    images.save(_doc(alpha=0), clear, options=SaveOptions(tiff_transparency=True))
    assert open_file(clear).composite()[4, 9, 3] == 0
    white = tmp_path / "white.tif"
    images.save(_doc(alpha=0), white, options=SaveOptions(tiff_transparency=False))
    assert tuple(open_file(white).composite()[4, 9]) == (255, 255, 255, 255)


def test_opaque_tiff_has_no_alpha_channel(tmp_path):
    path = tmp_path / "out.tif"
    images.save(_doc(), path)
    with Image.open(path) as image:
        assert image.mode == "RGB"


# --- BMP, Targa, WebP ---------------------------------------------------------

@pytest.mark.parametrize("depth", [24, 32])
def test_bmp_depth(tmp_path, depth):
    path = tmp_path / "out.bmp"
    images.save(_doc(), path, options=SaveOptions(bmp_depth=depth))
    bits = struct.unpack("<H", path.read_bytes()[28:30])[0]
    assert bits == depth


def test_targa_depth_and_rle(tmp_path):
    path = tmp_path / "out.tga"
    images.save(_doc(alpha=0), path, options=SaveOptions(tga_depth=32, tga_rle=True))
    with Image.open(path) as image:
        assert image.mode == "RGBA" and image.info["compression"] == "tga_rle"
    images.save(_doc(alpha=0), path, options=SaveOptions(tga_depth=24))
    with Image.open(path) as image:
        assert image.mode == "RGB" and image.getpixel((9, 4)) == (255, 255, 255)


def test_webp_lossless_is_exact(tmp_path):
    path = tmp_path / "out.webp"
    doc = _doc(alpha=100)
    images.save(doc, path, options=SaveOptions(webp_lossless=True))
    assert np.array_equal(open_file(path).composite(), doc.composite())


# --- GIF ----------------------------------------------------------------------

def test_gif_transparency(tmp_path):
    path = tmp_path / "out.gif"
    images.save(_doc(alpha=0), path)
    pixels = open_file(path).composite()
    assert pixels[4, 9, 3] == 0 and pixels[4, 2, 3] == 255


def test_gif_without_transparency_is_on_white(tmp_path):
    path = tmp_path / "out.gif"
    images.save(_doc(alpha=0), path, options=SaveOptions(gif_transparency=False))
    assert tuple(open_file(path).composite()[4, 9]) == (255, 255, 255, 255)


def test_gif_colors_limit(tmp_path):
    ramp = np.zeros((16, 64, 4), np.uint8)
    ramp[..., 0] = np.arange(64)[None, :] * 4
    ramp[..., 1] = np.arange(16)[:, None] * 16
    ramp[..., 3] = 255
    path = tmp_path / "out.gif"
    images.save(Document.from_pixels("Градієнт", ramp), path,
                options=SaveOptions(gif_colors=8, gif_dither=False))
    with Image.open(path) as image:
        assert len(image.getcolors()) <= 8


# --- контролер і вікно ----------------------------------------------------------

class _UI:
    def __init__(self, options):
        self.options = options
        self.asked = []

    def run_task(self, label, func, *args):
        return func(*args)

    def ask_save_options(self, key):
        self.asked.append(key)
        return self.options

    def show_error(self, text):
        raise AssertionError(text)

    def remember_file(self, path):
        pass


def test_controller_asks_format_options(tmp_path):
    doc = _doc()
    history = History(doc, "Відкрити")
    ui = _UI(SaveOptions(bmp_depth=32))
    assert FileController(ui).save_as(doc, history, tmp_path / "out.bmp")
    assert ui.asked == ["bmp"]
    assert struct.unpack("<H", (tmp_path / "out.bmp").read_bytes()[28:30])[0] == 32


def test_controller_cancel_in_options_saves_nothing(tmp_path):
    doc = _doc()
    ui = _UI(None)
    assert not FileController(ui).save_as(doc, History(doc, "Відкрити"), tmp_path / "out.tif")
    assert not (tmp_path / "out.tif").exists()


def test_default_save_format_like_cs5(tmp_path):
    from photonux.ui.window_files import default_save_format
    flat = _doc()
    assert default_save_format(flat).key == "pnx"          # новий документ
    flat.path = tmp_path / "photo.TIF"
    assert default_save_format(flat).key == "tiff"         # плаский — формат оригіналу
    layered = _doc(layers=2)
    layered.path = tmp_path / "photo.tif"
    assert default_save_format(layered).key == "pnx"       # шари — «рідний» формат
    flat.path = tmp_path / "big.psb"
    assert default_save_format(flat).key == "pnx"          # у PSB не зберігаємо


def test_save_as_dialog_filters(window, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog
    seen = {}

    def fake(parent, title, start, filters, selected):
        seen.update(title=title, start=start, filters=filters.split(";;"), selected=selected)
        return str(tmp_path / "name"), filters.split(";;")[1]

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake)
    doc = _doc()
    path = window.ask_save_path(doc)
    assert seen["filters"][0] == "Photonux (*.pnx)"
    assert seen["filters"][1] == "Photoshop (*.psd)"
    assert "CompuServe GIF (*.gif)" in seen["filters"]
    assert "Targa (*.tga *.vda *.icb *.vst)" in seen["filters"]
    assert seen["selected"] == seen["filters"][0]
    assert path == tmp_path / "name.psd"


def test_options_dialogs_remember_values(window, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from photonux.ui import save_options_dialog as sod

    def accept_with_lzw(dialog):
        if isinstance(dialog, sod.TiffDialog):
            next(b for b in dialog.compression.buttons() if b.property("value") == "lzw").click()
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(sod._OptionsDialog, "exec", accept_with_lzw)
    assert sod.ask_save_options("tiff").tiff_compression == "lzw"
    assert sod.stored_options().tiff_compression == "lzw"
    monkeypatch.setattr(sod._OptionsDialog, "exec", lambda dialog: QDialog.DialogCode.Rejected)
    assert sod.ask_save_options("gif") is None


@pytest.mark.parametrize("key", list(images.OPTION_FORMATS))
def test_options_dialogs_are_translated(window, key):
    from photonux.ui import save_options_dialog as sod
    for dialog_class in sod.DIALOGS[key]:
        dialog = dialog_class(SaveOptions(), window)
        assert "Options" not in dialog.windowTitle() and dialog.windowTitle()
        dialog.deleteLater()
