"""Фіксовані кроки масштабу, як у класичних редакторах (від 6,25% до 3200%)."""

from __future__ import annotations

ZOOM_LEVELS: list[float] = [
    1 / 16, 1 / 12, 1 / 8, 1 / 6, 1 / 4, 1 / 3, 1 / 2, 2 / 3,
    1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 12.0, 16.0, 32.0,
]

# Невелика похибка, щоб 0.6666 вважалося рівним 2/3.
_EPS = 1e-6


def zoom_in(current: float) -> float:
    """Наступний крок більшого масштабу (або максимум)."""
    for level in ZOOM_LEVELS:
        if level > current + _EPS:
            return level
    return ZOOM_LEVELS[-1]


def zoom_out(current: float) -> float:
    """Наступний крок меншого масштабу (або мінімум)."""
    for level in reversed(ZOOM_LEVELS):
        if level < current - _EPS:
            return level
    return ZOOM_LEVELS[0]


def clamp(value: float) -> float:
    """Обмежити довільний масштаб допустимими межами."""
    return max(ZOOM_LEVELS[0], min(ZOOM_LEVELS[-1], value))
