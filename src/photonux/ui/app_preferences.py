"""Налаштування програми у QSettings: прочитати й записати.

Окремий маленький модуль, щоб вікна, яким потрібне одне значення
(«Розмір зображення», «Друк», вікна корекцій), не тягнули за собою
саме вікно «Налаштування». Значення й межі — у photonux.core.preferences.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings

from photonux.core import preferences as pf


def stored() -> pf.Preferences:
    """Поточні налаштування (читаються щоразу, тож зміни діють одразу)."""
    return pf.load(QSettings())


def store(prefs: pf.Preferences) -> None:
    """Записати налаштування."""
    settings = QSettings()
    pf.save(prefs, settings)
    settings.sync()


def view_options() -> pf.ViewOptions:
    """Що показано на полотні: лінійки, сітка, напрямні, прив'язка."""
    return pf.load_view(QSettings())


def store_view(view: pf.ViewOptions) -> None:
    settings = QSettings()
    pf.save_view(view, settings)
    settings.sync()
