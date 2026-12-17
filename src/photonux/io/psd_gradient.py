"""Градієнт у дескрипторах Photoshop (етап 12а): об'єкт «Grdn».

Однаково записаний у файлах наборів .grd, у стилях шару («Накладання
градієнта», світіння й обведення градієнтом), у шарах-заливках («GdFl») і в
«Карті градієнта» («grdm» — там свій двійковий запис, див. psd_adjust).

Суцільний градієнт («GrdF» = «CstS»): «Intr» — «Гладкість» (0…4096),
«Clrs» — точки кольору («Clrt»: «Clr », «Type» = «UsrS» / «FrgC» / «BckC»,
«Lctn» 0…4096, «Mdpn» 0…100), «Trns» — точки непрозорості («TrnS»: «Opct»
у відсотках, «Lctn», «Mdpn»). Шумовий («ClNs»): «ShTr», «VctC», «ClrS»,
«RndS», «Smth», «Mnm », «Mxm ».

«Mdpn» точки — середня точка відрізка від неї до наступної точки (в
останньої точки не використовується): так читають і пишуть Krita
(kis_asl_xml_writer.cpp) та Imagine (psdstyle.cpp). Звіримо з CS5 на
psd-test/gradient-check/.
"""

from __future__ import annotations

from psd_tools.psd.descriptor import (Bool, Descriptor, Double, Enumerated, Integer, List,
                                      String, UnitFloat)
from psd_tools.terminology import Unit

from photonux.core import gradient as gr
from photonux.io.psd_styles import _number, _read_color, _value, _write_color, new_descriptor

# Середня точка відрізка i → i+1 записана в точці i+1 (True) чи в точці i (False)
MIDPOINT_ON_NEXT = False

_KINDS = {gr.USER: b"UsrS", gr.FOREGROUND: b"FrgC", gr.BACKGROUND: b"BckC"}
_KINDS_FROM = {v: k for k, v in _KINDS.items()}
_MODELS = {gr.MODEL_RGB: b"RGBC", gr.MODEL_HSB: b"HSBl", gr.MODEL_LAB: b"LbCl"}
_MODELS_FROM = {v: k for k, v in _MODELS.items()}
TYPES = {gr.LINEAR: b"Lnr ", gr.RADIAL: b"Rdl ", gr.ANGLE: b"Angl", gr.REFLECTED: b"Rflc",
         gr.DIAMOND: b"Dmnd", gr.SHAPE_BURST: b"shapeburst"}
TYPES_FROM = {v: k for k, v in TYPES.items()}


def _enum(item) -> bytes:
    return bytes(getattr(item, "enum", b"") or b"")


def _text(item) -> str:
    return str(_value(item) if item is not None else "").rstrip("\x00")


def _midpoints(stops: list, raw: list[float]) -> None:
    """Розкласти «Mdpn» з файлу по відрізках (midpoint точки — до наступної)."""
    for i, stop in enumerate(stops):
        source = i + 1 if MIDPOINT_ON_NEXT else i
        value = raw[source] if source < len(raw) else 50.0
        stop.midpoint = min(0.95, max(0.05, value / 100.0))


def read_gradient(desc) -> gr.Gradient:
    """Gradient з дескриптора «Grdn» (або з того, що лежить у ключі «Grad»)."""
    if desc is None or not hasattr(desc, "get"):
        return gr.foreground_to_background()
    name = _text(desc.get(b"Nm  "))
    if _enum(desc.get(b"GrdF")) == b"ClNs":
        mins = [int(round(_number(v))) for v in desc.get(b"Mnm ", [])] or [0, 0, 0, 0]
        maxs = [int(round(_number(v))) for v in desc.get(b"Mxm ", [])] or [100, 100, 100, 100]
        noise = gr.NoiseSettings(
            roughness=min(1.0, max(0.0, _number(desc.get(b"Smth", 2048)) / 4096)),
            model=_MODELS_FROM.get(_enum(desc.get(b"ClrS")), gr.MODEL_RGB),
            minimum=tuple((mins + [0, 0, 0, 0])[:4]), maximum=tuple((maxs + [100] * 4)[:4]),
            restrict=bool(_value(desc.get(b"VctC", False))),
            transparency=bool(_value(desc.get(b"ShTr", False))),
            seed=int(_number(desc.get(b"RndS", 1))))
        return gr.Gradient(name, gr.NOISE, noise=noise)
    colors, color_mids = [], []
    for item in desc.get(b"Clrs", []):
        kind = _KINDS_FROM.get(_enum(item.get(b"Type")), gr.USER)
        color = _read_color(item.get(b"Clr ")) or (0, 0, 0)
        colors.append(gr.ColorStop(_number(item.get(b"Lctn")) / 4096, color, kind))
        color_mids.append(_number(item.get(b"Mdpn", 50), 50))
    opacities, opacity_mids = [], []
    for item in desc.get(b"Trns", []):
        opacities.append(gr.OpacityStop(_number(item.get(b"Lctn")) / 4096,
                                        min(1.0, max(0.0, _number(item.get(b"Opct", 100)) / 100))))
        opacity_mids.append(_number(item.get(b"Mdpn", 50), 50))
    # Середні точки йдуть за порядком точок у файлі (CS5 пише їх відсортованими)
    _midpoints(colors, color_mids)
    _midpoints(opacities, opacity_mids)
    if not colors:
        colors = [gr.ColorStop(0.0, (0, 0, 0)), gr.ColorStop(1.0, (255, 255, 255))]
    if not opacities:
        opacities = [gr.OpacityStop(0.0, 1.0), gr.OpacityStop(1.0, 1.0)]
    smooth = min(1.0, max(0.0, _number(desc.get(b"Intr", 4096), 4096) / 4096))
    return gr.Gradient(name, gr.SOLID, smooth, colors, opacities)


def _mids_for_file(stops: list) -> list[int]:
    stops = sorted(stops, key=lambda s: s.location)
    out = [50] * len(stops)
    for i, stop in enumerate(stops[:-1]):
        out[i + 1 if MIDPOINT_ON_NEXT else i] = int(round(stop.midpoint * 100))
    return out


def write_gradient(gradient: gr.Gradient) -> Descriptor:
    """Дескриптор «Grdn» для градієнта."""
    desc = new_descriptor(b"Grdn")
    desc[b"Nm  "] = String((gradient.name or "Photonux") + "\x00")
    if gradient.kind == gr.NOISE:
        n = gradient.noise
        desc[b"GrdF"] = Enumerated(b"GrdF", b"ClNs")
        desc[b"ShTr"] = Bool(bool(n.transparency))
        desc[b"VctC"] = Bool(bool(n.restrict))
        desc[b"ClrS"] = Enumerated(b"ClrS", _MODELS.get(n.model, b"RGBC"))
        desc[b"RndS"] = Integer(int(n.seed))
        desc[b"Smth"] = Integer(int(round(n.roughness * 4096)))
        desc[b"Mnm "] = List([Integer(int(v)) for v in n.minimum])
        desc[b"Mxm "] = List([Integer(int(v)) for v in n.maximum])
        return desc
    desc[b"GrdF"] = Enumerated(b"GrdF", b"CstS")
    desc[b"Intr"] = Double(float(round(gradient.smoothness * 4096)))
    colors = sorted(gradient.colors, key=lambda s: s.location)
    mids = _mids_for_file(colors)
    items = List()
    for stop, mid in zip(colors, mids, strict=True):
        item = new_descriptor(b"Clrt")
        if stop.kind == gr.USER:
            item[b"Clr "] = _write_color(stop.color)
        item[b"Type"] = Enumerated(b"Clry", _KINDS[stop.kind])
        item[b"Lctn"] = Integer(int(round(stop.location * 4096)))
        item[b"Mdpn"] = Integer(mid)
        items.append(item)
    desc[b"Clrs"] = items
    opacities = sorted(gradient.opacities, key=lambda s: s.location)
    mids = _mids_for_file(opacities)
    items = List()
    for stop, mid in zip(opacities, mids, strict=True):
        item = new_descriptor(b"TrnS")
        item[b"Opct"] = UnitFloat(unit=Unit.Percent, value=float(round(stop.opacity * 100)))
        item[b"Lctn"] = Integer(int(round(stop.location * 4096)))
        item[b"Mdpn"] = Integer(mid)
        items.append(item)
    desc[b"Trns"] = items
    return desc


def read_type(item, default: str = gr.LINEAR) -> str:
    return TYPES_FROM.get(_enum(item), default)


def write_type(kind: str) -> Enumerated:
    return Enumerated(b"GrdT", TYPES.get(kind, b"Lnr "))


# --- розміщення градієнта: «Накладання градієнта», обведення, шар-заливка ----------------

def read_placement(desc) -> dict:
    """Стиль, кут, масштаб (%), «Інверсія», «Вирівняти по шару», зсув (частки рамки)
    і «Дизеринг» з дескриптора ефекту чи шару-заливки («GrFl», «FrFX», «GdFl»)."""
    offset = desc.get(b"Ofst")
    ox = oy = 0.0
    if offset is not None and hasattr(offset, "get"):
        ox = min(1.0, max(-1.0, _number(offset.get(b"Hrzn"), 0.0) / 100))
        oy = min(1.0, max(-1.0, _number(offset.get(b"Vrtc"), 0.0) / 100))
    return {
        "gradient": read_gradient(desc.get(b"Grad")),
        "style": read_type(desc.get(b"Type")),
        "angle": int(round(_number(desc.get(b"Angl"), 90.0))),
        "scale": int(round(_number(desc.get(b"Scl "), 100.0))),
        "reverse": bool(_value(desc.get(b"Rvrs", False))),
        "align": bool(_value(desc.get(b"Algn", True))),
        "offset": (ox, oy),
        "dither": bool(_value(desc.get(b"Dthr", False))),
    }


def write_placement(desc, params: dict, dither: bool | None = None,
                    order=(b"Grad", b"Angl", b"Type", b"Rvrs", b"Dthr", b"Algn", b"Scl ",
                           b"Ofst")) -> None:
    """Записати градієнт і його розміщення в desc у порядку order (як пише CS5).
    dither None — ключа «Дизеринг» немає (у «Накладанні градієнта» CS5 його немає)."""
    ox, oy = params.get("offset", (0.0, 0.0))
    point = new_descriptor(b"Pnt ")
    point[b"Hrzn"] = UnitFloat(unit=Unit.Percent, value=float(ox * 100))
    point[b"Vrtc"] = UnitFloat(unit=Unit.Percent, value=float(oy * 100))
    values = {
        b"Grad": write_gradient(params["gradient"]),
        b"Angl": UnitFloat(unit=Unit.Angle, value=float(params.get("angle", 90))),
        b"Type": write_type(params.get("style", gr.LINEAR)),
        b"Rvrs": Bool(bool(params.get("reverse"))),
        b"Dthr": None if dither is None else Bool(bool(dither)),
        b"Algn": Bool(bool(params.get("align", True))),
        b"Scl ": UnitFloat(unit=Unit.Percent, value=float(params.get("scale", 100))),
        b"Ofst": point,
    }
    for key in order:
        if values.get(key) is not None:
            desc[key] = values[key]


# --- шари-заливки: блоки «SoCo» і «GdFl» ------------------------------------------------

def read_fill(tagged_blocks):
    """FillContent шару-заливки з блоків запису PSD; None — не заливка кольором,
    градієнтом чи візерунком (або візерунка немає серед візерунків файлу)."""
    from psd_tools.constants import Tag

    from photonux.core import fill_layer as fl

    solid = tagged_blocks.get_data(Tag.SOLID_COLOR_SHEET_SETTING)
    if solid is not None:
        return fl.FillContent(fl.SOLID, _read_color(solid.get(b"Clr ")) or (0, 0, 0))
    desc = tagged_blocks.get_data(Tag.PATTERN_FILL_SETTING)
    if desc is not None:
        from photonux.io import psd_pattern
        pattern = psd_pattern.resolve(desc.get(b"Ptrn"))
        if pattern is None:
            return None
        scale = desc.get(b"Scl ")
        scale = float(getattr(scale, "value", scale)) if scale is not None else 100.0
        link = desc.get(b"Algn")
        return fl.FillContent(fl.PATTERN, pattern=pattern,
                              pattern_scale=min(10.0, max(0.01, scale / 100)),
                              link=True if link is None else bool(getattr(link, "value", link)),
                              phase=psd_pattern.read_phase(desc))
    desc = tagged_blocks.get_data(Tag.GRADIENT_FILL_SETTING)
    if desc is None:
        return None
    p = read_placement(desc)
    style = p["style"] if p["style"] in gr.TYPES else gr.LINEAR
    return fl.FillContent(fl.GRADIENT, gradient=p["gradient"], style=style,
                          angle=float(p["angle"]), scale=p["scale"] / 100,
                          reverse=p["reverse"], dither=p["dither"], align=p["align"],
                          offset=p["offset"])


def fill_block(content) -> tuple[bytes, bytes]:
    """Блок шару-заливки («SoCo» чи «GdFl», версія 16) — як пише CS5: значення
    за замовчуванням («Інверсія», «Вирівняти», масштаб 100 %) не записуються."""
    import io

    from psd_tools.psd.descriptor import DescriptorBlock

    from photonux.core import fill_layer as fl
    from photonux.io.psd_styles import CLASS_NAME

    root = DescriptorBlock(version=16, name=CLASS_NAME, classID=b"null")
    if content.kind == fl.SOLID:
        root[b"Clr "] = _write_color(content.color)
        key = b"SoCo"
    elif content.kind == fl.PATTERN:
        # Як пише Photoshop: «Algn», «phase» і «Scl » — лише не за замовчуванням
        from photonux.core import pattern as pt
        from photonux.io import psd_pattern
        key = b"PtFl"
        if not content.link:
            root[b"Algn"] = Bool(False)
        if any(content.phase):
            root[b"phase"] = psd_pattern.phase(content.phase)
        if abs(content.pattern_scale - 1.0) > 1e-6:
            root[b"Scl "] = UnitFloat(unit=Unit.Percent,
                                      value=float(round(content.pattern_scale * 100)))
        root[b"Ptrn"] = psd_pattern.reference(content.pattern or pt.default_pattern())
    else:
        key = b"GdFl"
        if content.dither:
            root[b"Dthr"] = Bool(True)
        if content.reverse:
            root[b"Rvrs"] = Bool(True)
        root[b"Angl"] = UnitFloat(unit=Unit.Angle, value=float(content.angle))
        root[b"Type"] = write_type(content.style)
        root[b"Grad"] = write_gradient(content.gradient)
        if abs(content.scale - 1.0) > 1e-6:
            root[b"Scl "] = UnitFloat(unit=Unit.Percent, value=float(round(content.scale * 100)))
        if not content.align:
            root[b"Algn"] = Bool(False)
        ox, oy = content.offset
        if ox or oy:
            point = new_descriptor(b"Pnt ")
            point[b"Hrzn"] = UnitFloat(unit=Unit.Percent, value=float(ox * 100))
            point[b"Vrtc"] = UnitFloat(unit=Unit.Percent, value=float(oy * 100))
            root[b"Ofst"] = point
    out = io.BytesIO()
    root.write(out)
    return key, out.getvalue()
