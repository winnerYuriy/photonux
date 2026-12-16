"""Напрямні, сітка й прив'язка («Перегляд → Показати → Напрямні / Сітка», як у CS5).

Напрямна — горизонтальна чи вертикальна лінія на певній відстані від лівого
чи верхнього краю документа (у пікселях, можна дробових). Напрямні належать
документу: зберігаються в .pnx і PSD, а їх створення, переміщення й видалення —
кроки «Історії».
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from photonux.core.commands import Command
from photonux.core.document import Document
from photonux.core.i18n import QT_TRANSLATE_NOOP

HORIZONTAL = "h"
VERTICAL = "v"

# Скільки пікселів одиниці при роздільній здатності res (пікс./дюйм); відсотки рахуються
# від розміру документа окремо
PIXELS_PER_UNIT = {
    "px": lambda res: 1.0,
    "in": lambda res: res,
    "cm": lambda res: res / 2.54,
    "mm": lambda res: res / 25.4,
    "pt": lambda res: res / 72,
    "pica": lambda res: res / 6,
}
UNITS = ("px", "in", "cm", "mm", "pt", "pica", "percent")
# Відстань, ближче якої (в екранних пікселях) курсор «прилипає» до напрямної чи сітки,
# як у CS5
SNAP_DISTANCE = 8


@dataclass(frozen=True)
class Guide:
    """orientation — HORIZONTAL або VERTICAL; position — у пікселях документа."""

    orientation: str
    position: float


def unit_pixels(unit: str, resolution: float, length: float) -> float:
    """Скільки пікселів документа в одній одиниці unit (length — ширина чи висота
    документа, для відсотків)."""
    if unit == "percent":
        return max(length, 1) / 100
    return PIXELS_PER_UNIT.get(unit, PIXELS_PER_UNIT["px"])(max(resolution, 1e-6))


def to_pixels(value: float, unit: str, resolution: float, length: float) -> float:
    return value * unit_pixels(unit, resolution, length)


def from_pixels(px: float, unit: str, resolution: float, length: float) -> float:
    return px / unit_pixels(unit, resolution, length)


def ruler_steps(unit_px: float, zoom: float, min_gap: float = 60) -> tuple[float, int]:
    """Крок підписаних поділок лінійки (в одиницях) і на скільки частин його поділити.

    unit_px — пікселів документа в одиниці; zoom — масштаб. Крок — 1, 2, 5, 10, 20…
    (або 0,1; 0,25; 0,5 для великих одиниць), щоб підписи стояли не густіше за min_gap
    екранних пікселів.
    """
    screen_per_unit = max(unit_px * zoom, 1e-9)
    candidates = []
    for exp in range(-3, 9):
        for base in (1, 2, 2.5, 5):
            candidates.append(base * 10 ** exp)
    for step in sorted(candidates):
        if step * screen_per_unit >= min_gap:
            break
    mantissa = step / 10 ** math.floor(math.log10(step))
    parts = {1: 10, 2: 4, 2.5: 5, 5: 5}.get(round(mantissa, 1), 4)
    # Дрібні поділки не густіше, ніж через 4 екранні пікселі
    while parts > 1 and step * screen_per_unit / parts < 4:
        parts = {10: 5, 5: 1, 4: 2, 2: 1}.get(parts, 1)
    return step, parts


def grid_lines(length: float, spacing: float) -> list[float]:
    """Положення ліній сітки від 0 до length (у пікселях) з кроком spacing."""
    if spacing <= 0:
        return []
    count = int(length / spacing)
    return [i * spacing for i in range(count + 1)]


def snap(value: float, targets: list[float], tolerance: float) -> float | None:
    """Найближча з targets не далі tolerance від value, або None."""
    best = None
    for target in targets:
        if abs(target - value) <= tolerance and (best is None or
                                                 abs(target - value) < abs(best - value)):
            best = target
    return best


def grid_neighbours(value: float, spacing: float) -> list[float]:
    """Дві лінії сітки (крок spacing), між якими лежить value."""
    if spacing <= 0:
        return []
    base = math.floor(value / spacing) * spacing
    return [base, base + spacing]


def guide_at(doc: Document, x: float, y: float, tolerance: float) -> int | None:
    """Номер напрямної під точкою (x, y) або None. Якщо поруч кілька — найближча."""
    best, best_dist = None, None
    for index, guide in enumerate(doc.guides):
        value = y if guide.orientation == HORIZONTAL else x
        dist = abs(value - guide.position)
        if dist <= tolerance and (best_dist is None or dist < best_dist):
            best, best_dist = index, dist
    return best


def inside(doc: Document, guide: Guide) -> bool:
    """Напрямна в межах документа (за межами — видаляється, як у CS5)."""
    limit = doc.height if guide.orientation == HORIZONTAL else doc.width
    return 0 <= guide.position <= limit


class GuidesCommand(Command):
    """Зміна набору напрямних (нова, переміщення, видалення, «Видалити напрямні»)."""

    NEW = QT_TRANSLATE_NOOP("Commands", "New Guide")
    MOVE = QT_TRANSLATE_NOOP("Commands", "Move Guide")
    DELETE = QT_TRANSLATE_NOOP("Commands", "Delete Guide")
    CLEAR = QT_TRANSLATE_NOOP("Commands", "Clear Guides")

    def __init__(self, name: str, before: list[Guide], after: list[Guide]) -> None:
        self.name = name
        self.before = list(before)
        self.after = list(after)

    def do(self, doc: Document) -> None:
        doc.guides = list(self.after)

    def undo(self, doc: Document) -> None:
        doc.guides = list(self.before)


def add_guide(doc: Document, guide: Guide) -> GuidesCommand:
    return GuidesCommand(GuidesCommand.NEW, doc.guides, [*doc.guides, guide])


def move_guide(doc: Document, index: int, position: float) -> GuidesCommand:
    """Перемістити напрямну; за межі документа — видалити (як у CS5)."""
    guide = Guide(doc.guides[index].orientation, position)
    after = list(doc.guides)
    if inside(doc, guide):
        after[index] = guide
        return GuidesCommand(GuidesCommand.MOVE, doc.guides, after)
    del after[index]
    return GuidesCommand(GuidesCommand.DELETE, doc.guides, after)


def clear_guides(doc: Document) -> GuidesCommand:
    return GuidesCommand(GuidesCommand.CLEAR, doc.guides, [])
