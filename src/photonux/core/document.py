"""Документ (зображення), відкритий у редакторі."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from photonux.core.layer import Layer, background_name, layer_name

if TYPE_CHECKING:   # лише для перевірки типів: ці модулі самі імпортують document
    from photonux.core.print_layout import PrintSettings
    from photonux.core.quick_mask import QuickMask
    from photonux.core.selection import Selection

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
    exif       — метадані фото (дата зйомки, камера), зберігаються при записі JPG;
    active     — номер вибраного шару (0 — нижній).
    """

    name: str
    width: int
    height: int
    layers: list[Layer] = field(default_factory=list)
    resolution: float = 72.0
    path: Path | None = None
    exif: bytes | None = None
    active: int = 0
    # Поточне виділення (core.selection.Selection) або None — нічого не виділено
    selection: Selection | None = None
    # «Швидка маска» (core.quick_mask.QuickMask) або None — режим вимкнено
    quick_mask: QuickMask | None = field(default=None, repr=False, compare=False)
    # Останнє зняте виділення — для «Виділення → Виділити знову»
    last_selection: Selection | None = field(default=None, repr=False, compare=False)
    # Що змінено під час відкриття чужого формату (PSD) — показати користувачу
    import_notes: list = field(default_factory=list, repr=False, compare=False)
    # Налаштування «Файл → Друк…» (core.print_layout.PrintSettings) на час сесії
    print_settings: PrintSettings | None = field(default=None, repr=False,
                                                 compare=False)
    # Шари, вибрані в палітрі «Шари» разом з активним (Ctrl+клік, Shift+клік), —
    # самі об'єкти шарів, тож номери можуть змінюватися. Діє, лише поки серед
    # них є активний шар: дія, що вибрала інший шар, сама скидає вибір кількох.
    picked: list = field(default_factory=list, repr=False, compare=False)
    # «Шар → Стиль шару → Глобальне освітлення…» (етап 11): кут і висота світла
    # для всіх ефектів із галочкою «Глобальне освітлення»
    global_angle: int = 120
    global_altitude: int = 30
    # Напрямні (core.guides.Guide): «Перегляд → Нова напрямна…» або перетягуванням із лінійки
    guides: list = field(default_factory=list, repr=False, compare=False)
    # Кеш зведення шарів під активним (див. core.compositor)
    _below_cache: object = field(default=None, init=False, repr=False, compare=False)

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
        doc = cls(name, width, height, resolution=resolution)
        if background == Background.TRANSPARENT:
            # Прозорий документ, як у CS5, починається зі звичайного «Шар 1»
            doc.layers.append(Layer(layer_name(1), pixels))
        else:
            doc.layers.append(Layer(background_name(), pixels, is_background=True))
        return doc

    @classmethod
    def from_pixels(cls, name: str, rgba: np.ndarray, resolution: float = 72.0,
                    path: Path | None = None, exif: bytes | None = None,
                    copy: bool = True) -> "Document":
        """Документ з одного шару — наприклад, з відкритого фото.

        Непрозоре фото (JPG) стає шаром «Фон», а зображення з прозорістю — «Шар 0».
        copy=False — використати масив без копіювання (економить пам'ять на великих фото).
        """
        h, w = rgba.shape[:2]
        doc = cls(name, w, h, resolution=resolution, path=path, exif=exif)
        pixels = np.ascontiguousarray(rgba, np.uint8)
        pixels = pixels.copy() if copy else pixels
        if bool((pixels[..., 3] == 255).all()):
            doc.layers.append(Layer(background_name(), pixels, is_background=True))
        else:
            doc.layers.append(Layer(layer_name(0), pixels))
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

    def clamp_active(self) -> None:
        """Тримати номер вибраного шару в межах списку."""
        self.active = max(0, min(self.active, len(self.layers) - 1))

    # --- вибір кількох шарів (палітра «Шари») ------------------------------

    def selected_indices(self) -> list[int]:
        """Номери вибраних шарів, знизу вгору; активний шар — завжди серед них."""
        self.clamp_active()
        if not self.layers:
            return []
        active = self.layers[self.active]
        ids = {id(layer) for layer in self.picked}
        if id(active) not in ids:
            return [self.active]
        return [i for i, layer in enumerate(self.layers) if id(layer) in ids]

    def select_layers(self, indices, active: int | None = None) -> None:
        """Вибрати кілька шарів (active — активний серед них; None — найвищий)."""
        indices = sorted(set(indices))
        if not indices:
            return
        self.active = indices[-1] if active is None else active
        if self.active not in indices:
            indices.append(self.active)
        self.picked = [self.layers[i] for i in indices] if len(indices) > 1 else []

    # --- зведення шарів ---------------------------------------------------

    def composite(self) -> np.ndarray:
        """Зведене зображення всіх видимих шарів (див. core.compositor.composite)."""
        from photonux.core.compositor import composite

        return composite(self)
