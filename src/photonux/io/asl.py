"""Файли стилів .asl (палітра «Стилі»: «Завантажити», «Зберегти», «Замінити стилі»).

Будова файлу, як у CS5:
- версія 2, підпис «8BSL», підверсія 3;
- блок візерунків (довжина й візерунки, як у блоці «Patt» PSD) — ті, що
  використовують ефекти стилів (io.pat);
- кількість стилів і для кожного: довжина, дескриптор з назвою («Nm  ») та
  ідентифікатором («Idnt»), дескриптор «Styl» з ефектами («Lefx», як «lfx2» у PSD)
  і, якщо стиль їх має, «Параметрами накладання» («blendOptions»).
"""

from __future__ import annotations

import io
import struct
import uuid
from pathlib import Path

from psd_tools.psd.descriptor import Descriptor, Enumerated, String, UnitFloat
from psd_tools.terminology import Unit

from photonux.core.layer_style import LayerStyle
from photonux.core.style_library import StylePreset
from photonux.io import pat, psd_pattern
from photonux.io import psd_styles as ps

SIGNATURE = b"8BSL"


class AslError(Exception):
    """Файл не схожий на файл стилів."""


def load(path: Path) -> list[StylePreset]:
    data = Path(path).read_bytes()
    try:
        return _parse(io.BytesIO(data))
    except AslError:
        raise
    except Exception as error:   # пошкоджений файл: psd-tools кидає різні винятки
        raise AslError(str(error) or type(error).__name__) from error


def _parse(fp) -> list[StylePreset]:
    version, signature, _sub = struct.unpack(">H4sH", fp.read(8))
    if signature != SIGNATURE or version != 2:
        raise AslError("not a styles file")
    (size,) = struct.unpack(">I", fp.read(4))
    block = fp.read(size)
    try:
        patterns = pat.read_block(block) if size else []
    except Exception:   # зіпсовані візерунки не повинні ламати стилі
        patterns = []
    (count,) = struct.unpack(">I", fp.read(4))
    presets = []
    with psd_pattern.using(patterns):
        for _ in range(count):
            (length,) = struct.unpack(">I", fp.read(4))
            start = fp.tell()
            presets.append(_read_style(fp))
            # Photoshop включає доповнення до 4 байтів у довжину; старі файли Photonux
            # писали його після — вирівнювання від початку файлу підходить для обох
            end = start + length
            fp.seek(end + (-end % 4))
    return presets


def patterns_of(path: Path) -> list:
    """Візерунки з блоку візерунків файлу стилів (для «Завантажити стилі»:
    CS5 додає їх і до набору візерунків)."""
    fp = io.BytesIO(Path(path).read_bytes())
    version, signature, _sub = struct.unpack(">H4sH", fp.read(8))
    if signature != SIGNATURE or version != 2:
        raise AslError("not a styles file")
    (size,) = struct.unpack(">I", fp.read(4))
    return pat.read_block(fp.read(size)) if size else []


def _read_descriptor(fp) -> Descriptor:
    (version,) = struct.unpack(">I", fp.read(4))
    if version != 16:
        raise AslError("unknown descriptor version")
    return Descriptor.read(fp)


def _read_style(fp) -> StylePreset:
    head = _read_descriptor(fp)
    name = str(getattr(head.get(b"Nm  "), "value", head.get(b"Nm  ", ""))).rstrip("\x00")
    body = _read_descriptor(fp)
    style = LayerStyle()
    effects = body.get(b"Lefx")
    if effects is not None:
        ps.read_effects(effects, style)
    blending = None
    options = body.get(b"blendOptions")
    if options is not None:
        blending = {"opacity": ps._number(options.get(b"Opct", 100.0), 100.0) / 100,
                    "blend_mode": ps._MODE_FROM.get(
                        bytes(getattr(options.get(b"Md  "), "enum", b"Nrml")), "normal"),
                    "fill_opacity": ps._number(options.get(b"fillOpacity", 100.0),
                                               100.0) / 100}
    style.touch()
    return StylePreset(name or "Style", style, blending)


def save(path: Path, presets: list[StylePreset]) -> None:
    out = struct.pack(">H4sH", 2, SIGNATURE, 3)
    patterns = psd_pattern.used([_Holder(p.style) for p in presets])
    block = pat.block_bytes(patterns) if patterns else b""
    out += struct.pack(">I", len(block)) + block
    out += struct.pack(">I", len(presets))
    for preset in presets:
        body = _style_bytes(preset)
        # Як у Photoshop: вирівнювання до 4 байтів від початку файлу,
        # і доповнення входить у довжину стилю
        body += b"\0" * (-(len(out) + 4 + len(body)) % 4)
        out += struct.pack(">I", len(body)) + body
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(out)
    tmp.replace(path)


class _Holder:
    """Стиль у вигляді «шару» для psd_pattern.used."""

    fill = None

    def __init__(self, style) -> None:
        self.style = style


def _descriptor_bytes(desc: Descriptor) -> bytes:
    buffer = io.BytesIO()
    desc.write(buffer)
    return struct.pack(">I", 16) + buffer.getvalue()


def _style_bytes(preset: StylePreset) -> bytes:
    head = ps.new_descriptor(b"null")
    head[b"Nm  "] = String(preset.name + "\x00")
    head[b"Idnt"] = String(str(uuid.uuid4()) + "\x00")
    body = ps.new_descriptor(b"Styl")
    mode = ps.new_descriptor(b"documentMode")
    body[b"documentMode"] = mode
    effects = ps.new_descriptor(b"Lefx")
    ps.fill_effects(effects, preset.style)
    body[b"Lefx"] = effects
    if preset.blending:
        options = ps.new_descriptor(b"blendOptions")
        options[b"Md  "] = Enumerated(b"BlnM", ps.DESCRIPTOR_MODES.get(
            preset.blending.get("blend_mode", "normal"), b"Nrml"))
        options[b"Opct"] = UnitFloat(unit=Unit.Percent,
                                     value=100.0 * preset.blending.get("opacity", 1.0))
        options[b"fillOpacity"] = UnitFloat(
            unit=Unit.Percent, value=100.0 * preset.blending.get("fill_opacity", 1.0))
        body[b"blendOptions"] = options
    return _descriptor_bytes(head) + _descriptor_bytes(body)
