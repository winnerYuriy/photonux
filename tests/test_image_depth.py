"""Глибина кольору, сторінки й колірні профілі при відкритті PNG/TIFF (IMG-M5, IMG-L5, INFO-1)."""

import numpy as np
import pytest
from PIL import Image, ImageCms

from photonux.io import images


def _gradient16(w=1024, h=4):
    """Градієнт 0…65535 у відтінках сірого, 16 біт."""
    return np.tile(np.linspace(0, 65535, w), (h, 1)).astype(np.uint16)


@pytest.mark.parametrize("suffix", [".png", ".tif"])
def test_16bit_gray_keeps_tones(tmp_path, suffix):
    """T-20, T-21: 16-бітний градієнт не стає майже білим."""
    path = tmp_path / ("g16" + suffix)
    Image.fromarray(_gradient16()).save(path)
    doc = images.load(path)
    gray = doc.layers[0].pixels[0, :, 0].astype(int)
    assert len(np.unique(gray)) >= 200
    assert (np.diff(gray) >= 0).all()          # градієнт не зламано
    assert gray[0] == 0 and gray[-1] == 255    # весь діапазон
    assert (doc.layers[0].pixels[..., 0] == doc.layers[0].pixels[..., 2]).all()
    assert images.NOTE_DEPTH in doc.import_notes


def test_32bit_integer_tiff_keeps_tones(tmp_path):
    path = tmp_path / "g32.tif"
    Image.fromarray(_gradient16().astype(np.int32)).save(path)
    gray = images.load(path).layers[0].pixels[0, :, 0].astype(int)
    assert len(np.unique(gray)) >= 200 and gray[-1] == 255


def test_8bit_image_has_no_notes(tmp_path):
    path = tmp_path / "g8.png"
    Image.fromarray((_gradient16() >> 8).astype(np.uint8)).save(path)
    assert images.load(path).import_notes == []


def test_multipage_tiff_says_only_first_page_opened(tmp_path):
    """T-22: про другу сторінку не мовчимо."""
    path = tmp_path / "pages.tif"
    first = Image.new("RGB", (8, 8), "red")
    first.save(path, save_all=True, append_images=[Image.new("RGB", (8, 8), "blue")])
    doc = images.load(path)
    assert tuple(doc.layers[0].pixels[0, 0, :3]) == (255, 0, 0)
    assert images.NOTE_PAGES in doc.import_notes


def _png_with_profile(path, profile: bytes | None):
    extra = {"icc_profile": profile} if profile is not None else {}
    Image.new("RGB", (8, 8), (10, 120, 200)).save(path, **extra)


def _profile_bytes(name: str) -> bytes:
    return ImageCms.ImageCmsProfile(ImageCms.createProfile(name)).tobytes()


def test_png_with_other_color_profile_gets_note(tmp_path):
    """T-23: профіль, відмінний від sRGB, не застосовується, і про це сказано."""
    path = tmp_path / "lab.png"
    _png_with_profile(path, _profile_bytes("LAB"))
    assert images.NOTE_PROFILE in images.load(path).import_notes


def test_png_with_srgb_profile_has_no_note(tmp_path):
    path = tmp_path / "srgb.png"
    _png_with_profile(path, _profile_bytes("sRGB"))
    assert images.load(path).import_notes == []


def test_unreadable_profile_gets_note(tmp_path):
    path = tmp_path / "bad.png"
    _png_with_profile(path, b"not a profile")
    assert images.NOTE_PROFILE in images.load(path).import_notes


def test_image_notes_are_translated():
    from PySide6.QtCore import QCoreApplication
    for note in (images.NOTE_DEPTH, images.NOTE_PAGES, images.NOTE_PROFILE):
        assert QCoreApplication.translate("PsdImport", note) != note


def test_open_16bit_png_shows_note(window, tmp_path, monkeypatch):
    path = tmp_path / "g16.png"
    Image.fromarray(_gradient16()).save(path)
    shown = []
    monkeypatch.setattr(window, "show_import_notes", lambda document: shown.append(document))
    window.open_path(path)
    assert shown and images.NOTE_DEPTH in shown[0].import_notes


def test_saving_over_16bit_png_asks_first(window, tmp_path, monkeypatch):
    """Перезапис 16-бітного оригіналу 8-бітним губить тони: спершу питаємо."""
    from PySide6.QtWidgets import QMessageBox
    path = tmp_path / "g16.png"
    Image.fromarray(_gradient16()).save(path)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    window.open_path(path)
    before = path.read_bytes()
    asked = []
    monkeypatch.setattr(window, "confirm_lossy_save", lambda name: asked.append(name) or False)
    assert not window.save_document()
    assert asked == ["g16.png"] and path.read_bytes() == before
