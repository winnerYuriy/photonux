"""Набори пензлів (палітра «Набори пензлів») — без інтерфейсу.

Набір пензля — назва і всі параметри палітри «Пензель» (BrushSettings).
Вибір набору копіює його параметри в пензель інструмента; режим,
непрозорість і натиск лишаються як на панелі параметрів (як у CS5).

Стандартні набори — власні круглі пензлі (жорсткі, м'які, аерограф).
Файл наборів — JSON: {"format": "photonux-brushes", "version": 1,
"presets": [{"name": ..., "settings": {...}}, ...]}.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.brush import BrushSettings

FILE_FORMAT = "photonux-brushes"

HARD_ROUND = QT_TRANSLATE_NOOP("BrushPresets", "Hard Round")
SOFT_ROUND = QT_TRANSLATE_NOOP("BrushPresets", "Soft Round")
AIRBRUSH = QT_TRANSLATE_NOOP("BrushPresets", "Airbrush Soft Round")


@dataclass
class BrushPreset:
    name: str
    settings: BrushSettings


def default_presets() -> list[BrushPreset]:
    result = [BrushPreset(HARD_ROUND, BrushSettings(size=size, hardness=1.0))
              for size in (1, 3, 5, 9, 13, 19)]
    result += [BrushPreset(SOFT_ROUND, BrushSettings(size=size, hardness=0.0))
               for size in (5, 9, 13, 17, 21, 27, 35, 45, 65, 100, 200, 300)]
    result += [BrushPreset(AIRBRUSH, BrushSettings(size=size, hardness=0.0, airbrush=True))
               for size in (17, 45, 65, 100, 200, 300)]
    return result


class PresetList:
    """Список наборів пензлів."""

    def __init__(self, presets: list[BrushPreset] | None = None) -> None:
        self.presets: list[BrushPreset] = list(default_presets() if presets is None
                                               else presets)
        self._listeners: list[Callable[[], None]] = []
        self._counter = 0

    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()

    def __len__(self) -> int:
        return len(self.presets)

    def __getitem__(self, index: int) -> BrushPreset:
        return self.presets[index]

    def next_number(self) -> int:
        self._counter += 1
        return self._counter

    def add(self, name: str, settings: BrushSettings) -> None:
        """Новий набір з поточних параметрів (зберігається копія)."""
        self.presets.append(BrushPreset(name, settings.copy()))
        self._notify()

    def remove(self, index: int) -> None:
        del self.presets[index]
        self._notify()

    def rename(self, index: int, name: str) -> None:
        self.presets[index] = BrushPreset(name, self.presets[index].settings)
        self._notify()

    def reset(self, append: bool = False) -> None:
        self.presets = (self.presets if append else []) + default_presets()
        self._notify()

    def replace_all(self, presets: list[BrushPreset], append: bool = False) -> None:
        self.presets = (self.presets if append else []) + list(presets)
        self._notify()

    def to_json(self) -> str:
        return json.dumps({"format": FILE_FORMAT, "version": 1,
                           "presets": [{"name": p.name, "settings": p.settings.to_dict()}
                                       for p in self.presets]}, ensure_ascii=False)

    def save(self, path: str | Path) -> None:
        from photonux.io.atomic import atomic_write   # тут: io імпортує ядро

        with atomic_write(Path(path)) as tmp:
            tmp.write_text(self.to_json(), encoding="utf-8")


def parse_presets(text: str) -> list[BrushPreset]:
    """Набори з тексту файлу. ValueError — це не файл наборів пензлів."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("not a brushes file") from exc
    if not isinstance(data, dict) or data.get("format") != FILE_FORMAT:
        raise ValueError("not a brushes file")
    return [BrushPreset(str(item.get("name", "")), BrushSettings.from_dict(item["settings"]))
            for item in data.get("presets", [])]


def load_presets(path: str | Path) -> list[BrushPreset]:
    return parse_presets(Path(path).read_text(encoding="utf-8"))
