"""Набори пензлів (без вікон)."""

import pytest

from photonux.core.brush import BrushSettings
from photonux.core.brush_presets import PresetList, default_presets, load_presets, parse_presets


def test_default_presets():
    presets = default_presets()
    assert len(presets) == 24
    assert presets[0].name == "Hard Round" and presets[0].settings.size == 1
    assert presets[6].name == "Soft Round" and presets[6].settings.hardness == 0.0
    assert presets[-1].settings.airbrush and presets[-1].settings.size == 300


def test_add_keeps_copy():
    lst = PresetList([])
    settings = BrushSettings(size=50)
    lst.add("Мій", settings)
    settings.size = 1
    assert lst[0].settings.size == 50


def test_rename_remove_reset():
    lst = PresetList()
    lst.rename(0, "Тонкий")
    assert lst[0].name == "Тонкий"
    lst.remove(0)
    assert len(lst) == 23
    lst.reset()
    assert len(lst) == 24


def test_save_and_load(tmp_path):
    lst = PresetList([])
    lst.add("Вологий", BrushSettings(size=30, wet_edges=True, angle=20))
    path = tmp_path / "b.pnxbrush"
    lst.save(path)
    loaded = load_presets(path)
    assert loaded[0].name == "Вологий" and loaded[0].settings.wet_edges
    assert loaded[0].settings.angle == 20
    with pytest.raises(ValueError):
        parse_presets('{"format": "photonux-swatches"}')
