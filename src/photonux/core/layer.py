"""Шар зображення."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QCoreApplication

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.outside import Outside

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


def blank_pixels(layer, width: int, height: int) -> np.ndarray:
    """Нові «пікселі» шару без власних пікселів для полотна width × height:
    у шару-заливки — його вміст, в інших — порожній масив без пам'яті.
    Текстовий шар теж отримує порожній масив: його перемальовує команда,
    що змінила полотно, після того як змінить опис (core.text_layer.refresh_all)."""
    if getattr(layer, "fill", None) is not None:
        return layer.fill.render(width, height)
    return empty_pixels(width, height)


def sparse_copy(pixels: np.ndarray) -> np.ndarray:
    """Копія масиву, що займає пам'ять лише під непорожню частину.

    np.zeros бере в системи нульові сторінки, які не займають пам'яті, доки
    в них не пишуть. Тож копіюємо лише прямокутник, де є ненульові байти,
    а решта копії так і лишається «безкоштовною». Для шару з маленьким
    написом на великому полотні це мегабайти замість сотень.
    """
    if pixels.ndim != 3 or not pixels.flags.c_contiguous or pixels.dtype != np.uint8:
        return pixels.copy()
    height, width, channels = pixels.shape
    if channels != 4:
        return pixels.copy()
    words = pixels.view(np.uint32).reshape(height, width)   # піксель — одне 32-бітне число
    rows = np.flatnonzero(words.any(axis=1))
    out = np.zeros(pixels.shape, pixels.dtype)   # не zeros_like: той заповнює пам'ять нулями
    if rows.size == 0:
        return out
    top, bottom = rows[0], rows[-1] + 1
    cols = np.flatnonzero(words[top:bottom].any(axis=0))
    left, right = cols[0], cols[-1] + 1
    out[top:bottom, left:right] = pixels[top:bottom, left:right]
    return out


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

    Групи шарів (етап 10). Список шарів документа лишається простим (як у PSD):
    група — окремий «шар» без пікселів, а її вміст — шари одразу під нею,
    у яких depth більший. Наприклад (знизу вгору): «Фон» (0), «Шар 1» (1),
    «Шар 2» (1), «Група 1» (0) — «Шар 1» і «Шар 2» лежать у «Групі 1».
    is_group — це група (папка);
    depth    — рівень вкладеності: 0 — верхній рівень, 1 — у групі, 2 — у вкладеній…;
    expanded — група розгорнута в палітрі «Шари» (трикутник);
    clipped  — шар обтравлено до шару нижче (обтравлювальна маска, Alt+Ctrl+G);
    color    — колір рядка в палітрі («Властивості шару» → «Колір»), ключ із COLORS.

    Пікселі за межами полотна (як у CS5, див. core.outside):
    outside      — те, що вийшло за край полотна (Outside) або None;
    mask_outside — те саме для маски.

    Стилі шару (етап 11):
    fill_opacity — «Заливка» (0..1): непрозорість вмісту без ефектів;
    style        — core.layer_style.LayerStyle (ефекти й «Параметри накладання») або None.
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
    is_group: bool = False
    depth: int = 0
    expanded: bool = True
    clipped: bool = False
    color: str = "none"
    fill_opacity: float = 1.0
    style: object = field(default=None, compare=False, repr=False)
    # Шар-заливка (етап 12а): core.fill_layer.FillContent; None — звичайний шар
    fill: object = field(default=None, compare=False, repr=False)
    # Текстовий шар (етап 14): core.text.TextContent; None — не текстовий.
    # Пікселі такого шару — намальований текст на все полотно (core.text_layout)
    text: object = field(default=None, compare=False, repr=False)
    # Пікселі шару й маски за межами полотна (core.outside.Outside) або None
    outside: Outside | None = field(default=None, compare=False, repr=False)
    mask_outside: Outside | None = field(default=None, compare=False, repr=False)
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
        # Журнал останніх змін — для кешів, яким треба знати, де саме змінилося
        # (ефекти шару й групи перемальовуються лише навколо мазка)
        log = self.__dict__.setdefault("_touch_log", [])
        log.append((self.revision, rect))
        if len(log) > 256:
            del log[:len(log) - 256]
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

    @property
    def has_pixels(self) -> bool:
        """Шар має власні пікселі, які можна малювати (у коригувального шару, групи,
        шару-заливки й текстового шару їх немає: текст спершу треба раструвати)."""
        return (self.adjustment is None and not self.is_group and self.fill is None
                and self.text is None)

    @property
    def is_fill(self) -> bool:
        """Шар-заливка (колір чи градієнт): вміст рахується з опису."""
        return self.fill is not None

    @property
    def is_text(self) -> bool:
        """Текстовий шар: вміст рахується з опису тексту."""
        return self.text is not None

    def copy(self, sparse: bool = False) -> "Layer":
        """Копія шару. sparse=True — пікселі займають пам'ять лише під
        непорожню частину (для знімків «Історії», див. sparse_copy)."""
        # У коригувального шару й групи «пікселі» — порожній масив лише для читання
        if not self.has_pixels:
            pixels = self.pixels
        else:
            pixels = sparse_copy(self.pixels) if sparse else self.pixels.copy()
        layer = Layer(self.name, pixels, self.visible, self.opacity,
                      self.blend_mode, self.is_background, self.lock_transparency,
                      self.lock_all)
        if self.mask is not None:
            layer.mask = self.mask.copy()
            layer.mask_outside = self.mask_outside
        # Outside не змінюється на місці, тож копія може ділити його з оригіналом
        layer.outside = self.outside if self.has_pixels else None
        for key, value in self.mask_props().items():
            setattr(layer, key, value)
        layer.edit_mask = self.edit_mask
        if self.adjustment is not None:
            layer.adjustment = self.adjustment.copy()
        if self.fill is not None:
            layer.fill = self.fill.copy()
        if self.text is not None:
            layer.text = self.text.copy()
        for key in STRUCTURE_PROPS:
            setattr(layer, key, getattr(self, key))
        layer.fill_opacity = self.fill_opacity
        if self.style is not None:
            layer.style = self.style.copy()
        return layer


def mark_raw_dirty(owner, rect) -> None:
    """Запам'ятати змінений прямокутник маски для показу маски на екрані
    (core.render оновлює зменшені копії лише в цих місцях)."""
    pending = owner.__dict__.setdefault("_raw_dirty", [])
    if len(pending) > 1000:
        pending[:] = [None]
    pending.append(rect)


# Властивості груп і обтравлювання, що копіюються разом із шаром
STRUCTURE_PROPS = ("is_group", "depth", "expanded", "clipped", "color")

# Кольори рядків палітри «Шари», як у CS5 («Властивості шару» → «Колір»):
# ключ, назва (контекст перекладу "Layers") і колір позначки
COLORS = [
    ("none", QT_TRANSLATE_NOOP("Layers", "None"), None),
    ("red", QT_TRANSLATE_NOOP("Layers", "Red"), "#c84a4a"),
    ("orange", QT_TRANSLATE_NOOP("Layers", "Orange"), "#d0803a"),
    ("yellow", QT_TRANSLATE_NOOP("Layers", "Yellow"), "#c9b43c"),
    ("green", QT_TRANSLATE_NOOP("Layers", "Green"), "#5c9e4e"),
    ("blue", QT_TRANSLATE_NOOP("Layers", "Blue"), "#4f78b8"),
    ("violet", QT_TRANSLATE_NOOP("Layers", "Violet"), "#8a62b0"),
    ("gray", QT_TRANSLATE_NOOP("Layers", "Gray"), "#8a8a8a"),
]
COLOR_KEYS = [key for key, _, _ in COLORS]


# Властивості маски, що зберігаються у файл і копіюються разом із шаром
MASK_PROPS = ("mask_enabled", "mask_linked", "mask_density", "mask_feather", "mask_default")
