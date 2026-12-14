"""«Швидка маска» (клавіша Q), як у CS5.

Виділення стає тимчасовою маскою, яку видно червоною плівкою; по ній
малюють пензлем, гумкою, заливкою. Повторне Q перетворює маску назад
на виділення.

Маска зберігається так, як її видно: чорне — під плівкою, біле — без
плівки. Що означає плівка, задає параметр «Колір показує»:
- «Масковані області» (за замовчуванням): плівка — там, що НЕ виділено;
- «Виділені області»: плівка — там, що виділено.
"""

from __future__ import annotations

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import Command
from photonux.core.document import Document
from photonux.core.layer import mark_raw_dirty
from photonux.core.selection import Selection

ENTER_NAME = QT_TRANSLATE_NOOP("Commands", "Quick Mask")
EXIT_NAME = QT_TRANSLATE_NOOP("Commands", "Clear Quick Mask")
CHANNEL_NAME = QT_TRANSLATE_NOOP("Channels", "Quick Mask")

DEFAULT_COLOR = (255, 0, 0)    # як у CS5: червона плівка 50 %
DEFAULT_OPACITY = 0.5


class QuickMask:
    """Тимчасовий канал «Швидкої маски» (висота × ширина, 8 біт)."""

    def __init__(self, mask: np.ndarray, masked_areas: bool = True,
                 color=DEFAULT_COLOR, opacity: float = DEFAULT_OPACITY) -> None:
        self.mask = mask
        self.masked_areas = masked_areas
        self.color = tuple(color)
        self.opacity = float(opacity)
        self.name = CHANNEL_NAME
        self.mask_default = 255
        self.mask_revision = 0

    def touch_mask(self, rect=None) -> None:
        self.mask_revision += 1
        mark_raw_dirty(self, rect)

    def copy(self) -> "QuickMask":
        return QuickMask(self.mask.copy(), self.masked_areas, self.color, self.opacity)

    def to_selection(self, width: int, height: int) -> Selection | None:
        """Маска назад у виділення (None — нічого не виділено)."""
        selected = self.mask if self.masked_areas else 255 - self.mask
        if self.masked_areas and bool((selected == 255).all()):
            return None  # без плівки в «Маскованих областях» — виділення немає
        return Selection._finish(0, 0, np.array(selected, np.uint8), width, height)


def from_selection(selection, width: int, height: int, masked_areas: bool = True,
                   color=DEFAULT_COLOR, opacity: float = DEFAULT_OPACITY) -> QuickMask:
    """Виділення як «Швидка маска». Без виділення плівки немає."""
    if selection is None:
        mask = np.full((height, width), 255, np.uint8)
    else:
        selected = selection.full_mask(width, height)
        mask = selected if masked_areas else 255 - selected
    return QuickMask(np.ascontiguousarray(mask), masked_areas, color, opacity)


class EnterQuickMaskCommand(Command):
    """Увімкнути «Швидку маску»: виділення стає плівкою, «біжучий пунктир» зникає."""

    name = ENTER_NAME

    def __init__(self, masked_areas: bool = True, color=DEFAULT_COLOR,
                 opacity: float = DEFAULT_OPACITY) -> None:
        self.masked_areas = masked_areas
        self.color = color
        self.opacity = opacity

    def do(self, doc: Document) -> None:
        self.selection = doc.selection
        doc.quick_mask = from_selection(doc.selection, doc.width, doc.height,
                                        self.masked_areas, self.color, self.opacity)
        doc.selection = None

    def undo(self, doc: Document) -> None:
        doc.quick_mask = None
        doc.selection = self.selection


class ExitQuickMaskCommand(Command):
    """Вимкнути «Швидку маску»: маска стає виділенням."""

    name = EXIT_NAME

    def do(self, doc: Document) -> None:
        self.quick = doc.quick_mask
        self.selection = doc.selection
        doc.selection = self.quick.to_selection(doc.width, doc.height)
        doc.quick_mask = None

    def undo(self, doc: Document) -> None:
        doc.quick_mask = self.quick
        doc.selection = self.selection

    def memory_bytes(self) -> int:
        quick = getattr(self, "quick", None)
        return 0 if quick is None else quick.mask.nbytes
