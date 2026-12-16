"""Ескіз у файлі, зв'язок маски з шаром і вибраний шар у PNX і PSD.

Вибраний шар перевіряємо й на файлах, де ресурси вибору записані так, як їх
можуть записати інші програми: номер «Layer state» (1024) з «кінцями груп» і без
них, а також з одним вибраним шаром у «Layer selection ID(s)» (1069).
"""

import io
import json
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from psd_tools import PSDImage
from psd_tools.constants import Resource

from photonux.core.document import Background, Document
from photonux.io import open_file, pnx, save_file
from photonux.io import psd as psdio

from test_psd_groups import doc_with_groups

ROOT = Path(__file__).resolve().parents[1]
THUMBNAILER = ROOT / "packaging" / "thumbnailer" / "photonux-thumbnailer"


def wide_doc(w=600, h=300):
    doc = Document.new("w", w, h, Background.WHITE)
    pixels = np.zeros((h, w, 4), np.uint8)
    pixels[:, : w // 2] = (255, 0, 0, 255)            # ліва половина червона
    doc.add_layer("Червоне", pixels)
    return doc


# --- 1. Ескіз ----------------------------------------------------------------------

def test_pnx_has_thumbnail_like_openraster(tmp_path):
    doc = wide_doc()
    path = tmp_path / "a.pnx"
    pnx.save(doc, path)
    with zipfile.ZipFile(path) as z:
        thumb = Image.open(io.BytesIO(z.read("Thumbnails/thumbnail.png")))
        thumb.load()
    assert thumb.size == (256, 128)                    # пропорції збережено
    assert thumb.mode == "RGBA"
    r, g, b, a = thumb.getpixel((20, 64))
    assert r > 240 and g < 15 and b < 15 and a == 255
    assert thumb.getpixel((236, 64))[:3] == (255, 255, 255)


def test_pnx_small_document_thumbnail_not_enlarged(tmp_path):
    doc = Document.new("s", 40, 30, Background.TRANSPARENT)
    path = tmp_path / "s.pnx"
    pnx.save(doc, path)
    with zipfile.ZipFile(path) as z:
        thumb = Image.open(io.BytesIO(z.read("Thumbnails/thumbnail.png")))
        assert thumb.size == (40, 30)
        assert thumb.getpixel((0, 0))[3] == 0          # прозорість лишається


def test_pnx_recovery_copy_without_thumbnail(tmp_path):
    path = tmp_path / "r.pnx"
    pnx.save(wide_doc(), path, thumbnail=False)
    with zipfile.ZipFile(path) as z:
        assert pnx.THUMBNAIL_NAME not in z.namelist()
    assert pnx.load(path).size() == (600, 300)


def test_pnx_thumbnail_does_not_change_format_version(tmp_path):
    path = tmp_path / "v.pnx"
    pnx.save(wide_doc(), path)
    with zipfile.ZipFile(path) as z:
        assert json.loads(z.read("document.json"))["version"] == pnx.FORMAT_VERSION


def test_psd_has_thumbnail_resource(tmp_path):
    doc = wide_doc()
    path = tmp_path / "a.psd"
    save_file(doc, path)
    psd = PSDImage.open(path)
    raw = psd.image_resources.get_data(Resource.THUMBNAIL_RESOURCE)
    assert raw is not None
    thumb = psd.thumbnail()
    assert thumb.size == (160, 80)
    r, g, b = thumb.convert("RGB").getpixel((10, 40))
    assert r > 230 and g < 30 and b < 30               # RGB, а не BGR (1033)


def test_psd_thumbnail_header_matches_spec(tmp_path):
    rgba = np.zeros((90, 300, 4), np.uint8)            # повністю прозоре
    data = psdio.thumbnail_resource(rgba)
    fmt, w, h, row, total, size, bits, planes = struct.unpack(">6IHH", data[:28])
    assert (fmt, w, h, bits, planes) == (1, 160, 48, 24, 1)
    assert row == (160 * 24 + 31) // 32 * 4 and total == row * 48
    assert size == len(data) - 28
    jpeg = Image.open(io.BytesIO(data[28:]))
    assert jpeg.format == "JPEG" and jpeg.size == (160, 48)
    assert min(jpeg.convert("RGB").getpixel((5, 5))) > 245   # прозоре — на білому


def test_psd_without_max_compatibility_still_has_thumbnail(tmp_path):
    path = tmp_path / "n.psd"
    save_file(wide_doc(), path, maximize=False)
    assert PSDImage.open(path).thumbnail().size == (160, 80)
    assert open_file(path).size() == (600, 300)


def test_thumbnailer_copies_embedded_png(tmp_path):
    path = tmp_path / "a.pnx"
    pnx.save(wide_doc(), path)
    out = tmp_path / "out.png"
    result = subprocess.run([sys.executable, "-I", str(THUMBNAILER), str(path), str(out)],
                            capture_output=True)
    assert result.returncode == 0, result.stderr
    with zipfile.ZipFile(path) as z:
        assert out.read_bytes() == z.read(pnx.THUMBNAIL_NAME)


def test_thumbnailer_fails_quietly_without_thumbnail(tmp_path):
    path = tmp_path / "old.pnx"
    pnx.save(wide_doc(), path, thumbnail=False)
    out = tmp_path / "out.png"
    result = subprocess.run([sys.executable, "-I", str(THUMBNAILER), str(path), str(out)],
                            capture_output=True)
    assert result.returncode == 1 and not out.exists()


def test_thumbnailer_entry_points_to_script():
    text = (ROOT / "packaging" / "thumbnailer" / "photonux.thumbnailer").read_text()
    assert "MimeType=application/x-photonux;" in text
    assert "Exec=/usr/libexec/photonux-thumbnailer %i %o" in text
    spec = (ROOT / "packaging" / "rpm" / "photonux.spec").read_text()
    assert "%{_datadir}/thumbnailers/photonux.thumbnailer" in spec
    assert "%{_libexecdir}/photonux-thumbnailer" in spec


# --- 2. Зв'язок маски з шаром -------------------------------------------------------

def masked_doc(linked: bool):
    doc = Document.new("m", 20, 16, Background.WHITE)
    pixels = np.zeros((16, 20, 4), np.uint8)
    pixels[6:12, 8:18] = (0, 0, 255, 255)              # шар не з кута полотна
    layer = doc.add_layer("Шар", pixels)
    layer.mask = np.full((16, 20), 255, np.uint8)
    layer.mask[:, 12:] = 0
    layer.mask_linked = linked
    return doc


@pytest.mark.parametrize("linked", [True, False])
def test_pnx_keeps_mask_link(tmp_path, linked):
    path = tmp_path / "m.pnx"
    pnx.save(masked_doc(linked), path)
    assert pnx.load(path).layers[1].mask_linked is linked


@pytest.mark.parametrize("linked", [True, False])
def test_psd_keeps_mask_link(tmp_path, linked):
    doc = masked_doc(linked)
    path = tmp_path / "m.psd"
    save_file(doc, path)
    back = open_file(path)
    layer = back.layers[1]
    assert layer.mask_linked is linked
    np.testing.assert_array_equal(layer.mask, doc.layers[1].mask)   # маска не зсунулась
    np.testing.assert_array_equal(layer.pixels, doc.layers[1].pixels)
    flags = PSDImage.open(path)[1].mask.flags
    assert flags.pos_relative_to_layer is (not linked)


def test_psd_unlinked_mask_layer_starts_at_canvas_corner(tmp_path):
    # Відв'язана маска: кут шару в (0, 0), щоб положення маски не залежало від того,
    # від чого програма відлічує її координати
    path = tmp_path / "m.psd"
    save_file(masked_doc(False), path)
    left, top, _, _ = PSDImage.open(path)[1].bbox
    assert (left, top) == (0, 0)
    path2 = tmp_path / "l.psd"
    save_file(masked_doc(True), path2)
    left, top, _, _ = PSDImage.open(path2)[1].bbox
    assert (left, top) == (8, 6)                      # зв'язана — як і раніше, обрізано


def test_psd_group_mask_link(tmp_path):
    doc = doc_with_groups()
    doc.layers[2].mask_linked = False                  # група «Хмари» з маскою
    path = tmp_path / "g.psd"
    save_file(doc, path)
    back = open_file(path)
    assert back.layers[2].mask_linked is False
    np.testing.assert_array_equal(back.layers[2].mask, doc.layers[2].mask)


# --- 4. Вибраний шар ---------------------------------------------------------------

def patch_resources(path: Path, changes: dict[int, bytes | None]) -> None:
    """Замінити (bytes) або прибрати (None) ресурси зображення у файлі PSD."""
    data = path.read_bytes()
    pos = 26
    pos += 4 + struct.unpack(">I", data[pos:pos + 4])[0]
    length = struct.unpack(">I", data[pos:pos + 4])[0]
    start, end = pos + 4, pos + 4 + length
    blocks, p = [], start
    while p < end:
        key = struct.unpack(">H", data[p + 4:p + 6])[0]
        name_len = data[p + 6]
        name_size = 1 + name_len + ((1 + name_len) % 2)
        q = p + 6 + name_size
        size = struct.unpack(">I", data[q:q + 4])[0]
        body = data[q + 4:q + 4 + size]
        blocks.append((key, body))
        p = q + 4 + size + size % 2
    out = b""
    for key, body in blocks:
        if key in changes:
            body = changes.pop(key)
            if body is None:
                continue
        out += psdio._resource(key, body)
    for key, body in changes.items():
        if body is not None:
            out += psdio._resource(key, body)
    path.write_bytes(data[:pos] + struct.pack(">I", len(out)) + out + data[end:])


def state(index: int) -> bytes:
    return struct.pack(">H", index)


def selection(*ids: int) -> bytes:
    return struct.pack(">H", len(ids)) + b"".join(struct.pack(">I", i) for i in ids)


def record_numbers(doc):
    """Номер запису (знизу, з «кінцями груп») і номер без них для кожного шару."""
    order = psdio.records_order(doc.layers)
    with_dividers = {i: n for n, (kind, i) in enumerate(order) if kind == "layer"}
    plain = {i: n for n, i in enumerate(i for kind, i in order if kind == "layer")}
    return with_dividers, plain


@pytest.mark.parametrize("active", range(8))
def test_psd_restores_any_selected_layer_with_groups(tmp_path, active):
    # Серед них: група (4), шар у згорнутій групі (1, 3), вкладена група (2)
    doc = doc_with_groups()
    doc.active = active
    path = tmp_path / "g.psd"
    save_file(doc, path)
    assert open_file(path).active == active


@pytest.mark.parametrize("active", [1, 2, 3, 4, 5, 7])
def test_psd_layer_state_without_dividers(tmp_path, active):
    """Номер 1024 без «кінців груп» і той самий шар у 1069 — вибрано його."""
    doc = doc_with_groups()
    path = tmp_path / "g.psd"
    save_file(doc, path)
    with_dividers, plain = record_numbers(doc)
    patch_resources(path, {1024: state(plain[active]),
                           1069: selection(with_dividers[active] + 1)})
    assert open_file(path).active == active


@pytest.mark.parametrize("active", [1, 4, 6])
def test_psd_selection_ids_win_over_wrong_layer_state(tmp_path, active):
    doc = doc_with_groups()
    path = tmp_path / "g.psd"
    save_file(doc, path)
    with_dividers, _ = record_numbers(doc)
    patch_resources(path, {1024: state(with_dividers[0]),       # вказує на «Фон»
                           1069: selection(with_dividers[active] + 1)})
    assert open_file(path).active == active


def test_psd_layer_state_alone(tmp_path):
    doc = doc_with_groups()
    path = tmp_path / "g.psd"
    save_file(doc, path)
    with_dividers, _ = record_numbers(doc)
    patch_resources(path, {1024: state(with_dividers[3]), 1069: None})
    assert open_file(path).active == 3


def test_psd_multi_selection_takes_target_from_layer_state(tmp_path):
    doc = doc_with_groups()
    path = tmp_path / "g.psd"
    save_file(doc, path)
    with_dividers, plain = record_numbers(doc)
    patch_resources(path, {1024: state(plain[1]),
                           1069: selection(with_dividers[5] + 1, with_dividers[1] + 1)})
    back = open_file(path)
    assert back.active == 1
    assert [back.layers.index(layer) for layer in back.picked] == [1, 5]


def test_psd_multi_selection_without_matching_state_takes_topmost(tmp_path):
    doc = doc_with_groups()
    path = tmp_path / "g.psd"
    save_file(doc, path)
    with_dividers, _ = record_numbers(doc)
    patch_resources(path, {1024: state(9999),
                           1069: selection(with_dividers[5] + 1, with_dividers[1] + 1)})
    assert open_file(path).active == 5


def test_pnx_restores_active_and_picked_in_groups(tmp_path):
    doc = doc_with_groups()
    doc.select_layers([1, 3, 6], active=3)
    path = tmp_path / "g.pnx"
    pnx.save(doc, path)
    back = pnx.load(path)
    assert back.active == 3
    assert [back.layers.index(layer) for layer in back.picked] == [1, 3, 6]


def test_pnx_single_selection_writes_no_picked(tmp_path):
    doc = doc_with_groups()
    doc.active = 4
    path = tmp_path / "g.pnx"
    pnx.save(doc, path)
    with zipfile.ZipFile(path) as z:
        assert json.loads(z.read("document.json"))["picked"] == []
    back = pnx.load(path)
    assert back.active == 4 and back.picked == []


def test_pnx_bad_picked_is_corruption(tmp_path):
    doc = doc_with_groups()
    path = tmp_path / "g.pnx"
    pnx.save(doc, path)
    with zipfile.ZipFile(path) as z:
        members = {name: z.read(name) for name in z.namelist()}
    meta = json.loads(members["document.json"])
    meta["picked"] = "1,2"
    members["document.json"] = json.dumps(meta).encode()
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    with pytest.raises(pnx.FormatError):
        pnx.load(path)

