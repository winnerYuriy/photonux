"""Набір візерунків (етап 12б): вибір візерунка в «Заливці…», на панелі параметрів,
у шарах-заливках і стилях шару.

Набір за замовчуванням — власний (core.pattern.default_patterns). Набір
зберігається між запусками в теці даних програми: кожен візерунок — PNG, а
порядок і назви — у library.json поруч.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from PySide6.QtCore import QCoreApplication

from photonux.core import pattern as pt

INDEX = "library.json"


class PatternLibrary:
    """Набір візерунків з повідомленням слухачів про зміни."""

    def __init__(self, patterns: list[pt.Pattern] | None = None) -> None:
        self.patterns = list(patterns) if patterns is not None else pt.default_patterns()
        self._listeners = []

    def add_listener(self, callback) -> None:
        self._listeners.append(callback)

    def remove_listener(self, callback) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()

    def next_name(self) -> str:
        """Ім'я нового візерунка, як у CS5: «Візерунок 1»…"""
        base = QCoreApplication.translate("Patterns", pt.PATTERN_NAME)
        used = {p.name for p in self.patterns}
        number = 1
        while f"{base} {number}" in used:
            number += 1
        return f"{base} {number}"

    def find(self, pattern_id: str) -> pt.Pattern | None:
        for pattern in self.patterns:
            if pattern.id == pattern_id:
                return pattern
        return None

    def add(self, pattern: pt.Pattern) -> None:
        self.patterns.append(pattern.copy())
        self._notify()

    def remove(self, index: int) -> None:
        del self.patterns[index]
        self._notify()

    def rename(self, index: int, name: str) -> None:
        self.patterns[index] = self.patterns[index].renamed(name)
        self._notify()

    def extend(self, patterns) -> None:
        """«Завантажити візерунки…»: додати з файлу в кінець набору."""
        self.patterns.extend(p.copy() for p in patterns)
        self._notify()

    def replace(self, patterns) -> None:
        """«Замінити візерунки…»: набір — лише візерунки з файлу."""
        self.patterns = [p.copy() for p in patterns]
        self._notify()

    def reset(self) -> None:
        """«Відновити візерунки»: набір за замовчуванням."""
        self.patterns = pt.default_patterns()
        self._notify()

    # --- тека з PNG ---------------------------------------------------------------

    def save_to(self, directory: Path) -> None:
        """Зберегти набір у теку: PNG на кожен візерунок і library.json з порядком."""
        from PIL import Image

        directory.mkdir(parents=True, exist_ok=True)
        items, files = [], set()
        for pattern in self.patterns:
            file = f"{pattern.id}.png"
            files.add(file)
            items.append({"name": pattern.name, "id": pattern.id, "file": file})
            path = directory / file
            if not path.exists():
                Image.fromarray(pattern.pixels, "RGBA").save(path)
        tmp = directory / (INDEX + ".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(directory / INDEX)
        for path in directory.glob("*.png"):
            if path.name not in files:
                path.unlink(missing_ok=True)

    @classmethod
    def load_from(cls, directory: Path) -> "PatternLibrary":
        """Набір з теки; без теки чи з пошкодженим описом — набір за замовчуванням."""
        from PIL import Image

        index = directory / INDEX
        if not index.exists():
            return cls()
        try:
            items = json.loads(index.read_text(encoding="utf-8"))
            patterns = []
            for item in items:
                path = directory / Path(str(item["file"])).name
                if not path.exists():
                    continue
                with Image.open(path) as image:
                    pixels = np.asarray(image.convert("RGBA"))
                patterns.append(pt.Pattern(str(item.get("name", "")), pixels,
                                           str(item.get("id") or "") or None))
        except (OSError, ValueError, KeyError, TypeError):
            return cls()
        return cls(patterns)
