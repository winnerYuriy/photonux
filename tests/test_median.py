"""Медіана ковзною гістограмою: той самий результат, що й повне сортування вікна.

Еталон — пряме сортування всіх (2r+1)² пікселів вікна (за краєм — крайні
пікселі), тож перевіряється точна медіана за будь-якого радіуса. До радіуса 3
нова медіана збігається зі старою піксель у піксель; із радіуса 4 стара
брала лише сітку 7 × 7 вибірок, а нова рахує все вікно.
"""

import dataclasses

import numpy as np
import pytest
from numpy.lib.stride_tricks import sliding_window_view

import photonux.core.filters as fl

NATIVE = fl._median_native


def reference(data: np.ndarray, radius: int) -> np.ndarray:
    """Медіана сортуванням усього вікна (повільно, лише для малих зображень)."""
    padded = np.pad(data, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
    size = 2 * radius + 1
    windows = sliding_window_view(padded, (size, size), axis=(0, 1))
    windows = windows.reshape(*data.shape, size * size)
    mid = size * size // 2
    return np.partition(windows, mid, axis=-1)[..., mid]


def textured(shape, seed=0) -> np.ndarray:
    """Шум із рівними смугами (багато однакових значень, як у справжніх фото)."""
    rng = np.random.default_rng(seed)
    data = rng.integers(0, 256, shape, dtype=np.uint8)
    data[::7] = 0
    data[:, ::5] = 255
    data[: shape[0] // 3, : shape[1] // 3] = 128
    return data


SHAPES = [(1, 1, 1), (1, 9, 3), (11, 1, 1), (5, 6, 4), (37, 53, 3), (61, 300, 1), (130, 41, 2)]
RADII = [1, 2, 3, 4, 5, 8, 9, 13, 20, 40, 100]


@pytest.fixture(params=["native", "numpy"])
def backend(request, monkeypatch):
    """Обидва шляхи: модуль на C і NumPy (якщо модуль не зібрано)."""
    if request.param == "native":
        if NATIVE is None:
            pytest.skip("модуль _median не зібрано")
        monkeypatch.setattr(fl, "_median_native", NATIVE)
    else:
        monkeypatch.setattr(fl, "_median_native", None)
    return request.param


def test_median_native_module_is_built():
    """Без модуля на C медіана в рази повільніша: pip install -e . має його зібрати
    (потрібні gcc і python3-devel)."""
    assert NATIVE is not None, "модуль photonux.core._median не зібрано"


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("radius", RADII)
def test_median_equals_full_sort(backend, shape, radius):
    data = textured(shape, seed=radius)
    assert np.array_equal(fl.median_u8(data, radius), reference(data, radius))


@pytest.mark.parametrize("radius", [1, 6, 9, 30])
def test_median_strips_join_seamlessly(monkeypatch, radius):
    """Вертикальні смуги в кількох потоках дають те саме, що одна смуга."""
    if NATIVE is None:
        pytest.skip("модуль _median не зібрано")
    data = textured((90, 1000, 3), seed=3)
    monkeypatch.setattr(fl, "_THREADS", 1)
    single = fl.median_u8(data, radius)
    monkeypatch.setattr(fl, "_THREADS", 7)
    monkeypatch.setattr(fl, "MEDIAN_MIN_STRIP", 16)
    assert np.array_equal(fl.median_u8(data, radius), single)
    assert np.array_equal(single, reference(data, radius))


@pytest.mark.parametrize("radius", [1, 2, 3])
def test_small_radius_same_as_sorting_samples(radius):
    """До радіуса 3 результат той самий, що й у колишньої медіани (сортування вибірок)."""
    data = textured((70, 90, 4), seed=radius)
    assert np.array_equal(fl.median_u8(data, radius), fl._median_sorted(data, radius))


@pytest.mark.parametrize("key, params", [
    (fl.MEDIAN, {"radius": 1}),
    (fl.MEDIAN, {"radius": 12}),
    (fl.DUST_AND_SCRATCHES, {"radius": 2, "threshold": 0}),
    (fl.DUST_AND_SCRATCHES, {"radius": 5, "threshold": 30}),
])
@pytest.mark.parametrize("gray", [False, True])
def test_uint8_path_same_as_float_path(monkeypatch, key, params, gray):
    """Шлях без копій у float32 дає те саме, що звичайний шлях фільтрів."""
    rng = np.random.default_rng(7)
    data = rng.integers(0, 256, (80, 120) if gray else (80, 120, 4), dtype=np.uint8)
    fast = fl.apply_filter(key, data, params)
    plain = dataclasses.replace(fl.FILTERS[key], run_u8=None)
    monkeypatch.setitem(fl.FILTERS, key, plain)
    assert np.array_equal(fl.apply_filter(key, data, params), fast)


@pytest.mark.parametrize("radius", [1, 7, 25])
def test_median_keeps_alpha_and_filters_whole_layer(radius):
    """Прозорість не змінюється; колір рахується як для всього шару одразу,
    хоч шар обробляється смугами рядків."""
    rng = np.random.default_rng(radius)
    data = rng.integers(0, 256, (300, 64, 4), dtype=np.uint8)
    out = fl.apply_filter(fl.MEDIAN, data, {"radius": radius})
    assert np.array_equal(out[..., 3], data[..., 3])
    assert np.array_equal(out[..., :3], reference(np.ascontiguousarray(data[..., :3]), radius))


def test_median_float_interface_unchanged():
    data = textured((20, 30, 3))
    out = fl.median(data.astype(np.float32), 2)
    assert out.dtype == np.float32
    assert np.array_equal(out.astype(np.uint8), reference(data, 2))
    assert fl.median(data.astype(np.float32), 0) is not None
