"""Тести збереження в PSD (етап 7б).

Збережений файл перевіряємо трьома незалежними читачами: нашим (io.psd),
psd-tools і Pillow (вона читає злите зображення).
"""

import numpy as np
import pytest
from PIL import Image
from psd_tools import PSDImage
from psd_tools.constants import ChannelID, Resource

from photonux.core import blend
from photonux.core.document import Document
from photonux.core.layer import Layer
from photonux.io import open_file, save_file
from photonux.io import psd as psdio


def doc_two_layers(background=True):
    doc = Document.new("a", 30, 20) if background else Document.new(
        "a", 30, 20, background=__import__("photonux.core.document", fromlist=["x"])
        .Background.TRANSPARENT)
    top = np.zeros((20, 30, 4), np.uint8)
    top[5:10, 8:20] = (255, 0, 0, 200)
    layer = Layer("Шар «Червоний»", top, opacity=0.5, blend_mode="multiply")
    doc.layers.append(layer)
    doc.active = 1
    doc.resolution = 300.0
    return doc


def test_round_trip_basic(tmp_path):
    doc = doc_two_layers()
    path = tmp_path / "a.psd"
    save_file(doc, path)
    got = open_file(path)
    assert (got.width, got.height) == (30, 20)
    assert [layer.name for layer in got.layers] == ["Фон", "Шар «Червоний»"]
    assert got.layers[0].is_background
    assert not got.layers[1].is_background
    np.testing.assert_array_equal(got.layers[1].pixels, doc.layers[1].pixels)
    np.testing.assert_array_equal(got.layers[0].pixels, doc.layers[0].pixels)
    assert got.layers[1].opacity == pytest.approx(0.5, abs=1 / 255)
    assert got.layers[1].blend_mode == "multiply"
    assert got.resolution == pytest.approx(300.0)
    assert got.active == 1
    assert got.import_notes == []


def test_psd_tools_sees_background_and_names(tmp_path):
    path = tmp_path / "a.psd"
    save_file(doc_two_layers(), path)
    psd = PSDImage.open(path)
    assert psd.channels == 3
    assert psd._record.layer_and_mask_information.layer_info.layer_count == 2
    bottom, top = list(psd)
    assert ChannelID.TRANSPARENCY_MASK not in {c.id for c in bottom._record.channel_info}
    assert top.name == "Шар «Червоний»"
    assert top.bbox == (8, 5, 20, 10)                      # лише непрозора частина
    info = psd.image_resources.get_data(Resource.VERSION_INFO)
    assert info.has_composite and info.writer == "Photonux"


def test_merged_image_matches_composite(tmp_path):
    doc = doc_two_layers()
    path = tmp_path / "a.psd"
    save_file(doc, path)
    with Image.open(path) as img:                          # Pillow читає злите зображення
        merged = np.asarray(img.convert("RGB"))
    np.testing.assert_array_equal(merged, doc.composite()[..., :3])


def test_transparent_document(tmp_path):
    doc = doc_two_layers(background=False)
    path = tmp_path / "a.psd"
    save_file(doc, path)
    psd = PSDImage.open(path)
    assert psd.channels == 4
    assert psd._record.layer_and_mask_information.layer_info.layer_count < 0
    got = open_file(path)
    assert not any(layer.is_background for layer in got.layers)
    # psd-tools знімає біле тло зі злитого зображення — має вийти наше зведення
    merged = np.asarray(psd.topil().convert("RGBA")).astype(int)
    ours = doc.composite().astype(int)
    seen = ours[..., 3] > 0
    assert np.abs(merged[seen] - ours[seen]).max() <= 2


@pytest.mark.parametrize("key", [k for k, _ in blend.BLEND_MODES if k])
def test_all_blend_modes(tmp_path, key):
    doc = doc_two_layers()
    doc.layers[1].blend_mode = key
    path = tmp_path / "a.psd"
    save_file(doc, path)
    assert open_file(path).layers[1].blend_mode == key


def test_visibility_and_locks(tmp_path):
    doc = doc_two_layers()
    doc.layers[1].visible = False
    doc.layers[1].lock_transparency = True
    path = tmp_path / "a.psd"
    save_file(doc, path)
    got = open_file(path).layers[1]
    assert not got.visible and got.lock_transparency and not got.lock_all
    doc.layers[1].lock_transparency = False
    doc.layers[1].lock_all = True
    save_file(doc, path)
    got = open_file(path).layers[1]
    assert got.lock_all and not got.lock_transparency


def test_masks(tmp_path):
    doc = doc_two_layers()
    layer = doc.layers[1]
    layer.mask = np.full((20, 30), 255, np.uint8)
    layer.mask[2:6, 3:9] = 40
    layer.mask_density = 0.6
    layer.mask_feather = 3.5
    path = tmp_path / "a.psd"
    save_file(doc, path)
    got = open_file(path).layers[1]
    np.testing.assert_array_equal(got.mask, layer.mask)
    assert got.mask_default == 255 and got.mask_enabled
    assert got.mask_density == pytest.approx(0.6, abs=1 / 255)
    assert got.mask_feather == pytest.approx(3.5)
    psd_layer = PSDImage.open(path)[1]
    assert psd_layer.mask.bbox == (3, 2, 9, 6)              # лише відмінна від тла частина


def test_disabled_black_mask(tmp_path):
    doc = doc_two_layers()
    layer = doc.layers[1]
    layer.mask = np.zeros((20, 30), np.uint8)
    layer.mask_default = 0
    layer.mask_enabled = False
    path = tmp_path / "a.psd"
    save_file(doc, path)
    got = open_file(path).layers[1]
    assert not got.mask.any() and got.mask_default == 0 and not got.mask_enabled


def test_empty_layer(tmp_path):
    doc = doc_two_layers()
    doc.layers.append(Layer("Порожній", np.zeros((20, 30, 4), np.uint8)))
    path = tmp_path / "a.psd"
    save_file(doc, path)
    got = open_file(path)
    assert got.layers[2].name == "Порожній" and not got.layers[2].pixels.any()


def test_exif_kept(tmp_path):
    doc = doc_two_layers()
    exif = Image.Exif()
    exif[0x010F] = "Камера"
    doc.exif = exif.tobytes()
    path = tmp_path / "a.psd"
    save_file(doc, path)
    assert open_file(path).exif == doc.exif


def test_without_maximize_compatibility(tmp_path):
    path = tmp_path / "a.psd"
    psdio.save(doc_two_layers(), path, maximize=False)
    psd = PSDImage.open(path)
    assert not psd.image_resources.get_data(Resource.VERSION_INFO).has_composite
    assert len(open_file(path).layers) == 2                   # шари на місці


def test_reopen_users_kind_of_file(tmp_path):
    """Відкрити → зберегти → відкрити: нічого не змінюється."""
    doc = doc_two_layers()
    first, second = tmp_path / "1.psd", tmp_path / "2.psd"
    save_file(doc, first)
    save_file(open_file(first), second)
    assert first.read_bytes() == second.read_bytes()


# --- інтерфейс ------------------------------------------------------------------------

def test_save_as_psd_from_window(window, tmp_path, monkeypatch):
    from test_painting_ui import new_canvas
    canvas = new_canvas(window, 30, 20)
    path = tmp_path / "Мій.psd"
    asked = []
    monkeypatch.setattr(window, "ask_maximize_compatibility", lambda: asked.append(1) or False)
    assert window.save_document_as(path)
    assert asked == [1] and canvas.document.path == path.resolve()
    assert not PSDImage.open(path).image_resources.get_data(Resource.VERSION_INFO).has_composite
    assert not canvas.history.dirty
    # Ctrl+S пише в той самий PSD без «Зберегти як»
    monkeypatch.setattr(window, "save_document_as", lambda path=None: pytest.fail("Save As"))
    assert window.save_document()
    assert asked == [1, 1]


def test_cancel_maximize_dialog_cancels_save(window, tmp_path, monkeypatch):
    from test_painting_ui import new_canvas
    new_canvas(window)
    monkeypatch.setattr(window, "ask_maximize_compatibility", lambda: None)
    path = tmp_path / "a.psd"
    assert not window.save_document_as(path)
    assert not path.exists()


def test_overwrite_opened_psd_with_notes_asks(window, tmp_path, monkeypatch):
    from psd_tools.api.layers import PixelLayer
    from psd_tools.constants import Tag
    psd = PSDImage.new("RGBA", (8, 8))
    layer = PixelLayer.frompil(Image.new("RGBA", (2, 2), (0, 255, 0, 255)), psd, "a", 0, 0)
    psd.append(layer)
    layer.tagged_blocks.set_data(Tag.BLEND_FILL_OPACITY, 51)   # «Заливка» < 100 % — є повідомлення
    path = tmp_path / "із заливкою.psd"
    psd.save(path)
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    window.open_path(path)
    before = path.read_bytes()
    asked = []
    monkeypatch.setattr(window, "confirm_lossy_save", lambda name: asked.append(name) or False)
    assert not window.save_document()
    assert asked == ["із заливкою.psd"] and path.read_bytes() == before
    # Інше ім'я — без питання; після збереження попередження більше не потрібне
    other = tmp_path / "інший.psd"
    assert window.save_document_as(other)
    assert len(asked) == 1 and window.current_canvas().document.import_notes == []


def test_maximize_dialog_remembers(qtbot):
    from photonux.ui import psd_dialog
    assert psd_dialog.remembered_choice() is None
    dialog = psd_dialog.MaximizeCompatibilityDialog()
    qtbot.addWidget(dialog)
    assert dialog.maximize.isChecked()
    dialog.maximize.setChecked(False)
    dialog.dont_ask.setChecked(True)
    dialog.accept()
    assert psd_dialog.remembered_choice() is False
