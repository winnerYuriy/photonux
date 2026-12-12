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


def empty_pixels(width: int, height: int) -> np.ndarray:
    """«Пікселі» коригувального шару: прозорий масив без пам'яті (лише для читання)."""
    return np.broadcast_to(np.zeros((1, 1, 4), np.uint8), (height, width, 4))


@dataclass
class Layer:
    """Один шар.

    pixels            — масив висота × ширина × 4 (R, G, B, A), 8 біт на канал;
    opacity           — непрозорість від 0.0 до 1.0;
    blend_mode        — режим накладання (ключ із core.blend.BLEND_MODES);
    is_background     — шар «Фон»: завжди внизу, непрозорий, режим «Звичайний»;
    lock_transparency — замок «прозорі пікселі»: малювати лише там, де вже є пікселі;
    lock_all          — замок «усе»: шар не можна змінювати.

    Маска шару (етап 5) — масив висота × ширина, 8 біт: 255 — шар видно,
    0 — приховано. mask = None — маски немає.
    mask_enabled — маску ввімкнено (Shift+клік по мініатюрі вимикає);
    mask_linked  — маска зв'язана з шаром (рухається й трансформується разом із ним);
    mask_density — «Щільність» з палітри «Маски» (0..1), mask_feather — «Розтушовка», пікселі;
    mask_default — значення маски за межами полотна (255 — «Показати все», 0 — «Приховати все»);
    edit_mask    — малюємо по масці, а не по шару (вибрано мініатюру маски).
    """

    name: str
    pixels: np.ndarray
    visible: bool = True
    opacity: float = 1.0
    blend_mode: str = "normal"
    is_background: bool = False
    lock_transparency: bool = False
    lock_all: bool = False
    mask: np.ndarray | None = field(default=None, compare=False, repr=False)
    mask_enabled: bool = True
    mask_linked: bool = True
    mask_density: float = 1.0
    mask_feather: float = 0.0
    mask_default: int = 255
    edit_mask: bool = False
    # Коригувальний шар (етап 8): core.adjust_layer.Adjustment; None — звичайний шар
    adjustment: object = field(default=None, compare=False, repr=False)
    # Лічильник змін пікселів «на місці» (для кешу зведення); не зберігається у файл
    revision: int = field(default=0, compare=False)
    # Лічильник змін маски «на місці» (для кешу розтушованої маски)
    mask_revision: int = field(default=0, compare=False)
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

    def touch_mask(self, rect: tuple[int, int, int, int] | None = None) -> None:
        """Позначити, що маску змінено на місці (оновлює показ так само, як touch)."""
        self.mask_revision += 1
        mark_raw_dirty(self, rect)
        self.touch(rect)

    @property
    def has_mask(self) -> bool:
        return self.mask is not None

    @property
    def mask_active(self) -> bool:
        """Маска є і впливає на зведення."""
        return self.mask is not None and self.mask_enabled

    def mask_props(self) -> dict:
        """Властивості маски (без пікселів) — для копіювання й історії."""
        return {key: getattr(self, key) for key in MASK_PROPS}

    @property
    def is_adjustment(self) -> bool:
        return self.adjustment is not None

    def copy(self) -> "Layer":
        # У коригувального шару «пікселі» — порожній масив лише для читання: не копіюємо
        pixels = self.pixels if self.is_adjustment else self.pixels.copy()
        layer = Layer(self.name, pixels, self.visible, self.opacity,
                      self.blend_mode, self.is_background, self.lock_transparency,
                      self.lock_all)
        if self.mask is not None:
            layer.mask = self.mask.copy()
        for key, value in self.mask_props().items():
            setattr(layer, key, value)
        layer.edit_mask = self.edit_mask
        if self.adjustment is not None:
            layer.adjustment = self.adjustment.copy()
        return layer


def mark_raw_dirty(owner, rect) -> None:
    """Запам'ятати змінений прямокутник маски для показу маски на екрані
    (core.render оновлює зменшені копії лише в цих місцях)."""
    pending = owner.__dict__.setdefault("_raw_dirty", [])
    if len(pending) > 1000:
        pending[:] = [None]
    pending.append(rect)


# Властивості маски, що зберігаються у файл і копіюються разом із шаром
MASK_PROPS = ("mask_enabled", "mask_linked", "mask_density", "mask_feather", "mask_default")
