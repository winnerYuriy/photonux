"""Розміщення зображення на аркуші для «Файл → Друк…», як у CS5.

Модуль не знає про принтери й вікна: лише розрахунки, які перевіряються тестами.
Усі довжини — у дюймах, відлік від верхнього лівого кута друкованої області
аркуша (без полів, які принтер не друкує). Масштаб — у відсотках.

Фізичний розмір зображення на папері = пікселі ÷ роздільна здатність документа
× масштаб. «Роздільна здатність друку» — скільки пікселів зображення припадає
на дюйм паперу після масштабування.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Скільки одиниць в одному дюймі (як у списку одиниць CS5)
UNITS_PER_INCH = {"in": 1.0, "cm": 2.54, "mm": 25.4, "pt": 72.0, "pica": 6.0}

# Межі поля «Масштаб» (у CS5 — від 1 до 1000 %)
MIN_SCALE = 1.0
MAX_SCALE = 1000.0


@dataclass
class PrintSettings:
    """Налаштування друку одного документа (CS5 пам'ятає їх для кожного файлу).

    center      — «По центру»; інакше діють left/top (дюйми);
    scale       — «Масштаб», %; fit_media — «Масштабувати під розмір носія»;
    selected_area — «Друкувати вибрану область»; bounding_box — «Обмежувальна рамка»;
    units       — одиниці полів положення й розміру; landscape — альбомна орієнтація;
    printer     — назва принтера ("" — типовий; PDF_PRINTER — у PDF-файл);
    page_layout — розмір паперу й поля з «Параметрів друку…» (QPageLayout або None).
    """

    center: bool = True
    left: float = 0.0
    top: float = 0.0
    scale: float = 100.0
    fit_media: bool = False
    selected_area: bool = False
    bounding_box: bool = False
    units: str = "mm"
    landscape: bool = False
    copies: int = 1
    printer: str = ""
    page_layout: object = None


# Особлива «назва принтера»: друк у PDF-файл
PDF_PRINTER = "__pdf__"


@dataclass
class Placement:
    """Де стоїть зображення на аркуші (дюйми) і з яким масштабом."""

    left: float
    top: float
    width: float
    height: float
    scale: float
    print_ppi: float
    fits: bool


def to_unit(inches: float, unit: str) -> float:
    """Дюйми → вибрані одиниці."""
    return inches * UNITS_PER_INCH[unit]


def from_unit(value: float, unit: str) -> float:
    """Вибрані одиниці → дюйми."""
    return value / UNITS_PER_INCH[unit]


def print_size(px_w: int, px_h: int, resolution: float, scale: float) -> tuple[float, float]:
    """Розмір зображення на папері (дюйми) при масштабі scale %."""
    k = scale / 100.0 / resolution
    return px_w * k, px_h * k


def print_resolution(resolution: float, scale: float) -> float:
    """«Роздільна здатність друку», пікс./дюйм."""
    return resolution / (scale / 100.0)


def scale_for_width(px_w: int, resolution: float, width: float) -> float:
    """Масштаб %, за якого ширина на папері дорівнює width дюймів."""
    return width / (px_w / resolution) * 100.0


def scale_for_height(px_h: int, resolution: float, height: float) -> float:
    """Масштаб %, за якого висота на папері дорівнює height дюймів."""
    return height / (px_h / resolution) * 100.0


def fit_scale(px_w: int, px_h: int, resolution: float, area_w: float, area_h: float) -> float:
    """«Масштабувати під розмір носія»: найбільший масштаб, що вміщає зображення."""
    return min(scale_for_width(px_w, resolution, area_w),
               scale_for_height(px_h, resolution, area_h))


def layout(settings: PrintSettings, px_w: int, px_h: int, resolution: float,
           area_w: float, area_h: float) -> Placement:
    """Положення й розмір зображення в друкованій області area_w × area_h дюймів."""
    scale = settings.scale
    if settings.fit_media:
        scale = fit_scale(px_w, px_h, resolution, area_w, area_h)
    width, height = print_size(px_w, px_h, resolution, scale)
    if settings.center or settings.fit_media:
        left, top = (area_w - width) / 2, (area_h - height) / 2
    else:
        left, top = settings.left, settings.top
    eps = 1e-6
    fits = (left >= -eps and top >= -eps
            and left + width <= area_w + eps and top + height <= area_h + eps)
    return Placement(left, top, width, height, scale, print_resolution(resolution, scale), fits)


def source_rect(doc, selected_area: bool) -> tuple[int, int, int, int]:
    """Яку частину документа друкувати: (x, y, ширина, висота) у пікселях.

    «Друкувати вибрану область» без виділення друкує все зображення, як у CS5;
    з виділенням — прямокутник, що його охоплює."""
    if selected_area and doc.selection is not None:
        x, y, w, h = doc.selection.bounds()
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(doc.width, x + w), min(doc.height, y + h)
        if x1 > x0 and y1 > y0:
            return x0, y0, x1 - x0, y1 - y0
    return 0, 0, doc.width, doc.height


def print_pixels(doc, rect: tuple[int, int, int, int]) -> np.ndarray:
    """Зведене зображення (RGB, uint8) прямокутника rect; прозоре — на білому тлі."""
    x, y, w, h = rect
    rgba = doc.composite()[y:y + h, x:x + w]
    alpha = rgba[..., 3:4].astype(np.float32) / 255.0
    rgb = rgba[..., :3].astype(np.float32) * alpha + 255.0 * (1.0 - alpha)
    return np.ascontiguousarray(np.clip(rgb + 0.5, 0, 255).astype(np.uint8))
