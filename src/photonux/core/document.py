"""Документ (зображення), відкритий у редакторі."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import numpy as np

from photonux.core.layer import Layer

RGB = tuple[int, int, int]


class Background(Enum):
    """Вміст фону нового документа (як у діалозі «Новий»)."""

    WHITE = "white"
    TRANSPARENT = "transparent"


@dataclass
class Document:
    """Зображення з шарами.

    resolution — роздільна здатність, пікс./дюйм (важлива для друку);
    path       — файл, з якого відкрито або куди збережено (None — ще не збережено);
    exif       — метадані фото (дата зйомки, камера), зберігаються при записі JPG.
    """

    name: str
    width: int
    height: int
    layers: list[Layer] = field(default_factory=list)
    resolution: float = 72.0
    path: Path | None = None
    exif: bytes | None = None

    # --- створення --------------------------------------------------------

    @classmethod
    def new(cls, name: str, width: int, height: int,
            background: Background | RGB = Background.WHITE,
            resolution: float = 72.0) -> "Document":
        pixels = np.zeros((height, width, 4), np.uint8)
        if background == Background.WHITE:
            pixels[:] = 255
        elif isinstance(background, tuple):
            pixels[..., :3] = background
            pixels[..., 3] = 255
        # Background.TRANSPARENT — лишаємо нулі
        doc = cls(name, width, height, resolution=resolution)
        doc.layers.append(Layer(BACKGROUND_LAYER_NAME, pixels))
        return doc

    @classmethod
    def from_pixels(cls, name: str, rgba: np.ndarray, resolution: float = 72.0,
                    path: Path | None = None, exif: bytes | None = None,
                    copy: bool = True) -> "Document":
        """Документ з одного шару — наприклад, з відкритого фото.

        copy=False — використати масив без копіювання (економить пам'ять на великих фото).
        """
        h, w = rgba.shape[:2]
        doc = cls(name, w, h, resolution=resolution, path=path, exif=exif)
        pixels = np.ascontiguousarray(rgba, np.uint8)
        doc.layers.append(Layer(BACKGROUND_LAYER_NAME, pixels.copy() if copy else pixels))
        return doc

    def add_layer(self, name: str, pixels: np.ndarray) -> Layer:
        layer = Layer(name, pixels.astype(np.uint8, copy=True))
        self.layers.append(layer)
        return layer

    # --- властивості ------------------------------------------------------

    def size(self) -> tuple[int, int]:
        return self.width, self.height

    def sync_size(self) -> None:
        """Оновити розмір за першим шаром (після повороту)."""
        if self.layers:
            self.height, self.width = self.layers[0].pixels.shape[:2]

    # --- зведення шарів ---------------------------------------------------

    def composite(self) -> np.ndarray:
        """Зведене зображення всіх видимих шарів (режим «Звичайний»).

        Результат — масив висота × ширина × 4, uint8. Його не можна змінювати:
        для одного шару це самі пікселі шару (без копіювання, щоб великі фото
        не займали зайву пам'ять).
        """
        visible = [layer for layer in self.layers if layer.visible and layer.opacity > 0]
        if len(visible) == 1 and visible[0].opacity >= 1.0:
            return visible[0].pixels
        # TODO(етап 3): зводити шматками, щоб на фото 20+ Мп не тримати в пам'яті
        # кілька повнорозмірних масивів float32.
        out_rgb = np.zeros((self.height, self.width, 3), np.float32)
        out_a = np.zeros((self.height, self.width, 1), np.float32)
        for layer in self.layers:
            if not layer.visible or layer.opacity <= 0:
                continue
            src = layer.pixels.astype(np.float32) / 255.0
            src_a = src[..., 3:4] * layer.opacity
            # Класична формула «джерело поверх»
            new_a = src_a + out_a * (1.0 - src_a)
            with np.errstate(invalid="ignore", divide="ignore"):
                out_rgb = np.where(
                    new_a > 0,
                    (src[..., :3] * src_a + out_rgb * out_a * (1.0 - src_a)) / new_a,
                    0.0,
                )
            out_a = new_a
        result = np.concatenate([out_rgb, out_a], axis=2)
        return np.clip(np.rint(result * 255.0), 0, 255).astype(np.uint8)


# Назва фонового шару (перекладається в інтерфейсі, контекст "Layers")
BACKGROUND_LAYER_NAME = "Background"
