"""Коригувальні шари (етап 8), як у CS5.

Коригувальний шар не має власних пікселів: він змінює вигляд усіх видимих
шарів під ним. На скільки — задають маска шару (біла за замовчуванням),
непрозорість і режим накладання. Параметри корекції — ті самі, що в
діалогах «Зображення → Корекція» (етап 6), тож їх можна змінити будь-коли.

Малювання на такому шарі йде лише в маску (edit_mask завжди True).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QCoreApplication

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core import adjust as aj
from photonux.core import gradient_map as gm
from photonux.core import hue_sat as hs
from photonux.core.commands import Command
from photonux.core.document import Document
from photonux.core.layer import Layer, empty_pixels
from photonux.core.mask import selection_mask

BRIGHTNESS_CONTRAST = "brightness_contrast"
LEVELS = "levels"
CURVES = "curves"
HUE_SATURATION = "hue_saturation"
INVERT = "invert"
GRADIENT_MAP = "gradient_map"

# Корекції, які вже вміють коригувальні шари: ключ → назва (як у CS5)
KINDS = {
    BRIGHTNESS_CONTRAST: QT_TRANSLATE_NOOP("AdjustmentLayers", "Brightness/Contrast"),
    LEVELS: QT_TRANSLATE_NOOP("AdjustmentLayers", "Levels"),
    CURVES: QT_TRANSLATE_NOOP("AdjustmentLayers", "Curves"),
    HUE_SATURATION: QT_TRANSLATE_NOOP("AdjustmentLayers", "Hue/Saturation"),
    INVERT: QT_TRANSLATE_NOOP("AdjustmentLayers", "Invert"),
    GRADIENT_MAP: QT_TRANSLATE_NOOP("AdjustmentLayers", "Gradient Map"),
}

# Назви кроків «Історії», як у CS5
NEW_NAMES = {
    BRIGHTNESS_CONTRAST: QT_TRANSLATE_NOOP("Commands", "New Brightness/Contrast Layer"),
    LEVELS: QT_TRANSLATE_NOOP("Commands", "New Levels Layer"),
    CURVES: QT_TRANSLATE_NOOP("Commands", "New Curves Layer"),
    HUE_SATURATION: QT_TRANSLATE_NOOP("Commands", "New Hue/Saturation Layer"),
    INVERT: QT_TRANSLATE_NOOP("Commands", "New Invert Layer"),
    GRADIENT_MAP: QT_TRANSLATE_NOOP("Commands", "New Gradient Map Layer"),
}
MODIFY_NAMES = {
    BRIGHTNESS_CONTRAST: QT_TRANSLATE_NOOP("Commands", "Modify Brightness/Contrast Layer"),
    LEVELS: QT_TRANSLATE_NOOP("Commands", "Modify Levels Layer"),
    CURVES: QT_TRANSLATE_NOOP("Commands", "Modify Curves Layer"),
    HUE_SATURATION: QT_TRANSLATE_NOOP("Commands", "Modify Hue/Saturation Layer"),
    INVERT: QT_TRANSLATE_NOOP("Commands", "Modify Invert Layer"),
    GRADIENT_MAP: QT_TRANSLATE_NOOP("Commands", "Modify Gradient Map Layer"),
}

_DEFAULTS = {
    BRIGHTNESS_CONTRAST: aj.BrightnessContrast,
    LEVELS: aj.Levels,
    CURVES: aj.Curves,
    HUE_SATURATION: hs.HueSaturation,
    INVERT: lambda: None,
    GRADIENT_MAP: gm.GradientMap,
}


# Мітки змін параметрів: кожна зміна (і кожна копія) отримує нову, тож за міткою
# кеші плиток і зведення знають, чи корекція та сама
_stamps = itertools.count(1)


def kind_name(kind: str) -> str:
    return QCoreApplication.translate("AdjustmentLayers", KINDS[kind])


@dataclass
class Adjustment:
    """Вид корекції і її параметри (ті самі класи, що в діалогах етапу 6)."""

    kind: str
    settings: object = None
    _luts: np.ndarray | None = field(default=None, init=False, repr=False, compare=False)
    stamp: int = field(default_factory=lambda: next(_stamps), init=False, repr=False,
                       compare=False)

    @classmethod
    def new(cls, kind: str) -> "Adjustment":
        return cls(kind, _DEFAULTS[kind]())

    def copy(self) -> "Adjustment":
        return Adjustment(self.kind, None if self.settings is None else self.settings.copy())

    def set_settings(self, settings) -> None:
        self.settings = settings
        self._luts = None
        self.stamp = next(_stamps)

    def luts(self) -> np.ndarray | None:
        """LUT 3 × 256 для корекцій-таблиць; None — «Відтінок/насиченість» і
        «Карта градієнта» (колір залежить від усіх каналів разом)."""
        if self.kind in (HUE_SATURATION, GRADIENT_MAP):
            return None
        if self._luts is None:
            self._luts = aj.invert_luts() if self.kind == INVERT else self.settings.luts()
        return self._luts

    def apply(self, rgba: np.ndarray) -> np.ndarray:
        """Скоригувати пікселі (uint8 RGBA, будь-якого розміру); прозорість та сама."""
        luts = self.luts()
        if luts is not None:
            return aj.apply_luts(rgba, luts)
        if self.kind == GRADIENT_MAP:
            return self.settings.apply(rgba)
        return hs.apply(rgba, self.settings)

    def adjust_rgb(self, rgb: np.ndarray) -> np.ndarray:
        """Скоригувати шматок зведення (float32 0…1, … × 3) → float32 0…1
        (для core.blend.blend_stack)."""
        h, w = rgb.shape[:2]
        rgba = np.empty((h, w, 4), np.uint8)
        rgba[..., :3] = np.clip(np.rint(rgb * 255), 0, 255)
        rgba[..., 3] = 255
        out = self.apply(rgba)[..., :3].astype(np.float32)
        out *= 1 / 255
        return out

    # --- файл .pnx ----------------------------------------------------------------

    def to_dict(self) -> dict:
        s = self.settings
        if self.kind == CURVES:
            data = {"points": {c: [list(p) for p in pts] for c, pts in s.points.items()},
                    "pencil": {c: (None if v is None else [float(x) for x in v])
                               for c, v in s.pencil.items()}}
        elif self.kind == LEVELS:
            data = {c: [ch.in_black, ch.in_white, ch.gamma, ch.out_black, ch.out_white]
                    for c, ch in s.channels.items()}
        elif self.kind == BRIGHTNESS_CONTRAST:
            data = {"brightness": s.brightness, "contrast": s.contrast, "legacy": s.legacy}
        elif self.kind == HUE_SATURATION:
            data = hs.to_dict(s)
        elif self.kind == GRADIENT_MAP:
            data = s.to_dict()
        else:
            data = {}
        return {"kind": self.kind, "settings": data}

    @classmethod
    def from_dict(cls, data: dict) -> "Adjustment":
        kind = data["kind"]
        if kind not in KINDS:
            raise ValueError(f"unknown adjustment: {kind}")
        d = data.get("settings", {})
        if kind == CURVES:
            settings = aj.Curves(
                {c: [tuple(int(v) for v in p) for p in pts] for c, pts in d["points"].items()},
                {c: (None if v is None else np.array(v, np.float64))
                 for c, v in d["pencil"].items()})
        elif kind == LEVELS:
            settings = aj.Levels({c: aj.LevelsChannel(int(v[0]), int(v[1]), float(v[2]),
                                                      int(v[3]), int(v[4]))
                                  for c, v in d.items()})
        elif kind == BRIGHTNESS_CONTRAST:
            settings = aj.BrightnessContrast(int(d["brightness"]), int(d["contrast"]),
                                             bool(d["legacy"]))
        elif kind == HUE_SATURATION:
            settings = hs.from_dict(d)
        elif kind == GRADIENT_MAP:
            settings = gm.GradientMap.from_dict(d)
        else:
            settings = None
        return cls(kind, settings)


def is_adjustment(layer) -> bool:
    return getattr(layer, "adjustment", None) is not None


def default_name(doc: Document, kind: str) -> str:
    """Ім'я нового шару, як у CS5: «Криві 1», «Криві 2»…"""
    number = 1 + sum(1 for layer in doc.layers
                     if is_adjustment(layer) and layer.adjustment.kind == kind)
    return f"{kind_name(kind)} {number}"


def make_layer(doc: Document, kind: str, name: str | None = None, mask=None,
               opacity: float = 1.0, blend_mode: str = "normal") -> Layer:
    """Новий коригувальний шар з білою маскою (або маскою з виділення)."""
    if name is None:
        name = default_name(doc, kind)
    layer = Layer(name, empty_pixels(doc.width, doc.height), opacity=opacity,
                  blend_mode=blend_mode)
    layer.adjustment = Adjustment.new(kind)
    if mask is None:
        layer.mask, layer.mask_default = np.full((doc.height, doc.width), 255, np.uint8), 255
    else:
        layer.mask, layer.mask_default = mask, 0
    layer.edit_mask = True
    return layer


class NewAdjustmentLayerCommand(Command):
    """«Шар → Новий коригувальний шар → …»: шар над вибраним. Якщо є виділення,
    маска береться з нього, а виділення знімається (як у CS5)."""

    def __init__(self, kind: str, name: str | None = None, opacity: float = 1.0,
                 blend_mode: str = "normal", settings=None) -> None:
        self.kind = kind
        self.name = NEW_NAMES[kind]
        self.layer_name = name
        self.opacity = opacity
        self.blend_mode = blend_mode
        self.settings = settings
        self.layer: Layer | None = None

    def do(self, doc: Document) -> None:
        self.old_active = doc.active
        self.old_selection = doc.selection
        if self.layer is None:
            mask = None
            if doc.selection is not None:
                mask = selection_mask(doc.selection, doc.width, doc.height)
            self.layer = make_layer(doc, self.kind, self.layer_name, mask, self.opacity,
                                    self.blend_mode)
            if self.settings is not None:
                self.layer.adjustment.set_settings(self.settings.copy())
        from photonux.core.groups import place_new_layer

        self.old_picked = list(doc.picked)
        place_new_layer(doc, self.layer)
        doc.selection = None

    def undo(self, doc: Document) -> None:
        del doc.layers[doc.active]
        doc.active = self.old_active
        doc.picked = self.old_picked
        doc.selection = self.old_selection


class ModifyAdjustmentCommand(Command):
    """Зміна параметрів коригувального шару (палітра «Коригування»)."""

    def __init__(self, index: int, kind: str, before, after) -> None:
        self.index = index
        self.before = None if before is None else before.copy()
        self.after = None if after is None else after.copy()
        self.name = MODIFY_NAMES[kind]

    def _set(self, doc: Document, settings) -> None:
        layer = doc.layers[self.index]
        layer.adjustment.set_settings(None if settings is None else settings.copy())

    def do(self, doc: Document) -> None:
        self._set(doc, self.after)

    def undo(self, doc: Document) -> None:
        self._set(doc, self.before)

