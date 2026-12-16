"""Файли стилів .asl: запис і читання (палітра «Стилі»)."""

import struct

import pytest

from photonux.core.style_library import StyleLibrary, StylePreset
from photonux.io import asl

from test_psd_styles import every_effect


def test_round_trip_keeps_effects_and_blending(tmp_path):
    presets = [StylePreset("Усі ефекти", every_effect(),
                           {"opacity": 0.8, "blend_mode": "multiply", "fill_opacity": 0.5}),
               *StyleLibrary().styles[:3]]
    path = tmp_path / "мої.asl"
    asl.save(path, presets)
    data = path.read_bytes()
    assert data[:8] == struct.pack(">H4sH", 2, b"8BSL", 3)
    again = asl.load(path)
    assert [p.name for p in again] == [p.name for p in presets]
    assert again[0].style == presets[0].style
    assert again[0].blending == pytest.approx(presets[0].blending) or (
        again[0].blending["blend_mode"] == "multiply"
        and again[0].blending["opacity"] == pytest.approx(0.8)
        and again[0].blending["fill_opacity"] == pytest.approx(0.5))
    for a, b in zip(again[1:], presets[1:], strict=True):
        assert a.style == b.style


def test_not_a_styles_file(tmp_path):
    path = tmp_path / "x.asl"
    path.write_bytes(b"hello world, not styles")
    with pytest.raises(asl.AslError):
        asl.load(path)


def test_patterns_block_is_skipped(tmp_path):
    """Візерунки (етап 12) пропускаються: стилі після них читаються."""
    path = tmp_path / "p.asl"
    asl.save(path, StyleLibrary().styles[:2])
    data = path.read_bytes()
    fake = b"\x01\x02\x03\x04\x05\x06\x07\x08"
    data = data[:8] + struct.pack(">I", len(fake)) + fake + data[12:]
    path.write_bytes(data)
    assert len(asl.load(path)) == 2


def _walk(desc):
    """Усі вкладені дескриптори (з самим desc)."""
    yield desc
    for value in desc.values():
        if hasattr(value, "classID") and hasattr(value, "items"):
            yield from _walk(value)
        elif isinstance(value, list):
            for item in value:
                if hasattr(item, "classID") and hasattr(item, "items"):
                    yield from _walk(item)


def test_written_like_photoshop(tmp_path):
    """Будова як у файлах Photoshop: інакше CS5 пише «файл несумісний».

    Ім'я класу кожного дескриптора — один нульовий символ, довжина стилю
    включає доповнення, кожен стиль починається з позиції, кратної 4.
    """
    from psd_tools.psd.descriptor import Descriptor
    import io
    presets = [StylePreset("Усі ефекти", every_effect(),
                           {"opacity": 0.8, "blend_mode": "multiply", "fill_opacity": 0.5}),
               *StyleLibrary().styles[:4]]
    path = tmp_path / "ps.asl"
    asl.save(path, presets)
    fp = io.BytesIO(path.read_bytes())
    fp.seek(8)
    (patterns,) = struct.unpack(">I", fp.read(4))
    fp.seek(patterns, io.SEEK_CUR)
    (count,) = struct.unpack(">I", fp.read(4))
    assert count == len(presets)
    for _ in range(count):
        assert fp.tell() % 4 == 0
        (length,) = struct.unpack(">I", fp.read(4))
        start = fp.tell()
        for class_id in (b"null", b"Styl"):
            assert struct.unpack(">I", fp.read(4))[0] == 16
            desc = Descriptor.read(fp)
            assert desc.classID == class_id
            for inner in _walk(desc):
                assert inner.name == "\x00", inner.classID
        assert 0 <= start + length - fp.tell() < 4
        assert set(fp.getvalue()[fp.tell():start + length]) <= {0}
        fp.seek(start + length)
    assert fp.tell() == len(fp.getvalue())


def test_reads_files_from_older_photonux(tmp_path):
    """Старі файли Photonux (доповнення поза довжиною) теж відкриваються."""
    from photonux.io.asl import _style_bytes
    presets = StyleLibrary().styles[:3]
    out = struct.pack(">H4sHII", 2, b"8BSL", 3, 0, len(presets))
    for preset in presets:
        body = _style_bytes(preset)
        out += struct.pack(">I", len(body)) + body + b"\0" * (-len(body) % 4)
    path = tmp_path / "old.asl"
    path.write_bytes(out)
    assert [p.name for p in asl.load(path)] == [p.name for p in presets]
