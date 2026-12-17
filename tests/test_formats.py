"""Тести каталогу форматів: відкриття кожного формату, фільтри вікна, перетягування,
і що .desktop, README та сайт не розходяться з каталогом."""

import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from psd_tools.constants import Compression

from photonux.io import formats, images, open_file

ROOT = Path(__file__).resolve().parents[1]
RED = (200, 30, 40)


def _image(mode="RGB"):
    color = RED + (255,) if mode == "RGBA" else RED
    return Image.new(mode, (12, 8), color)


@pytest.mark.parametrize("ext", [".png", ".jpg", ".jpeg", ".jpe", ".bmp", ".dib", ".gif",
                                 ".tga", ".vda", ".icb", ".vst", ".tif", ".tiff", ".webp"])
def test_every_image_extension_opens(tmp_path, ext):
    path = tmp_path / f"picture{ext}"
    fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".jpe": "JPEG", ".dib": "BMP", ".vda": "TGA",
           ".icb": "TGA", ".vst": "TGA", ".tif": "TIFF", ".tiff": "TIFF",
           ".webp": "WEBP"}.get(ext, ext[1:].upper())
    _image().save(path, fmt, **({"lossless": True} if fmt == "WEBP" else {}))
    doc = open_file(path)
    assert doc.size() == (12, 8)
    pixel = doc.composite()[4, 6]
    assert np.abs(pixel[:3].astype(int) - RED).max() <= 3   # JPEG і GIF — майже точно
    assert pixel[3] == 255


def test_psb_opens_with_layers(tmp_path):
    """Великий документ (PSB) читає psd-tools, як і PSD."""
    psd = PSDImage.new("RGB", (12, 8))
    psd.append(PixelLayer.frompil(_image("RGBA"), psd, "Red", compression=Compression.RAW))
    psd._record.header.version = 2   # PSB
    path = tmp_path / "big.psb"
    psd.save(path)
    doc = open_file(path)
    assert [layer.name for layer in doc.layers] == ["Red"]
    assert tuple(doc.composite()[4, 6]) == RED + (255,)


def test_animated_gif_says_only_first_frame(tmp_path):
    path = tmp_path / "anim.gif"
    _image().save(path, save_all=True, append_images=[Image.new("RGB", (12, 8), "blue")])
    doc = open_file(path)
    assert images.NOTE_FRAMES in doc.import_notes
    assert images.NOTE_PAGES not in doc.import_notes


def test_gif_transparency_is_kept(tmp_path):
    path = tmp_path / "clear.gif"
    image = Image.new("P", (4, 4), 1)
    image.putpalette([0, 0, 0, 255, 0, 0] + [0] * 762)
    image.putpixel((0, 0), 0)
    image.save(path, transparency=0)
    pixels = open_file(path).composite()
    assert pixels[0, 0, 3] == 0 and tuple(pixels[1, 1]) == (255, 0, 0, 255)


def test_unknown_extension_is_refused(tmp_path):
    path = tmp_path / "notes.txt"
    _image().save(path, "PNG")       # навіть якщо всередині картинка
    with pytest.raises(formats.UnsupportedFormatError):
        open_file(path)


def test_format_lookup_ignores_case():
    assert formats.format_for("ФОТО.JPG").key == "jpeg"
    assert formats.format_for("plan.PSB").key == "psb"
    assert formats.format_for("readme.txt") is None
    assert formats.format_for("no_extension") is None


def test_extensions_are_unique():
    extensions = formats.open_extensions()
    assert len(extensions) == len(set(extensions))
    assert all(ext == ext.lower() and ext.startswith(".") for ext in extensions)


# --- вікно ------------------------------------------------------------------

def test_open_filters_like_cs5(window):
    from photonux.ui.window_files import open_filters
    filters = open_filters()
    assert filters[0].startswith("Усі формати (*.pnx *.psd ")
    assert "*.psb" in filters[0] and "*.tga" in filters[0]
    assert len(filters) == len(formats.FORMATS) + 1
    assert filters[1] == "Photonux (*.pnx)"
    assert "Формат великих документів (*.psb)" in filters
    assert "JPEG (*.jpg *.jpeg *.jpe)" in filters


def test_open_unknown_file_shows_cs5_message(window, tmp_path, monkeypatch):
    path = tmp_path / "list.docx"
    path.write_bytes(b"PK")
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    window.open_path(path)
    assert window.tabs.count() == 0
    assert errors and "не розпізнає" in errors[0] and "list.docx" in errors[0]


def _drag_event(paths):
    from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    event = QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, data,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    return event, data


def test_drag_accepts_only_known_formats(window, tmp_path):
    event, _data = _drag_event([tmp_path / "a.txt"])
    event.ignore()
    window.dragEnterEvent(event)
    assert not event.isAccepted()
    event, _data = _drag_event([tmp_path / "a.txt", tmp_path / "b.TGA"])
    event.ignore()
    window.dragEnterEvent(event)
    assert event.isAccepted()


def test_format_names_are_translated(window):
    from PySide6.QtCore import QCoreApplication
    assert QCoreApplication.translate("Formats", formats.ALL_FORMATS) == "Усі формати"
    assert QCoreApplication.translate("Formats", "Large Document Format") \
        == "Формат великих документів"
    assert QCoreApplication.translate("PsdImport", images.NOTE_FRAMES) != images.NOTE_FRAMES


# --- .desktop, README і сайт збігаються з каталогом ---------------------------

def test_desktop_mime_types_match_catalog():
    text = (ROOT / "packaging" / "appimage" / "photonux.desktop").read_text(encoding="utf-8")
    line = re.search(r"^MimeType=(.*)$", text, re.M).group(1)
    assert [m for m in line.split(";") if m] == formats.mime_types()


def test_psb_mime_type_is_registered():
    text = (ROOT / "packaging" / "appimage" / "photonux-mime.xml").read_text(encoding="utf-8")
    assert f'type="{formats.PSB_MIME}"' in text and '<glob pattern="*.psb"/>' in text


def _mentions_all(text):
    missing = [fmt.short for fmt in formats.FORMATS if fmt.short not in text]
    assert not missing, missing


def test_readme_lists_every_open_format():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if "Відкриває" in line and "форматів" in line)
    assert f"Відкриває {len(formats.FORMATS)} форматів" in line
    _mentions_all(line)


def _mentions_all_saved(text):
    missing = [fmt.short for fmt in formats.save_formats() if fmt.short not in text]
    assert not missing, missing


def test_readme_and_site_list_every_save_format():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    line = next(line for line in readme.splitlines() if "Зберігає в" in line)
    assert f"Зберігає в {len(formats.save_formats())} форматів" in line
    _mentions_all_saved(line.split("Зберігає в", 1)[1])
    site = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    _mentions_all_saved(re.search(r"Зберігає в ([^<]*)</p>", site).group(1))


def test_site_counter_matches_catalog():
    text = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    counter = re.search(r"<b[^>]*>(\d+)</b><span>форматів на відкриття: ([^<]*)</span>", text)
    assert int(counter.group(1)) == len(formats.FORMATS)
    _mentions_all(counter.group(2))
    card = re.search(r"<p>Відкриває ([^<]*)</p>", text).group(1)
    _mentions_all(card)
