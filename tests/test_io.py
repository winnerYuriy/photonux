"""Тести відкриття й збереження файлів."""

import json
import zipfile

import numpy as np
import pytest
from PIL import Image

from photonux.core.document import Background, Document
from photonux.io import images, pnx


def gradient(w=40, h=30):
    y, x = np.mgrid[0:h, 0:w]
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., 0] = x * 6
    rgba[..., 1] = y * 8
    rgba[..., 2] = 100
    rgba[..., 3] = 255
    return rgba


def test_png_roundtrip_with_alpha(tmp_path):
    rgba = gradient()
    rgba[0, 0, 3] = 0
    doc = Document.from_pixels("a", rgba, resolution=300)
    path = tmp_path / "a.png"
    images.save(doc, path)
    loaded = images.load(path)
    assert (loaded.layers[0].pixels == rgba).all()
    assert loaded.resolution == pytest.approx(300, abs=0.5)
    assert loaded.name == "a.png"
    assert loaded.path == path


def test_jpg_roundtrip_close(tmp_path):
    doc = Document.from_pixels("a", gradient())
    path = tmp_path / "a.jpg"
    images.save(doc, path, jpeg_quality=12)
    loaded = images.load(path)
    diff = np.abs(loaded.layers[0].pixels.astype(int) - gradient().astype(int))
    assert diff.mean() < 3


def test_jpg_quality_affects_size(tmp_path):
    rng = np.random.default_rng(1)
    noisy = rng.integers(0, 255, (200, 200, 4), dtype=np.uint8)
    noisy[..., 3] = 255
    doc = Document.from_pixels("a", noisy)
    low, high = tmp_path / "low.jpg", tmp_path / "high.jpg"
    images.save(doc, low, jpeg_quality=0)
    images.save(doc, high, jpeg_quality=12)
    assert low.stat().st_size < high.stat().st_size


def test_jpg_transparent_becomes_white(tmp_path):
    doc = Document.new("a", 4, 4, Background.TRANSPARENT)
    path = tmp_path / "t.jpg"
    images.save(doc, path)
    assert (images.load(path).layers[0].pixels[..., :3] > 250).all()


def test_exif_orientation_applied_and_exif_kept(tmp_path):
    # Фото «з телефону»: збережене лежачи 4×2, а EXIF каже повернути на 90°
    src = Image.new("RGB", (4, 2), (255, 255, 255))
    src.putpixel((0, 0), (255, 0, 0))
    exif = Image.Exif()
    exif[0x0112] = 6        # Orientation: повернути на 90° за годинниковою
    exif[0x0110] = "TestCam"  # модель камери
    path = tmp_path / "phone.jpg"
    src.save(path, quality=100, exif=exif)

    doc = images.load(path)
    assert doc.size() == (2, 4)  # тепер стоїть вертикально

    out = tmp_path / "out.jpg"
    images.save(doc, out)
    saved = Image.open(out).getexif()
    assert saved.get(0x0110) == "TestCam"     # дані камери збережено
    assert saved.get(0x0112, 1) == 1           # орієнтацію вже застосовано


def test_flattens_layers_but_keeps_document(tmp_path):
    doc = Document.new("a", 2, 2, Background.WHITE)
    doc.add_layer("Шар 1", np.full((2, 2, 4), (0, 0, 0, 255), np.uint8))
    images.save(doc, tmp_path / "f.png")
    assert len(doc.layers) == 2
    assert (images.load(tmp_path / "f.png").layers[0].pixels[..., :3] == 0).all()


def test_pnx_roundtrip(tmp_path):
    doc = Document.new("a", 5, 4, Background.WHITE, resolution=240)
    layer = doc.add_layer("Шар 1", gradient(5, 4))
    layer.opacity = 0.5
    layer.visible = False
    doc.exif = b"Exif\x00\x00test"
    path = tmp_path / "a.pnx"
    pnx.save(doc, path)

    loaded = pnx.load(path)
    assert loaded.size() == (5, 4)
    assert loaded.resolution == 240
    assert [l.name for l in loaded.layers] == [doc.layers[0].name, "Шар 1"]
    assert loaded.layers[1].opacity == 0.5
    assert loaded.layers[1].visible is False
    assert (loaded.layers[1].pixels == layer.pixels).all()
    assert loaded.exif == doc.exif
    assert loaded.name == "a.pnx"


def test_pnx_keeps_masks(tmp_path):
    doc = Document.new("a", 5, 4, Background.WHITE)
    layer = doc.add_layer("Шар 1", gradient(5, 4))
    layer.mask = np.zeros((4, 5), np.uint8)
    layer.mask[:, :2] = 255
    layer.mask_enabled = False
    layer.mask_linked = False
    layer.mask_density = 0.25
    layer.mask_feather = 3.5
    layer.mask_default = 0
    pnx.save(doc, tmp_path / "m.pnx")
    loaded = pnx.load(tmp_path / "m.pnx").layers
    assert loaded[0].mask is None
    assert (loaded[1].mask == layer.mask).all()
    assert loaded[1].mask_props() == layer.mask_props()


def test_pnx_is_readable_zip(tmp_path):
    doc = Document.new("a", 2, 2)
    path = tmp_path / "a.pnx"
    pnx.save(doc, path)
    with zipfile.ZipFile(path) as z:
        meta = json.loads(z.read("document.json"))
    assert meta["format"] == "photonux"
    assert meta["version"] == pnx.FORMAT_VERSION


def test_pnx_minimal_old_file_gets_defaults(tmp_path):
    """Файл версії 1 без необов'язкових полів відкривається з типовими значеннями."""
    path = tmp_path / "old.pnx"
    png = tmp_path / "l.png"
    Image.new("RGBA", (3, 2), (1, 2, 3, 255)).save(png)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("document.json", json.dumps({
            "format": "photonux", "version": 1, "width": 3, "height": 2,
            "layers": [{"name": "Фон", "file": "layers/0.png"}],
        }))
        z.write(png, "layers/0.png")
    doc = pnx.load(path)
    assert doc.resolution == 72
    assert doc.layers[0].opacity == 1.0 and doc.layers[0].visible


def test_pnx_newer_version_refused(tmp_path):
    path = tmp_path / "new.pnx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("document.json", json.dumps({"format": "photonux", "version": 999}))
    with pytest.raises(pnx.FormatError):
        pnx.load(path)


def test_open_any_dispatches(tmp_path):
    doc = Document.new("a", 2, 2)
    pnx.save(doc, tmp_path / "a.pnx")
    images.save(doc, tmp_path / "a.png")
    from photonux.io import open_file
    assert open_file(tmp_path / "a.pnx").name == "a.pnx"
    assert open_file(tmp_path / "a.png").name == "a.png"


def test_pnx_keeps_layer_flags_modes_and_active(tmp_path):
    doc = Document.new("a", 2, 2, Background.WHITE)
    top = doc.add_layer("Шар 1", np.zeros((2, 2, 4), np.uint8))
    top.blend_mode = "screen"
    top.lock_transparency = True
    top.lock_all = True
    doc.active = 1
    path = tmp_path / "a.pnx"
    pnx.save(doc, path)
    back = pnx.load(path)
    assert back.layers[0].is_background and not back.layers[1].is_background
    assert back.layers[1].blend_mode == "screen"
    assert back.layers[1].lock_transparency and back.layers[1].lock_all
    assert back.active == 1


def test_pnx_keeps_groups_clipping_and_colors(tmp_path):
    # Версія 4: групи, вкладеність, згорнутість, обтравлювання, колір рядка
    from photonux.core import group_commands as gc
    from photonux.core import groups as gr
    from photonux.core import layer_commands as lc
    from photonux.core.history import History

    doc = Document.new("A", 4, 3, Background.WHITE)
    hist = History(doc, "Новий")
    for _ in range(3):
        hist.push(lc.NewLayerCommand())
    hist.push(gc.ClippingMaskCommand([3], True))
    hist.push(gc.GroupLayersCommand([2, 3], mode="normal", opacity=0.4, color="green"))
    group = doc.layers[doc.active]
    group.expanded = False
    group.mask = np.full((3, 4), 200, np.uint8)
    doc.layers[1].color = "red"
    path = tmp_path / "groups.pnx"
    pnx.save(doc, path)
    back = pnx.load(path)
    assert [(l.name, l.depth, l.is_group, l.clipped, l.color) for l in back.layers] == \
        [(l.name, l.depth, l.is_group, l.clipped, l.color) for l in doc.layers]
    g = back.layers[4]
    assert g.blend_mode == "normal" and g.opacity == 0.4 and not g.expanded
    assert g.mask is not None and int(g.mask[0, 0]) == 200
    assert gr.is_valid(back.layers)
    np.testing.assert_array_equal(back.composite(), doc.composite())


def test_pnx_broken_group_structure_refused(tmp_path):
    path = tmp_path / "bad.pnx"
    doc = Document.new("A", 2, 2, Background.WHITE)
    doc.layers[0].depth = 3
    pnx.save(doc, path)
    with pytest.raises(pnx.FormatError):
        pnx.load(path)


def test_loses_layers():
    from photonux.core.document import Document
    from photonux.io.images import loses_layers
    doc = Document.new("a", 4, 4)
    assert not loses_layers(doc)
    doc.add_layer("b", np.zeros((4, 4, 4), np.uint8))
    assert loses_layers(doc)
