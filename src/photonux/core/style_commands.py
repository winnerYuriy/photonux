"""Дії зі стилями шару для «Історії» (етап 11).

Кожна зміна стилю — один крок, як у CS5: «Стиль шару» (вікно «Стиль шару»),
«Вставити стиль шару», «Очистити стиль шару», «Масштабувати ефекти»,
«Глобальне освітлення», «Створити шари», показати / сховати ефект.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QCoreApplication

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import Command
from photonux.core.compositor import doc_light
from photonux.core.document import Document
from photonux.core.effects import INNER, UNDER
from photonux.core.layer import Layer
from photonux.core.layer_style import LayerStyle, effect_name, style_active

LAYER_STYLE = QT_TRANSLATE_NOOP("Commands", "Layer Style")
PASTE_STYLE = QT_TRANSLATE_NOOP("Commands", "Paste Layer Style")
CLEAR_STYLE = QT_TRANSLATE_NOOP("Commands", "Clear Layer Style")
SCALE_EFFECTS = QT_TRANSLATE_NOOP("Commands", "Scale Effects")
APPLY_STYLE = QT_TRANSLATE_NOOP("Commands", "Apply Style")
SHOW_EFFECT = QT_TRANSLATE_NOOP("Commands", "Show Effect")
HIDE_EFFECT = QT_TRANSLATE_NOOP("Commands", "Hide Effect")
SHOW_EFFECTS = QT_TRANSLATE_NOOP("Commands", "Show Layer Effects")
HIDE_EFFECTS = QT_TRANSLATE_NOOP("Commands", "Hide Layer Effects")
SHOW_ALL = QT_TRANSLATE_NOOP("Commands", "Show All Effects")
HIDE_ALL = QT_TRANSLATE_NOOP("Commands", "Hide All Effects")
GLOBAL_LIGHT = QT_TRANSLATE_NOOP("Commands", "Global Light")
CREATE_LAYERS = QT_TRANSLATE_NOOP("Commands", "Create Layers")
MOVE_STYLE = QT_TRANSLATE_NOOP("Commands", "Move Layer Style")
COPY_STYLE = QT_TRANSLATE_NOOP("Commands", "Copy Layer Style")

# Назви нових шарів у «Створити шари» (контекст "LayerStyle")
PIECE_NAMES = {
    ("drop_shadow", ""): QT_TRANSLATE_NOOP("LayerStyle", "%1's Drop Shadow"),
    ("outer_glow", ""): QT_TRANSLATE_NOOP("LayerStyle", "%1's Outer Glow"),
    ("color_overlay", ""): QT_TRANSLATE_NOOP("LayerStyle", "%1's Color Fill"),
    ("satin", ""): QT_TRANSLATE_NOOP("LayerStyle", "%1's Satin"),
    ("inner_glow", ""): QT_TRANSLATE_NOOP("LayerStyle", "%1's Inner Glow"),
    ("inner_shadow", ""): QT_TRANSLATE_NOOP("LayerStyle", "%1's Inner Shadow"),
    ("bevel", "shadow"): QT_TRANSLATE_NOOP("LayerStyle", "%1's Inner Bevel Shadows"),
    ("bevel", "highlight"): QT_TRANSLATE_NOOP("LayerStyle", "%1's Inner Bevel Highlights"),
    ("stroke", ""): QT_TRANSLATE_NOOP("LayerStyle", "%1's Outer Stroke"),
}


def can_have_style(layer: Layer) -> bool:
    """Як у CS5: стиль можна задати звичайному шару й групі, але не «Фону» і
    не коригувальному шару."""
    return not layer.is_background and not layer.is_adjustment


def _clean(style):
    """Порожній стиль не зберігаємо на шарі (шар без стилю — None)."""
    if style is None or style.is_empty():
        return None
    return style


class SetStyleCommand(Command):
    """Змінити стиль (і, за потреби, режим, непрозорість, «Заливку») кількох шарів.

    changes — {номер шару: {"style": LayerStyle | None, "opacity": …, …}}."""

    PROPS = ("style", "opacity", "blend_mode", "fill_opacity")

    def __init__(self, changes: dict, name: str = LAYER_STYLE) -> None:
        self.changes = changes
        self.name = name
        self.before: dict = {}

    def do(self, doc: Document) -> None:
        for index, props in self.changes.items():
            layer = doc.layers[index]
            if index not in self.before:
                self.before[index] = {key: getattr(layer, key) for key in props}
            for key, value in props.items():
                if key == "style":
                    value = None if value is None else _clean(value.copy())
                setattr(layer, key, value)

    def undo(self, doc: Document) -> None:
        for index, props in self.before.items():
            layer = doc.layers[index]
            for key, value in props.items():
                setattr(layer, key, value)


def style_change(doc: Document, index: int, style, name: str = LAYER_STYLE,
                 **props) -> SetStyleCommand:
    return SetStyleCommand({index: {"style": style, **props}}, name)


def toggle_effect(doc: Document, index: int, key: str) -> SetStyleCommand:
    """Око ефекту в палітрі «Шари»."""
    style = doc.layers[index].style.copy()
    effect = style.effects[key]
    effect.enabled = not effect.enabled
    style.touch()
    return style_change(doc, index, style, SHOW_EFFECT if effect.enabled else HIDE_EFFECT)


def toggle_effects(doc: Document, index: int) -> SetStyleCommand:
    """Око рядка «Ефекти»: усі ефекти шару разом."""
    style = doc.layers[index].style.copy()
    style.visible = not style.visible
    style.touch()
    return style_change(doc, index, style, SHOW_EFFECTS if style.visible else HIDE_EFFECTS)


def any_effects(doc: Document) -> bool:
    return any(layer.style is not None and layer.style.has_effects for layer in doc.layers)


def all_effects_hidden(doc: Document) -> bool:
    """Ефекти є, і всі сховано («Показати всі ефекти» замість «Сховати…»)."""
    styled = [layer for layer in doc.layers
              if layer.style is not None and layer.style.has_effects]
    return bool(styled) and all(not layer.style.visible for layer in styled)


def show_all_effects(doc: Document, visible: bool) -> SetStyleCommand:
    changes = {}
    for i, layer in enumerate(doc.layers):
        if layer.style is not None and layer.style.has_effects \
                and layer.style.visible != visible:
            style = layer.style.copy()
            style.visible = visible
            style.touch()
            changes[i] = {"style": style}
    return SetStyleCommand(changes, SHOW_ALL if visible else HIDE_ALL)


def paste_style(doc: Document, indices, copied: dict) -> SetStyleCommand:
    """«Вставити стиль шару»: copied — {"style": …, "opacity":…, "blend_mode":…,
    "fill_opacity":…} (CS5 вставляє й «Параметри накладання»)."""
    changes = {}
    for i in indices:
        layer = doc.layers[i]
        if not can_have_style(layer):
            continue
        props = {"style": None if copied["style"] is None else copied["style"].copy()}
        for key in ("opacity", "blend_mode", "fill_opacity"):
            if key in copied:
                value = copied[key]
                if key == "blend_mode" and value == "pass_through" and not layer.is_group:
                    value = "normal"
                if key == "fill_opacity" and layer.is_group:
                    continue
                props[key] = value
        changes[i] = props
    return SetStyleCommand(changes, PASTE_STYLE)


def copied_style(layer: Layer) -> dict:
    """Що запам'ятовує «Копіювати стиль шару»."""
    return {"style": None if layer.style is None else layer.style.copy(),
            "opacity": layer.opacity, "blend_mode": layer.blend_mode,
            "fill_opacity": layer.fill_opacity}


def clear_style(doc: Document, indices) -> SetStyleCommand:
    """«Очистити стиль шару»: прибрати ефекти й «Параметри накладання» (100 % заливки)."""
    changes = {}
    for i in indices:
        layer = doc.layers[i]
        if layer.style is None and layer.fill_opacity >= 1.0:
            continue
        props = {"style": None}
        if not layer.is_group:
            props["fill_opacity"] = 1.0
        changes[i] = props
    return SetStyleCommand(changes, CLEAR_STYLE)


def scale_effects(doc: Document, indices, factor: float) -> SetStyleCommand:
    """«Масштабувати ефекти…» (factor 0.01…10)."""
    changes = {i: {"style": doc.layers[i].style.scaled(factor)}
               for i in indices if doc.layers[i].style is not None}
    return SetStyleCommand(changes, SCALE_EFFECTS)


def apply_preset(doc: Document, indices, preset: LayerStyle, add: bool = False,
                 blending: dict | None = None) -> SetStyleCommand:
    """Клацання в палітрі «Стилі»: замінити стиль (add — додати ефекти до наявних, Shift)."""
    changes = {}
    for i in indices:
        layer = doc.layers[i]
        if not can_have_style(layer):
            continue
        if add and layer.style is not None:
            style = layer.style.copy()
            for key, effect in preset.effects.items():
                if effect.present:
                    style.effects[key] = effect.copy()
            style.touch()
        else:
            style = preset.copy()
        props = {"style": style}
        if blending and not add:
            for key, value in blending.items():
                if key == "fill_opacity" and layer.is_group:
                    continue
                props[key] = value
        changes[i] = props
    return SetStyleCommand(changes, APPLY_STYLE)


class GlobalLightCommand(Command):
    """«Глобальне освітлення…»: кут і висота світла документа."""

    name = GLOBAL_LIGHT

    def __init__(self, angle: int, altitude: int, before: tuple | None = None) -> None:
        self.after = (int(angle), int(altitude))
        self.before = before

    def do(self, doc: Document) -> None:
        if self.before is None:
            self.before = (doc.global_angle, doc.global_altitude)
        doc.global_angle, doc.global_altitude = self.after

    def undo(self, doc: Document) -> None:
        doc.global_angle, doc.global_altitude = self.before


class CreateLayersCommand(Command):
    """«Створити шари»: кожен ефект шару стає окремим звичайним шаром, як у CS5.

    Тінь і зовнішнє світіння — під шаром; накладання, глянець, внутрішні ефекти
    й тиснення — обтравлені до шару над ним; обведення — над усім."""

    name = CREATE_LAYERS

    @staticmethod
    def allowed(doc: Document) -> bool:
        layer = doc.layers[doc.active]
        return (not layer.is_group and layer.style is not None
                and bool(layer.style.active_keys()))

    def do(self, doc: Document) -> None:
        from photonux.core.style_sources import layer_render

        index = doc.active
        layer = doc.layers[index]
        self.old_layers = list(doc.layers)
        self.old_active = doc.active
        self.old_picked = list(doc.picked)
        self.old_style = layer.style
        render = layer_render(layer, doc_light(doc), doc.width, doc.height)
        below, clipped, above = [], [], []
        for piece in render.pieces:
            info = piece.info
            pixels = np.zeros((doc.height, doc.width, 4), np.uint8)
            if piece.alpha.ndim == 3:   # градієнт: колір у кожному пікселі
                pixels[...] = piece.alpha
            else:
                pixels[..., :3] = info.color
                pixels[..., 3] = piece.alpha
            name = QCoreApplication.translate(
                "LayerStyle", PIECE_NAMES.get((info.key, info.part),
                                              "%1's " + effect_name(info.key)))
            new = Layer(name.replace("%1", layer.name), pixels, opacity=info.opacity,
                        blend_mode=info.mode, depth=layer.depth)
            if info.place == UNDER:
                new.clipped = layer.clipped
                below.append(new)
            elif info.place == INNER:
                new.clipped = True
                clipped.append(new)
            else:
                new.clipped = layer.clipped
                above.append(new)
        self.created = below + clipped + above
        self.new_layer = layer.copy()
        self.new_layer.style = None
        # «Заливка» лишається на вмісті шару, як у CS5
        new_list = (doc.layers[:index] + below + [self.new_layer]
                    + clipped + above + doc.layers[index + 1:])
        doc.layers = new_list
        doc.active = index + len(below)
        doc.picked = []

    def undo(self, doc: Document) -> None:
        doc.layers = self.old_layers
        doc.active = self.old_active
        doc.picked = self.old_picked

    def memory_bytes(self) -> int:
        return sum(layer.pixels.nbytes for layer in getattr(self, "created", []))


def has_style(layer: Layer) -> bool:
    return style_active(layer) or (layer.style is not None and layer.style.has_effects)
