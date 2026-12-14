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


def check_size(width: int, height: int, layers: int) -> None:
    """Кинути TooLargeError, якщо документ не вміститься в пам'ять.

    layers — кількість шарів; ще одну копію рахуємо на зведене зображення.
    """
    if width > MAX_SIDE or height > MAX_SIDE or width * height > MAX_PIXELS:
        raise TooLargeError(f"Зображення завелике: {width}×{height} пікселів. "
                            f"Photonux відкриває до {MAX_PIXELS // 10**6} Мп.")
    need = width * height * BYTES_PER_PIXEL * (max(layers, 1) + 1)
    free = available_memory()
    if free is not None and need > free:
        raise TooLargeError(f"Для документа {width}×{height} із шарами ({layers}) потрібно "
                            f"близько {_gb(need)} ГБ пам'яті, а вільно лише {_gb(free)} ГБ. "
                            f"Закрийте інші документи чи програми й спробуйте ще раз.")
