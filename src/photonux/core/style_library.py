"""Набір стилів палітри «Стилі» (етап 11).

Стиль у наборі — назва, стиль шару (ефекти) і, за бажанням, «Параметри
накладання» (непрозорість, режим, «Заливка»), як «Новий стиль…» у CS5.
Набір за замовчуванням — власний (прості тіні, обведення, світіння, тиснення),
без наборів Adobe. Набір зберігається в налаштуваннях програми.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.layer_style import LayerStyle

STYLE_NAME = QT_TRANSLATE_NOOP("Styles", "Style %1")


@dataclass
class StylePreset:
    name: str
    style: LayerStyle
    blending: dict | None = None   # {"opacity":…, "blend_mode":…, "fill_opacity":…}

    def to_dict(self) -> dict:
        return {"name": self.name, "style": self.style.to_dict(), "blending": self.blending}

    @classmethod
    def from_dict(cls, data: dict) -> "StylePreset":
        return cls(str(data.get("name", "")), LayerStyle.from_dict(data.get("style", {})),
                   data.get("blending"))


def _style(**effects) -> LayerStyle:
    style = LayerStyle()
    for key, params in effects.items():
        effect = style.effects[key]
        effect.enabled = effect.present = True
        effect.params.update(params)
    style.touch()
    return style


# Власний набір за замовчуванням: (назва, ефекти, параметри накладання)
_DEFAULTS = [
    (QT_TRANSLATE_NOOP("Styles", "Default Style (None)"), {}, {"fill_opacity": 1.0}),
    (QT_TRANSLATE_NOOP("Styles", "Soft Shadow"),
     {"drop_shadow": {"opacity": 60, "distance": 6, "size": 10}}, None),
    (QT_TRANSLATE_NOOP("Styles", "Hard Shadow"),
     {"drop_shadow": {"opacity": 90, "distance": 4, "size": 0}}, None),
    (QT_TRANSLATE_NOOP("Styles", "Black Stroke"),
     {"stroke": {"size": 3, "color": (0, 0, 0)}}, None),
    (QT_TRANSLATE_NOOP("Styles", "White Stroke with Shadow"),
     {"stroke": {"size": 4, "color": (255, 255, 255)},
      "drop_shadow": {"opacity": 70, "distance": 3, "size": 6}}, None),
    (QT_TRANSLATE_NOOP("Styles", "Outline Only"),
     {"stroke": {"size": 2, "color": (0, 0, 0), "position": "center"}},
     {"fill_opacity": 0.0}),
    (QT_TRANSLATE_NOOP("Styles", "Warm Glow"),
     {"outer_glow": {"color": (255, 190, 60), "size": 14, "opacity": 85}}, None),
    (QT_TRANSLATE_NOOP("Styles", "Blue Glow"),
     {"outer_glow": {"color": (80, 160, 255), "size": 18, "opacity": 90, "mode": "screen"}},
     None),
    (QT_TRANSLATE_NOOP("Styles", "Soft Bevel"),
     {"bevel": {"size": 8, "soften": 2}, "drop_shadow": {"opacity": 50, "size": 6}}, None),
    (QT_TRANSLATE_NOOP("Styles", "Pressed Button"),
     {"inner_shadow": {"opacity": 70, "distance": 3, "size": 5},
      "color_overlay": {"color": (200, 200, 200)}}, None),
    (QT_TRANSLATE_NOOP("Styles", "Emboss"),
     {"bevel": {"style": "emboss", "size": 6, "depth": 150}}, None),
    (QT_TRANSLATE_NOOP("Styles", "Satin Gloss"),
     {"satin": {"opacity": 40}, "bevel": {"size": 10, "highlight_opacity": 90}}, None),
]


def default_presets() -> list[StylePreset]:
    return [StylePreset(QCoreApplication.translate("Styles", name), _style(**effects),
                        dict(blending) if blending else None)
            for name, effects, blending in _DEFAULTS]


class StyleLibrary:
    """Стилі палітри «Стилі» з повідомленням слухачів про зміни."""

    def __init__(self, styles: list[StylePreset] | None = None) -> None:
        self.styles = list(styles) if styles is not None else default_presets()
        self._listeners = []

    def add_listener(self, callback) -> None:
        self._listeners.append(callback)

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()

    def next_name(self) -> str:
        return QCoreApplication.translate("Styles", STYLE_NAME).replace(
            "%1", str(len(self.styles) + 1))

    def add(self, name: str, style: LayerStyle, blending: dict | None = None) -> None:
        self.styles.append(StylePreset(name, style.copy(), dict(blending) if blending else None))
        self._notify()

    def remove(self, index: int) -> None:
        del self.styles[index]
        self._notify()

    def rename(self, index: int, name: str) -> None:
        self.styles[index].name = name
        self._notify()

    def extend(self, presets) -> None:
        """«Завантажити стилі…»: додати стилі з файлу в кінець набору."""
        self.styles.extend(presets)
        self._notify()

    def replace(self, presets) -> None:
        """«Замінити стилі…»: набір — лише стилі з файлу."""
        self.styles = list(presets)
        self._notify()

    def reset(self) -> None:
        """«Відновити стилі»: набір за замовчуванням."""
        self.styles = default_presets()
        self._notify()

    def to_json(self) -> str:
        return json.dumps([p.to_dict() for p in self.styles], ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "StyleLibrary":
        return cls([StylePreset.from_dict(item) for item in json.loads(text)])
