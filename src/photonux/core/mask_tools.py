"""Переміщення й вільне трансформування з урахуванням масок шарів.

Як у CS5:
- без виділення зв'язана маска рухається й трансформується разом із шаром;
- розв'язана маска, коли вибрано її мініатюру, рухається сама;
- з виділенням і вибраною маскою переміщується виділена частина маски,
  а на її місці лишається фоновий колір (як на шарі «Фон»).
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from photonux.core.commands import Command
from photonux.core.document import Document
from photonux.core.mask import (MaskPatchCommand, editing_mask, gray_color, proxy_document,
                                rgba_to_gray, sync_proxy)
from photonux.core import outside as offcanvas
from photonux.core.move import MOVE_NAME, MoveCommand, Mover, _union_all
from photonux.core.transform import TRANSFORM_NAME, Transformer

Rect = tuple[int, int, int, int]


class CompoundCommand(Command):
    """Кілька змін як один крок історії (шар і його маска разом)."""

    def __init__(self, commands: list[Command]) -> None:
        self.commands = commands
        self.name = commands[0].name

    def do(self, doc: Document) -> None:
        for command in self.commands:
            command.do(doc)

    def undo(self, doc: Document) -> None:
        for command in reversed(self.commands):
            command.undo(doc)

    def memory_bytes(self) -> int:
        return sum(command.memory_bytes() for command in self.commands)


def _combine(commands: list) -> Command | None:
    commands = [c for c in commands if c is not None]
    if not commands:
        return None
    return commands[0] if len(commands) == 1 else CompoundCommand(commands)


def _mask_layer_view(doc: Document, index: int, selection) -> tuple[bool, bool]:
    """(рухати шар, рухати маску) для переміщення чи трансформування."""
    layer = doc.layers[index]
    if layer.is_text:
        # Текст рухається весь (виділення не «піднімає» його частину, як у CS5);
        # зв'язана маска — разом із ним, незв'язана — лише якщо вибрано її
        on_mask = editing_mask(doc, index)
        if layer.mask is None:
            return True, False
        if layer.mask_linked:
            return True, True
        return (not on_mask, on_mask)
    if not layer.has_pixels:
        # У коригувального шару й групи немає пікселів — рухається лише маска
        return False, layer.mask is not None
    on_mask = editing_mask(doc, index)
    if selection is not None:
        return (not on_mask, on_mask)
    if layer.mask is None:
        return True, False
    if layer.mask_linked:
        return True, True
    return (not on_mask, on_mask)


# --- переміщення -------------------------------------------------------------

class MaskShift:
    """Зсув усієї маски; місце, що звільнилося, — значення маски за межами полотна.

    Те, що вийшло за край, зберігається (layer.mask_outside), як і пікселі шару."""

    def __init__(self, doc: Document, index: int) -> None:
        self.index = index
        self.layer = doc.layers[index]
        self.original = self.layer.mask.copy()
        self.outside_before = self.layer.mask_outside
        self.full, self.fx, self.fy = offcanvas.full(self.original, self.outside_before,
                                               self.layer.mask_default)
        self.dx = self.dy = 0

    def move_to(self, dx: int, dy: int) -> Rect:
        self.dx, self.dy = int(dx), int(dy)
        mask = self.layer.mask
        h, w = mask.shape
        mask[...] = self.layer.mask_default
        offcanvas.paste(mask, self.full, self.fx + self.dx, self.fy + self.dy)
        self.layer.touch_mask()
        return 0, 0, w, h

    def moved_selection(self):
        return None

    def finish(self, name: str = MOVE_NAME):
        if self.dx == 0 and self.dy == 0:
            self.cancel()
            return None
        h, w = self.original.shape
        patch = MaskPatchCommand(name, self.index, 0, 0, self.original, self.layer.mask.copy())
        _, after = offcanvas.split(self.full, self.fx + self.dx, self.fy + self.dy, w, h,
                             self.layer.mask_default)
        if after is None and self.outside_before is None:
            return patch
        self.layer.mask_outside = after
        return MoveCommand(patch, None, None,
                           [offcanvas.OutsideCommand(self.index, self.outside_before, after,
                                               "mask_outside")])

    def cancel(self) -> None:
        self.layer.mask[...] = self.original
        self.layer.touch_mask()


class ProxyMover:
    """Переміщення виділеної частини маски (через «замісник»)."""

    def __init__(self, doc: Document, index: int, selection, background_color) -> None:
        self.index = index
        self.layer = doc.layers[index]
        self.proxy = proxy_document(doc, index)
        self.mover = Mover(self.proxy, 0, selection, gray_color(background_color))
        sync_proxy(self.proxy, self.layer, self.mover.bounds)

    @property
    def dx(self) -> int:
        return self.mover.dx

    @property
    def dy(self) -> int:
        return self.mover.dy

    def move_to(self, dx: int, dy: int) -> Rect:
        rect = self.mover.move_to(dx, dy)
        sync_proxy(self.proxy, self.layer, rect)
        return rect

    def moved_selection(self):
        return self.mover.moved_selection()

    def finish(self, name: str = MOVE_NAME):
        command = self.mover.finish(name)
        if command is None:
            sync_proxy(self.proxy, self.layer, (0, 0, *self.mover.size))
            return None
        patch = command.patch
        mask_patch = MaskPatchCommand(name, self.index, patch.x, patch.y,
                                      rgba_to_gray(patch.before), rgba_to_gray(patch.after))
        return MoveCommand(mask_patch, command.selection_before, command.selection_after)

    def cancel(self) -> None:
        self.mover.cancel()
        sync_proxy(self.proxy, self.layer, (0, 0, *self.mover.size))


class GroupMover:
    """Кілька переміщень з однаковим зсувом (шар і зв'язана маска)."""

    def __init__(self, movers: list) -> None:
        self.movers = movers

    @property
    def dx(self) -> int:
        return self.movers[0].dx

    @property
    def dy(self) -> int:
        return self.movers[0].dy

    def move_to(self, dx: int, dy: int) -> Rect:
        return _union_all([m.move_to(dx, dy) for m in self.movers])

    def moved_selection(self):
        return self.movers[0].moved_selection()

    def finish(self, name: str = MOVE_NAME):
        return _combine([m.finish(name) for m in self.movers])

    def cancel(self) -> None:
        for m in self.movers:
            m.cancel()


def new_mover(doc: Document, index: int, selection, background_color=(255, 255, 255)):
    """Переміщення для інструмента «Переміщення» і стрілок."""
    move_layer, move_mask = _mask_layer_view(doc, index, selection)
    movers = []
    if move_layer and doc.layers[index].is_text:
        from photonux.core.text_layer import TextMover
        movers.append(TextMover(doc, index, selection))
        if move_mask:
            movers.append(MaskShift(doc, index))
        return movers[0] if len(movers) == 1 else GroupMover(movers)
    if move_layer:
        movers.append(Mover(doc, index, selection, background_color))
    if move_mask:
        if selection is not None:
            movers.append(ProxyMover(doc, index, selection, background_color))
        else:
            movers.append(MaskShift(doc, index))
    return movers[0] if len(movers) == 1 else GroupMover(movers)


def move_blocked(doc: Document, index: int, selection) -> str | None:
    """Чому не можна пересунути: "locked", "hidden", "not_editable" або None."""
    from photonux.core.move import blocked_reason

    from photonux.core import groups as gr

    layer = doc.layers[index]
    locked, shown = gr.is_locked(doc.layers, index), gr.is_shown(doc.layers, index)
    if layer.is_text:
        return "locked" if locked else ("hidden" if not shown else None)
    if not layer.has_pixels:
        # Коригувальний шар: рухається лише маска (якщо вона є)
        if layer.mask is None:
            return "not_editable"
        return "locked" if locked else ("hidden" if not shown else None)
    if editing_mask(doc, index) and not (layer.mask_linked and selection is None):
        # Маска «Фону» не буває, тож перевіряємо лише замки й видимість
        if locked:
            return "locked"
        if not shown:
            return "hidden"
        return None
    return blocked_reason(doc, index, selection)


# --- вільне трансформування -----------------------------------------------

def warp_mask(mask: np.ndarray, matrix: np.ndarray, default: int,
              origin: tuple[int, int] = (0, 0), rect=None) -> np.ndarray:
    """Перетворити всю маску матрицею (документ → документ); поза нею — default.

    origin — де в документі лежить mask[0, 0]; rect — який прямокутник
    документа повернути (за замовчуванням — полотно розміром із маску)."""
    h, w = mask.shape
    rx, ry, rw, rh = rect if rect is not None else (0, 0, w, h)
    to_mask = np.array([[1, 0, -origin[0]], [0, 1, -origin[1]], [0, 0, 1]], float)
    to_doc = np.array([[1, 0, rx], [0, 1, ry], [0, 0, 1]], float)
    inverse = to_mask @ np.linalg.inv(matrix) @ to_doc
    a, b, c = inverse[0]
    d, e, f = inverse[1]
    image = Image.fromarray(np.ascontiguousarray(mask), "L")
    out = image.transform((rw, rh), Image.Transform.AFFINE, (a, b, c, d, e, f),
                          resample=Image.Resampling.BICUBIC, fillcolor=int(default))
    return np.asarray(out).copy()


def warp_mask_full(layer, matrix: np.ndarray, width: int, height: int):
    """Перетворити маску шару разом із тим, що за полотном.

    Повертає (маска полотна, нове mask_outside). За полотном — не далі,
    ніж на його розмір з кожного боку (як у Transformer)."""
    arr, ax, ay = offcanvas.mask_full(layer)
    h, w = arr.shape
    corners = np.array([[ax, ay, 1], [ax + w, ay, 1], [ax, ay + h, 1], [ax + w, ay + h, 1]],
                       float) @ matrix.T
    margin = max(width, height)
    x0 = min(0, max(-margin, int(np.floor(corners[:, 0].min()))))
    y0 = min(0, max(-margin, int(np.floor(corners[:, 1].min()))))
    x1 = max(width, min(width + margin, int(np.ceil(corners[:, 0].max()))))
    y1 = max(height, min(height + margin, int(np.ceil(corners[:, 1].max()))))
    warped = warp_mask(arr, matrix, layer.mask_default, (ax, ay), (x0, y0, x1 - x0, y1 - y0))
    return offcanvas.split(warped, x0, y0, width, height, layer.mask_default)


class MaskTransformer:
    """Трансформування маски: та сама рамка, що й у Transformer, але дані — маска.

    Для всієї маски «замісник» — звичайний шар із сірими пікселями (рамка
    охоплює все полотно); для виділення — шар «Фон» (дірка — фоновий колір).
    """

    def __init__(self, doc: Document, index: int, selection, background_color) -> None:
        self.index = index
        self.layer = doc.layers[index]
        self.proxy = proxy_document(doc, index)
        if selection is None:
            self.proxy.layers[0].is_background = False
        self.transformer = Transformer(self.proxy, 0, selection, gray_color(background_color))
        self.floating = self.transformer.floating
        self.origin = self.transformer.origin
        self.box = self.transformer.box
        self.selection = selection

    def cancel(self) -> None:
        self.transformer.cancel()

    def finish(self, name: str = TRANSFORM_NAME):
        self.transformer.box = self.box
        command = self.transformer.finish(name)
        if command is None:
            return None
        after = command.patch.after
        if self.selection is None:
            # Поза перетвореною маскою — її значення за межами полотна
            a = after[..., 3:4].astype(np.float32) / 255.0
            gray = after[..., :3].astype(np.float32) * a + self.layer.mask_default * (1 - a)
            after = np.clip(np.rint(gray), 0, 255).astype(np.uint8)
            after = np.concatenate([after, np.full(after.shape[:2] + (1,), 255, np.uint8)], -1)
        patch = MaskPatchCommand(name, self.index, 0, 0, self.layer.mask.copy(),
                                 rgba_to_gray(after))
        return MoveCommand(patch, command.selection_before, command.selection_after)


class LinkedTransformer:
    """Трансформування шару разом зі зв'язаною маскою (однакова рамка)."""

    def __init__(self, doc: Document, index: int, background_color,
                 transformer=None) -> None:
        self.index = index
        self.layer = doc.layers[index]
        # transformer — для текстового шару TextTransformer (рамка — межі тексту)
        self.transformer = transformer or Transformer(doc, index, None, background_color)
        self.floating = self.transformer.floating
        self.origin = self.transformer.origin
        self.box = self.transformer.box

    def cancel(self) -> None:
        self.transformer.cancel()

    def finish(self, name: str = TRANSFORM_NAME):
        self.transformer.box = self.box
        matrix = self.box.matrix()
        if self.box.is_identity():
            self.cancel()
            return None
        h, w = self.layer.mask.shape
        mask, outside_after = warp_mask_full(self.layer, matrix, w, h)
        mask_patch = MaskPatchCommand(name, self.index, 0, 0, self.layer.mask.copy(), mask)
        outside_before = self.layer.mask_outside
        if outside_after is not None or outside_before is not None:
            self.layer.mask_outside = outside_after
            mask_patch = MoveCommand(mask_patch, None, None, [
                offcanvas.OutsideCommand(self.index, outside_before, outside_after, "mask_outside")])
        return _combine([self.transformer.finish(name), mask_patch])


def new_transformer(doc: Document, index: int, selection, background_color=(255, 255, 255)):
    """Вільне трансформування (Ctrl+T) шару, маски або обох."""
    move_layer, move_mask = _mask_layer_view(doc, index, selection)
    if move_layer and doc.layers[index].is_text:
        from photonux.core.text_layer import TextTransformer
        if move_mask:
            return LinkedTransformer(doc, index, background_color,
                                     TextTransformer(doc, index))
        return TextTransformer(doc, index)
    if move_layer and move_mask:
        return LinkedTransformer(doc, index, background_color)
    if move_mask:
        return MaskTransformer(doc, index, selection, background_color)
    return Transformer(doc, index, selection, background_color)


def transform_blocked(doc: Document, index: int, selection) -> str | None:
    """Чому не можна трансформувати: "locked", "hidden", "not_editable" або None."""
    from photonux.core.transform import can_transform

    from photonux.core import groups as gr

    layer = doc.layers[index]
    locked, shown = gr.is_locked(doc.layers, index), gr.is_shown(doc.layers, index)
    if layer.is_text:
        return "locked" if locked else ("hidden" if not shown else None)
    if not layer.has_pixels:
        # Коригувальний шар: рухається лише маска (якщо вона є)
        if layer.mask is None:
            return "not_editable"
        return "locked" if locked else ("hidden" if not shown else None)
    if editing_mask(doc, index) and not (layer.mask_linked and selection is None):
        if locked:
            return "locked"
        if not shown:
            return "hidden"
        return None
    return can_transform(doc, index, selection)


# --- кілька шарів і групи (етап 10) ------------------------------------------------

def _single(doc: Document, indices) -> bool:
    return list(indices) == [doc.active] and not doc.layers[doc.active].is_group


def items_blocked(doc: Document, indices, selection, single_check) -> str | None:
    """Чому не можна пересунути чи трансформувати вибрані шари або групу."""
    from photonux.core import groups as gr

    if _single(doc, indices):
        return single_check(doc, doc.active, selection)
    targets = gr.move_targets(doc.layers, indices)
    if not targets:
        return "not_editable"
    for i in targets:
        layer = doc.layers[i]
        if gr.is_locked(doc.layers, i) or (layer.is_background and selection is None):
            return "locked"
    items = gr.selected_items(doc.layers, indices)
    if not any(gr.is_shown(doc.layers, i) for i in items):
        return "hidden"
    return None


def items_move_blocked(doc: Document, indices, selection) -> str | None:
    return items_blocked(doc, indices, selection, move_blocked)


def items_transform_blocked(doc: Document, indices, selection) -> str | None:
    return items_blocked(doc, indices, selection, transform_blocked)


def new_items_mover(doc: Document, indices, selection, background_color=(255, 255, 255)):
    """Переміщення вибраних шарів (групи — з усім умістом) однаковим зсувом."""
    from photonux.core import groups as gr

    if _single(doc, indices):
        return new_mover(doc, doc.active, selection, background_color)
    movers = [new_mover(doc, i, selection, background_color)
              for i in gr.move_targets(doc.layers, indices)]
    return movers[0] if len(movers) == 1 else GroupMover(movers)


class MultiTransformer:
    """Вільне трансформування кількох шарів однією рамкою (група, вибір кількох)."""

    def __init__(self, parts: list, doc: Document) -> None:
        from photonux.core.move import over_uint8
        from photonux.core.transform import TransformBox

        self.parts = parts
        pixel_parts = [p for p in parts if not isinstance(p, MaskTransformer)]
        filled = [p for p in pixel_parts if p.floating[..., 3].any()]
        rects = [(*p.origin, p.floating.shape[1], p.floating.shape[0]) for p in filled]
        if not rects:
            rects = [p.box.source for p in parts[:1]] or [(0, 0, doc.width, doc.height)]
        x0 = min(r[0] for r in rects)
        y0 = min(r[1] for r in rects)
        x1 = max(r[0] + r[2] for r in rects)
        y1 = max(r[1] + r[3] for r in rects)
        self.origin = (int(x0), int(y0))
        self.box = TransformBox((x0, y0, x1 - x0, y1 - y0))
        for part in parts:
            part.box = self.box
        # Що показати під час трансформування: плаваючі частини шарів одна над одною
        preview = np.zeros((int(y1 - y0), int(x1 - x0), 4), np.uint8)
        for part in filled:
            ox, oy = part.origin[0] - self.origin[0], part.origin[1] - self.origin[1]
            h, w = part.floating.shape[:2]
            over_uint8(preview[oy:oy + h, ox:ox + w], part.floating)
        self.floating = preview

    def cancel(self) -> None:
        for part in reversed(self.parts):
            part.cancel()

    def finish(self, name: str = TRANSFORM_NAME):
        if self.box.is_identity():
            self.cancel()
            return None
        return _combine([part.finish(name) for part in self.parts])


def new_items_transformer(doc: Document, indices, selection, background_color=(255, 255, 255)):
    """Вільне трансформування (Ctrl+T) вибраних шарів чи групи з усім умістом."""
    from photonux.core import groups as gr

    if _single(doc, indices):
        return new_transformer(doc, doc.active, selection, background_color)
    parts = [new_transformer(doc, i, selection, background_color)
             for i in gr.move_targets(doc.layers, indices)]
    return MultiTransformer(parts, doc)
