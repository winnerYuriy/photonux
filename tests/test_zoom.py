"""Тести кроків масштабу."""

from photonux.core.zoom import ZOOM_LEVELS, zoom_in, zoom_out


def test_steps_from_100():
    assert zoom_in(1.0) == 2.0
    assert zoom_out(1.0) == 2 / 3


def test_limits():
    assert zoom_in(ZOOM_LEVELS[-1]) == ZOOM_LEVELS[-1]
    assert zoom_out(ZOOM_LEVELS[0]) == ZOOM_LEVELS[0]


def test_between_levels_goes_to_nearest_next():
    # після «за розміром вікна» масштаб буває довільним, напр. 0.43
    assert zoom_in(0.43) == 0.5
    assert zoom_out(0.43) == 1 / 3
