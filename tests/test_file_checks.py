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


# --- SEC-M3, SEC-M4, PNX-L1 повного аудиту (тести T-10–T-17 плану) ---

def _write_pnx_stream(path, meta_bytes_len, layer_member=None):
    """PNX, у якому document.json чи шар розпаковуються у великий обсяг, а файл маленький."""
    meta = json.dumps(_meta()).encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        with z.open("document.json", "w", force_zip64=True) as f:
            f.write(meta)
            left = meta_bytes_len - len(meta)
            chunk = b" " * 2**20
            while left > 0:
                f.write(chunk[:left])
                left -= len(chunk)
        if layer_member:
            with z.open("layers/0.png", "w", force_zip64=True) as f:
                for _ in range(layer_member // 2**20):
                    f.write(b"\0" * 2**20)
        else:
            z.writestr("layers/0.png", _png(100, 100))


def test_pnx_oversized_json_is_rejected_before_reading(tmp_path, monkeypatch):
    """T-10 (швидкий варіант): document.json більший за межу не читається в пам'ять."""
    monkeypatch.setattr(pnx, "MAX_JSON_BYTES", 2**20)
    path = tmp_path / "big.pnx"
    _write_pnx_stream(path, 3 * 2**20)
    read = []
    original = zipfile.ZipFile.read
    monkeypatch.setattr(zipfile.ZipFile, "read",
                        lambda self, name, *a: read.append(name) or original(self, name, *a))
    with pytest.raises(pnx.FormatError):
        pnx.load(path)
    assert "document.json" not in read


def test_pnx_oversized_layer_is_rejected_before_reading(tmp_path, monkeypatch):
    """T-11 (швидкий варіант): член шару, більший за можливий PNG полотна, не читається."""
    path = tmp_path / "big.pnx"
    _write_pnx_stream(path, 0, layer_member=8 * 2**20)   # полотно 100×100 — це ~40 КБ
    read = []
    original = zipfile.ZipFile.read
    monkeypatch.setattr(zipfile.ZipFile, "read",
                        lambda self, name, *a: read.append(name) or original(self, name, *a))
    with pytest.raises(pnx.FormatError):
        pnx.load(path)
    assert "layers/0.png" not in read


def _peak_mb(func):
    import tracemalloc
    tracemalloc.start()
    try:
        func()
    except Exception:   # noqa: BLE001 — тут цікавить лише пам'ять
        pass
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return peak / 2**20


@pytest.mark.slow
def test_pnx_400mb_json_uses_little_memory(tmp_path):
    """T-10: document.json 400 МБ у файлі на кілька сотень КБ — FormatError, пік < 50 МБ."""
    path = tmp_path / "bomb.pnx"
    _write_pnx_stream(path, 400 * 2**20)
    assert path.stat().st_size < 2 * 2**20
    with pytest.raises(pnx.FormatError):
        pnx.load(path)
    assert _peak_mb(lambda: pnx.load(path)) < 50


@pytest.mark.slow
def test_pnx_300mb_layer_uses_little_memory(tmp_path):
    """T-11: член шару 300 МБ нулів — FormatError до читання, пік < 50 МБ."""
    path = tmp_path / "bomb.pnx"
    _write_pnx_stream(path, 0, layer_member=300 * 2**20)
    with pytest.raises(pnx.FormatError):
        pnx.load(path)
    assert _peak_mb(lambda: pnx.load(path)) < 50


@pytest.mark.parametrize("change", [
    {"width": 1e400},                          # T-12: OverflowError
    {"global_light": [30]},                    # T-13: IndexError
    {"global_light": "x"},
    {"version": 1e400},
    {"layers": [{"name": "Фон", "file": "layers/0.png", "opacity": 1e400}]},
    {"layers": [{"name": "Фон", "file": "layers/0.png", "depth": 1e400}]},
], ids=["width-inf", "light-short", "light-str", "version-inf", "opacity-inf", "depth-inf"])
def test_pnx_bad_values_give_format_error(tmp_path, change):
    meta = {**_meta(), **change}
    path = tmp_path / "bad.pnx"
    _write_pnx(path, json.dumps(meta), {"layers/0.png": _png(100, 100)})
    with pytest.raises(pnx.FormatError):
        pnx.load(path)


def test_pnx_layer_that_is_not_an_image(tmp_path):
    """T-16: шар — не зображення: FormatError, а не UnidentifiedImageError."""
    path = tmp_path / "bad.pnx"
    _write_pnx(path, _meta(), {"layers/0.png": b"not an image at all"})
    with pytest.raises(pnx.FormatError):
        pnx.load(path)


@pytest.mark.parametrize("value,expected", [(5.0, 1.0), (-1, 0.0), (0.25, 0.25)])
def test_pnx_opacity_is_clamped(tmp_path, value, expected):
    """T-14: непрозорість і «Заливка» поза 0–1 обмежуються."""
    layers = [{"name": "Фон", "file": "layers/0.png", "opacity": value, "fill_opacity": value}]
    path = tmp_path / "o.pnx"
    _write_pnx(path, _meta(layers=layers), {"layers/0.png": _png(100, 100)})
    layer = pnx.load(path).layers[0]
    assert layer.opacity == expected and layer.fill_opacity == expected


def test_pnx_unknown_blend_mode_becomes_normal_with_note(tmp_path):
    """T-15: невідомий режим — «Звичайний» з приміткою імпорту."""
    layers = [{"name": "Фон", "file": "layers/0.png", "blend_mode": "bogus"}]
    path = tmp_path / "b.pnx"
    _write_pnx(path, _meta(layers=layers), {"layers/0.png": _png(100, 100)})
    doc = pnx.load(path)
    assert doc.layers[0].blend_mode == "normal"
    assert doc.import_notes


def test_pnx_missing_file_is_not_called_damaged(tmp_path):
    with pytest.raises(FileNotFoundError):
        pnx.load(tmp_path / "nope.pnx")


def _psd_with_huge_layer(tmp_path, side):
    from psd_tools import PSDImage
    from psd_tools.api.layers import PixelLayer
    doc = PSDImage.new("RGB", (100, 100))
    layer = PixelLayer.frompil(Image.new("RGBA", (side, side), (255, 0, 0, 255)), doc, "huge", 0, 0)
    doc.append(layer)
    path = tmp_path / "huge.psd"
    doc.save(path)
    return path


def test_psd_layer_much_larger_than_canvas_is_not_decoded(tmp_path, monkeypatch):
    """T-17 (швидкий варіант): шар у 16+ разів більший за полотно не розпаковується цілком."""
    monkeypatch.setattr(psd, "MIN_OVERSIZE_PIXELS", 0)
    path = _psd_with_huge_layer(tmp_path, 1000)        # 1 Мп при полотні 0,01 Мп
    decoded = []
    original = psd._layer_image
    monkeypatch.setattr(psd, "_layer_image", lambda record: decoded.append(record) or original(record))
    doc = psd.load(path)
    assert decoded == []
    assert psd.NOTE_HUGE_LAYERS in doc.import_notes
    assert doc.size() == (100, 100)


def test_psd_layer_slightly_larger_than_canvas_still_opens(tmp_path):
    from psd_tools import PSDImage
    from psd_tools.api.layers import PixelLayer
    image = PSDImage.new("RGB", (100, 100))
    image.append(PixelLayer.frompil(Image.new("RGBA", (300, 300), (0, 255, 0, 255)), image, "big",
                                    -100, -100))
    path = tmp_path / "ok.psd"
    image.save(path)
    doc = psd.load(path)
    assert tuple(doc.layers[-1].pixels[50, 50]) == (0, 255, 0, 255)


@pytest.mark.slow
def test_psd_12000_layer_on_100_canvas_uses_little_memory(tmp_path):
    """T-17: полотно 100×100, шар 12000×12000 — пік < 200 МБ."""
    path = _psd_with_huge_layer(tmp_path, 12000)
    assert _peak_mb(lambda: psd.load(path)) < 200
