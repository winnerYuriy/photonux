"""Дії з шарами (меню «Шар» і палітра «Шари»), які можна скасувати.

Правило: об'єкт шару в кожен момент належить або документу, або дії
(видалений шар зберігається в дії до скасування), тож пікселі ніколи
не бувають спільними для двох живих шарів.
"""

from __future__ import annotations

import re

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core import groups as gr
from photonux.core import outside as offcanvas
from photonux.core.commands import Command
from photonux.core.compositor import composite_list, doc_light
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
        self.old_picked = list(doc.picked)
        # Як у CS5: над вибраним шаром на його рівні; якщо вибрано групу — у неї вгору
        layer = Layer(layer_name(next_layer_number(doc)),
                      np.zeros((doc.height, doc.width, 4), np.uint8))
        gr.place_new_layer(doc, layer)

    def undo(self, doc: Document) -> None:
        del doc.layers[doc.active]
        doc.active = self.old_active
        doc.picked = self.old_picked


class DuplicateLayerCommand(Command):
    """Копія вибраного шару над ним (меню «Дублювати шар»)."""

    name = QT_TRANSLATE_NOOP("Commands", "Duplicate Layer")

    def do(self, doc: Document) -> None:
        source = doc.layers[doc.active]
        layer = source.copy()
        layer.name = copy_name(source.name)
        layer.is_background = False  # копія фону — звичайний шар
        # Копія основи обтравлювальної маски теж потрапляє в маску (як у CS5)
        layer.clipped = source.clipped or bool(gr.clipped_above(doc.layers, doc.active))
        self.old_picked = list(doc.picked)
        doc.layers.insert(doc.active + 1, layer)
        doc.active += 1
        doc.picked = []

    def undo(self, doc: Document) -> None:
        del doc.layers[doc.active]
        doc.active -= 1
        doc.picked = self.old_picked


class LayerViaCopyCommand(DuplicateLayerCommand):
    """Ctrl+J без виділення: копія всього шару (з виділенням — етап 4)."""

    name = QT_TRANSLATE_NOOP("Commands", "Layer Via Copy")


class DeleteLayerCommand(Command):
    """Видалити вибраний шар."""

    name = QT_TRANSLATE_NOOP("Commands", "Delete Layer")

    @staticmethod
    def allowed(doc: Document) -> bool:
        # Групу з умістом видаляє group_commands.DeleteItemsCommand
        return len(doc.layers) > 1 and not doc.layers[doc.active].is_group

    def do(self, doc: Document) -> None:
        self.index = doc.active
        self.removed = doc.layers.pop(self.index)
        doc.active = max(0, self.index - 1)

    def undo(self, doc: Document) -> None:
        doc.layers.insert(self.index, self.removed)
        doc.active = self.index


class MoveLayerCommand(Command):
    """Перемістити шар у списку без груп (у документі з групами —
    group_commands.MoveItemsCommand)."""

    name = QT_TRANSLATE_NOOP("Commands", "Layer Order")

    def __init__(self, source: int, target: int) -> None:
        self.source = source
        self.target = target

    @staticmethod
    def allowed(doc: Document, source: int, target: int) -> bool:
        n = len(doc.layers)
        if not (0 <= source < n and 0 <= target < n) or source == target:
            return False
        if doc.layers[source].is_background or gr.has_structure(doc.layers):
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

    PROPS = ("visible", "opacity", "blend_mode", "name", "lock_transparency", "lock_all",
             "color", "fill_opacity")
    # Що можна змінювати у фону та в шарі із замком «усе»
    BACKGROUND_PROPS = frozenset({"visible", "name", "color"})
    LOCKED_PROPS = frozenset({"visible", "name", "lock_all", "color"})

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
        if "fill_opacity" in props:
            return QT_TRANSLATE_NOOP("Commands", "Fill Opacity Change")
        if "blend_mode" in props:
            return QT_TRANSLATE_NOOP("Commands", "Blending Change")
        if "name" in props:
            return QT_TRANSLATE_NOOP("Commands", "Rename Layer")
        if "color" in props:
            return QT_TRANSLATE_NOOP("Commands", "Layer Properties")
        return QT_TRANSLATE_NOOP("Commands", "Layer Lock Change")

    @classmethod
    def allowed(cls, doc: Document, index: int, **props) -> bool:
        layer = doc.layers[index]
        if layer.is_background:
            return set(props) <= cls.BACKGROUND_PROPS
        if layer.is_group and "lock_transparency" in props:
            return False   # у групи, як у CS5, лише замок «усе»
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
        # Лише з шаром під ним у тій самій групі (не з групою й не з шаром поза групою)
        if upper.is_group or lower.is_group or lower.depth != upper.depth:
            return False
        # Як у CS5: на коригувальний шар об'єднати не можна (у нього немає пікселів)
        return upper.visible and lower.visible and not lower.lock_all \
            and not lower.is_adjustment

    def do(self, doc: Document) -> None:
        i = doc.active
        lower = doc.layers[i - 1]
        self.upper = doc.layers.pop(i)
        self.lower_pixels = lower.pixels
        self.lower_mask = (lower.mask, lower.mask_props(), lower.edit_mask)
        self.lower_outside = (lower.outside, lower.mask_outside)
        # Нижній шар як є: 100%, «Звичайний»; його маска (як і маска верхнього)
        # застосовується, щоб результат виглядав так само
        base = Layer("", lower.pixels)
        mask = effective_mask(lower)
        if mask is not None:
            base.pixels = apply_mask_to_pixels(lower.pixels, mask)
        # Стиль нижнього шару «запікається» в результат, як у CS5
        self.lower_style = (lower.style, lower.fill_opacity)
        base.style, base.fill_opacity = lower.style, lower.fill_opacity
        # Текстовий шар знизу раструється, як у CS5 (результат — звичайний шар)
        self.lower_text = lower.text
        upper = self.upper
        if upper.clipped and lower.clipped:
            # Обидва обтравлені до тієї самої основи: верхній — як звичайний
            upper = upper.copy()
            upper.clipped = False
        upper_flat = Layer("", upper.pixels, True, upper.opacity, upper.blend_mode,
                           clipped=upper.clipped)
        upper_flat.adjustment, upper_flat.mask = upper.adjustment, upper.mask
        for key, value in upper.mask_props().items():
            setattr(upper_flat, key, value)
        upper_flat.mask_revision = upper.mask_revision
        upper_flat.style, upper_flat.fill_opacity = upper.style, upper.fill_opacity
        lower.pixels = composite_list([base, upper_flat], doc.width, doc.height,
                                      light=doc_light(doc))
        lower.outside = offcanvas.merge_over(lower, upper, doc.width, doc.height)
        lower.mask_outside = None
        lower.style, lower.fill_opacity = None, 1.0
        lower.text = None
        lower.mask = None
        lower.edit_mask = False
        lower.touch_mask()
        doc.active = i - 1

    def undo(self, doc: Document) -> None:
        i = doc.active
        lower = doc.layers[i]
        lower.pixels = self.lower_pixels
        lower.outside, lower.mask_outside = self.lower_outside
        lower.style, lower.fill_opacity = self.lower_style
        lower.text = self.lower_text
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
        self.old_picked = list(doc.picked)
        doc.layers, doc.active = self._new_layers(doc)
        doc.picked = []

    def undo(self, doc: Document) -> None:
        doc.layers, doc.active = self.old_layers, self.old_active
        doc.picked = self.old_picked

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
        return len(_shown_layers(doc)) >= 2

    def _new_layers(self, doc):
        visible = _shown_layers(doc)
        if doc.layers[0].is_background and doc.layers[0].visible:
            target = 0
        elif doc.active in visible:
            target = doc.active
        else:
            target = visible[-1]
        old = doc.layers[target]
        merged = Layer(old.name, composite_list(doc.layers, doc.width, doc.height,
                                                light=doc_light(doc)),
                       is_background=old.is_background)
        layers, active = [], 0
        # Групи зникають; сховані шари лишаються як є (на верхньому рівні)
        self.old_structure = [(l.depth, l.clipped, l.visible) for l in doc.layers]
        for i, layer in enumerate(doc.layers):
            if i == target:
                active = len(layers)
                layers.append(merged)
            elif not layer.is_group and not gr.is_shown(doc.layers, i):
                hidden = layer.visible   # видно сам, але схована група над ним
                layer.depth, layer.clipped = 0, False
                if hidden:
                    layer.visible = False
                layers.append(layer)
        return layers, active

    def undo(self, doc: Document) -> None:
        super().undo(doc)
        for layer, (depth, clipped, visible) in zip(doc.layers, self.old_structure, strict=True):
            layer.depth, layer.clipped, layer.visible = depth, clipped, visible


def _shown_layers(doc: Document) -> list[int]:
    """Номери видимих шарів (не груп), з урахуванням видимості груп."""
    return [i for i, layer in enumerate(doc.layers)
            if not layer.is_group and gr.is_shown(doc.layers, i)]


class FlattenCommand(_ReplaceAllCommand):
    """Звести зображення: один шар «Фон», приховані шари відкидаються,
    прозорі місця заповнюються білим."""

    name = QT_TRANSLATE_NOOP("Commands", "Flatten Image")

    def _new_layers(self, doc):
        pixels = flatten_pixels(composite_list(doc.layers, doc.width, doc.height,
                                               light=doc_light(doc)))
        return [Layer(background_name(), pixels, is_background=True)], 0


def flatten_pixels(rgba: np.ndarray) -> np.ndarray:
    """Прозорі місця зведення — білим (для шару «Фон»)."""
    h, w = rgba.shape[:2]
    rgba = rgba.astype(np.float32)
    a = rgba[..., 3:4] / 255.0
    rgb = rgba[..., :3] * a + 255.0 * (1 - a)
    pixels = np.empty((h, w, 4), np.uint8)
    pixels[..., :3] = np.clip(np.rint(rgb), 0, 255)
    pixels[..., 3] = 255
    return pixels
