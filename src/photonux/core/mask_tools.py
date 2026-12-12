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
from photonux.core.move import MOVE_NAME, MoveCommand, Mover, _shift_slices, _union_all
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
    if layer.is_adjustment:
        # У коригувального шару немає пікселів — рухається лише маска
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
    """Зсув усієї маски; місце, що звільнилося, — значення маски за межами полотна."""

    def __init__(self, doc: Document, index: int) -> None:
        self.index = index
        self.layer = doc.layers[index]
        self.original = self.layer.mask.copy()
        self.dx = self.dy = 0

    def move_to(self, dx: int, dy: int) -> Rect:
        self.dx, self.dy = int(dx), int(dy)
        mask = self.layer.mask
        h, w = mask.shape
        mask[...] = self.layer.mask_default
        xs, ys = _shift_slices(w, self.dx), _shift_slices(h, self.dy)
        if xs is not None and ys is not None:
            mask[ys[1], xs[1]] = self.original[ys[0], xs[0]]
        self.layer.touch_mask()
        return 0, 0, w, h

    def moved_selection(self):
        return None

    def finish(self, name: str = MOVE_NAME):
        if self.dx == 0 and self.dy == 0:
            self.cancel()
            return None
        return MaskPatchCommand(name, self.index, 0, 0, self.original, self.layer.mask.copy())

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

    layer = doc.layers[index]
    if layer.is_adjustment:
        # Коригувальний шар: рухається лише маска (якщо вона є)
        if layer.mask is None:
            return "not_editable"
        return "locked" if layer.lock_all else ("hidden" if not layer.visible else None)
    if editing_mask(doc, index) and not (layer.mask_linked and selection is None):
        # Маска «Фону» не буває, тож перевіряємо лише замки й видимість
        if layer.lock_all:
            return "locked"
        if not layer.visible:
            return "hidden"
        return None
    return blocked_reason(doc, index, selection)


# --- вільне трансформування -----------------------------------------------

def warp_mask(mask: np.ndarray, matrix: np.ndarray, default: int) -> np.ndarray:
    """Перетворити всю маску матрицею (документ → документ); поза нею — default."""
    h, w = mask.shape
    inverse = np.linalg.inv(matrix)
    a, b, c = inverse[0]
    d, e, f = inverse[1]
    image = Image.fromarray(np.ascontiguousarray(mask), "L")
    out = image.transform((w, h), Image.Transform.AFFINE, (a, b, c, d, e, f),
                          resample=Image.Resampling.BICUBIC, fillcolor=int(default))
    return np.asarray(out).copy()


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

    def __init__(self, doc: Document, index: int, background_color) -> None:
        self.index = index
        self.layer = doc.layers[index]
        self.transformer = Transformer(doc, index, None, background_color)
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
        mask = warp_mask(self.layer.mask, matrix, self.layer.mask_default)
        mask_patch = MaskPatchCommand(name, self.index, 0, 0, self.layer.mask.copy(), mask)
        return _combine([self.transformer.finish(name), mask_patch])


def new_transformer(doc: Document, index: int, selection, background_color=(255, 255, 255)):
    """Вільне трансформування (Ctrl+T) шару, маски або обох."""
    move_layer, move_mask = _mask_layer_view(doc, index, selection)
    if move_layer and move_mask:
        return LinkedTransformer(doc, index, background_color)
    if move_mask:
        return MaskTransformer(doc, index, selection, background_color)
    return Transformer(doc, index, selection, background_color)


def transform_blocked(doc: Document, index: int, selection) -> str | None:
    """Чому не можна трансформувати: "locked", "hidden", "not_editable" або None."""
    from photonux.core.transform import can_transform

    layer = doc.layers[index]
    if layer.is_adjustment:
        # Коригувальний шар: рухається лише маска (якщо вона є)
        if layer.mask is None:
            return "not_editable"
        return "locked" if layer.lock_all else ("hidden" if not layer.visible else None)
    if editing_mask(doc, index) and not (layer.mask_linked and selection is None):
        if layer.lock_all:
            return "locked"
        if not layer.visible:
            return "hidden"
        return None
    return can_transform(doc, index, selection)
