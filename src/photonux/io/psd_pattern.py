"""Посилання на візерунки в дескрипторах PSD і .asl (етап 12б).

Ефекти й шари-заливки не містять пікселів візерунка — лише його назву («Nm  ») та
ідентифікатор («Idnt») в об'єкті «Ptrn», а самі візерунки лежать у документі
(блок «Patt») чи на початку .asl. Тому читання йде так: спершу візерунки
документа, потім (у межах using(...)) — ефекти, які їх знаходять за ідентифікатором.

Ключі параметрів, як у файлах Photoshop: «Scl » — масштаб (%), «Algn» —
«Зв'язати з шаром» (в обведенні — «Lnkd»), «phase» — зсув плитки (Pnt: Hrzn,
Vrtc у пікселях). «Текстура» тиснення: «useTexture», «InvT», «Algn», «Scl »,
«textureDepth », «Ptrn», «phase» (порядок і назви — як у Krita, яка читає й
пише стилі Photoshop).
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterable

from psd_tools.psd.descriptor import Double, String

from photonux.core.pattern import Pattern

_known: list[dict[str, Pattern]] = []


@contextlib.contextmanager
def using(patterns):
    """Візерунки, серед яких шукати посилання під час читання."""
    _known.append({p.id: p for p in patterns})
    try:
        yield
    finally:
        _known.pop()


def _text(item) -> str:
    return str(getattr(item, "value", item) or "").rstrip("\x00")


def resolve(desc) -> Pattern | None:
    """Візерунок за об'єктом «Ptrn» (спершу за ідентифікатором, потім за назвою)."""
    if desc is None or not hasattr(desc, "get") or not _known:
        return None
    patterns = _known[-1]
    pattern_id = _text(desc.get(b"Idnt"))
    if pattern_id in patterns:
        return patterns[pattern_id]
    name = _text(desc.get(b"Nm  "))
    if name.startswith("$$$/") and "=" in name:
        name = name.split("=", 1)[1]
    for pattern in patterns.values():
        if name and pattern.name == name:
            return pattern
    return None


def reference(pattern: Pattern):
    """Об'єкт «Ptrn» для запису: назва й ідентифікатор."""
    from photonux.io.psd_styles import new_descriptor

    desc = new_descriptor(b"Ptrn")
    desc[b"Nm  "] = String(pattern.name + "\x00")
    desc[b"Idnt"] = String(pattern.id + "\x00")
    return desc


def read_phase(desc) -> tuple[float, float]:
    phase = desc.get(b"phase") if hasattr(desc, "get") else None
    if phase is None or not hasattr(phase, "get"):
        return (0.0, 0.0)

    def number(key):
        try:
            return float(getattr(phase.get(key), "value", phase.get(key)) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    return (number(b"Hrzn"), number(b"Vrtc"))


def phase(point):
    from photonux.io.psd_styles import new_descriptor

    desc = new_descriptor(b"Pnt ")
    desc[b"Hrzn"] = Double(float(point[0]))
    desc[b"Vrtc"] = Double(float(point[1]))
    return desc


def used(layers: Iterable[object]) -> list[Pattern]:
    """Візерунки, які використовують шари (ефекти й шари-заливки), без повторів."""
    from photonux.core.fill_layer import PATTERN

    found: dict[str, Pattern] = {}

    def add(pattern):
        if isinstance(pattern, Pattern) and pattern.id not in found:
            found[pattern.id] = pattern

    for layer in layers:
        fill = getattr(layer, "fill", None)
        if fill is not None and fill.kind == PATTERN:
            from photonux.core.pattern import default_pattern
            add(fill.pattern or default_pattern())
        style = getattr(layer, "style", None)
        if style is None:
            continue
        for key in style.present_keys():
            p = style.effects[key].params
            if "psd_raw" in p:
                continue
            if key == "pattern_overlay":
                add(p.get("pattern"))
            elif key == "stroke" and p.get("fill_type") == "pattern":
                add(p.get("pattern"))
            elif key == "bevel" and p.get("texture_enabled"):
                add(p.get("texture_pattern"))
    return list(found.values())
