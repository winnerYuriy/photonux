"""Текстові шари в документі (етап 14): створення, правка, растрування,
перемальовування після змін полотна, переміщення й трансформування.

Пікселі текстового шару — намальований опис (core.text.TextContent) на все
полотно. Масив пікселів не змінюється на місці: кожне перемальовування дає
новий масив, тож копії шару в «Історії» можуть ділити старий масив безпечно
(так само, як у шарів-заливок).

Геометрія — у матриці опису, а не в пікселях (план етапу 14, питання 3):
переміщення, «Вільне трансформування», поворот і віддзеркалення полотна,
кадрування й зміна розміру змінюють матрицю; текст за межами полотна не
обрізається, бо його завжди можна намалювати з опису знову.
"""

from __future__ import annotations

import numpy as np

from photonux.core import outside as offcanvas
from photonux.core import text as tx
from photonux.core.commands import Command
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.layer import Layer, layer_name

NEW_NAME = QT_TRANSLATE_NOOP("Commands", "Type Layer")
EDIT_NAME = QT_TRANSLATE_NOOP("Commands", "Edit Type Layer")
RASTERIZE_NAME = QT_TRANSLATE_NOOP("Commands", "Rasterize Type")
MOVE_NAME = QT_TRANSLATE_NOOP("Commands", "Move")
TRANSFORM_NAME = QT_TRANSLATE_NOOP("Commands", "Free Transform")
ORIENTATION_NAME = QT_TRANSLATE_NOOP("Commands", "Change Text Orientation")
MASK_NAME = QT_TRANSLATE_NOOP("Commands", "Type Mask")


def is_text(layer) -> bool:
    return getattr(layer, "text", None) is not None


def render(content: tx.TextContent, doc) -> np.ndarray:
    from photonux.core.text_layout import render as draw
    return draw(content, doc.resolution, doc.width, doc.height)


def refresh(layer: Layer, doc) -> None:
    """Перемалювати текстовий шар з опису (новий масив пікселів)."""
    layer.pixels = render(layer.text, doc)
    layer.touch()


def refresh_all(doc) -> None:
    for layer in doc.layers:
        if is_text(layer):
            refresh(layer, doc)


def contents(doc) -> list:
    """Описи текстів усіх шарів (None — не текстовий) — для скасування."""
    return [layer.text for layer in doc.layers]


def restore_contents(doc, saved: list) -> None:
    """Повернути описи, збережені contents() (пікселі повертає сама команда)."""
    for layer, content in zip(doc.layers, saved, strict=True):
        layer.text = content


def transform_all(doc, affine) -> None:
    """Застосувати перетворення полотна (3×3: стара точка документа → нова) до
    всіх текстових шарів. Перемалювати — refresh_all після зміни розміру полотна."""
    for layer in doc.layers:
        if is_text(layer):
            layer.text = layer.text.transformed(affine)


def rescale_all(doc, factor: float) -> None:
    """Зміна роздільної здатності без зміни розміру в пікселях: текст лишається
    тим самим у пікселях (кегль у пт той самий, а матриця масштабується)."""
    for layer in doc.layers:
        if is_text(layer):
            layer.text = layer.text.scaled_locally(factor)


def full_pixels(layer: Layer, doc) -> tuple[np.ndarray, int, int]:
    """Увесь намальований текст разом із частиною за полотном: (масив, x, y)
    — де в документі лівий верхній кут масиву. Масив охоплює полотно."""
    from photonux.core.text_layout import TextLayout

    layout = TextLayout(layer.text, doc.resolution)
    x0, y0, x1, y1 = layout.bounds()
    x0, y0 = min(x0, 0), min(y0, 0)
    x1, y1 = max(x1, doc.width), max(y1, doc.height)
    return layout.render_region(x0, y0, x1, y1), x0, y0


def make_layer(doc, content: tx.TextContent, name: str | None = None) -> Layer:
    """Новий текстовий шар; назва — з тексту, як у CS5."""
    content = content.copy()
    layer = Layer(name or content.layer_name() or layer_name(len(doc.layers)),
                  render(content, doc))
    layer.text = content
    return layer


def auto_name(layer: Layer) -> bool:
    """Назва шару досі береться з тексту (шар не перейменовано вручну)."""
    return is_text(layer) and layer.name == layer.text.layer_name()


class NewTextLayerCommand(Command):
    """Новий текстовий шар над вибраним (завершення набору новим текстом)."""

    name = NEW_NAME

    def __init__(self, content: tx.TextContent, name: str | None = None) -> None:
        self.content = content.copy()
        self.layer_name = name
        self.layer: Layer | None = None

    def do(self, doc) -> None:
        from photonux.core.groups import place_new_layer

        self.old_active = doc.active
        self.old_picked = list(doc.picked)
        if self.layer is None:
            self.layer = make_layer(doc, self.content, self.layer_name)
        place_new_layer(doc, self.layer)

    def undo(self, doc) -> None:
        del doc.layers[doc.active]
        doc.active = self.old_active
        doc.picked = self.old_picked

    def memory_bytes(self) -> int:
        return 0 if self.layer is None else int(self.layer.pixels.nbytes)


class ModifyTextCommand(Command):
    """Зміна опису текстового шару: правка тексту й стилів, переміщення,
    трансформування, згладжування… Назва шару, яку не змінювали вручну,
    іде за текстом (як у CS5)."""

    def __init__(self, index: int, before: tx.TextContent, after: tx.TextContent,
                 name: str = EDIT_NAME) -> None:
        self.index = index
        self.before = before.copy()
        self.after = after.copy()
        self.name = name
        self.names: tuple[str, str] | None = None

    def do(self, doc) -> None:
        layer = doc.layers[self.index]
        if self.names is None:
            new_name = layer.name
            if layer.name == self.before.layer_name() and self.after.layer_name():
                new_name = self.after.layer_name()
            self.names = (layer.name, new_name)
        layer.text = self.after.copy()
        layer.name = self.names[1]
        refresh(layer, doc)

    def undo(self, doc) -> None:
        layer = doc.layers[self.index]
        layer.text = self.before.copy()
        layer.name = self.names[0]
        refresh(layer, doc)


class RasterizeTextCommand(Command):
    """«Шар → Растрування → Текст»: текстовий шар стає звичайним. Те, що за
    межами полотна, зберігається в layer.outside, як у звичайного шару."""

    name = RASTERIZE_NAME

    def __init__(self, index: int) -> None:
        self.index = index

    def do(self, doc) -> None:
        layer = doc.layers[self.index]
        self.before = (layer.text, layer.pixels, layer.outside)
        arr, x, y = full_pixels(layer, doc)
        inner, outside = offcanvas.split(arr, x, y, doc.width, doc.height)
        layer.text = None
        layer.pixels = inner
        layer.outside = outside
        layer.touch()

    def undo(self, doc) -> None:
        layer = doc.layers[self.index]
        layer.text, layer.pixels, layer.outside = self.before
        layer.touch()

    def memory_bytes(self) -> int:
        before = getattr(self, "before", None)
        return 0 if before is None else int(before[1].nbytes)


def rasterize_commands(doc, indices) -> list[Command]:
    """Кроки растрування для текстових шарів серед indices (перед об'єднанням тощо)."""
    return [RasterizeTextCommand(i) for i in indices if is_text(doc.layers[i])]


# --- переміщення й трансформування ------------------------------------------

def _translation(dx: float, dy: float):
    return [[1.0, 0.0, dx], [0.0, 1.0, dy], [0.0, 0.0, 1.0]]


class TextMover:
    """Переміщення текстового шару («Переміщення», стрілки): змінюється лише
    матриця тексту. Виділення не «піднімає» частину тексту (як у CS5 — текст
    рухається весь), тож воно лишається на місці."""

    def __init__(self, doc, index: int, selection=None) -> None:
        self.doc = doc
        self.index = index
        self.layer = doc.layers[index]
        self.selection = selection
        self.before = self.layer.text.copy()
        self.original = self.layer.pixels
        self.dx = self.dy = 0

    def move_to(self, dx: int, dy: int):
        self.dx, self.dy = int(dx), int(dy)
        self.layer.text = self.before.translated(self.dx, self.dy)
        refresh(self.layer, self.doc)
        return 0, 0, self.doc.width, self.doc.height

    def moved_selection(self):
        return self.selection

    def finish(self, name: str = MOVE_NAME) -> Command | None:
        if self.dx == 0 and self.dy == 0:
            self.cancel()
            return None
        # Шар уже в новому стані; do() крока («Історія».push) лише повторить його
        command = ModifyTextCommand(self.index, self.before, self.layer.text, name)
        command.names = (self.layer.name, self.layer.name)
        return command

    def cancel(self) -> None:
        self.layer.text = self.before
        self.layer.pixels = self.original
        self.layer.touch()


class TextTransformer:
    """«Вільне трансформування» (Ctrl+T) текстового шару: рамка — межі тексту,
    підсумок — нова матриця опису (текст лишається редагованим, як у CS5).

    Поки рамку тягнуть, шар схований, а UI показує floating (намальований
    текст) так само, як для звичайного шару."""

    def __init__(self, doc, index: int) -> None:
        from photonux.core.transform import TransformBox

        self.doc = doc
        self.index = index
        self.layer = doc.layers[index]
        self.selection = None
        self.before = self.layer.text.copy()
        self.original = self.layer.pixels
        arr, ax, ay = full_pixels(self.layer, doc)
        alpha = arr[..., 3]
        rows = np.flatnonzero(alpha.any(axis=1))
        if rows.size == 0:
            x0, y0, w, h = 0, 0, doc.width, doc.height
            self.floating = np.zeros((h, w, 4), np.uint8)
        else:
            cols = np.flatnonzero(alpha[rows[0]:rows[-1] + 1].any(axis=0))
            top, left = int(rows[0]), int(cols[0])
            h, w = int(rows[-1]) + 1 - top, int(cols[-1]) + 1 - left
            self.floating = arr[top:top + h, left:left + w].copy()
            x0, y0 = left + ax, top + ay
        self.origin = (x0, y0)
        self.box = TransformBox((x0, y0, w, h))
        self.layer.pixels = np.zeros_like(self.original)
        self.layer.touch()

    def cancel(self) -> None:
        self.layer.text = self.before
        self.layer.pixels = self.original
        self.layer.touch()

    def finish(self, name: str = TRANSFORM_NAME) -> Command | None:
        if self.box.is_identity():
            self.cancel()
            return None
        after = self.before.transformed(self.box.matrix().tolist())
        self.layer.pixels = self.original   # do() крока перемалює текст з нової матриці
        command = ModifyTextCommand(self.index, self.before, after, name)
        command.names = (self.layer.name, self.layer.name)
        return command
