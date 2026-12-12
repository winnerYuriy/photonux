"""Основний і фоновий колір (квадратики внизу панелі інструментів)."""

from __future__ import annotations

from typing import Callable

RGB = tuple[int, int, int]

BLACK: RGB = (0, 0, 0)
WHITE: RGB = (255, 255, 255)


class ColorPair:
    """Пара кольорів: основний (малювання) і фоновий."""

    def __init__(self) -> None:
        self.foreground: RGB = BLACK
        self.background: RGB = WHITE
        self._listeners: list[Callable[[], None]] = []

    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def set_foreground(self, color: RGB) -> None:
        self.foreground = tuple(int(c) for c in color)
        self._notify()

    def set_background(self, color: RGB) -> None:
        self.background = tuple(int(c) for c in color)
        self._notify()

    def swap(self) -> None:
        """Поміняти кольори місцями (клавіша X)."""
        self.foreground, self.background = self.background, self.foreground
        self._notify()

    def reset(self) -> None:
        """Чорний основний і білий фоновий (клавіша D)."""
        self.foreground, self.background = BLACK, WHITE
        self._notify()

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()
