"""Завантаження іконок. Іконки — Tabler Icons (MIT), див. resources/icons/TABLER-LICENSE.txt."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QIcon

ICON_DIR = Path(__file__).resolve().parent.parent / "resources" / "icons"


@lru_cache(maxsize=None)
def icon(name: str) -> QIcon:
    """Іконка за назвою файлу без розширення (наприклад, "brush")."""
    return QIcon(str(ICON_DIR / f"{name}.svg"))


def app_icon() -> QIcon:
    """Іконка самої програми (діафрагма з теплими пелюстками)."""
    return icon("photonux")
