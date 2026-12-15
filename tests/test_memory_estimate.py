"""INFO-3 аудиту: оцінка пам'яті перед відкриттям і перед фільтром не занижена.

Реальний пік відкриття фото 8K — 5 розмірів шару (стиснені дані, розкодоване
зображення, RGBA, масив NumPy, знімок «Історії»), а стара формула давала 2.
Фільтри теж беруть кілька копій шару; перевірки перед ними не було зовсім.
"""

import gc
import os
import subprocess
import sys
import tracemalloc
import weakref
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from photonux.core import filters as fl
from photonux.core.document import Document
from photonux.io import images, limits, pnx, psd
from photonux.ui.new_dialog import NewDocumentParams

LAYER = 1000 * 1000 * 4


# --- відкриття ------------------------------------------------------------------------

def test_one_layer_needs_room_for_decoding(monkeypatch):
    """Фото 1000×1000: виміряний пік — трохи більше 5 розмірів шару, тож 5 замало."""
    monkeypatch.setattr(limits, "available_memory", lambda: LAYER * 5)
    with pytest.raises(limits.TooLargeError):
        limits.check_size(1000, 1000, layers=1)
    monkeypatch.setattr(limits, "available_memory", lambda: LAYER * 6)
    limits.check_size(1000, 1000, layers=1)


def test_estimate_grows_by_one_layer_per_layer():
    one = limits.memory_needed(1000, 1000, layers=1)
    assert limits.memory_needed(1000, 1000, layers=8) - one == 7 * LAYER


def test_extra_bytes_count(monkeypatch):
    """PSD: поки шари перетворюються, psd-tools тримає в пам'яті ще й сам файл."""
    monkeypatch.setattr(limits, "available_memory", lambda: LAYER * 6)
    limits.check_size(1000, 1000, layers=1)
    with pytest.raises(limits.TooLargeError):
        limits.check_size(1000, 1000, layers=1, extra=LAYER)


def test_psd_counts_file_size(tmp_path, monkeypatch):
    doc = Document.from_pixels("x", np.full((100, 100, 4), 200, np.uint8))
    path = tmp_path / "a.psd"
    psd.save(doc, path)
    seen = []
    monkeypatch.setattr(limits, "check_size",
                        lambda w, h, layers, extra=0: seen.append((w, h, extra)))
    psd.load(path)
    assert seen[0] == (100, 100, os.path.getsize(path))


def test_psd_load_frees_psd_tools_objects(tmp_path, monkeypatch):
    """Після відкриття PSD розібраний файл не висить у пам'яті до прибирання сміття.

    psd-tools тримає дані в циклічних посиланнях: без gc.collect() 8 шарів 8K
    займали після відкриття 2,1 ГБ замість 1,1 ГБ."""
    doc = Document.from_pixels("x", np.full((50, 50, 4), 200, np.uint8))
    path = tmp_path / "a.psd"
    psd.save(doc, path)
    real = psd.PSDImage.open
    refs = []

    def tracked(*args, **kwargs):
        image = real(*args, **kwargs)
        refs.append(weakref.ref(image))
        return image
    monkeypatch.setattr(psd.PSDImage, "open", tracked)
    gc.disable()
    try:
        psd.load(path)
        assert refs and refs[0]() is None
    finally:
        gc.enable()


# --- фільтри --------------------------------------------------------------------------

CASES = [
    (fl.GAUSSIAN_BLUR, {"radius": 2.0}),
    (fl.GAUSSIAN_BLUR, {"radius": 60.0}),
    ("unsharp_mask", {"amount": 100, "radius": 5.0, "threshold": 0}),
    ("median", {"radius": 3}),
    (fl.ADD_NOISE, None),
    ("dust_and_scratches", None),
    ("blur", None),
    ("sharpen_more", None),
]


def _peak(doc, key, params):
    tracemalloc.start()
    fl.filter_command(doc, key, params)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return peak


@pytest.mark.parametrize(("key", "params"), CASES)
@pytest.mark.parametrize("alpha", [False, True])
def test_filter_estimate_covers_real_peak(key, params, alpha, monkeypatch):
    monkeypatch.setattr(fl, "STRIPE_PIXELS", 60_000)   # кілька смуг і на малому шарі
    rng = np.random.default_rng(3)
    data = rng.integers(0, 256, (300, 400, 4), dtype=np.uint8)
    data[..., 3] = 255
    if alpha:
        data[:150, :, 3] = 90
    doc = Document.from_pixels("x", data)
    need = fl.memory_needed(doc, key, params)
    peak = _peak(doc, key, params)
    assert peak <= need <= 3 * peak + 4 * data.nbytes


@pytest.mark.parametrize(("key", "params"), CASES)
def test_filter_estimate_on_mask(key, params, monkeypatch):
    """Маска — 1 байт на піксель: оцінка покриває пік і менша, ніж для шару."""
    monkeypatch.setattr(fl, "STRIPE_PIXELS", 60_000)
    doc = Document.from_pixels("x", np.zeros((300, 400, 4), np.uint8))
    layer_need = fl.memory_needed(doc, key, params)
    doc.layers[0].is_background = False
    doc.layers[0].mask = np.random.default_rng(0).integers(0, 256, (300, 400), dtype=np.uint8)
    doc.layers[0].edit_mask = True
    need = fl.memory_needed(doc, key, params)
    assert _peak(doc, key, params) <= need < layer_need


def test_filter_estimate_counts_selection():
    """З виділенням для «Історії» зберігається ще й змішаний результат."""
    from photonux.core.selection import Selection
    doc = Document.from_pixels("x", np.zeros((300, 400, 4), np.uint8))
    plain = fl.memory_needed(doc, fl.GAUSSIAN_BLUR, {"radius": 2.0})
    doc.selection = Selection.rect(0, 0, 400, 300, 400, 300)
    assert fl.memory_needed(doc, fl.GAUSSIAN_BLUR, {"radius": 2.0}) == plain + 300 * 400 * 4


def test_filter_refused_when_memory_is_short(window, monkeypatch):
    """Фільтру не вистачить пам'яті: зрозуміле повідомлення, документ не змінено."""
    window.create_document(NewDocumentParams(width=200, height=150))
    canvas = window.current_canvas()
    before = canvas.document.layers[0].pixels.copy()
    steps = len(canvas.history.steps)
    shown = []
    monkeypatch.setattr(window, "show_error", shown.append)
    monkeypatch.setattr(limits, "available_memory", lambda: 1000)
    window.apply_filter(fl.ADD_NOISE, dialog=False)
    assert shown and "пам'яті" in shown[0]
    assert len(canvas.history.steps) == steps
    assert (canvas.document.layers[0].pixels == before).all()
    assert window.last_filter is None


def test_filter_runs_when_memory_is_unknown(window, monkeypatch):
    window.create_document(NewDocumentParams(width=40, height=30))
    monkeypatch.setattr(limits, "available_memory", lambda: None)
    window.apply_filter(fl.ADD_NOISE, dialog=False)
    assert len(window.current_canvas().history.steps) >= 1


# --- справжній пік на великому фото ----------------------------------------------------

_PEAK_SCRIPT = r"""
import sys
from pathlib import Path
from photonux.io import images, pnx, limits
from photonux.core.history import History

def status(key):
    for line in open("/proc/self/status"):
        if line.startswith(key):
            return int(line.split()[1]) * 1024
    raise SystemExit("no " + key)

open("/proc/self/clear_refs", "w").write("5")   # скинути пік
base = status("VmRSS")
path = Path(sys.argv[1])
doc = (pnx if path.suffix == ".pnx" else images).load(path)
History(doc, "s")
peak = status("VmHWM") - base
need = limits.memory_needed(doc.width, doc.height, layers=len(doc.layers))
print(peak, need)
"""


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/clear_refs").exists(), reason="лише Linux")
@pytest.mark.parametrize("name", ["8k.jpg", "8k.png", "8k.pnx"])
def test_real_peak_of_opening_8k_fits_estimate(tmp_path, name):
    rng = np.random.default_rng(0)
    rgb = rng.integers(0, 256, (4320, 7680, 3), dtype=np.uint8)
    path = tmp_path / name
    if name.endswith(".pnx"):
        rgba = np.concatenate([rgb, np.full(rgb.shape[:2] + (1,), 255, np.uint8)], axis=2)
        doc = Document.from_pixels("x", rgba)
        doc.add_layer("2", rgba.copy())
        pnx.save(doc, path)
    else:
        Image.fromarray(rgb).save(path, quality=90, compress_level=1)
    del rgb
    out = subprocess.run([sys.executable, "-c", _PEAK_SCRIPT, str(path)],
                         capture_output=True, text=True, check=True).stdout.split()
    peak, need = int(out[0]), int(out[1])
    assert peak <= need, f"пік {peak / 2**20:.0f} МБ, оцінка {need / 2**20:.0f} МБ"


@pytest.mark.slow
def test_filter_estimate_covers_8k_peak():
    rng = np.random.default_rng(1)
    data = rng.integers(0, 256, (4320, 7680, 4), dtype=np.uint8)
    data[..., 3] = 255
    doc = Document.from_pixels("x", data)
    for key, params in [(fl.GAUSSIAN_BLUR, {"radius": 250.0}), (fl.GAUSSIAN_BLUR, {"radius": 10.0}),
                        ("median", {"radius": 3})]:
        need = fl.memory_needed(doc, key, params)
        peak = _peak(doc, key, params)
        assert peak <= need <= 2 * peak, (key, params, peak / data.nbytes, need / data.nbytes)


def test_images_load_still_works(tmp_path):
    path = tmp_path / "a.png"
    Image.new("RGB", (30, 20), "red").save(path)
    assert images.load(path).width == 30
