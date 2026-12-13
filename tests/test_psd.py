"""Тести відкриття PSD (етап 7а).

Тестові PSD створюємо самі бібліотекою psd-tools, щоб не тримати
у репозиторії чужих файлів.
"""

import struct

import numpy as np
import pytest
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import Group, PixelLayer
from psd_tools.constants import BlendMode

from photonux.core import blend
from photonux.io import open_file
from photonux.io import psd as psdio


def rgba(w, h, color):
    return Image.new("RGBA", (w, h), color)


def add(psd, image, name, left=0, top=0, parent=None):
    layer = PixelLayer.frompil(image, psd, "x", top, left)
    (psd if parent is None else parent).append(layer)  # порожня група — «хибна»
    layer.name = name  # так psd-tools записує юнікодну назву
    return layer


def save(psd, tmp_path, name="t.psd"):
    path = tmp_path / name
    psd.save(path)
    return path


def flip_layer_count(path):
    """Зробити кількість шарів додатною — так CS5 позначає документ із «Фоном»."""
    data = bytearray(path.read_bytes())
    pos = 26
    pos += 4 + struct.unpack(">I", data[pos:pos + 4])[0]   # дані колірного режиму
    pos += 4 + struct.unpack(">I", data[pos:pos + 4])[0]   # ресурси зображення
    pos += 4 + 4                                            # довжини шарів і масок
    count = struct.unpack(">h", data[pos:pos + 2])[0]
    data[pos:pos + 2] = struct.pack(">h", abs(count))
    path.write_bytes(bytes(data))


def test_layers_names_props(tmp_path):
    psd = PSDImage.new("RGBA", (40, 20))
    add(psd, rgba(40, 20, (10, 20, 30, 255)), "Низ")
    top = add(psd, rgba(10, 5, (255, 0, 0, 128)), "Шар «1»", left=3, top=5)
    top.opacity = 128
    top.blend_mode = BlendMode.MULTIPLY
    top.visible = False
    doc = open_file(save(psd, tmp_path))
    assert (doc.width, doc.height) == (40, 20)
    assert [layer.name for layer in doc.layers] == ["Низ", "Шар «1»"]
    layer = doc.layers[1]
    assert layer.pixels.shape == (20, 40, 4)
    assert tuple(layer.pixels[5, 3]) == (255, 0, 0, 128)       # лівий верхній кут шару
    assert layer.pixels[4, 3, 3] == 0 and layer.pixels[5, 2, 3] == 0
    assert layer.opacity == pytest.approx(128 / 255)
    assert layer.blend_mode == "multiply"
    assert not layer.visible
    assert doc.active == 1
    assert doc.import_notes == []


@pytest.mark.parametrize("key", [k for k, _ in blend.BLEND_MODES if k])
def test_all_blend_modes(tmp_path, key):
    psd = PSDImage.new("RGBA", (4, 4))
    layer = add(psd, rgba(4, 4, (1, 2, 3, 255)), "a")
    layer.blend_mode = psdio.PSD_BLEND_MODES[key]
    doc = open_file(save(psd, tmp_path))
    assert doc.layers[0].blend_mode == key
    assert (psdio.NOTE_BLEND in doc.import_notes) == (key not in blend.IMPLEMENTED)
    doc.composite()                               # не падає й на ще не зроблених режимах


def test_mask_and_params(tmp_path):
    psd = PSDImage.new("RGBA", (20, 10))
    layer = add(psd, rgba(20, 10, (0, 0, 255, 255)), "m")
    mask = np.zeros((4, 6), np.float32)
    mask[:, :3] = 1.0
    layer.create_mask_from_array(mask, top=2, left=5)
    doc = open_file(save(psd, tmp_path))
    got = doc.layers[0]
    assert got.mask is not None and got.mask.shape == (10, 20)
    assert got.mask[3, 5] == 255 and got.mask[3, 9] == 0
    assert got.mask[0, 0] == got.mask_default == 0               # поза маскою — колір тла маски
    assert got.mask_enabled


def test_disabled_mask(tmp_path):
    psd = PSDImage.new("RGBA", (8, 8))
    layer = add(psd, rgba(8, 8, (0, 0, 255, 255)), "m")
    layer.create_mask_from_array(np.zeros((8, 8), np.float32))
    layer.mask.disabled = True
    doc = open_file(save(psd, tmp_path))
    assert not doc.layers[0].mask_enabled


def test_background_layer(tmp_path):
    psd = PSDImage.new("RGBA", (8, 8))
    add(psd, rgba(8, 8, (9, 9, 9, 255)), "Background")
    add(psd, rgba(2, 2, (255, 0, 0, 255)), "Шар 1")
    path = save(psd, tmp_path)
    assert not open_file(path).layers[0].is_background   # від'ємна кількість — без «Фону»
    flip_layer_count(path)
    doc = open_file(path)
    assert doc.layers[0].is_background and not doc.layers[1].is_background
    assert doc.layers[0].name == "Фон"


def test_groups_become_layers(tmp_path):
    psd = PSDImage.new("RGBA", (8, 8))
    add(psd, rgba(8, 8, (9, 9, 9, 255)), "Низ")
    group = Group.new(psd, "g")
    group.name = "Група"
    add(psd, rgba(2, 2, (0, 255, 0, 255)), "У групі", parent=group)
    group.opacity = 100
    group.visible = False
    add(psd, rgba(2, 2, (255, 0, 0, 255)), "Верх")
    doc = open_file(save(psd, tmp_path))
    assert [layer.name for layer in doc.layers] == ["Низ", "У групі", "Верх"]
    assert not doc.layers[1].visible                         # прихована група — шар прихований
    assert psdio.NOTE_GROUPS in doc.import_notes
    assert psdio.NOTE_GROUP_PROPS in doc.import_notes


def test_clipping_and_fill_opacity_notes(tmp_path):
    psd = PSDImage.new("RGBA", (8, 8))
    add(psd, rgba(8, 8, (9, 9, 9, 255)), "Низ")
    top = add(psd, rgba(8, 8, (200, 9, 9, 255)), "Верх")
    top.clipping = True
    top.opacity = 200
    top.tagged_blocks.set_data(psdio.Tag.BLEND_FILL_OPACITY, 51)
    doc = open_file(save(psd, tmp_path))
    assert psdio.NOTE_CLIPPING in doc.import_notes
    assert psdio.NOTE_FILL_OPACITY in doc.import_notes
    assert doc.layers[1].opacity == pytest.approx(200 / 255 * 51 / 255)


def test_pixels_outside_canvas_cropped(tmp_path):
    psd = PSDImage.new("RGBA", (10, 10))
    add(psd, rgba(6, 6, (255, 0, 0, 255)), "a", left=-2, top=7)
    doc = open_file(save(psd, tmp_path))
    pixels = doc.layers[0].pixels
    assert pixels[7:, :4, 3].all() and not pixels[:7, :, 3].any()
    assert psdio.NOTE_OUTSIDE in doc.import_notes


def test_path_and_default_resolution(tmp_path):
    psd = PSDImage.new("RGBA", (8, 8))
    add(psd, rgba(8, 8, (9, 9, 9, 255)), "a")
    add(psd, rgba(8, 8, (9, 9, 9, 255)), "b")
    path = save(psd, tmp_path)
    doc = open_file(path)
    assert doc.resolution == 72.0
    assert doc.path == path and doc.name == "t.psd"


def test_resolution_from_resources():
    class Info:
        horizontal = 300 << 16
    assert psdio.resolution_of(Info()) == 300.0
    assert psdio.resolution_of(None) == 72.0


def test_classify_kinds():
    """Що робимо з кожним видом шару (див. таблицю в STAGE-7.md)."""
    from psd_tools.api import adjustments, layers
    assert psdio.classify(layers.TypeLayer) == ("raster", psdio.NOTE_TEXT)
    assert psdio.classify(layers.SmartObjectLayer) == ("raster", psdio.NOTE_SMART)
    assert psdio.classify(layers.ShapeLayer) == ("raster", psdio.NOTE_SHAPES)
    assert psdio.classify(adjustments.SolidColorFill) == ("raster", psdio.NOTE_SHAPES)
    assert psdio.classify(adjustments.Curves) == ("adjustment", None)   # етап 8б
    assert psdio.classify(layers.PixelLayer) == ("pixels", None)


def test_flat_psd_without_layers(tmp_path):
    image = Image.new("RGB", (12, 6), (50, 60, 70))
    psd = PSDImage.frompil(image)
    doc = open_file(save(psd, tmp_path))
    assert len(doc.layers) == 1 and doc.layers[0].is_background
    assert tuple(doc.layers[0].pixels[3, 3]) == (50, 60, 70, 255)


def test_grayscale_converted(tmp_path):
    psd = PSDImage.frompil(Image.new("L", (6, 4), 128))
    doc = open_file(save(psd, tmp_path))
    assert tuple(doc.layers[0].pixels[0, 0]) == (128, 128, 128, 255)
    assert psdio.NOTE_MODE in doc.import_notes


def test_broken_file(tmp_path):
    path = tmp_path / "bad.psd"
    path.write_bytes(b"8BPS" + b"\0" * 10)
    with pytest.raises(psdio.PsdError):
        open_file(path)


def test_open_extensions():
    from photonux.io import images
    assert ".psd" not in images.OPEN_EXTENSIONS
    assert psdio.EXTENSION == ".psd"


# --- інтерфейс ------------------------------------------------------------------------

def test_open_in_window_shows_notes(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    psd = PSDImage.new("RGBA", (8, 8))
    group = Group.new(psd, "g")
    add(psd, rgba(2, 2, (0, 255, 0, 255)), "У групі", parent=group)
    path = save(psd, tmp_path)
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: shown.append(args[2]))
    window.open_path(path)
    canvas = window.current_canvas()
    assert canvas.document.layers[0].name == "У групі"
    assert canvas.history.names() == ["Відкрити"]
    assert len(shown) == 1 and "t.psd" in shown[0]
    assert "• Групи шарів" in shown[0]


def test_open_plain_psd_no_notes(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    psd = PSDImage.new("RGBA", (8, 8))
    add(psd, rgba(8, 8, (1, 2, 3, 255)), "a")
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: shown.append(args))
    window.open_path(save(psd, tmp_path))
    assert window.current_canvas() is not None and shown == []


def test_ctrl_s_saves_opened_psd_in_place(window, tmp_path, monkeypatch):
    """7б: документ, відкритий із PSD, Ctrl+S зберігає в той самий PSD."""
    psd = PSDImage.new("RGBA", (8, 8))
    add(psd, rgba(8, 8, (1, 2, 3, 255)), "a")
    path = save(psd, tmp_path)
    window.open_path(path)
    monkeypatch.setattr(window, "save_document_as", lambda path=None: pytest.fail("Save As"))
    assert window.save_document()
    assert open_file(path).layers[0].name == "a"



def test_background_drops_transparency_lock(tmp_path):
    psd = PSDImage.new("RGBA", (8, 8))
    bottom = add(psd, rgba(8, 8, (9, 9, 9, 255)), "Фон")
    bottom.lock(5)   # так CS5 записує «Фон»: прозорість + положення
    path = save(psd, tmp_path)
    flip_layer_count(path)
    layer = open_file(path).layers[0]
    assert layer.is_background and not layer.lock_transparency


def cmyk_with_transparent_layer(tmp_path):
    """CMYK-файл: синій «Фон» і шар із чорною плашкою на прозорому. Під прозорими
    пікселями шару лежать дані «без фарби» (білий) — як у файлах із CS5."""
    psd = PSDImage.new("CMYK", (20, 12))
    add(psd, Image.new("RGB", (20, 12), (60, 160, 230)), "bg")
    layer = add(psd, Image.new("RGB", (10, 6), (255, 255, 255)), "text", left=5, top=3)
    alpha = np.zeros((6, 10), np.uint8)
    alpha[2:4, 2:8] = 255
    for info, channel in zip(layer._record.channel_info, layer._channels):
        if info.id == -1:
            channel.set_data(alpha.tobytes(), 10, 6, 8)
            info.length = len(channel.data) + 2
    return save(psd, tmp_path)


def test_cmyk_layer_keeps_transparency(tmp_path):
    doc = open_file(cmyk_with_transparent_layer(tmp_path))
    text = doc.layers[1].pixels
    assert text[3, 5, 3] == 0                 # прозорий край шару, а не біла плашка
    assert text[5, 7, 3] == 255               # сама «літера» непрозора
    assert psdio.NOTE_MODE in doc.import_notes
    composite = doc.composite()
    assert tuple(composite[3, 5]) == tuple(composite[0, 0])   # під прозорим видно фон
