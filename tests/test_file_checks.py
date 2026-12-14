"""Перевірка розмірів і будови файлів (знахідки 5, 7, 9 аудиту)."""

import io
import json
import zipfile

import numpy as np
import pytest
from PIL import Image

from photonux.core.document import Document
from photonux.io import images, limits, pnx, psd


def _png(width, height, mode="RGBA"):
    buf = io.BytesIO()
    Image.new(mode, (width, height)).save(buf, "PNG")
    return buf.getvalue()


def _write_pnx(path, meta, files=None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("document.json", meta if isinstance(meta, str) else json.dumps(meta))
        for name, data in (files or {}).items():
            z.writestr(name, data)


def _meta(width=100, height=100, layers=None):
    return {"format": "photonux", "version": 5, "width": width, "height": height,
            "layers": layers if layers is not None else
            [{"name": "Фон", "file": "layers/0.png"}]}


# --- .pnx: будова й розміри (знахідка 5) ---

def test_pnx_layer_of_wrong_size_is_rejected(tmp_path):
    path = tmp_path / "a.pnx"
    _write_pnx(path, _meta(), {"layers/0.png": _png(50, 30)})
    with pytest.raises(pnx.FormatError, match="50×30"):
        pnx.load(path)


def test_pnx_mask_of_wrong_size_is_rejected(tmp_path):
    path = tmp_path / "a.pnx"
    layers = [{"name": "Шар", "file": "layers/0.png", "mask": {"file": "masks/0.png"}}]
    _write_pnx(path, _meta(layers=layers),
               {"layers/0.png": _png(100, 100), "masks/0.png": _png(10, 10, "L")})
    with pytest.raises(pnx.FormatError, match="10×10"):
        pnx.load(path)


@pytest.mark.parametrize("width,height", [(-5, 100), (0, 100), (100, 0)])
def test_pnx_bad_size_is_rejected(tmp_path, width, height):
    path = tmp_path / "a.pnx"
    _write_pnx(path, _meta(width, height, layers=[]))
    with pytest.raises(pnx.FormatError):
        pnx.load(path)


@pytest.mark.parametrize("meta", [
    "[1, 2, 3]",                                                     # не словник
    json.dumps({**_meta(), "layers": "шари"}),                       # layers не список
    json.dumps({**_meta(), "layers": [5]}),                          # шар не словник
    json.dumps({**_meta(), "width": "широкий"}),                     # ширина не число
    "{не json",
])
def test_pnx_broken_json_gives_format_error(tmp_path, meta):
    path = tmp_path / "a.pnx"
    _write_pnx(path, meta, {"layers/0.png": _png(100, 100)})
    with pytest.raises(pnx.FormatError):
        pnx.load(path)


def test_pnx_good_file_still_loads(tmp_path):
    doc = Document.new("a", 30, 20)
    doc.add_layer("b", np.zeros((20, 30, 4), np.uint8))
    doc.layers[1].mask = np.full((20, 30), 255, np.uint8)
    pnx.save(doc, tmp_path / "a.pnx")
    loaded = pnx.load(tmp_path / "a.pnx")
    assert loaded.size() == (30, 20) and len(loaded.layers) == 2


# --- межі пам'яті (знахідка 7) ---

def test_check_size_rejects_when_memory_is_short(monkeypatch):
    monkeypatch.setattr(limits, "available_memory", lambda: 100 * 2**20)   # 100 МБ
    with pytest.raises(limits.TooLargeError, match="ГБ"):
        limits.check_size(10000, 10000, layers=3)
    limits.check_size(100, 100, layers=3)   # маленький документ проходить


def test_check_size_without_memory_info(monkeypatch):
    monkeypatch.setattr(limits, "available_memory", lambda: None)
    limits.check_size(20000, 20000, layers=2)   # не знаємо пам'ять — не заважаємо


def test_check_size_rejects_too_many_pixels(monkeypatch):
    monkeypatch.setattr(limits, "available_memory", lambda: None)
    with pytest.raises(limits.TooLargeError):
        limits.check_size(limits.MAX_SIDE + 1, 10, layers=1)


def test_pnx_too_large_for_memory(tmp_path, monkeypatch):
    path = tmp_path / "big.pnx"
    _write_pnx(path, _meta(40000, 30000, layers=[]))
    monkeypatch.setattr(limits, "available_memory", lambda: 2**30)
    with pytest.raises(limits.TooLargeError):
        pnx.load(path)


def test_psd_too_large_for_memory(tmp_path, monkeypatch):
    doc = Document.new("a", 300, 200)
    psd.save(doc, tmp_path / "a.psd")
    monkeypatch.setattr(limits, "available_memory", lambda: 2**10)
    with pytest.raises(limits.TooLargeError):
        psd.load(tmp_path / "a.psd")


def test_image_too_large_for_memory(tmp_path, monkeypatch):
    path = tmp_path / "a.png"
    Image.new("RGB", (300, 200)).save(path)
    monkeypatch.setattr(limits, "available_memory", lambda: 2**10)
    with pytest.raises(limits.TooLargeError):
        images.load(path)


def test_decompression_bomb_gets_clear_message(tmp_path, monkeypatch):
    path = tmp_path / "a.png"
    Image.new("RGB", (300, 200)).save(path)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(limits.TooLargeError, match="60 000"):
        images.load(path)


def test_pillow_limit_is_set_by_photonux():
    assert Image.MAX_IMAGE_PIXELS == limits.MAX_PIXELS


# --- PSD понад 30000 пікселів (знахідка 9) ---

def test_psd_save_rejects_more_than_30000(tmp_path, monkeypatch):
    doc = Document("wide", psd.MAX_PSD_SIDE + 1, 1)
    path = tmp_path / "wide.psd"
    with pytest.raises(limits.TooLargeError, match="30000"):
        psd.save(doc, path)
    assert not path.exists()


def test_psd_save_at_limit_still_works(tmp_path):
    doc = Document.new("a", 10, 10)
    psd.save(doc, tmp_path / "a.psd")
    assert psd.load(tmp_path / "a.psd").size() == (10, 10)
