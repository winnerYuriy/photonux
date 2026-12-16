"""Межі розміру документа: зрозуміла відмова замість нестачі пам'яті чи збою.

Кожен шар у пам'яті займає ширина × висота × 4 байти, тож файл, що оголошує
величезне полотно чи багато шарів, може забрати всю пам'ять комп'ютера.
Перед читанням шарів оцінюємо потрібну пам'ять і порівнюємо з вільною.
"""

from __future__ import annotations

import os

from PIL import Image

# Найбільша сторона документа (як у PSB) і найбільша кількість пікселів
MAX_SIDE = 300_000
MAX_PIXELS = 30_000 * 30_000   # 900 Мп — більше не має сенсу навіть для друку
BYTES_PER_PIXEL = 4

# Pillow за замовчуванням відмовляє вже на 179 Мп зі словами «decompression bomb».
# Ставимо свою межу, а пам'ять перевіряє check_size() з власним повідомленням.
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class TooLargeError(Exception):
    """Документ завеликий для цього комп'ютера чи формату."""


def available_memory() -> int | None:
    """Скільки байтів пам'яті вільно зараз. None — невідомо (тоді не перевіряємо)."""
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, ValueError, OSError):
        return None


def _gb(size: int) -> str:
    return f"{size / 2**30:.1f}".replace(".", ",")


# Поки шар розкодовується, він тимчасово займає ще кілька копій: розкодоване
# зображення, перетворення в RGBA, масив NumPy. Виміряний пік відкриття фото 8K
# — трохи більше за 5 розмірів шару (INFO-3 аудиту): шар, зведення, три копії
# і ще одна про запас на сторонні бібліотеки.
DECODE_COPIES = 4


def memory_needed(width: int, height: int, layers: int, extra: int = 0) -> int:
    """Скільки байтів пам'яті потрібно, щоб відкрити документ.

    Шари, одна копія на зведене зображення і тимчасові копії на розкодування
    одного шару; extra — що ще тримається в пам'яті під час читання (напр. файл PSD)."""
    layer = width * height * BYTES_PER_PIXEL
    return layer * (max(layers, 1) + 1 + DECODE_COPIES) + max(0, extra)


def check_size(width: int, height: int, layers: int, extra: int = 0) -> None:
    """Кинути TooLargeError, якщо документ не вміститься в пам'ять.

    layers — кількість шарів; extra — додаткові байти (див. memory_needed)."""
    if width > MAX_SIDE or height > MAX_SIDE or width * height > MAX_PIXELS:
        raise TooLargeError(f"Зображення завелике: {width}×{height} пікселів. "
                            f"Photonux відкриває до {MAX_PIXELS // 10**6} Мп.")
    need = memory_needed(width, height, layers, extra)
    free = available_memory()
    if free is not None and need > free:
        raise TooLargeError(f"Для документа {width}×{height} із шарами ({layers}) потрібно "
                            f"близько {_gb(need)} ГБ пам'яті, а вільно лише {_gb(free)} ГБ. "
                            f"Закрийте інші документи чи програми й спробуйте ще раз.")


def check_memory(need: int, what: str) -> None:
    """Кинути TooLargeError, якщо для дії what («фільтра») забракне вільної пам'яті."""
    free = available_memory()
    if free is not None and need > free:
        raise TooLargeError(f"Для {what} потрібно близько {_gb(need)} ГБ пам'яті, "
                            f"а вільно лише {_gb(free)} ГБ. "
                            f"Закрийте інші документи чи програми й спробуйте ще раз.")
