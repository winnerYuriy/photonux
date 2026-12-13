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
    for a, b in zip(again[1:], presets[1:]):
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
