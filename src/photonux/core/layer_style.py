"""Стиль шару (етап 11): ефекти і «Параметри накладання», як у CS5.

Стиль — це опис, а не пікселі: ефекти (тінь, обведення…) малює
core.effects з прозорості шару щоразу, коли шар змінюється. Тому стиль
«живий»: домалював шар — тінь перерахувалася.

Параметри зберігаються в словниках з ключами англійською; значення за
замовчуванням — такі, як у CS5 при першому ввімкненні ефекту. Відстані й
розміри — у пікселях, непрозорість — у відсотках (0…100), кути — у градусах.
"""

from __future__ import annotations

import copy
import itertools

from PySide6.QtCore import QCoreApplication

from photonux.core import gradient as gr
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.pattern import Pattern

# Порядок ефектів у вікні «Стиль шару», як у CS5
EFFECTS = [
    ("drop_shadow", QT_TRANSLATE_NOOP("LayerStyle", "Drop Shadow")),
    ("inner_shadow", QT_TRANSLATE_NOOP("LayerStyle", "Inner Shadow")),
    ("outer_glow", QT_TRANSLATE_NOOP("LayerStyle", "Outer Glow")),
    ("inner_glow", QT_TRANSLATE_NOOP("LayerStyle", "Inner Glow")),
    ("bevel", QT_TRANSLATE_NOOP("LayerStyle", "Bevel and Emboss")),
    ("satin", QT_TRANSLATE_NOOP("LayerStyle", "Satin")),
    ("color_overlay", QT_TRANSLATE_NOOP("LayerStyle", "Color Overlay")),
    ("gradient_overlay", QT_TRANSLATE_NOOP("LayerStyle", "Gradient Overlay")),
    ("pattern_overlay", QT_TRANSLATE_NOOP("LayerStyle", "Pattern Overlay")),
    ("stroke", QT_TRANSLATE_NOOP("LayerStyle", "Stroke")),
]
EFFECT_KEYS = [key for key, _ in EFFECTS]

# Параметри з візерунком (core.pattern.Pattern): None у DEFAULTS — візерунок
# за замовчуванням підставляє default_params (назва залежить від мови)
PATTERN_PARAMS = ("pattern", "texture_pattern")

# Глобальне освітлення документа за замовчуванням (CS5)
GLOBAL_ANGLE = 120
GLOBAL_ALTITUDE = 30

LINEAR = [(0, 0), (255, 255)]

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
GLOW = (255, 255, 190)   # світло-жовтий колір світіння CS5


def _glow_gradient() -> gr.Gradient:
    """Градієнт світіння за замовчуванням: колір світіння → прозорий."""
    return gr.Gradient("Custom", colors=[gr.ColorStop(0.0, GLOW), gr.ColorStop(1.0, GLOW)],
                       opacities=[gr.OpacityStop(0.0, 1.0), gr.OpacityStop(1.0, 0.0)])


def _black_white() -> gr.Gradient:
    return gr.two_color("Custom", BLACK, WHITE)

# Значення CS5 за замовчуванням для кожного ефекту
DEFAULTS: dict[str, dict] = {
    "drop_shadow": {
        "mode": "multiply", "color": BLACK, "opacity": 75, "angle": 120,
        "use_global": True, "distance": 5, "spread": 0, "size": 5,
        "contour": LINEAR, "anti_alias": False, "noise": 0, "knockout": True,
    },
    "inner_shadow": {
        "mode": "multiply", "color": BLACK, "opacity": 75, "angle": 120,
        "use_global": True, "distance": 5, "choke": 0, "size": 5,
        "contour": LINEAR, "anti_alias": False, "noise": 0,
    },
    "outer_glow": {
        "mode": "screen", "opacity": 75, "noise": 0, "fill_type": "color", "color": GLOW,
        "gradient": _glow_gradient(),
        "technique": "softer", "spread": 0, "size": 5, "contour": LINEAR,
        "anti_alias": False, "range": 50, "jitter": 0,
    },
    "inner_glow": {
        "mode": "screen", "opacity": 75, "noise": 0, "fill_type": "color", "color": GLOW,
        "gradient": _glow_gradient(),
        "technique": "softer", "source": "edge", "choke": 0, "size": 5,
        "contour": LINEAR, "anti_alias": False, "range": 50, "jitter": 0,
    },
    "bevel": {
        "style": "inner", "technique": "smooth", "depth": 100, "direction": "up",
        "size": 5, "soften": 0, "angle": 120, "use_global": True, "altitude": 30,
        "gloss_contour": LINEAR, "gloss_anti_alias": False,
        "highlight_mode": "screen", "highlight_color": WHITE, "highlight_opacity": 75,
        "shadow_mode": "multiply", "shadow_color": BLACK, "shadow_opacity": 75,
        # Підрозділ «Контур»
        "contour_enabled": False, "contour": LINEAR, "contour_anti_alias": False,
        "contour_range": 50,
        # Підрозділ «Текстура»: візерунок як нерівність поверхні
        "texture_enabled": False, "texture_pattern": None, "texture_scale": 100,
        "texture_depth": 100, "texture_invert": False, "texture_link": True,
        "texture_offset": (0.0, 0.0),
    },
    "satin": {
        "mode": "multiply", "color": BLACK, "opacity": 50, "angle": 19,
        "distance": 11, "size": 14, "contour": None, "anti_alias": True, "invert": True,
    },
    "color_overlay": {"mode": "normal", "color": (255, 0, 0), "opacity": 100},
    "gradient_overlay": {
        "mode": "normal", "opacity": 100, "gradient": _black_white(), "reverse": False,
        "style": "linear", "align": True, "angle": 90, "scale": 100,
        # Зсув центру (частки рамки): перетягування по зображенню, поки вікно відкрите
        "offset": (0.0, 0.0),
    },
    "pattern_overlay": {
        "mode": "normal", "opacity": 100, "pattern": None, "scale": 100, "link": True,
        # Зсув плитки («фаза», пікселі): перетягування по зображенню, поки вікно відкрите
        "offset": (0.0, 0.0),
    },
    "stroke": {
        "size": 3, "position": "outside", "mode": "normal", "opacity": 100,
        "fill_type": "color", "color": (255, 0, 0),
        # Тип заливки «Градієнт» (стиль ще й «Розрив форми»)
        "gradient": _black_white(), "reverse": False, "style": "linear", "align": True,
        "angle": 90, "scale": 100, "offset": (0.0, 0.0),
        # Тип заливки «Візерунок»
        "pattern": None, "pattern_scale": 100, "pattern_link": True,
        "pattern_offset": (0.0, 0.0),
    },
}

# Параметри-відстані в пікселях (множаться в «Масштабувати ефекти…»)
SCALED = ("distance", "size", "soften")

# Межі значень, як у полях CS5 (для перевірки й повзунків)
LIMITS = {
    "opacity": (0, 100), "highlight_opacity": (0, 100), "shadow_opacity": (0, 100),
    "distance": (0, 30000), "spread": (0, 100), "choke": (0, 100), "size": (0, 250),
    "noise": (0, 100), "range": (1, 100), "jitter": (0, 100), "depth": (1, 1000),
    "soften": (0, 16), "altitude": (0, 90), "contour_range": (1, 100), "scale": (1, 1000),
    "pattern_scale": (1, 1000), "texture_scale": (1, 1000), "texture_depth": (-1000, 1000),
    "angle": (-180, 180),
}

_stamps = itertools.count(1)


def effect_name(key: str) -> str:
    """Назва ефекту мовою інтерфейсу."""
    return QCoreApplication.translate("LayerStyle", dict(EFFECTS)[key])


def default_params(key: str) -> dict:
    params = copy.deepcopy(DEFAULTS[key])
    if key == "satin" and params["contour"] is None:
        from photonux.core.contours import preset_points
        params["contour"] = preset_points("gaussian")
    for name in PATTERN_PARAMS:
        if name in params and params[name] is None:
            from photonux.core.pattern import default_pattern
            params[name] = default_pattern()
    return params


class Effect:
    """Один ефект: enabled — галочка у вікні «Стиль шару» (і око в палітрі «Шари»).

    present — ефект показано в списку «Ефекти» під шаром у палітрі: його ввімкнули
    галочкою. Око в палітрі ховає ефект (enabled = False), але лишає в списку, а
    знята галочка у вікні прибирає зі списку, як у CS5."""

    def __init__(self, key: str, enabled: bool = False, params: dict | None = None,
                 present: bool | None = None) -> None:
        self.key = key
        self.enabled = enabled
        self.present = enabled if present is None else present
        self.params = default_params(key)
        if params:
            self.params.update(copy.deepcopy(params))

    def copy(self) -> "Effect":
        return Effect(self.key, self.enabled, self.params, self.present)

    __hash__ = None   # type: ignore[assignment]  # змінюваний, тож не ключ словника

    def __eq__(self, other) -> bool:
        return (isinstance(other, Effect) and self.key == other.key
                and self.enabled == other.enabled and self.present == other.present
                and _plain(self.params) == _plain(other.params))

    def __repr__(self) -> str:
        return f"Effect({self.key!r}, enabled={self.enabled})"


def default_blend_if() -> dict:
    """«Накладати, якщо»: для кожного каналу повзунки «Цей шар» і «Нижній шар» —
    (чорний ліворуч, чорний праворуч, білий ліворуч, білий праворуч). Розділені
    Alt половинки повзунка — різні числа ліворуч і праворуч."""
    return {channel: {"this": (0, 0, 255, 255), "under": (0, 0, 255, 255)}
            for channel in ("gray", "red", "green", "blue")}


class LayerStyle:
    """Ефекти й додаткові «Параметри накладання» одного шару чи групи.

    visible       — головний перемикач ефектів (око біля «Ефекти» в палітрі);
    knockout      — «Нокаут»: "none", "shallow" («Неглибокий»), "deep» («Глибокий»);
    channels      — «Канали» R, G, B (знятий канал шар не змінює);
    blend_interior — «Накладати внутрішні ефекти як групу»;
    blend_clipped — «Накладати обтравлені шари як групу»;
    transparency_shapes — «Прозорі ділянки формують шар»;
    mask_hides    — «Маска шару приховує ефекти»;
    blend_if_channel — канал, вибраний у списку «Накладати, якщо» (лише для вікна);
    blend_if      — повзунки «Накладати, якщо» для кожного каналу.
    """

    def __init__(self) -> None:
        self.effects: dict[str, Effect] = {key: Effect(key) for key in EFFECT_KEYS}
        self.visible = True
        self.knockout = "none"
        self.channels = (True, True, True)
        self.blend_interior = False
        self.blend_clipped = True
        self.transparency_shapes = True
        self.mask_hides = False
        self.blend_if_channel = "gray"
        self.blend_if = default_blend_if()
        self.stamp = next(_stamps)

    # --- стан -----------------------------------------------------------------------

    def copy(self) -> "LayerStyle":
        out = LayerStyle()
        out.effects = {key: effect.copy() for key, effect in self.effects.items()}
        for name in _BLENDING:
            setattr(out, name, copy.deepcopy(getattr(self, name)))
        return out

    def touch(self) -> None:
        """Позначити зміну (щоб ефекти перемалювалися)."""
        self.stamp = next(_stamps)

    __hash__ = None   # type: ignore[assignment]  # змінюваний, тож не ключ словника

    def __eq__(self, other) -> bool:
        return (isinstance(other, LayerStyle) and self.effects == other.effects
                and all(_plain(getattr(self, n)) == _plain(getattr(other, n))
                        for n in _BLENDING))

    def __repr__(self) -> str:
        return f"LayerStyle({[k for k in self.present_keys()]})"

    def present_keys(self) -> list[str]:
        """Ефекти зі списку «Ефекти» під шаром (у порядку CS5)."""
        return [key for key in EFFECT_KEYS if self.effects[key].present]

    def active_keys(self) -> list[str]:
        """Ефекти, які зараз малюються."""
        if not self.visible:
            return []
        return [key for key in EFFECT_KEYS
                if self.effects[key].enabled and self.effects[key].present]

    @property
    def has_effects(self) -> bool:
        """Є хоч один ефект у списку (тоді в палітрі значок fx)."""
        return bool(self.present_keys())

    def blending_is_default(self) -> bool:
        default = LayerStyle()
        return all(_plain(getattr(self, n)) == _plain(getattr(default, n))
                   for n in _BLENDING if n not in ("visible", "blend_if_channel"))

    def is_empty(self) -> bool:
        """Ні ефектів, ні змінених «Параметрів накладання»: стиль можна прибрати."""
        return not self.has_effects and self.blending_is_default()

    def blend_if_active(self) -> bool:
        return any(values["this"] != (0, 0, 255, 255) or values["under"] != (0, 0, 255, 255)
                   for values in self.blend_if.values())

    def reach(self) -> int:
        """На скільки пікселів ефекти виходять за межі шару (для оновлення частини)."""
        from photonux.core.effects import effect_reach
        return max([effect_reach(key, self.effects[key].params)
                    for key in self.active_keys()] or [0])

    # --- «Масштабувати ефекти» --------------------------------------------------------

    def scaled(self, factor: float) -> "LayerStyle":
        """Копія з ефектами, збільшеними в factor разів (відстані, розміри)."""
        out = self.copy()
        for effect in out.effects.values():
            for name in SCALED:
                if name in effect.params:
                    low, high = LIMITS.get(name, (0, 30000))
                    value = round(effect.params[name] * factor)
                    effect.params[name] = int(min(high, max(low, value)))
            for name in ("scale", "pattern_scale", "texture_scale"):
                if name in effect.params:
                    effect.params[name] = int(min(1000, max(1, round(
                        effect.params[name] * factor))))
        out.touch()
        return out

    # --- файл .pnx -----------------------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "effects": {key: {"enabled": e.enabled, "present": e.present,
                              "params": _plain(e.params)}
                        for key, e in self.effects.items()},
            **{name: _plain(getattr(self, name)) for name in _BLENDING},
        }

    @classmethod
    def from_dict(cls, data: dict) -> "LayerStyle":
        out = cls()
        for key, item in data.get("effects", {}).items():
            if key not in out.effects:
                continue   # ефект з новішої версії — пропускаємо
            params = {name: _from_plain(name, value)
                      for name, value in item.get("params", {}).items()}
            out.effects[key] = Effect(key, bool(item.get("enabled")), params,
                                      bool(item.get("present", item.get("enabled"))))
        for name in _BLENDING:
            if name in data:
                value = data[name]
                if name == "channels":
                    value = tuple(bool(v) for v in value)
                elif name == "blend_if":
                    value = {ch: {k: tuple(int(x) for x in v) for k, v in sl.items()}
                             for ch, sl in value.items()}
                setattr(out, name, value)
        return out


_BLENDING = ("visible", "knockout", "channels", "blend_interior", "blend_clipped",
             "transparency_shapes", "mask_hides", "blend_if_channel", "blend_if")


def _plain(value):
    """Значення для JSON і порівняння: кортежі → списки, градієнт → словник."""
    if isinstance(value, gr.Gradient):
        return value.to_dict()
    if isinstance(value, Pattern):
        return value.to_dict()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _from_plain(name: str, value):
    if name == "gradient" and isinstance(value, dict):
        return gr.Gradient.from_dict(value)
    if name in PATTERN_PARAMS and isinstance(value, dict):
        try:
            return Pattern.from_dict(value)
        except (KeyError, ValueError, OSError):
            return None
    if name.endswith("offset") and isinstance(value, list):
        return tuple(float(v) for v in value)
    if name.endswith("color") and isinstance(value, list):
        return tuple(int(v) for v in value)
    if name.endswith("contour") and isinstance(value, list):
        return [tuple(int(c) for c in p) for p in value]
    return value


def style_active(layer) -> bool:
    """Стиль шару щось змінює в зведенні (ефекти чи «Параметри накладання»)."""
    style = getattr(layer, "style", None)
    if style is None:
        return False
    return bool(style.active_keys()) or not style.blending_is_default()
