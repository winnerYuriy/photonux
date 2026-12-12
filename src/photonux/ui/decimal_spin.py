"""Поле для дробових чисел, у якому кома й крапка означають одне й те саме."""

from __future__ import annotations

from PySide6.QtWidgets import QDoubleSpinBox


class DecimalSpinBox(QDoubleSpinBox):
    """QDoubleSpinBox, що приймає «20,5» і «20.5» як 20,5 за будь-якої мови системи.

    Звичайне поле Qt в англійській локалі вважає кому роздільником тисяч
    і перетворює «20,5» на 205. Тут обидва знаки замінюються на десятковий
    роздільник поточної мови, а роздільники тисяч не використовуються.
    """

    def _normalized(self, text: str) -> str:
        # Префікс і суфікс (наприклад, « пікс./дюйм») не чіпаємо — там теж бувають крапки
        prefix, suffix = self.prefix(), self.suffix()
        body = text
        if prefix and body.startswith(prefix):
            body = body[len(prefix):]
        else:
            prefix = ""
        if suffix and body.endswith(suffix):
            body = body[:-len(suffix)]
        else:
            suffix = ""
        point = self.locale().decimalPoint()
        body = body.replace(",", point).replace(".", point)
        return prefix + body + suffix

    def validate(self, text: str, pos: int):
        normalized = self._normalized(text)
        state = super().validate(normalized, pos)
        # PySide повертає або стан, або (стан, текст, позицію)
        if isinstance(state, tuple):
            state = state[0]
        return state, normalized, pos

    def valueFromText(self, text: str) -> float:
        return super().valueFromText(self._normalized(text))
