"""Шар зображення."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication

# Назви шарів (контекст перекладу "Layers")
BACKGROUND_NAME = QT_TRANSLATE_NOOP("Layers", "Background")
LAYER_NAME = QT_TRANSLATE_NOOP("Layers", "Layer %1")
COPY_NAME = QT_TRANSLATE_NOOP("Layers", "%1 copy")


def tr(text: str) -> str:
    return QCoreApplication.translate("Layers", text)


def background_name() -> str:
    """«Фон» мовою інтерфейсу."""
    return tr(BACKGROUND_NAME)


def layer_name(number: int) -> str:
    """«Шар N» мовою інтерфейсу."""
    return tr(LAYER_NAME).replace("%1", str(number))


def copy_name(name: str) -> str:
    """«<назва> копія» мовою інтерфейсу."""
    return tr(COPY_NAME).replace("%1", name)


@dataclass
class Layer:
    """Один шар.

    pixels            — масив висота × ширина × 4 (R, G, B, A), 8 біт на канал;
    opacity           — непрозорість від 0.0 до 1.0;
    blend_mode        — режим накладання (ключ із core.blend.BLEND_MODES);
    is_background     — шар «Фон»: завжди внизу, непрозорий, режим «Звичайний»;
    lock_transparency — замок «прозорі пікселі»: малювати лише там, де вже є пікселі;
    lock_all          — замок «усе»: шар не можна змінювати.
    """

    name: str
    pixels: np.ndarray
    visible: bool = True
    opacity: float = 1.0
    blend_mode: str = "normal"
    is_background: bool = False
    lock_transparency: bool = False
    lock_all: bool = False
    # Лічильник змін пікселів «на місці» (для кешу зведення); не зберігається у файл
    revision: int = field(default=0, compare=False)
    # Змінені прямокутники (x, y, ш, в), ще не оброблені показом на екрані;
    # None — змінено весь шар
    dirty: list = field(default_factory=list, compare=False, repr=False)

    @property
    def width(self) -> int:
        return self.pixels.shape[1]

    @property
    def height(self) -> int:
        return self.pixels.shape[0]

    def touch(self, rect: tuple[int, int, int, int] | None = None) -> None:
        """Позначити, що пікселі змінено на місці (щоб оновилися кеші зведення й показу).

        rect — змінений прямокутник (x, y, ширина, висота); None — увесь шар.
        """
        self.revision += 1
        if len(self.dirty) > 1000:
            self.dirty[:] = [None]  # забагато дрібних змін — оновимо все
        self.dirty.append(rect)

    def copy(self) -> "Layer":
        return Layer(self.name, self.pixels.copy(), self.visible, self.opacity,
                     self.blend_mode, self.is_background, self.lock_transparency,
                     self.lock_all)
