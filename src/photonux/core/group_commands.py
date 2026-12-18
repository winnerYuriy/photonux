"""Дії з групами шарів, кількома вибраними шарами й обтравлювальними масками (етап 10).

Кожна дія — один крок «Історії», як у CS5. Більшість дій змінює лише будову
списку (порядок, групи, depth, обтравлювання), тож крок зберігає сам список
шарів і їхню будову «до» і «після» — без копій пікселів.
"""

from __future__ import annotations

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core import groups as gr
from photonux.core.commands import Command
from photonux.core.compositor import composite_list, doc_light
from photonux.core.document import Document
from photonux.core.layer import Layer, copy_name
from photonux.core.mask import apply_mask_to_pixels, effective_mask

# Будова одного шару, яку відновлює «Історія»
_STRUCTURE = ("depth", "clipped", "expanded")


def _snapshot(doc: Document):
    return (list(doc.layers), [tuple(getattr(l, k) for k in _STRUCTURE) for l in doc.layers],
            doc.active, list(doc.picked))


def _restore(doc: Document, snap) -> None:
    layers, props, active, picked = snap
    doc.layers = list(layers)
    for layer, values in zip(layers, props, strict=True):
        for key, value in zip(_STRUCTURE, values, strict=True):
            setattr(layer, key, value)
    doc.active, doc.picked = active, list(picked)


class StructureCommand(Command):
    """Дія, що змінює будову списку шарів (без пікселів).

    Підкласи пишуть _change(doc); перше виконання запам'ятовує стан «до» і
    «після», тож повтор (Ctrl+Shift+Z) відновлює ті самі об'єкти шарів.
    """

    _before = None
    _after = None

    def _change(self, doc: Document) -> None:
        raise NotImplementedError

    def do(self, doc: Document) -> None:
        if self._after is not None:
            _restore(doc, self._after)
            return
        self._before = _snapshot(doc)
        self._change(doc)
        self._after = _snapshot(doc)

    def undo(self, doc: Document) -> None:
        _restore(doc, self._before)

    def memory_bytes(self) -> int:
        # Пікселі шарів, які видалено з документа, тримає лише цей крок
        if self._before is None or self._after is None:
            return 0
        alive = {id(l) for l in self._after[0]}
        return sum(l.pixels.nbytes for l in self._before[0]
                   if id(l) not in alive and (l.has_pixels or l.is_text))


# --- допоміжне: вибрані елементи й переставляння ------------------------------

def _height(layers: list[Layer], index: int) -> int:
    """Скільки рівнів займає піддерево (шар — 0, група з шаром — 1…)."""
    return max(layers[i].depth for i in gr.subtree(layers, index)) - layers[index].depth


def plan_move(layers: list[Layer], items: list[int], anchor: int | None, where: str):
    """Новий порядок після перенесення елементів items (з їхнім вмістом).

    where: "above" — над елементом anchor на його рівні; "below" — під ним
    (під усім його вмістом); "into" — у групу anchor угору; "into_bottom" —
    у групу anchor униз; "bottom" — на самий низ документа (anchor не потрібен).
    Повертає список (шар, новий depth) або None, якщо так перенести не можна.
    """
    moved = set()
    blocks = []
    for i in items:
        block = list(gr.subtree(layers, i))
        moved.update(block)
        blocks.append((i, block))
    if anchor is not None and anchor in moved:
        return None
    if any(layers[i].is_background for i in items):
        return None
    rest = [i for i in range(len(layers)) if i not in moved]
    if where == "bottom":
        pos, depth = 0, 0
    else:
        a = rest.index(anchor)
        anchor_layer = layers[anchor]
        if where == "above":
            pos, depth = a + 1, anchor_layer.depth
        elif where == "below":
            start = gr.subtree_start(layers, anchor)
            pos, depth = rest.index(start), anchor_layer.depth
        elif where in ("into", "into_bottom"):
            if not anchor_layer.is_group:
                return None
            depth = anchor_layer.depth + 1
            if where == "into":
                pos = a
            else:
                start = gr.subtree_start(layers, anchor)
                pos = rest.index(start)
        else:
            raise ValueError(where)
    # Нічого не можна класти під «Фон»
    if pos == 0 and rest and layers[rest[0]].is_background:
        return None
    block = []
    for root, indices in blocks:
        shift = depth - layers[root].depth
        if depth + _height(layers, root) > gr.MAX_DEPTH:
            return None
        block.extend((layers[i], layers[i].depth + shift) for i in indices)
    order = [(layers[i], layers[i].depth) for i in rest]
    order[pos:pos] = block
    probe = [Layer("", np.empty((0, 0, 4), np.uint8), depth=d, is_group=l.is_group)
             for l, d in order]
    return order if gr.is_valid(probe) else None


def _apply_order(doc: Document, order, active_layer=None, picked=None) -> None:
    doc.layers = [layer for layer, _ in order]
    for layer, depth in order:
        layer.depth = depth
    if active_layer is not None:
        doc.active = doc.layers.index(active_layer)
    doc.picked = list(picked or [])
    doc.clamp_active()


# --- нові групи -----------------------------------------------------------------

class NewGroupCommand(StructureCommand):
    """«Шар → Новий → Група…» і кнопка-папка палітри «Шари»."""

    name = QT_TRANSLATE_NOOP("Commands", "New Group")

    def __init__(self, title: str | None = None, mode: str = gr.PASS_THROUGH,
                 opacity: float = 1.0, color: str = "none") -> None:
        self.group_title, self.mode, self.opacity, self.color = title, mode, opacity, color

    def _change(self, doc: Document) -> None:
        position, depth = gr.insert_position(doc.layers, doc.active)
        name = self.group_title or gr.group_name(gr.next_group_number(doc.layers))
        group = gr.new_group(name, doc.width, doc.height, self.mode, self.opacity, depth)
        group.color = self.color
        doc.layers.insert(position, group)
        doc.active = position
        doc.picked = []


class GroupLayersCommand(StructureCommand):
    """«Шар → Згрупувати шари» (Ctrl+G) і «Новий → Група з шарів…»: вибрані
    шари переходять у нову групу на місці верхнього з них."""

    name = QT_TRANSLATE_NOOP("Commands", "Group Layers")

    def __init__(self, indices, title: str | None = None, mode: str = gr.PASS_THROUGH,
                 opacity: float = 1.0, color: str = "none") -> None:
        self.indices = list(indices)
        self.group_title, self.mode, self.opacity, self.color = title, mode, opacity, color

    @staticmethod
    def allowed(doc: Document, indices) -> bool:
        items = gr.selected_items(doc.layers, indices)
        if not items or any(doc.layers[i].is_background for i in items):
            return False
        top = items[-1]
        depth = doc.layers[top].depth
        return all(depth + 1 + _height(doc.layers, i) <= gr.MAX_DEPTH for i in items)

    def _change(self, doc: Document) -> None:
        layers = doc.layers
        items = gr.selected_items(layers, self.indices)
        top = items[-1]
        depth = layers[top].depth
        moved = set()
        block = []
        for root in items:
            shift = depth + 1 - layers[root].depth
            for i in gr.subtree(layers, root):
                moved.add(i)
                block.append((layers[i], layers[i].depth + shift))
        name = self.group_title or gr.group_name(gr.next_group_number(layers))
        group = gr.new_group(name, doc.width, doc.height, self.mode, self.opacity, depth)
        group.color = self.color
        block.append((group, depth))
        rest = [i for i in range(len(layers)) if i not in moved]
        pos = sum(1 for i in rest if i < gr.subtree_start(layers, top))
        order = [(layers[i], layers[i].depth) for i in rest]
        order[pos:pos] = block
        _apply_order(doc, order, group)


class UngroupLayersCommand(StructureCommand):
    """«Шар → Розгрупувати шари» (Shift+Ctrl+G): група зникає, її вміст лишається."""

    name = QT_TRANSLATE_NOOP("Commands", "Ungroup Layers")

    def __init__(self, indices) -> None:
        self.indices = list(indices)

    @staticmethod
    def allowed(doc: Document, indices) -> bool:
        return any(doc.layers[i].is_group for i in indices)

    def _change(self, doc: Document) -> None:
        groups = [doc.layers[i] for i in sorted(set(self.indices)) if doc.layers[i].is_group]
        released = []
        for group in reversed(groups):
            g = doc.layers.index(group)
            kids = [doc.layers[i] for i in gr.children(doc.layers, g)]
            for i in gr.subtree(doc.layers, g):
                doc.layers[i].depth -= 1
            del doc.layers[g]
            released.extend(kids)
        alive = [l for l in released if l in doc.layers]
        if alive:
            doc.select_layers([doc.layers.index(l) for l in alive])
        else:
            doc.picked = []
            doc.clamp_active()


# --- перенесення ------------------------------------------------------------------

class MoveItemsCommand(StructureCommand):
    """Перенести шари й групи (перетягування в палітрі, «Шар → Упорядкувати»)."""

    name = QT_TRANSLATE_NOOP("Commands", "Layer Order")

    def __init__(self, indices, anchor: int | None, where: str) -> None:
        self.indices, self.anchor, self.where = list(indices), anchor, where

    @staticmethod
    def allowed(doc: Document, indices, anchor, where) -> bool:
        items = gr.selected_items(doc.layers, indices)
        if not items:
            return False
        order = plan_move(doc.layers, items, anchor, where)
        return order is not None and [l for l, _ in order] != list(doc.layers) or (
            order is not None and any(l.depth != d for l, d in order))

    def _change(self, doc: Document) -> None:
        layers = doc.layers
        items = gr.selected_items(layers, self.indices)
        active = layers[doc.active]
        picked = list(doc.picked)
        order = plan_move(layers, items, self.anchor, self.where)
        if order is None:
            return
        _apply_order(doc, order, active, picked)


def arrange_plan(doc: Document, how: str):
    """(anchor, where) для «Шар → Упорядкувати» вибраного шару, або None.

    how: "front", "forward", "backward", "back" — як Shift+Ctrl+], Ctrl+], Ctrl+[,
    Shift+Ctrl+[ у CS5. Шар рухається серед шарів своєї групи; Ctrl+] біля
    верху групи виводить шар з неї, а над розгорнутою групою — заходить у неї.
    """
    layers = doc.layers
    i = doc.active
    if layers[i].is_background:
        return None
    parent = gr.parent_index(layers, i)
    siblings = gr.children(layers, parent) if parent is not None else gr.top_items(layers)
    pos = siblings.index(i)
    if how == "front":
        return (siblings[-1], "above") if pos < len(siblings) - 1 else None
    if how == "back":
        lowest = siblings[0]
        if layers[lowest].is_background:
            return (lowest, "above") if pos > 1 else None
        return (lowest, "below") if pos > 0 else None
    if how == "forward":
        if pos == len(siblings) - 1:
            return (parent, "above") if parent is not None else None
        above = siblings[pos + 1]
        if layers[above].is_group and layers[above].expanded:
            return above, "into_bottom"
        return above, "above"
    if how == "backward":
        if pos == 0:
            return (parent, "below") if parent is not None else None
        below = siblings[pos - 1]
        if layers[below].is_background:
            return None
        if layers[below].is_group and layers[below].expanded:
            return below, "into"
        return below, "below"
    raise ValueError(how)


# --- видалення й дублювання -----------------------------------------------------------

class DeleteItemsCommand(StructureCommand):
    """Видалити вибрані шари й групи. group_only — лише групи, без вмісту
    (у CS5 — кнопка «Лише групу» у питанні при видаленні групи)."""

    name = QT_TRANSLATE_NOOP("Commands", "Delete Layer")

    def __init__(self, indices, group_only: bool = False) -> None:
        self.indices, self.group_only = list(indices), group_only
        if len(self.indices) > 1:
            self.name = QT_TRANSLATE_NOOP("Commands", "Delete Layers")
        elif group_only:
            self.name = QT_TRANSLATE_NOOP("Commands", "Delete Group")

    @staticmethod
    def allowed(doc: Document, indices, group_only: bool = False) -> bool:
        items = gr.selected_items(doc.layers, indices)
        if not items:
            return False
        if group_only:
            return any(doc.layers[i].is_group for i in items)
        removed = sum(len(gr.subtree(doc.layers, i)) for i in items)
        return removed < len(doc.layers)

    def _change(self, doc: Document) -> None:
        layers = doc.layers
        items = gr.selected_items(layers, self.indices)
        lowest = min(gr.subtree_start(layers, i) for i in items)
        if self.group_only:
            groups = [layers[i] for i in items if layers[i].is_group]
            for group in groups:
                g = doc.layers.index(group)
                for i in gr.subtree(doc.layers, g):
                    doc.layers[i].depth -= 1
                del doc.layers[g]
            doc.picked = []
            doc.active = max(0, min(doc.active, len(doc.layers) - 1))
            return
        removed = set()
        for i in items:
            removed.update(gr.subtree(layers, i))
        doc.layers = [l for k, l in enumerate(layers) if k not in removed]
        doc.picked = []
        # Як у CS5: вибраним стає шар під видаленим
        doc.active = max(0, min(lowest - 1, len(doc.layers) - 1)) if lowest > 0 else 0


class DuplicateItemsCommand(StructureCommand):
    """«Дублювати шар / групу / шари»: копії вибраних над верхнім з них."""

    name = QT_TRANSLATE_NOOP("Commands", "Duplicate Layer")

    def __init__(self, indices) -> None:
        self.indices = list(indices)
        if len(self.indices) > 1:
            self.name = QT_TRANSLATE_NOOP("Commands", "Duplicate Layers")

    def _change(self, doc: Document) -> None:
        layers = doc.layers
        items = gr.selected_items(layers, self.indices)
        top = items[-1]
        depth = layers[top].depth
        block = []
        roots = []
        for root in items:
            shift = depth - layers[root].depth
            for i in gr.subtree(layers, root):
                copy = layers[i].copy()
                copy.is_background = False
                copy.depth = layers[i].depth + shift
                if i == root:
                    copy.name = copy_name(layers[i].name)
                    roots.append(copy)
                block.append((copy, copy.depth))
        order = [(l, l.depth) for l in layers]
        order[top + 1:top + 1] = block
        _apply_order(doc, order)
        doc.select_layers([doc.layers.index(r) for r in roots])
        if len(roots) == 1:
            if layers[top].is_group:
                self.name = QT_TRANSLATE_NOOP("Commands", "Duplicate Group")

    def memory_bytes(self) -> int:
        if self._after is None:
            return 0
        before = {id(l) for l in self._before[0]}
        return sum(l.pixels.nbytes for l in self._after[0]
                   if id(l) not in before and l.has_pixels)


# --- обтравлювальні маски ---------------------------------------------------------------

def can_clip(doc: Document, index: int) -> bool:
    """Чи можна обтравити шар до нижчого («Створити обтравлювальну маску»)."""
    layers = doc.layers
    layer = layers[index]
    if layer.is_group or layer.is_background or layer.clipped:
        return False
    parent = gr.parent_index(layers, index)
    siblings = gr.children(layers, parent) if parent is not None else gr.top_items(layers)
    pos = siblings.index(index)
    if pos == 0:
        return False
    below = layers[siblings[pos - 1]]
    if below.is_group:
        return False
    if below.clipped:
        return gr.clip_base(layers, siblings[pos - 1]) is not None
    return not below.is_adjustment


class ClippingMaskCommand(StructureCommand):
    """«Шар → Створити / Звільнити обтравлювальну маску» (Alt+Ctrl+G).

    Як у CS5: звільнення шару посеред обтравлювальної маски звільняє й шари над ним."""

    def __init__(self, indices, clip: bool) -> None:
        self.indices, self.clip = list(indices), clip
        self.name = (QT_TRANSLATE_NOOP("Commands", "Create Clipping Mask") if clip
                     else QT_TRANSLATE_NOOP("Commands", "Release Clipping Mask"))

    @staticmethod
    def allowed(doc: Document, indices, clip: bool) -> bool:
        if clip:
            return any(can_clip(doc, i) for i in indices)
        return any(doc.layers[i].clipped and not doc.layers[i].is_group for i in indices)

    def _change(self, doc: Document) -> None:
        layers = doc.layers
        targets = [layers[i] for i in sorted(set(self.indices))]
        if self.clip:
            for layer in targets:
                i = layers.index(layer)
                if can_clip(doc, i):
                    layer.clipped = True
            return
        for layer in targets:
            i = layers.index(layer)
            if not layer.clipped:
                continue
            parent = gr.parent_index(layers, i)
            siblings = gr.children(layers, parent) if parent is not None \
                else gr.top_items(layers)
            for j in siblings[siblings.index(i):]:
                if not layers[j].clipped:
                    break
                layers[j].clipped = False


# --- видимість і замки кількох шарів --------------------------------------------------

class SetManyPropsCommand(Command):
    """Ті самі властивості для кількох шарів («Сховати шари», «Заблокувати всі шари в групі…»)."""

    def __init__(self, name: str, indices, **props) -> None:
        self.name = name
        self.indices = sorted(set(indices))
        self.props = props
        self.before = None

    def do(self, doc: Document) -> None:
        if self.before is None:
            self.before = [{k: getattr(doc.layers[i], k) for k in self.props}
                           for i in self.indices]
        for i in self.indices:
            for key, value in self.props.items():
                setattr(doc.layers[i], key, value)

    def undo(self, doc: Document) -> None:
        for i, values in zip(self.indices, self.before, strict=True):
            for key, value in values.items():
                setattr(doc.layers[i], key, value)


HIDE_LAYERS_NAME = QT_TRANSLATE_NOOP("Commands", "Hide Layers")
SHOW_LAYERS_NAME = QT_TRANSLATE_NOOP("Commands", "Show Layers")
LOCK_GROUP_NAME = QT_TRANSLATE_NOOP("Commands", "Lock All Layers in Group")


def lock_group_command(doc: Document, group: int, lock_transparency: bool | None,
                       lock_all: bool | None) -> Command | None:
    """«Заблокувати всі шари в групі…»: замки для групи й усього її вмісту."""
    indices = list(gr.subtree(doc.layers, group))
    props = {}
    if lock_all is not None:
        props["lock_all"] = lock_all
    commands = []
    if props:
        commands.append(SetManyPropsCommand(LOCK_GROUP_NAME, indices, **props))
    if lock_transparency is not None:
        pixel = [i for i in indices if doc.layers[i].has_pixels
                 and not doc.layers[i].is_background]
        if pixel:
            commands.append(SetManyPropsCommand(LOCK_GROUP_NAME, pixel,
                                                lock_transparency=lock_transparency))
    if not commands:
        return None
    if len(commands) == 1:
        return commands[0]
    from photonux.core.mask_tools import CompoundCommand
    return CompoundCommand(commands)


# --- об'єднання ---------------------------------------------------------------------------

class _MergeCommand(StructureCommand):
    """Спільне для об'єднань: замінює кілька шарів одним новим (пікселі старих
    тримає крок «Історії», поки його не забуто)."""

    def _merge(self, doc: Document, items: list[int], name: str, mode: str = "normal",
               opacity: float = 1.0, background: bool = False) -> None:
        layers = doc.layers
        top = items[-1]
        depth = layers[top].depth
        indices = []
        for root in items:
            indices.extend(gr.subtree(layers, root))
        chosen = set(indices)
        stack = []
        for i in indices:
            base = gr.clip_base(layers, i)
            # Обтравлений шар без своєї основи серед об'єднуваних — як звичайний
            stack.append(_relevel(layers[i], layers[i].depth, False)
                         if base is not None and base not in chosen else layers[i])
        pixels = composite_list(stack, doc.width, doc.height, light=doc_light(doc))
        if background:
            from photonux.core.layer_commands import flatten_pixels
            pixels = flatten_pixels(pixels)
        merged = Layer(name, pixels, opacity=opacity, blend_mode=mode, depth=depth,
                       is_background=background)
        merged.color = layers[top].color
        removed = set(indices)
        rest = [i for i in range(len(layers)) if i not in removed]
        if background:
            pos = 0
        else:
            pos = sum(1 for i in rest if i < gr.subtree_start(layers, top))
        order = [(layers[i], layers[i].depth) for i in rest]
        order.insert(pos, (merged, 0 if background else depth))
        _apply_order(doc, order, merged)


class MergeLayersCommand(_MergeCommand):
    """«Шар → Об'єднати шари» (Ctrl+E, коли вибрано кілька шарів)."""

    name = QT_TRANSLATE_NOOP("Commands", "Merge Layers")

    def __init__(self, indices) -> None:
        self.indices = list(indices)

    @staticmethod
    def allowed(doc: Document, indices) -> bool:
        items = gr.selected_items(doc.layers, indices)
        if len(items) < 2:
            return False
        has_pixels = any(doc.layers[k].has_pixels or doc.layers[k].is_text for i in items
                         for k in gr.subtree(doc.layers, i))
        return has_pixels and not any(doc.layers[i].lock_all for i in items)

    def _change(self, doc: Document) -> None:
        layers = doc.layers
        items = gr.selected_items(layers, self.indices)
        background = any(layers[i].is_background for i in items)
        top = layers[items[-1]]
        name = layers[items[0]].name if background else top.name
        self._merge(doc, items, name, background=background)


class MergeGroupCommand(_MergeCommand):
    """«Шар → Об'єднати групу» (Ctrl+E, коли вибрано групу): група стає одним шаром."""

    name = QT_TRANSLATE_NOOP("Commands", "Merge Group")

    @staticmethod
    def allowed(doc: Document) -> bool:
        layer = doc.layers[doc.active]
        return layer.is_group and not layer.lock_all and any(
            doc.layers[i].has_pixels or doc.layers[i].is_text
            for i in gr.subtree(doc.layers, doc.active))

    def _change(self, doc: Document) -> None:
        group = doc.layers[doc.active]
        mode = "normal" if group.blend_mode == gr.PASS_THROUGH else group.blend_mode
        # Непрозорість і маска групи входять у пікселі (зведення групи)
        self._merge(doc, [doc.active], group.name, mode)


class MergeClippingMaskCommand(StructureCommand):
    """«Шар → Об'єднати обтравлювальну маску» (Ctrl+E, коли вибрано основу):
    обтравлені шари входять в основу, як у CS5."""

    name = QT_TRANSLATE_NOOP("Commands", "Merge Clipping Mask")

    @staticmethod
    def allowed(doc: Document) -> bool:
        layer = doc.layers[doc.active]
        return bool(gr.clipped_above(doc.layers, doc.active)) and not layer.lock_all

    def _change(self, doc: Document) -> None:
        layers = doc.layers
        base = layers[doc.active]
        clipped = [layers[i] for i in gr.clipped_above(layers, doc.active)]
        plain = Layer("", base.pixels)
        mask = effective_mask(base)
        if mask is not None:
            plain.pixels = apply_mask_to_pixels(base.pixels, mask)
        shown = [c for c in clipped if c.visible]
        stack = [plain] + [_relevel(c, 0, True) for c in shown]
        merged = base.copy()
        merged.pixels = composite_list(stack, doc.width, doc.height, light=doc_light(doc))
        merged.mask = None
        merged.mask_outside = None
        merged.edit_mask = False
        merged.clipped = base.clipped
        merged.touch_mask()
        drop = {id(c) for c in clipped}
        order = [(merged if l is base else l, l.depth) for l in layers if id(l) not in drop]
        _apply_order(doc, order, merged)


def _relevel(layer: Layer, depth: int, clipped: bool) -> Layer:
    """Неглибока копія шару (ті самі пікселі) з іншим depth і обтравлюванням —
    для зведення шматка списку."""
    out = Layer(layer.name, layer.pixels, layer.visible, layer.opacity, layer.blend_mode,
                depth=depth, clipped=clipped, is_group=layer.is_group)
    out.adjustment = layer.adjustment
    out.mask = layer.mask
    for key, value in layer.mask_props().items():
        setattr(out, key, value)
    out.mask_revision = layer.mask_revision
    return out
