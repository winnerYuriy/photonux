"""Стилі шару в PSD (етап 11б): читання й запис так, як це робить CS5.

CS5 зберігає ефекти шару двічі:
- «lfx2» — дескриптор з усіма 10 ефектами і всіма параметрами (його читає CS5);
- «lrFX» — старий короткий запис (лише тіні, світіння, тиснення, заливка кольором)
  для старіших програм.

Поруч — блоки «Параметрів накладання»: «iOpa» (заливка), «knko» (вибивання),
«infx», «clbl», «tsly», «lmgm» (прапорці), «brst» (вимкнені канали), а
«Накладати, якщо» — у діапазонах накладання самого запису шару.
Глобальне освітлення — ресурси документа 1037 (кут) і 1049 (висота).

Дескриптори читає і пише бібліотека psd-tools (її класи Descriptor тощо), а
відповідність параметрів Photonux і ключів CS5 — у таблицях нижче.
"""

from __future__ import annotations

import io
import struct

from psd_tools.constants import BlendMode, Tag
from psd_tools.psd.descriptor import (Bool, Descriptor, DescriptorBlock2, Double, Enumerated,
                                      List, String, UnitFloat)
from psd_tools.terminology import Unit

from photonux.core.layer_style import (EFFECT_KEYS, LINEAR, LayerStyle, default_blend_if,
                                       default_params)

# Ім'я класу в дескрипторі: Photoshop (і CS5) завжди пише один нульовий символ
# (довжина 1), а не порожній рядок. З порожнім CS5 відмовляється читати .asl.
CLASS_NAME = "\x00"


def new_descriptor(class_id: bytes) -> Descriptor:
    """Новий дескриптор з ім'ям класу, як його пише Photoshop."""
    return Descriptor(name=CLASS_NAME, classID=class_id)


# Режими накладання в дескрипторах (тип «BlnM»)
DESCRIPTOR_MODES = {
    "normal": b"Nrml", "dissolve": b"Dslv", "darken": b"Drkn", "multiply": b"Mltp",
    "color_burn": b"CBrn", "linear_burn": b"linearBurn", "darker_color": b"darkerColor",
    "lighten": b"Lghn", "screen": b"Scrn", "color_dodge": b"CDdg",
    "linear_dodge": b"linearDodge", "lighter_color": b"lighterColor", "overlay": b"Ovrl",
    "soft_light": b"SftL", "hard_light": b"HrdL", "vivid_light": b"vividLight",
    "linear_light": b"linearLight", "pin_light": b"pinLight", "hard_mix": b"hardMix",
    "difference": b"Dfrn", "exclusion": b"Xclu", "subtract": b"blendSubtraction",
    "divide": b"blendDivide", "hue": b"H   ", "saturation": b"Strt", "color": b"Clr ",
    "luminosity": b"Lmns",
}
_MODE_FROM = {value: key for key, value in DESCRIPTOR_MODES.items()}
# Деякі програми (і новіші версії) пишуть режими повними назвами
_MODE_FROM.update({
    b"normal": "normal", b"dissolve": "dissolve", b"darken": "darken",
    b"multiply": "multiply", b"colorBurn": "color_burn", b"lighten": "lighten",
    b"screen": "screen", b"colorDodge": "color_dodge", b"overlay": "overlay",
    b"softLight": "soft_light", b"hardLight": "hard_light", b"difference": "difference",
    b"exclusion": "exclusion", b"hue": "hue", b"saturation": "saturation",
    b"color": "color", b"luminosity": "luminosity", b"subtract": "subtract",
    b"divide": "divide",
})

# Ключ ефекту в «lfx2» (у CS5 — по одному дескриптору на ефект)
EFFECT_TAGS = {
    "drop_shadow": b"DrSh", "inner_shadow": b"IrSh", "outer_glow": b"OrGl",
    "inner_glow": b"IrGl", "bevel": b"ebbl", "satin": b"ChFX", "color_overlay": b"SoFi",
    "gradient_overlay": b"GrFl", "pattern_overlay": b"patternFill", "stroke": b"FrFX",
}
# Новіші версії пишуть ще й списки (кілька тіней тощо) — беремо перший елемент
MULTI_TAGS = {
    "drop_shadow": b"dropShadowMulti", "inner_shadow": b"innerShadowMulti",
    "color_overlay": b"solidFillMulti", "gradient_overlay": b"gradientFillMulti",
    "stroke": b"frameFXMulti",
}
# Порядок ефектів у «lfx2», як пише CS5
WRITE_ORDER = ["drop_shadow", "inner_shadow", "outer_glow", "inner_glow", "bevel", "satin",
               "color_overlay", "gradient_overlay", "pattern_overlay", "stroke"]

# Перелічувані значення: параметр Photonux → (тип CS5, {значення Photonux: значення CS5})
ENUMS = {
    "technique_glow": (b"BETE", {"softer": b"SfBL", "precise": b"PrBL"}),
    "source": (b"IGSr", {"center": b"SrcC", "edge": b"SrcE"}),
    "bevel_style": (b"BESl", {"outer": b"OtrB", "inner": b"InrB", "emboss": b"Embs",
                              "pillow": b"PlEb", "stroke": b"strokeEmboss"}),
    "bevel_technique": (b"bvlT", {"smooth": b"SfBL", "chisel_hard": b"PrBL",
                                  "chisel_soft": b"Slmt"}),
    "direction": (b"BESs", {"up": b"In  ", "down": b"Out "}),
    "position": (b"FStl", {"outside": b"OutF", "inside": b"InsF", "center": b"CtrF"}),
}

# Поля кожного ефекту: (параметр Photonux, ключ CS5, вид)
# Види: mode, color, pct (%), px (пікселі), ang (градуси), bool, contour, enum:<назва>
_SHADOW = [("mode", b"Md  ", "mode"), ("color", b"Clr ", "color"), ("opacity", b"Opct", "pct"),
           ("use_global", b"uglg", "bool"), ("angle", b"lagl", "ang"),
           ("distance", b"Dstn", "px"), (None, b"Ckmt", "px"), ("size", b"blur", "px"),
           ("noise", b"Nose", "pct"), ("anti_alias", b"AntA", "bool"),
           ("contour", b"TrnS", "contour")]
_GLOW = [("mode", b"Md  ", "mode"), ("color", b"Clr ", "color"), ("opacity", b"Opct", "pct"),
         ("technique", b"GlwT", "enum:technique_glow"), (None, b"Ckmt", "px"),
         ("size", b"blur", "px"), ("noise", b"Nose", "pct"), ("jitter", b"ShdN", "pct"),
         ("anti_alias", b"AntA", "bool"), ("contour", b"TrnS", "contour"),
         ("range", b"Inpr", "pct")]
FIELDS = {
    "drop_shadow": [*_SHADOW, ("knockout", b"layerConceals", "bool")],
    "inner_shadow": _SHADOW,
    "outer_glow": _GLOW,
    "inner_glow": [*_GLOW, ("source", b"glwS", "enum:source")],
    "bevel": [
        ("highlight_mode", b"hglM", "mode"), ("highlight_color", b"hglC", "color"),
        ("highlight_opacity", b"hglO", "pct"), ("shadow_mode", b"sdwM", "mode"),
        ("shadow_color", b"sdwC", "color"), ("shadow_opacity", b"sdwO", "pct"),
        ("technique", b"bvlT", "enum:bevel_technique"), ("style", b"bvlS", "enum:bevel_style"),
        ("use_global", b"uglg", "bool"), ("angle", b"lagl", "ang"),
        ("altitude", b"Lald", "ang"), ("depth", b"srgR", "pct"), ("size", b"blur", "px"),
        ("direction", b"bvlD", "enum:direction"), ("gloss_contour", b"TrnS", "contour"),
        ("gloss_anti_alias", b"antialiasGloss", "bool"), ("soften", b"Sftn", "px"),
        ("contour_enabled", b"useShape", "bool"), ("contour", b"MpgS", "contour"),
        ("contour_anti_alias", b"AntA", "bool"), ("contour_range", b"Inpr", "pct"),
        ("texture_enabled", b"useTexture", "bool"), (None, b"Ptrn", "texture"),
    ],
    "satin": [("mode", b"Md  ", "mode"), ("color", b"Clr ", "color"),
              ("anti_alias", b"AntA", "bool"), ("invert", b"Invr", "bool"),
              ("opacity", b"Opct", "pct"), ("angle", b"lagl", "ang"),
              ("distance", b"Dstn", "px"), ("size", b"blur", "px"),
              ("contour", b"MpgS", "contour")],
    "color_overlay": [("mode", b"Md  ", "mode"), ("color", b"Clr ", "color"),
                      ("opacity", b"Opct", "pct")],
    "gradient_overlay": [("mode", b"Md  ", "mode"), ("opacity", b"Opct", "pct"),
                         (None, b"Grad", "gradient")],
    "pattern_overlay": [("mode", b"Md  ", "mode"), ("opacity", b"Opct", "pct"),
                        (None, b"Ptrn", "pattern")],
    "stroke": [("position", b"Styl", "enum:position"), (None, b"PntT", "filltype"),
               ("mode", b"Md  ", "mode"), ("opacity", b"Opct", "pct"),
               ("size", b"Sz  ", "px"), ("color", b"Clr ", "color"),
               (None, b"Grad", "gradient"), (None, b"Ptrn", "pattern")],
}
# Параметр, що стоїть за ключем «Ckmt» (розмах чи стягування)
_CHOKE = {"drop_shadow": "spread", "outer_glow": "spread", "inner_shadow": "choke",
          "inner_glow": "choke"}

# Ефекти з візерунком, якого немає серед візерунків файлу: дескриптор зберігаємо
# як є («psd_raw»), щоб записати назад без втрат
RAW_ONLY = ()
# Ефекти, що бувають залиті градієнтом (етап 12а)
GRADIENT_EFFECTS = ("outer_glow", "inner_glow", "gradient_overlay", "stroke")
_RAW = "psd_raw"

_UNITS = {"pct": Unit.Percent, "px": Unit.Pixels, "ang": Unit.Angle}


# --- допоміжне -------------------------------------------------------------------------

def _value(item):
    return getattr(item, "value", item)


def _number(item, default=0.0) -> float:
    try:
        return float(_value(item))
    except (TypeError, ValueError):
        return default


def _read_color(desc) -> tuple[int, int, int] | None:
    """Колір з дескриптора (RGB; CMYK і сірий — простою формулою)."""
    if desc is None or not hasattr(desc, "get"):
        return None
    if b"Rd  " in desc:
        rgb = (_number(desc[b"Rd  "]), _number(desc.get(b"Grn ")), _number(desc.get(b"Bl  ")))
        return tuple(int(round(min(255.0, max(0.0, v)))) for v in rgb)
    if b"Cyn " in desc:
        c, m, y, k = (_number(desc.get(key)) / 100 for key in
                      (b"Cyn ", b"Mgnt", b"Ylw ", b"Blck"))
        return tuple(int(round(255 * (1 - v) * (1 - k))) for v in (c, m, y))
    if b"Gry " in desc:
        g = int(round(255 * (1 - _number(desc[b"Gry "]) / 100)))
        return (g, g, g)
    return None


def _write_color(rgb) -> Descriptor:
    desc = new_descriptor(b"RGBC")
    desc[b"Rd  "] = Double(float(rgb[0]))
    desc[b"Grn "] = Double(float(rgb[1]))
    desc[b"Bl  "] = Double(float(rgb[2]))
    return desc


def _read_contour(desc):
    points = []
    for point in desc.get(b"Crv ", []) if hasattr(desc, "get") else []:
        points.append((int(round(_number(point.get(b"Hrzn")))),
                       int(round(_number(point.get(b"Vrtc"))))))
    return points or list(LINEAR)


def _write_contour(points) -> Descriptor:
    desc = new_descriptor(b"ShpC")
    desc[b"Nm  "] = String("Photonux\x00")
    curve = List()
    for x, y in points or LINEAR:
        point = new_descriptor(b"CrPt")
        point[b"Hrzn"] = Double(float(x))
        point[b"Vrtc"] = Double(float(y))
        curve.append(point)
    desc[b"Crv "] = curve
    return desc


def descriptor_hex(desc: Descriptor) -> str:
    """Дескриптор ефекту → рядок (для параметрів .pnx, де байти не зберігаються)."""
    out = io.BytesIO()
    desc.write(out)
    return out.getvalue().hex()


def _descriptor_from_hex(text: str) -> Descriptor:
    return Descriptor.read(io.BytesIO(bytes.fromhex(text)))


# --- читання ---------------------------------------------------------------------------

def read_style(tagged_blocks) -> tuple[LayerStyle | None, list[str]]:
    """Стиль шару з блоків запису PSD; (стиль або None, ключі незмальованих ефектів)."""
    style = LayerStyle()
    unsupported: list[str] = []
    lfx2 = tagged_blocks.get_data(Tag.OBJECT_BASED_EFFECTS_LAYER_INFO)
    if lfx2 is None:
        lfx2 = tagged_blocks.get_data(Tag.OBJECT_BASED_EFFECTS_LAYER_INFO_V1)
    if lfx2 is not None:
        unsupported = read_effects(lfx2, style)
    _read_blending(tagged_blocks, style)
    style.touch()
    return (None if style.is_empty() else style), unsupported


def read_effects(lfx, style: LayerStyle) -> list[str]:
    """Ефекти з дескриптора («lfx2» у PSD, «Lefx» у .asl) у style.
    Повертає ключі ефектів, яких Photonux ще не малює."""
    unsupported = []
    style.visible = bool(_value(lfx.get(b"masterFXSwitch", True)))
    for key in EFFECT_KEYS:
        desc = lfx.get(EFFECT_TAGS[key])
        multi = lfx.get(MULTI_TAGS.get(key, b""))
        if desc is None and multi:
            desc = multi[0]
        if desc is None or not hasattr(desc, "get"):
            continue
        effect = style.effects[key]
        effect.present = bool(_value(desc.get(b"present", True)))
        effect.enabled = bool(_value(desc.get(b"enab", True))) and effect.present
        if not effect.present:
            continue
        effect.params = _read_params(key, desc)
        if _RAW in effect.params and effect.enabled:
            unsupported.append(key)
    return unsupported


def _read_params(key: str, desc) -> dict:
    from photonux.io.psd_gradient import read_placement

    from photonux.io import psd_pattern

    params = default_params(key)
    if key == "pattern_overlay" or _pattern_fill(desc) or (
            key == "bevel" and _value(desc.get(b"useTexture", False))):
        pattern = psd_pattern.resolve(desc.get(b"Ptrn"))
        if pattern is None:
            # Візерунка немає у файлі: дескриптор зберігаємо, щоб записати без втрат,
            # а візерунок не малюємо
            params[_RAW] = descriptor_hex(desc)
            for name in ("pattern", "texture_pattern"):
                if name in params:
                    params[name] = None
        elif key == "pattern_overlay":
            params.update(pattern=pattern, scale=_scale(desc), offset=psd_pattern.read_phase(desc),
                          link=bool(_value(desc.get(b"Algn", True))))
        elif key == "stroke":
            params.update(fill_type="pattern", pattern=pattern, pattern_scale=_scale(desc),
                          pattern_offset=psd_pattern.read_phase(desc),
                          pattern_link=bool(_value(desc.get(b"Lnkd", True))))
        else:
            depth = desc.get(b"textureDepth ", desc.get(b"textureDepth", 100.0))
            params.update(texture_pattern=pattern, texture_scale=_scale(desc),
                          texture_depth=int(round(_number(depth, 100.0))),
                          texture_invert=bool(_value(desc.get(b"InvT", False))),
                          texture_link=bool(_value(desc.get(b"Algn", True))),
                          texture_offset=psd_pattern.read_phase(desc))
    elif key in GRADIENT_EFFECTS and _gradient_fill(desc):
        placement = read_placement(desc)
        placement.pop("dither")   # «Дизеринг» ефектів — з CS6
        if key in ("outer_glow", "inner_glow"):
            params["gradient"] = placement["gradient"]
        else:
            params.update(placement)
        if key != "gradient_overlay":
            params["fill_type"] = "gradient"
    for name, tag, kind in FIELDS.get(key, []):
        if tag not in desc:
            continue
        item = desc[tag]
        name = name or _CHOKE.get(key)
        if name is None or kind in ("pattern", "texture"):
            continue
        if kind == "mode":
            params[name] = _MODE_FROM.get(bytes(getattr(item, "enum", b"")), params[name])
        elif kind == "color":
            color = _read_color(item)
            if color is not None:
                params[name] = color
        elif kind in ("pct", "px", "ang"):
            params[name] = int(round(_number(item, params.get(name, 0))))
        elif kind == "bool":
            params[name] = bool(_value(item))
        elif kind == "contour":
            params[name] = _read_contour(item)
        elif kind.startswith("enum:"):
            _type, table = ENUMS[kind[5:]]
            reverse = {v: k for k, v in table.items()}
            params[name] = reverse.get(bytes(getattr(item, "enum", b"")), params[name])
    return params


def _scale(desc) -> int:
    return int(round(min(1000.0, max(1.0, _number(desc.get(b"Scl ", 100.0), 100.0)))))


def _pattern_fill(desc) -> bool:
    """Обведення, залите візерунком."""
    fill = desc.get(b"PntT")
    return fill is not None and bytes(getattr(fill, "enum", b"")) == b"Ptrn"


def _gradient_fill(desc) -> bool:
    """Світіння чи обведення, залиті градієнтом (і «Накладання градієнта»)."""
    fill = desc.get(b"PntT")
    if fill is not None:
        return bytes(getattr(fill, "enum", b"")) == b"GrFl"
    return b"Grad" in desc


def _read_blending(blocks, style: LayerStyle) -> None:
    """Додаткові «Параметри накладання» з окремих блоків шару."""
    knock = blocks.get_data(Tag.KNOCKOUT_SETTING)
    if knock is not None:
        style.knockout = {0: "none", 1: "shallow", 2: "deep"}.get(int(knock), "none")
    for tag, name in ((Tag.BLEND_INTERIOR_ELEMENTS, "blend_interior"),
                      (Tag.BLEND_CLIPPING_ELEMENTS, "blend_clipped"),
                      (Tag.TRANSPARENCY_SHAPES_LAYER, "transparency_shapes"),
                      (Tag.LAYER_MASK_AS_GLOBAL_MASK, "mask_hides")):
        value = blocks.get_data(tag)
        if value is not None:
            setattr(style, name, bool(value))
    off = blocks.get_data(Tag.CHANNEL_BLENDING_RESTRICTIONS_SETTING)
    if off:
        off = {int(c) for c in off}
        style.channels = tuple(i not in off for i in range(3))


def read_blend_if(record, style: LayerStyle | None) -> LayerStyle | None:
    """«Накладати, якщо» з діапазонів накладання запису шару (сірий, R, G, B)."""
    ranges = getattr(record, "blending_ranges", None)
    if ranges is None or ranges.composite_ranges is None:
        return style
    pairs = [tuple(ranges.composite_ranges)] + [tuple(r) for r in ranges.channel_ranges or []]
    blend_if = default_blend_if()
    # Діапазонів у файлі може бути менше чи більше за чотири (сірі, CMYK): беремо спільні
    for channel, pair in zip(("gray", "red", "green", "blue"), pairs, strict=False):
        source, dest = pair
        blend_if[channel] = {"this": _range_tuple(source), "under": _range_tuple(dest)}
    if blend_if == default_blend_if():
        return style
    if style is None:
        style = LayerStyle()
    style.blend_if = blend_if
    style.touch()
    return style


def _range_tuple(value) -> tuple[int, int, int, int]:
    """psd-tools дає (чорний, білий) як два 16-бітні числа: старший байт — ліва
    половинка повзунка, молодший — права."""
    black, white = int(value[0]), int(value[1])
    return (black >> 8, black & 255, white >> 8, white & 255)


def read_global_light(resources) -> tuple[int, int] | None:
    angle = resources.get_data(1037)
    altitude = resources.get_data(1049)
    if angle is None and altitude is None:
        return None
    return (int(angle) if angle is not None else 120,
            int(altitude) if altitude is not None else 30)


# --- запис -----------------------------------------------------------------------------

def blocks(style: LayerStyle | None, fill_opacity: float) -> list[tuple[bytes, bytes]]:
    """Блоки запису шару, як їх пише CS5: прапорці накладання, заливка, ефекти."""
    s = style if style is not None else LayerStyle()
    out = [
        (b"clbl", _byte_block(s.blend_clipped)),
        (b"infx", _byte_block(s.blend_interior)),
        (b"knko", _byte_block({"none": 0, "shallow": 1, "deep": 2}[s.knockout])),
    ]
    if not s.transparency_shapes:
        out.append((b"tsly", _byte_block(False)))
    if s.mask_hides:
        out.append((b"lmgm", _byte_block(True)))
    off = [i for i, on in enumerate(s.channels) if not on]
    if off:
        out.append((b"brst", b"".join(struct.pack(">i", i) for i in off)))
    if fill_opacity < 1.0:
        out.append((b"iOpa", _byte_block(int(round(fill_opacity * 255)))))
    if style is not None and style.present_keys():
        out.append((b"lrFX", legacy_effects(style)))
        out.append((b"lfx2", effects_block(style)))
    return out


def _byte_block(value) -> bytes:
    return struct.pack(">B3x", int(value))


def effects_block(style: LayerStyle) -> bytes:
    """Блок «lfx2»: версія 0 і дескриптор з усіма доданими ефектами."""
    root = DescriptorBlock2(version=0, name=CLASS_NAME, classID=b"null")
    fill_effects(root, style)
    out = io.BytesIO()
    root.write(out)
    return out.getvalue()


def fill_effects(root, style: LayerStyle) -> None:
    """Записати в дескриптор root масштаб, головний перемикач і додані ефекти."""
    root[b"Scl "] = UnitFloat(unit=Unit.Percent, value=100.0)
    root[b"masterFXSwitch"] = Bool(bool(style.visible))
    for key in WRITE_ORDER:
        effect = style.effects[key]
        if effect.present:
            root[EFFECT_TAGS[key]] = _effect_descriptor(key, effect)


def _effect_descriptor(key: str, effect) -> Descriptor:
    params = effect.params
    if _RAW in params:
        desc = _descriptor_from_hex(params[_RAW])
        desc[b"enab"] = Bool(bool(effect.enabled))
        if key in RAW_ONLY:
            return desc
        # Колірні поля, які Photonux дає змінювати, переписуємо поверх збереженого
    else:
        desc = new_descriptor(EFFECT_TAGS[key])
        desc[b"enab"] = Bool(bool(effect.enabled))
    from photonux.io.psd_gradient import write_placement

    gradient = _RAW not in params and (
        key == "gradient_overlay" or params.get("fill_type") == "gradient")
    for name, tag, kind in FIELDS[key]:
        name = name or _CHOKE.get(key)
        if kind == "filltype":
            if _RAW not in params:
                fill = params.get("fill_type")
                desc[tag] = Enumerated(b"FrFl", b"GrFl" if gradient else (
                    b"Ptrn" if fill == "pattern" else b"SClr"))
            continue
        if kind in ("pattern", "texture"):
            if _RAW not in params:
                _write_pattern(key, desc, params)
            continue
        if kind == "gradient":
            if gradient:   # «Накладання градієнта» й обведення: як пише CS5
                write_placement(desc, params, order=(
                    b"Grad", b"Angl", b"Type", b"Rvrs", b"Algn", b"Scl ", b"Ofst")
                    if key == "gradient_overlay" else (
                    b"Grad", b"Angl", b"Type", b"Rvrs", b"Scl ", b"Algn", b"Ofst"))
            continue
        if kind == "color" and name == "color" and gradient and key in (
                "outer_glow", "inner_glow"):
            # Світіння градієнтом: «Grad» на місці кольору (так у файлах CS5)
            write_placement(desc, params, order=(b"Grad",))
            continue
        if name is None or name not in params:
            continue
        value = params[name]
        if _RAW in params and kind == "color" and tag not in desc:
            continue    # заливка градієнтом / візерунком: кольору немає
        if kind == "mode":
            desc[tag] = Enumerated(b"BlnM", DESCRIPTOR_MODES.get(value, b"Nrml"))
        elif kind == "color":
            desc[tag] = _write_color(value)
        elif kind in _UNITS:
            desc[tag] = UnitFloat(unit=_UNITS[kind], value=float(value))
        elif kind == "bool":
            desc[tag] = Bool(bool(value))
        elif kind == "contour":
            desc[tag] = _write_contour(value)
        elif kind.startswith("enum:"):
            type_id, table = ENUMS[kind[5:]]
            desc[tag] = Enumerated(type_id, table[value])
    return desc


def _write_pattern(key: str, desc, params: dict) -> None:
    """Візерунок ефекту: посилання, масштаб, «Зв'язати з шаром» і зсув (фаза)."""
    from photonux.io import psd_pattern

    if key == "pattern_overlay":
        desc[b"Ptrn"] = psd_pattern.reference(params["pattern"])
        desc[b"Scl "] = UnitFloat(unit=Unit.Percent, value=float(params["scale"]))
        desc[b"Algn"] = Bool(bool(params.get("link", True)))
        desc[b"phase"] = psd_pattern.phase(params.get("offset", (0, 0)))
    elif key == "stroke":
        if params.get("fill_type") != "pattern":
            return
        desc[b"Ptrn"] = psd_pattern.reference(params["pattern"])
        desc[b"Scl "] = UnitFloat(unit=Unit.Percent, value=float(params["pattern_scale"]))
        desc[b"Lnkd"] = Bool(bool(params.get("pattern_link", True)))
        desc[b"phase"] = psd_pattern.phase(params.get("pattern_offset", (0, 0)))
    elif key == "bevel":
        if not params.get("texture_enabled"):
            return
        desc[b"InvT"] = Bool(bool(params.get("texture_invert")))
        desc[b"Algn"] = Bool(bool(params.get("texture_link", True)))
        desc[b"Scl "] = UnitFloat(unit=Unit.Percent, value=float(params["texture_scale"]))
        desc[b"textureDepth "] = UnitFloat(unit=Unit.Percent,
                                           value=float(params["texture_depth"]))
        desc[b"Ptrn"] = psd_pattern.reference(params["texture_pattern"])
        desc[b"phase"] = psd_pattern.phase(params.get("texture_offset", (0, 0)))


# --- старий запис «lrFX» ----------------------------------------------------------------

def _legacy_mode(key: str) -> bytes:
    try:
        return b"8BIM" + BlendMode[key.upper()].value
    except KeyError:
        return b"8BIMnorm"


def _legacy_color(rgb) -> bytes:
    """Колір старого запису: простір 0 (RGB) і чотири 16-бітні складові."""
    return struct.pack(">H4H", 0, rgb[0] * 257, rgb[1] * 257, rgb[2] * 257, 0)


def _fixed(value: float) -> bytes:
    """Число з фіксованою комою 16.16 (так у старому записі розміри й кути)."""
    return struct.pack(">i", int(round(value * 65536)))


def _opacity_byte(percent: float) -> int:
    return int(round(percent * 255 / 100))


def legacy_effects(style: LayerStyle) -> bytes:
    """Блок «lrFX», як його пише CS5: cmnS і шість старих ефектів (завжди всі)."""
    e = style.effects
    parts = [(b"cmnS", struct.pack(">IB2x", 0, 1 if style.visible else 0))]
    for key, tag in (("drop_shadow", b"dsdw"), ("inner_shadow", b"isdw")):
        p = e[key].params if e[key].present else default_params(key)
        on = e[key].present and e[key].enabled
        parts.append((tag, struct.pack(">I", 2) + _fixed(p["size"]) + _fixed(0)
                      + _fixed(p["angle"]) + _fixed(p["distance"]) + _legacy_color(p["color"])
                      + _legacy_mode(p["mode"])
                      + struct.pack(">BBB", on, bool(p["use_global"]),
                                    _opacity_byte(p["opacity"]))
                      + _legacy_color(p["color"])))
    for key, tag in (("outer_glow", b"oglw"), ("inner_glow", b"iglw")):
        p = e[key].params if e[key].present else default_params(key)
        on = e[key].present and e[key].enabled
        data = (struct.pack(">I", 2) + _fixed(p["size"]) + _fixed(0)
                + _legacy_color(p["color"]) + _legacy_mode(p["mode"])
                + struct.pack(">BB", on, _opacity_byte(p["opacity"])))
        if key == "inner_glow":
            data += struct.pack(">B", p.get("source") == "center")
        parts.append((tag, data + _legacy_color(p["color"])))
    p = e["bevel"].params if e["bevel"].present else default_params("bevel")
    on = e["bevel"].present and e["bevel"].enabled
    style_number = {"outer": 1, "inner": 2, "emboss": 3, "pillow": 4, "stroke": 5}[p["style"]]
    parts.append((b"bevl", struct.pack(">I", 2) + _fixed(p["angle"])
                  + _fixed(round(p["depth"] * p["size"] / 100)) + _fixed(p["size"])
                  + _legacy_mode(p["highlight_mode"]) + _legacy_mode(p["shadow_mode"])
                  + _legacy_color(p["highlight_color"]) + _legacy_color(p["shadow_color"])
                  + struct.pack(">6B", style_number, _opacity_byte(p["highlight_opacity"]),
                                _opacity_byte(p["shadow_opacity"]), on,
                                bool(p["use_global"]), p["direction"] == "down")
                  + _legacy_color(p["highlight_color"]) + _legacy_color(p["shadow_color"])))
    p = e["color_overlay"].params if e["color_overlay"].present \
        else default_params("color_overlay")
    on = e["color_overlay"].present and e["color_overlay"].enabled
    parts.append((b"sofi", struct.pack(">I", 2) + _legacy_mode(p["mode"])
                  + _legacy_color(p["color"])
                  + struct.pack(">BB", _opacity_byte(p["opacity"]), on)
                  + _legacy_color(p["color"])))
    data = struct.pack(">HH", 0, len(parts))
    for tag, body in parts:
        data += b"8BIM" + tag + struct.pack(">I", len(body)) + body
    return data


# --- діапазони накладання й ресурси ---------------------------------------------------------

def blending_ranges(style: LayerStyle | None) -> bytes:
    """«Накладати, якщо» для запису шару (з довжиною). Без стилю — як і раніше, порожньо."""
    if style is None or style.blend_if == default_blend_if():
        return struct.pack(">I", 0)
    data = b""
    for channel in ("gray", "red", "green", "blue"):
        for side in ("this", "under"):
            data += struct.pack(">4B", *style.blend_if[channel][side])
    # CS5 пише ще один діапазон (для каналу прозорості) — завжди повний
    data += struct.pack(">8B", 0, 0, 255, 255, 0, 0, 255, 255)
    return struct.pack(">I", len(data)) + data


def global_light_resources(angle: int, altitude: int) -> list[tuple[int, bytes]]:
    return [(1037, struct.pack(">i", int(angle))), (1049, struct.pack(">i", int(altitude)))]
