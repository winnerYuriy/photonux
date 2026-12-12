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
        # Вибрано маску шару: кольори — лише відтінки сірого, D дає білий/чорний (як у CS5)
        self.mask_mode = False
        self._listeners: list[Callable[[], None]] = []

    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def _fit(self, color) -> RGB:
        color = tuple(int(c) for c in color[:3])
        if self.mask_mode:
            v = int(round(0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]))
            color = (v, v, v)
        return color

    def set_foreground(self, color: RGB) -> None:
        self.foreground = self._fit(color)
        self._notify()

    def set_background(self, color: RGB) -> None:
        self.background = self._fit(color)
        self._notify()

    def set_mask_mode(self, on: bool) -> None:
        """Увімкнути/вимкнути режим маски; при ввімкненні кольори стають сірими."""
        if on == self.mask_mode:
            return
        self.mask_mode = on
        if on:
            self.foreground, self.background = self._fit(self.foreground), \
                self._fit(self.background)
        self._notify()

    def swap(self) -> None:
        """Поміняти кольори місцями (клавіша X)."""
        self.foreground, self.background = self.background, self.foreground
        self._notify()

    def reset(self) -> None:
        """Чорний основний і білий фоновий (клавіша D); для маски — навпаки, як у CS5."""
        self.foreground, self.background = (WHITE, BLACK) if self.mask_mode else (BLACK, WHITE)
        self._notify()

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()
