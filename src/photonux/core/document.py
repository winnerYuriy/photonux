"""Документ (зображення), відкритий у редакторі.

На етапі 1 документ — це лише розмір і назва. Пікселі й шари
з'являться на етапах 2–3.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Document:
    name: str
    width: int
    height: int

    def size(self) -> tuple[int, int]:
        return self.width, self.height
