"""Дії з шарами (меню «Шар» і палітра «Шари»), які можна скасувати.

Правило: об'єкт шару в кожен момент належить або документу, або дії
(видалений шар зберігається в дії до скасування), тож пікселі ніколи
не бувають спільними для двох живих шарів.
"""

from __future__ import annotations

import re

import numpy as np
from PySide6.QtCore import QT_TRANSLATE_NOOP

from photonux.core.commands import Command
from photonux.core.compositor import composite_list
from photonux.core.document import Document
from photonux.core.layer import Layer, background_name, copy_name, layer_name
from photonux.core.mask import apply_mask_to_pixels, effective_mask


def next_layer_number(doc: Document) -> int:
    """Наступний номер для «Шар N» (на одиницю більший за найбільший наявний)."""
    pattern = re.compile("^" + re.escape(layer_name(0)).replace("0", r"(\d+)", 1) + "$")
    numbers = [int(m.group(1)) for layer in doc.layers if (m := pattern.match(layer.name))]
    return max(numbers, default=0) + 1


class NewLayerCommand(Command):
    """Новий прозорий шар над вибраним (Shift+Ctrl+N)."""

    name = QT_TRANSLATE_NOOP("Commands", "New Layer")

    def do(self, doc: Document) -> None:
        self.old_active = doc.active
        layer = Layer(layer_name(next_layer_number(doc)),
                      np.zeros((doc.height, doc.width, 4), np.uint8))
        doc.layers.insert(doc.active + 1, layer)
        doc.active += 1

    def undo(self, doc: Document) -> None:
        del doc.layers[doc.active]
        doc.active = self.old_active


class DuplicateLayerCommand(Command):
    """Копія вибраного шару над ним (меню «Дублювати шар»)."""

    name = QT_TRANSLATE_NOOP("Commands", "Duplicate Layer")

    def do(self, doc: Document) -> None:
        source = doc.layers[doc.active]
        layer = source.copy()
        layer.name = copy_name(source.name)
        layer.is_background = False  # копія фону — звичайний шар
        doc.layers.insert(doc.active + 1, layer)
        doc.active += 1

    def undo(self, doc: Document) -> None:
        del doc.layers[doc.active]
        doc.active -= 1


class LayerViaCopyCommand(DuplicateLayerCommand):
    """Ctrl+J без виділення: копія всього шару (з виділенням — етап 4)."""

    name = QT_TRANSLATE_NOOP("Commands", "Layer Via Copy")


class DeleteLayerCommand(Command):
    """Видалити вибраний шар."""

    name = QT_TRANSLATE_NOOP("Commands", "Delete Layer")

    @staticmethod
    def allowed(doc: Document) -> bool:
        return len(doc.layers) > 1

    def do(self, doc: Document) -> None:
        self.index = doc.active
        self.removed = doc.layers.pop(self.index)
        doc.active = max(0, self.index - 1)

    def undo(self, doc: Document) -> None:
        doc.layers.insert(self.index, self.removed)
        doc.active = self.index


class MoveLayerCommand(Command):
    """Перемістити шар у списку (меню «Шар → Упорядкувати», перетягування)."""

    name = QT_TRANSLATE_NOOP("Commands", "Layer Order")

    def __init__(self, source: int, target: int) -> None:
        self.source = source
        self.target = target

    @staticmethod
    def allowed(doc: Document, source: int, target: int) -> bool:
        n = len(doc.layers)
        if not (0 <= source < n and 0 <= target < n) or source == target:
            return False
        if doc.layers[source].is_background:
            return False
        return not (target == 0 and doc.layers[0].is_background)

    def _move(self, doc: Document, a: int, b: int) -> None:
        doc.layers.insert(b, doc.layers.pop(a))
        doc.active = b

    def do(self, doc: Document) -> None:
        self.old_active = doc.active
        self._move(doc, self.source, self.target)

    def undo(self, doc: Document) -> None:
        self._move(doc, self.target, self.source)
        doc.active = self.old_active


class SetLayerPropsCommand(Command):
    """Змінити властивості шару: видимість, непрозорість, режим, назву, замки.

    before — значення «до», якщо шар уже змінено для попереднього перегляду
    (наприклад, поки тягнуть повзунок непрозорості).
    """

    PROPS = ("visible", "opacity", "blend_mode", "name", "lock_transparency", "lock_all")
    # Що можна змінювати у фону та в шарі із замком «усе»
    BACKGROUND_PROPS = {"visible", "name"}
    LOCKED_PROPS = {"visible", "name", "lock_all"}

    def __init__(self, index: int, before: dict | None = None, **props) -> None:
        unknown = set(props) - set(self.PROPS)
        if unknown:
            raise ValueError(unknown)
        self.index = index
        self.props = props
        self.before = before
        self.name = self._name(props)

    @staticmethod
    def _name(props: dict) -> str:
        if "visible" in props and len(props) == 1:
            return (QT_TRANSLATE_NOOP("Commands", "Show Layer") if props["visible"]
                    else QT_TRANSLATE_NOOP("Commands", "Hide Layer"))
        if "opacity" in props:
            return QT_TRANSLATE_NOOP("Commands", "Opacity Change")
        if "blend_mode" in props:
            return QT_TRANSLATE_NOOP("Commands", "Blending Change")
        if "name" in props:
            return QT_TRANSLATE_NOOP("Commands", "Rename Layer")
        return QT_TRANSLATE_NOOP("Commands", "Layer Lock Change")

    @classmethod
    def allowed(cls, doc: Document, index: int, **props) -> bool:
        layer = doc.layers[index]
        if layer.is_background:
            return set(props) <= cls.BACKGROUND_PROPS
        if layer.lock_all:
            return set(props) <= cls.LOCKED_PROPS
        return True

    def do(self, doc: Document) -> None:
        layer = doc.layers[self.index]
        if self.before is None:
            self.before = {key: getattr(layer, key) for key in self.props}
        for key, value in self.props.items():
            setattr(layer, key, value)

    def undo(self, doc: Document) -> None:
        layer = doc.layers[self.index]
        for key, value in self.before.items():
            setattr(layer, key, value)


class BackgroundToLayerCommand(Command):
    """Перетворити «Фон» на звичайний «Шар 0» (подвійний клік по фону)."""

    name = QT_TRANSLATE_NOOP("Commands", "Layer From Background")

    @staticmethod
    def allowed(doc: Document) -> bool:
        return bool(doc.layers) and doc.layers[0].is_background

    def do(self, doc: Document) -> None:
        layer = doc.layers[0]
        self.old_name = layer.name
        layer.name = layer_name(0)
        layer.is_background = False

    def undo(self, doc: Document) -> None:
        layer = doc.layers[0]
        layer.name = self.old_name
        layer.is_background = True


class MergeDownCommand(Command):
    """Об'єднати вибраний шар з нижнім (Ctrl+E).

    Як у CS5, результат отримує назву, непрозорість і режим нижнього шару.
    """

    name = QT_TRANSLATE_NOOP("Commands", "Merge Down")

    @staticmethod
    def allowed(doc: Document) -> bool:
        i = doc.active
        if i < 1 or i >= len(doc.layers):
            return False
        upper, lower = doc.layers[i], doc.layers[i - 1]
        # Як у CS5: на коригувальний шар об'єднати не можна (у нього немає пікселів)
        return upper.visible and lower.visible and not lower.lock_all \
            and not lower.is_adjustment

    def do(self, doc: Document) -> None:
        i = doc.active
        lower = doc.layers[i - 1]
        self.upper = doc.layers.pop(i)
        self.lower_pixels = lower.pixels
        self.lower_mask = (lower.mask, lower.mask_props(), lower.edit_mask)
        # Нижній шар як є: 100%, «Звичайний»; його маска (як і маска верхнього)
        # застосовується, щоб результат виглядав так само
        base = Layer("", lower.pixels)
        mask = effective_mask(lower)
        if mask is not None:
            base.pixels = apply_mask_to_pixels(lower.pixels, mask)
        lower.pixels = composite_list([base, self.upper], doc.width, doc.height)
        lower.mask = None
        lower.edit_mask = False
        lower.touch_mask()
        doc.active = i - 1

    def undo(self, doc: Document) -> None:
        i = doc.active
        lower = doc.layers[i]
        lower.pixels = self.lower_pixels
        lower.mask, props, lower.edit_mask = self.lower_mask
        for key, value in props.items():
            setattr(lower, key, value)
        lower.touch_mask()
        doc.layers.insert(i + 1, self.upper)
        doc.active = i + 1


class _ReplaceAllCommand(Command):
    """Спільне для дій, що замінюють увесь список шарів (зберігають старий)."""

    def _new_layers(self, doc: Document) -> tuple[list[Layer], int]:
        raise NotImplementedError

    def do(self, doc: Document) -> None:
        self.old_layers, self.old_active = doc.layers, doc.active
        doc.layers, doc.active = self._new_layers(doc)

    def undo(self, doc: Document) -> None:
        doc.layers, doc.active = self.old_layers, self.old_active

    def memory_bytes(self) -> int:
        return sum(layer.pixels.nbytes for layer in getattr(self, "old_layers", []))


class MergeVisibleCommand(_ReplaceAllCommand):
    """Об'єднати видимі шари (Shift+Ctrl+E); приховані лишаються як є.

    Результат потрапляє у «Фон», якщо він видимий, інакше — у вибраний шар
    (або в найвищий видимий, якщо вибраний прихований).
    """

    name = QT_TRANSLATE_NOOP("Commands", "Merge Visible")

    @staticmethod
    def allowed(doc: Document) -> bool:
        return sum(layer.visible for layer in doc.layers) >= 2

    def _new_layers(self, doc):
        visible = [i for i, layer in enumerate(doc.layers) if layer.visible]
        if doc.layers[0].is_background and doc.layers[0].visible:
            target = 0
        elif doc.layers[doc.active].visible:
            target = doc.active
        else:
            target = visible[-1]
        old = doc.layers[target]
        merged = Layer(old.name, composite_list(doc.layers, doc.width, doc.height),
                       is_background=old.is_background)
        layers, active = [], 0
        for i, layer in enumerate(doc.layers):
            if i == target:
                active = len(layers)
                layers.append(merged)
            elif not layer.visible:
                layers.append(layer)
        return layers, active


class FlattenCommand(_ReplaceAllCommand):
    """Звести зображення: один шар «Фон», приховані шари відкидаються,
    прозорі місця заповнюються білим."""

    name = QT_TRANSLATE_NOOP("Commands", "Flatten Image")

    def _new_layers(self, doc):
        rgba = composite_list(doc.layers, doc.width, doc.height).astype(np.float32)
        a = rgba[..., 3:4] / 255.0
        rgb = rgba[..., :3] * a + 255.0 * (1 - a)
        pixels = np.empty((doc.height, doc.width, 4), np.uint8)
        pixels[..., :3] = np.clip(np.rint(rgb), 0, 255)
        pixels[..., 3] = 255
        return [Layer(background_name(), pixels, is_background=True)], 0
