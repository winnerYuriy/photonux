"""Який курсор показати над полотном — правила як у CS5.

Тут немає малювання: лише вибір форми за інструментом, клавішами-модифікаторами
й тим, що під курсором. Самі курсори малює ui/cursors.py. Завдяки цьому
правила легко перевіряти тестами.

Типові налаштування — як у CS5 («Налаштування → Курсори»): курсори малювання —
«Звичайний кінчик пензля», інші курсори — «Стандартні». Caps Lock у CS5 вмикає
точний курсор; Qt не повідомляє стан Caps Lock, тож тут цього немає.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from photonux.core import retouch as rt
from photonux.core import zoom as zoom_steps
from photonux.ui.cloning import CLONE_TOOLS
from photonux.ui.painting import BRUSH_TOOLS, PAINT_TOOLS, TEMP_MOVE_TOOLS

MARQUEE_TOOLS = ("rect_marquee", "elliptical_marquee")
# Форма курсора кожного інструмента виділення
SELECT_SHAPES = {"rect_marquee": "crosshair", "elliptical_marquee": "crosshair",
                 "lasso": "lasso", "polygonal_lasso": "polygonal_lasso",
                 "magic_wand": "magic_wand"}
# Менше за стільки екранних пікселів коло пензля не показується — точний хрестик
MIN_TIP = 6.0

# Напрямок подвійної стрілки над ручкою рамки (градуси, 0 — горизонтально)
HANDLE_ANGLES = {"e": 0, "w": 0, "n": 90, "s": 90, "ne": 45, "sw": 45, "nw": 135, "se": 135}


@dataclass(frozen=True)
class CursorPrefs:
    """Налаштування курсорів (як «Налаштування → Курсори» CS5).

    painting — "brush_tip" (коло розміру пензля) або "precise" (хрестик);
    other    — "standard" (форма інструмента) або "precise".
    """

    painting: str = "brush_tip"
    other: str = "standard"


class Cursor(NamedTuple):
    """Форма курсора. badge — значок режиму виділення ("add", "subtract",
    "intersect"); angle — поворот подвійної стрілки (кратний 15°)."""

    shape: str
    badge: str | None = None
    angle: int = 0

    @property
    def key(self) -> str:
        key = self.shape
        if self.badge:
            key += "+" + self.badge
        if self.shape == "resize":
            key += f"@{self.angle}"
        return key


@dataclass(frozen=True)
class CursorState:
    """Усе, від чого залежить курсор, у простих значеннях."""

    tool: str
    ctrl: bool = False
    alt: bool = False
    shift: bool = False
    space: bool = False             # утримується пробіл — тимчасова «Рука»
    pressed: bool = False           # ліва кнопка натиснута на полотні
    zoom: float = 1.0
    brush_size: int | None = None   # діаметр пензля в пікселях документа
    selection_op: str = "new"       # режим з панелі параметрів
    selection_op_locked: str | None = None  # виділення вже почалось — його режим
    over_selection: bool = False    # курсор усередині наявного виділення
    moving_selection: bool = False  # тягнемо саме виділення
    crop_active: bool = False       # рамка обрізання вже є
    crop_hit: str | None = None     # ручка, "inside" або None
    transform_hit: str | None = None  # None — трансформування немає
    transform_angle: float = 0.0
    sampling: bool = False          # тягнемо піпеткою (або Alt з пензлем)
    stroke: bool = False            # мазок пензля триває
    mover: bool = False             # тягнемо «Переміщенням»


def _resize(handle: str, extra: float = 0.0) -> Cursor:
    angle = (HANDLE_ANGLES[handle] - extra) % 180
    return Cursor("resize", angle=int(round(angle / 15.0)) * 15 % 180)


DEFAULT_PREFS = CursorPrefs()


def resolve(state: CursorState, prefs: CursorPrefs = DEFAULT_PREFS) -> Cursor:
    """Курсор для стану полотна."""
    tool = state.tool
    precise_other = prefs.other == "precise"
    if state.space or tool == "hand":
        return Cursor("hand_closed" if state.pressed else "hand_open")
    if state.transform_hit is not None:
        if state.transform_hit == "inside":
            return Cursor("pointer")
        if state.transform_hit == "outside":
            return Cursor("rotate")
        # Кут рамки: вісь y вниз, тож поворот за годинниковою стрілкою на екрані
        return _resize(state.transform_hit, state.transform_angle)
    if state.mover or tool == "move" or (state.ctrl and tool in TEMP_MOVE_TOOLS):
        return Cursor("move")
    if tool == "zoom":
        if state.alt:
            out = state.zoom > zoom_steps.ZOOM_LEVELS[0] + 1e-6
            return Cursor("zoom_out" if out else "zoom_limit")
        more = state.zoom < zoom_steps.ZOOM_LEVELS[-1] - 1e-6
        return Cursor("zoom_in" if more else "zoom_limit")
    if tool == "crop":
        if state.crop_active and state.crop_hit is not None:
            return Cursor("pointer") if state.crop_hit == "inside" else _resize(state.crop_hit)
        return Cursor("precise" if precise_other else "crop")
    if state.sampling or tool == "eyedropper":
        return Cursor("precise" if precise_other else "eyedropper")
    if tool in SELECT_SHAPES:
        if state.moving_selection:
            return Cursor("move_selection")
        op = state.selection_op_locked
        if op is None:
            op = op_from_modifiers_flags(state.shift, state.alt, state.selection_op)
            if (tool in MARQUEE_TOOLS and op == "new" and state.over_selection
                    and not state.pressed):
                return Cursor("move_selection")
        shape = "crosshair" if precise_other else SELECT_SHAPES[tool]
        return Cursor(shape, None if op == "new" else op)
    if state.stroke:
        return _tip(state, prefs)
    if state.alt and tool in CLONE_TOOLS:
        return Cursor("target")       # Alt+клік — точка джерела
    if state.alt and (tool in PAINT_TOOLS or tool == "gradient") and tool not in rt.TOOLS:
        return Cursor("precise" if precise_other else "eyedropper")   # тимчасова піпетка
    if tool in BRUSH_TOOLS:
        return _tip(state, prefs)
    if tool == "gradient":
        return Cursor("crosshair")       # як у CS5: хрестик
    if tool in ("type_horizontal", "type_mask_horizontal"):
        return Cursor("ibeam")           # текстовий курсор, як у CS5
    if tool in ("type_vertical", "type_mask_vertical"):
        return Cursor("ibeam_vertical")
    if tool in ("paint_bucket", "patch", "red_eye"):
        return Cursor("precise" if precise_other else tool)
    return Cursor("arrow")


def _tip(state: CursorState, prefs: CursorPrefs) -> Cursor:
    size = (state.brush_size or 0) * state.zoom
    if prefs.painting == "precise" or size < MIN_TIP:
        return Cursor("precise")
    return Cursor("brush_tip")


def op_from_modifiers_flags(shift: bool, alt: bool, default: str) -> str:
    """Режим виділення за Shift/Alt (як selecting.op_from_modifiers)."""
    if shift and alt:
        return "intersect"
    if shift:
        return "add"
    if alt:
        return "subtract"
    return default
