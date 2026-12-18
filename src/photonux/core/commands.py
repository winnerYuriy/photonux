"""Дії, які можна скасувати.

Кожна дія вміє виконатися (do) і скасуватися (undo). Щоб історія
не займала багато пам'яті, дія зберігає лише те, що потрібно для
скасування: поворот не зберігає нічого (його можна повернути назад),
а зміна пікселів — лише змінений прямокутник «до» і «після».
"""

from __future__ import annotations

from typing import ClassVar

import numpy as np
from PySide6.QtCore import QCoreApplication

from photonux.core import outside as offcanvas
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.document import Document
from photonux.core.layer import blank_pixels


class Command:
    """Базова дія. name — назва англійською (перекладається в палітрі «Історія»)."""

    name: str = ""

    def do(self, doc: Document) -> None:
        raise NotImplementedError

    def undo(self, doc: Document) -> None:
        raise NotImplementedError

    def memory_bytes(self) -> int:
        """Скільки пам'яті займає крок в історії."""
        return 0

    def title(self) -> str:
        """Назва кроку для «Історії» й «Скасувати …» (перекладена)."""
        return QCoreApplication.translate("Commands", self.name)


class RotateCommand(Command):
    """Поворот усього зображення: 90 — за годинниковою, -90 — проти, 180."""

    NAMES: ClassVar[dict[int, str]] = {
        90: QT_TRANSLATE_NOOP("Commands", "Rotate Canvas 90° CW"),
        -90: QT_TRANSLATE_NOOP("Commands", "Rotate Canvas 90° CCW"),
        180: QT_TRANSLATE_NOOP("Commands", "Rotate Canvas 180°"),
    }

    def __init__(self, degrees: int) -> None:
        if degrees not in self.NAMES:
            raise ValueError(degrees)
        self.degrees = degrees
        self.name = self.NAMES[degrees]

    @staticmethod
    def _rotate(doc: Document, degrees: int) -> None:
        # np.rot90 з k=-1 повертає за годинниковою стрілкою
        k = {90: -1, -90: 1, 180: 2}[degrees]
        width, height = doc.width, doc.height
        from photonux.core import text_layer
        # Текст повертається разом із полотном (у матриці опису, без втрат)
        text_layer.transform_all(doc, {
            90: [[0, -1, height], [1, 0, 0], [0, 0, 1]],
            -90: [[0, 1, 0], [-1, 0, width], [0, 0, 1]],
            180: [[-1, 0, width], [0, -1, height], [0, 0, 1]],
        }[degrees])
        for layer in doc.layers:
            # Пікселі за полотном повертаються разом із ним
            layer.outside = offcanvas.rotate(layer.outside, k, width, height)
            layer.mask_outside = offcanvas.rotate(layer.mask_outside, k, width, height)
            if not layer.has_pixels:   # коригувальний шар чи група: лише новий розмір, без пам'яті
                h, w = layer.pixels.shape[:2]
                layer.pixels = blank_pixels(layer, *((h, w) if k % 2 else (w, h)))
            else:
                layer.pixels = np.ascontiguousarray(np.rot90(layer.pixels, k))
            if layer.mask is not None:
                layer.mask = np.ascontiguousarray(np.rot90(layer.mask, k))
            layer.touch_mask()
        doc.sync_size()
        text_layer.refresh_all(doc)

    def do(self, doc: Document) -> None:
        self._rotate(doc, self.degrees)

    def undo(self, doc: Document) -> None:
        self._rotate(doc, -self.degrees if self.degrees != 180 else 180)


class FlipCommand(Command):
    """Віддзеркалення всього зображення."""

    def __init__(self, horizontal: bool) -> None:
        self.horizontal = horizontal
        self.name = (QT_TRANSLATE_NOOP("Commands", "Flip Canvas Horizontal") if horizontal
                     else QT_TRANSLATE_NOOP("Commands", "Flip Canvas Vertical"))

    def do(self, doc: Document) -> None:
        from photonux.core import text_layer
        axis = 1 if self.horizontal else 0
        text_layer.transform_all(doc, [[-1, 0, doc.width], [0, 1, 0], [0, 0, 1]]
                                 if self.horizontal else
                                 [[1, 0, 0], [0, -1, doc.height], [0, 0, 1]])
        for layer in doc.layers:
            layer.outside = offcanvas.flip(layer.outside, self.horizontal, doc.width, doc.height)
            layer.mask_outside = offcanvas.flip(layer.mask_outside, self.horizontal,
                                                doc.width, doc.height)
            if layer.has_pixels:
                layer.pixels = np.ascontiguousarray(np.flip(layer.pixels, axis))
            if layer.mask is not None:
                layer.mask = np.ascontiguousarray(np.flip(layer.mask, axis))
            layer.touch_mask()
        text_layer.refresh_all(doc)

    undo = do  # віддзеркалення скасовується ним самим


class PatchCommand(Command):
    """Зміна пікселів у прямокутнику одного шару (пензель, штамп тощо).

    before/after — вміст прямокутника до і після зміни.
    """

    def __init__(self, name: str, layer: int, x: int, y: int,
                 before: np.ndarray, after: np.ndarray) -> None:
        self.name = name
        self.layer = layer
        self.x, self.y = x, y
        self.before = before
        self.after = after

    def _put(self, doc: Document, data: np.ndarray) -> None:
        h, w = data.shape[:2]
        layer = doc.layers[self.layer]
        layer.pixels[self.y:self.y + h, self.x:self.x + w] = data
        layer.touch((self.x, self.y, w, h))

    def do(self, doc: Document) -> None:
        self._put(doc, self.after)

    def undo(self, doc: Document) -> None:
        self._put(doc, self.before)

    def memory_bytes(self) -> int:
        return self.before.nbytes + self.after.nbytes
