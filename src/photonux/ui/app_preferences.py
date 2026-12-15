"""Установки програми у QSettings: прочитати й записати.

Окремий маленький модуль, щоб вікна, яким потрібне одне значення
(«Розмір зображення», «Друк», вікна корекцій), не тягнули за собою
саме вікно «Установки». Значення й межі — у photonux.core.preferences.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings

from photonux.core import preferences as pf


def stored() -> pf.Preferences:
    """Поточні установки (читаються щоразу, тож зміни діють одразу)."""
    return pf.load(QSettings())


def store(prefs: pf.Preferences) -> None:
    """Записати установки."""
    settings = QSettings()
    pf.save(prefs, settings)
    settings.sync()
