"""QT_TRANSLATE_NOOP з типом для перевірки (mypy).

У PySide6 QT_TRANSLATE_NOOP описано як функцію, що повертає object, тож
кожен текст, позначений нею, для mypy був «не рядком». Ця функція робить
те саме (повертає текст без змін), але з типом str. lupdate знаходить
виклики за назвою, тож переклади від заміни імпорту не змінюються.
"""

from __future__ import annotations


def QT_TRANSLATE_NOOP(context: str, text: str) -> str:  # noqa: N802 — назва як у Qt
    """Позначити текст для перекладу в контексті context; переклад — пізніше."""
    return text
