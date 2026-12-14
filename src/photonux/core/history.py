"""Історія змін документа (палітра «Історія»).

Перший рядок — знімок стану при відкритті/створенні (повна копія),
далі — кроки (дії). Зберігається не більше limit кроків; найстаріші
відкидаються, але знімок лишається, тож до початкового стану можна
повернутися завжди.
"""

from __future__ import annotations

from typing import Callable


from photonux.core.commands import Command
from photonux.core.document import Document

DEFAULT_LIMIT = 20  # як у CS5 за замовчуванням


class History:
    def __init__(self, doc: Document, snapshot_name: str, limit: int = DEFAULT_LIMIT) -> None:
        self.doc = doc
        self.snapshot_name = snapshot_name
        self.limit = limit
        self.steps: list[Command] = []
        # position: 0 — стан знімка, N — після N-го кроку
        self.position = 0
        self._snapshot = self._copy_state()
        # Стан перед першим збереженим кроком (змінюється, коли старі кроки відкидаються)
        self._base = None
        self._saved_position: int | None = 0
        self._toggled = False
        self._listeners: list[Callable[[], None]] = []
        # Викликаються перед кожною зміною історії (палітра «Коригування» дописує
        # незбережені зміни коригувального шару окремим кроком)
        self._before: list[Callable[[], None]] = []

    # --- підписка ---------------------------------------------------------

    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def add_before_change(self, callback: Callable[[], None]) -> None:
        self._before.append(callback)

    def remove_before_change(self, callback: Callable[[], None]) -> None:
        if callback in self._before:
            self._before.remove(callback)

    def _flush(self) -> None:
        for callback in list(self._before):
            callback()

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()

    # --- копії стану ------------------------------------------------------

    def _copy_state(self) -> tuple:
        doc = self.doc
        quick = doc.quick_mask.copy() if doc.quick_mask is not None else None
        return ([layer.copy(sparse=True) for layer in doc.layers], doc.width, doc.height, doc.active,
                doc.selection, quick, (doc.global_angle, doc.global_altitude))

    def _restore(self, state) -> None:
        self._put_state(self.doc, state)

    @staticmethod
    def _put_state(doc: Document, state) -> None:
        """Записати в документ копію збереженого стану."""
        layers, w, h, active, selection, quick = state[:6]
        if len(state) > 6:
            doc.global_angle, doc.global_altitude = state[6]
        doc.layers = [layer.copy(sparse=True) for layer in layers]
        doc.quick_mask = quick.copy() if quick is not None else None
        doc.width, doc.height = w, h
        doc.active = active
        doc.selection = selection  # виділення не змінюється на місці, копія не потрібна
        doc.clamp_active()

    # --- основні дії ------------------------------------------------------

    def push(self, command: Command) -> None:
        """Виконати дію й додати її в історію."""
        self._flush()
        command.do(self.doc)
        if self._saved_position is not None and self._saved_position > self.position:
            self._saved_position = None  # збережений стан більше недосяжний
        del self.steps[self.position:]
        self.steps.append(command)
        self.position += 1
        if len(self.steps) > self.limit:
            self._drop_oldest()
        self._toggled = False
        self._notify()

    def _drop_oldest(self) -> None:
        """Відкинути найстаріший крок, запам'ятавши стан після нього («база»)."""
        oldest = self.steps.pop(0)
        temp = Document("", 0, 0)
        self._put_state(temp, self._base if self._base is not None else self._snapshot)
        oldest.do(temp)
        self._base = (temp.layers, temp.width, temp.height, temp.active, temp.selection,
                      temp.quick_mask, (temp.global_angle, temp.global_altitude))
        self.position -= 1
        if self._saved_position is not None:
            self._saved_position = self._saved_position - 1 if self._saved_position > 0 else None

    def can_undo(self) -> bool:
        return self.position > 0

    def can_redo(self) -> bool:
        return self.position < len(self.steps)

    @property
    def toggled(self) -> bool:
        """Останнім був Ctrl+Z, що скасував крок: наступний Ctrl+Z його поверне."""
        return self._toggled

    def undo(self) -> None:
        """Крок назад (Alt+Ctrl+Z)."""
        self._flush()
        self._toggled = False
        self._step_back()
        self._notify()

    def redo(self) -> None:
        """Крок вперед (Shift+Ctrl+Z)."""
        self._flush()
        self._toggled = False
        self._step_forward()
        self._notify()

    def toggle_undo(self) -> None:
        """Ctrl+Z як у CS5: скасувати останню дію, повторне натискання — повернути."""
        self._flush()
        if self._toggled and self.can_redo():
            self._step_forward()
            self._toggled = False
        elif self.can_undo():
            self._step_back()
            self._toggled = True
        self._notify()

    def _step_back(self) -> None:
        if not self.can_undo():
            return
        if self.position == 1 and self._base is not None:
            # Крок перед першим уже відкинуто — повертаємося до знімка
            self._restore(self._snapshot)
        else:
            self.steps[self.position - 1].undo(self.doc)
        self.position -= 1

    def _step_forward(self) -> None:
        if not self.can_redo():
            return
        if self.position == 0 and self._base is not None:
            # Зі знімка до першого кроку: база + перший крок
            self._restore(self._base)
        self.steps[self.position].do(self.doc)
        self.position += 1

    def jump_to(self, position: int) -> None:
        """Клік по рядку палітри «Історія»."""
        self._flush()
        position = max(0, min(position, len(self.steps)))
        if position == 0:
            self._restore(self._snapshot)
            self.position = 0
        while self.position > position:
            self._step_back()
        while self.position < position:
            self._step_forward()
        self._toggled = False
        self._notify()

    # --- збереження та інформація -----------------------------------------

    @property
    def dirty(self) -> bool:
        return self._saved_position != self.position

    def mark_saved(self) -> None:
        self._saved_position = self.position
        self._notify()

    def mark_unsaved(self) -> None:
        """Документ ніде не збережено в теперішньому стані (відновлений після збою)."""
        self._saved_position = None
        self._notify()

    def names(self) -> list[str]:
        """Рядки палітри «Історія» (перекладені)."""
        return [self.snapshot_name] + [
            step.title() for step in self.steps
        ]

    def steps_memory_bytes(self) -> int:
        return sum(step.memory_bytes() for step in self.steps)
