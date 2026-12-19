"""Палітра «Абзац» («Вікно → Абзац»), як у CS5 (етап 14а).

Угорі — сім кнопок вирівнювання: ліворуч, по центру, праворуч і чотири «за
шириною» (останній рядок ліворуч, по центру, праворуч; повністю). Далі —
відступи ліворуч, праворуч і першого рядка, інтервали перед і після абзацу
(пункти) та прапорець «Перенесення».

Як у CS5, «за шириною» діє лише на абзацний текст: для точкового ці кнопки сірі.
Прапорець «Перенесення» сірий: переносів слів поки немає (план етапу 14,
питання 6 — на потім). Відхилення: останній рядок у «за шириною» по центру,
праворуч і «повністю» поки ставиться ліворуч.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, Signal
from PySide6.QtWidgets import (
    QCheckBox, QGridLayout, QHBoxLayout, QToolButton, QVBoxLayout, QWidget,
)

from photonux.core import text as tx
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.ui.character_panel import NumberField, _labeled, common, points
from photonux.ui.icons import icon
from photonux.ui.type_options import align_look

ALIGN_BUTTONS = (
    (tx.ALIGN_LEFT, "align_text_left", QT_TRANSLATE_NOOP("TypeOptions", "Left align text")),
    (tx.ALIGN_CENTER, "align_text_center", QT_TRANSLATE_NOOP("TypeOptions", "Center text")),
    (tx.ALIGN_RIGHT, "align_text_right", QT_TRANSLATE_NOOP("TypeOptions", "Right align text")),
    (tx.JUSTIFY_LEFT, "justify_left",
     QT_TRANSLATE_NOOP("ParagraphPanel", "Justify last left")),
    (tx.JUSTIFY_CENTER, "justify_center",
     QT_TRANSLATE_NOOP("ParagraphPanel", "Justify last centered")),
    (tx.JUSTIFY_RIGHT, "justify_right",
     QT_TRANSLATE_NOOP("ParagraphPanel", "Justify last right")),
    (tx.JUSTIFY_ALL, "justify_all", QT_TRANSLATE_NOOP("ParagraphPanel", "Justify all")),
)
JUSTIFY = (tx.JUSTIFY_LEFT, tx.JUSTIFY_CENTER, tx.JUSTIFY_RIGHT, tx.JUSTIFY_ALL)
# Підказки для вертикального тексту (етап 14б): кнопки ті самі, значки повернуті
VERTICAL_TITLES = {
    tx.ALIGN_LEFT: QT_TRANSLATE_NOOP("TypeOptions", "Top align text"),
    tx.ALIGN_CENTER: QT_TRANSLATE_NOOP("TypeOptions", "Center text"),
    tx.ALIGN_RIGHT: QT_TRANSLATE_NOOP("TypeOptions", "Bottom align text"),
    tx.JUSTIFY_LEFT: QT_TRANSLATE_NOOP("ParagraphPanel", "Justify last top"),
    tx.JUSTIFY_CENTER: QT_TRANSLATE_NOOP("ParagraphPanel", "Justify last centered"),
    tx.JUSTIFY_RIGHT: QT_TRANSLATE_NOOP("ParagraphPanel", "Justify last bottom"),
    tx.JUSTIFY_ALL: QT_TRANSLATE_NOOP("ParagraphPanel", "Justify all"),
}


class ParagraphPanel(QWidget):
    """Поля стилю абзацу. changed("paragraph", зміни)."""

    changed = Signal(str, dict)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = None           # функція вікна → TypeState
        self._vertical = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        row = QHBoxLayout()
        row.setSpacing(1)
        self.align_buttons: dict[str, QToolButton] = {}
        for key, name, tip in ALIGN_BUTTONS:
            button = QToolButton(self)
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setIcon(icon(name))
            context = "TypeOptions" if key in (tx.ALIGN_LEFT, tx.ALIGN_CENTER,
                                               tx.ALIGN_RIGHT) else "ParagraphPanel"
            button.setToolTip(QCoreApplication.translate(context, tip))
            button.clicked.connect(lambda _c=False, k=key: self._emit(alignment=k))
            row.addWidget(button)
            self.align_buttons[key] = button
        row.addStretch(1)
        layout.addLayout(row)

        grid = QGridLayout()
        self.fields: dict[str, NumberField] = {}
        for name, mark, tip, place in (
            ("indent_left", "→|", self.tr("Indent left margin"), (0, 0)),
            ("indent_right", "|←", self.tr("Indent right margin"), (0, 1)),
            ("indent_first", "→¶", self.tr("Indent first line"), (1, 0)),
            ("space_before", "¶↑", self.tr("Add space before paragraph"), (2, 0)),
            ("space_after", "¶↓", self.tr("Add space after paragraph"), (2, 1)),
        ):
            field = NumberField(points(), self)
            field.edited.connect(lambda v, n=name: self._emit(**{n: v}))
            grid.addLayout(_labeled(mark, tip, field), *place)
            self.fields[name] = field
        layout.addLayout(grid)
        self.hyphenate = QCheckBox(self.tr("Hyphenate"), self)
        self.hyphenate.setEnabled(False)     # переносів поки немає (питання 6 плану)
        layout.addWidget(self.hyphenate)
        layout.addStretch(1)

    def _emit(self, **changes) -> None:
        self.changed.emit("paragraph", changes)

    def refresh(self) -> None:
        if self.state is None:
            return
        state = self.state()
        paragraphs = state.paragraphs
        vertical = state.orientation == tx.VERTICAL
        if vertical != self._vertical:
            self._vertical = vertical
            for key, name, tip in ALIGN_BUTTONS:
                context = "TypeOptions" if key in (tx.ALIGN_LEFT, tx.ALIGN_CENTER,
                                                   tx.ALIGN_RIGHT) else "ParagraphPanel"
                look = align_look(key, name, vertical, {key: tip}, VERTICAL_TITLES, context)
                if vertical and key in JUSTIFY:
                    look = (look[0], QCoreApplication.translate("ParagraphPanel",
                                                                VERTICAL_TITLES[key]))
                self.align_buttons[key].setIcon(look[0])
                self.align_buttons[key].setToolTip(look[1])
        alignment = common(p.alignment for p in paragraphs)
        for key, button in self.align_buttons.items():
            button.blockSignals(True)
            button.setChecked(key == alignment)
            button.blockSignals(False)
            if key in JUSTIFY:
                button.setEnabled(state.kind != tx.POINT)
        for name, field in self.fields.items():
            field.set_value(common(getattr(p, name) for p in paragraphs))
        self.hyphenate.setChecked(common(p.hyphenate for p in paragraphs) is True)
