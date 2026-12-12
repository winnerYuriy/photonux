"""Тести перетворення кольорів (HSB, Lab, HEX) для вибору кольору."""

import numpy as np
import pytest

from photonux.core.color_models import (
    hex_to_rgb, hsb_to_rgb, lab_to_rgb, rgb_to_hex, rgb_to_hsb, rgb_to_lab,
)


def test_hsb():
    assert rgb_to_hsb((255, 0, 0)) == pytest.approx((0, 100, 100))
    assert rgb_to_hsb((0, 0, 0))[2] == 0
    assert rgb_to_hsb((128, 255, 128)) == pytest.approx((120, 49.8, 100), abs=0.1)
    for rgb in [(10, 200, 30), (255, 255, 255), (12, 34, 56)]:
        back = hsb_to_rgb(rgb_to_hsb(rgb))
        assert back == pytest.approx(rgb, abs=0.5)


def test_hsb_arrays():
    h = np.array([0.0, 120.0, 240.0])
    rgb = hsb_to_rgb((h, np.full(3, 100.0), np.full(3, 100.0)))
    assert np.allclose(np.stack(rgb, -1), [[255, 0, 0], [0, 255, 0], [0, 0, 255]])


def test_lab_white_black_red():
    assert rgb_to_lab((255, 255, 255)) == pytest.approx((100, 0, 0), abs=0.5)
    assert rgb_to_lab((0, 0, 0)) == pytest.approx((0, 0, 0), abs=0.5)
    lab = rgb_to_lab((255, 0, 0))
    assert lab == pytest.approx((54.3, 80.8, 69.9), abs=1.5)  # Lab D50, як показує CS5
    assert lab_to_rgb(lab) == pytest.approx((255, 0, 0), abs=1)


def test_hex():
    assert rgb_to_hex((255, 128, 0)) == "ff8000"
    assert hex_to_rgb("FF8000") == (255, 128, 0)
    assert hex_to_rgb("#0f0") is None or hex_to_rgb("#0f0") == (0, 255, 0)
    assert hex_to_rgb("zzz") is None
