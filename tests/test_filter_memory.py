"""Фільтри смугами (PERF-M6 аудиту): менше пам'яті, той самий результат."""

import tracemalloc

import numpy as np
import pytest

from photonux.core import filters as fl

# Ключі з параметрами: малий, середній і дуже великий радіус (шлях зі зменшеною копією)
CASES = [
    (fl.BLUR, None),
    (fl.BLUR_MORE, None),
    (fl.GAUSSIAN_BLUR, {"radius": 2.0}),
    (fl.GAUSSIAN_BLUR, {"radius": 12.0}),
    (fl.GAUSSIAN_BLUR, {"radius": 45.0}),
    (fl.SHARPEN, None),
    (fl.SHARPEN_MORE, None),
    (fl.SHARPEN_EDGES, None),
    (fl.UNSHARP_MASK, {"amount": 150, "radius": 7.0, "threshold": 3}),
    (fl.MEDIAN, {"radius": 2}),
    (fl.MEDIAN, {"radius": 9}),
    (fl.DUST_AND_SCRATCHES, {"radius": 3, "threshold": 10}),
    (fl.ADD_NOISE, {"amount": 30.0, "distribution": fl.GAUSSIAN, "monochromatic": False}),
    (fl.ADD_NOISE, {"amount": 20.0, "distribution": fl.UNIFORM, "monochromatic": True}),
]


def _image(h=300, w=170, seed=5, transparent=False):
    rng = np.random.default_rng(seed)
    rgba = rng.integers(0, 256, (h, w, 4), dtype=np.uint8)
    rgba[40:90, 30:120, :3] = (250, 20, 20)        # чіткі краї, щоб розмиття було видно
    rgba[..., 3] = 255
    if transparent:
        rgba[:120, :, 3] = rng.integers(0, 256, (120, w), dtype=np.uint8)
        rgba[150:180, :, 3] = 0
    return rgba


def _whole(monkeypatch, key, data, params):
    monkeypatch.setattr(fl, "STRIPE_PIXELS", 10**12)   # одна смуга на все зображення
    return fl.apply_filter(key, data, params)


@pytest.mark.parametrize("transparent", [False, True])
@pytest.mark.parametrize("key,params", CASES)
def test_stripes_give_same_result(monkeypatch, key, params, transparent):
    data = _image(transparent=transparent)
    whole = _whole(monkeypatch, key, data, params)
    monkeypatch.setattr(fl, "STRIPE_PIXELS", 170 * 7)   # багато вузьких смуг
    striped = fl.apply_filter(key, data, params)
    diff = np.abs(striped.astype(np.int16) - whole.astype(np.int16))
    # Розмиття сумами з плаваючою комою може відрізнитися на 1 рівень; швів немає
    assert diff.max() <= 1, (key, params)
    assert (diff > 0).mean() < 0.01


def test_stripes_on_mask(monkeypatch):
    mask = _image()[..., 0].copy()
    whole = _whole(monkeypatch, fl.GAUSSIAN_BLUR, mask, {"radius": 6.0})
    monkeypatch.setattr(fl, "STRIPE_PIXELS", 170 * 5)
    striped = fl.apply_filter(fl.GAUSSIAN_BLUR, mask, {"radius": 6.0})
    assert striped.shape == mask.shape
    assert np.abs(striped.astype(np.int16) - whole.astype(np.int16)).max() <= 1


def test_small_image_still_works():
    data = _image(h=3, w=2)
    for key, params in CASES:
        assert fl.apply_filter(key, data, params).shape == data.shape


def _peak(key, data, params):
    tracemalloc.start()
    try:
        fl.apply_filter(key, data, params)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@pytest.mark.slow
@pytest.mark.parametrize("key,params,transparent", [
    (fl.GAUSSIAN_BLUR, {"radius": 10.0}, False),
    (fl.GAUSSIAN_BLUR, {"radius": 10.0}, True),
    (fl.UNSHARP_MASK, {"amount": 100, "radius": 5.0, "threshold": 0}, False),
    (fl.BLUR, None, True),
    (fl.MEDIAN, {"radius": 3}, False),
    (fl.ADD_NOISE, None, False),
])
def test_peak_memory_on_8k(key, params, transparent):
    # До виправлення пік був 10–29 розмірів шару; тепер — сам результат і смуга
    data = _image(h=4320, w=7680, transparent=transparent)
    peak = _peak(key, data, params)
    assert peak < 4 * data.nbytes, f"{peak / data.nbytes:.1f}× шару"
