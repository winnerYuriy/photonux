"""QT_TRANSLATE_NOOP з типом для перевірки (mypy).

У PySide6 QT_TRANSLATE_NOOP описано як функцію, що повертає object, тож
кожен текст, позначений нею, для mypy був «не рядком». Ця функція робить
те саме (повертає текст без змін), але з типом str. lupdate знаходить
виклики за назвою, тож переклади від заміни імпорту не змінюються.
"""

from __future__ import annotations

import re

_MARKER = re.compile(r"%(\d+)")


def QT_TRANSLATE_NOOP(context: str, text: str) -> str:  # noqa: N802 — назва як у Qt
    """Позначити текст для перекладу в контексті context; переклад — пізніше."""
    return text


def fill(text: str, *args: object) -> str:
    """Підставити args замість %1, %2… за один прохід, як QString::arg у Qt.

    Ланцюжок .replace("%1", a).replace("%2", b) підмінив би «%2» усередині
    самого a (наприклад, у назві файлу). Тут кожна позначка заміняється лише
    один раз, а позначки без значення лишаються як є.
    """
    values = [str(a) for a in args]

    def repl(match: re.Match[str]) -> str:
        index = int(match.group(1)) - 1
        return values[index] if 0 <= index < len(values) else match.group(0)

    return _MARKER.sub(repl, text)
