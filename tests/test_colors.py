"""Тести основного й фонового кольору."""

from photonux.core.colors import ColorPair, BLACK, WHITE


def test_defaults_black_and_white():
    pair = ColorPair()
    assert pair.foreground == BLACK
    assert pair.background == WHITE


def test_swap():
    pair = ColorPair()
    pair.swap()
    assert pair.foreground == WHITE
    assert pair.background == BLACK


def test_reset_after_change():
    pair = ColorPair()
    pair.foreground = (255, 0, 0)
    pair.reset()
    assert (pair.foreground, pair.background) == (BLACK, WHITE)


def test_listener():
    pair = ColorPair()
    calls = []
    pair.add_listener(lambda: calls.append(1))
    pair.swap()
    pair.reset()
    assert len(calls) == 2
