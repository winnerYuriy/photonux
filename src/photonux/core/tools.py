"""Інструменти редактора та їхні гарячі клавіші.

Тут немає жодного інтерфейсу: лише список інструментів, групи
й правила вибору. Завдяки цьому логіку легко перевіряти тестами.

Порядок груп і клавіші відповідають класичній панелі інструментів
(див. docs/SHORTCUTS.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from photonux.core.i18n import QT_TRANSLATE_NOOP


@dataclass(frozen=True)
class Tool:
    """Один інструмент.

    id    — внутрішня назва (також ім'я файлу іконки);
    name  — назва для людини (англійською, перекладається в інтерфейсі);
    key   — гаряча клавіша групи;
    enabled — False для інструмента, якого ще немає (у списку групи сірий).
    """

    id: str
    name: str
    key: str
    enabled: bool = True


@dataclass
class ToolGroup:
    """Група інструментів під однією кнопкою (як прямокутне й овальне виділення).

    active — інструмент, який був обраний у групі останнім.
    """

    tools: list[Tool]
    active: int = 0

    @property
    def key(self) -> str:
        return self.tools[0].key

    @property
    def current(self) -> Tool:
        return self.tools[self.active]


# Контекст перекладу для назв інструментів.
TR_CONTEXT = "Tools"


def _default_groups() -> list[ToolGroup]:
    """Інструменти першої версії у класичному порядку."""

    def t(id_: str, name: str, key: str, enabled: bool = True) -> Tool:
        return Tool(id_, name, key, enabled)

    return [
        ToolGroup([t("move", QT_TRANSLATE_NOOP("Tools", "Move Tool"), "V")]),
        ToolGroup([
            t("rect_marquee", QT_TRANSLATE_NOOP("Tools", "Rectangular Marquee Tool"), "M"),
            t("elliptical_marquee", QT_TRANSLATE_NOOP("Tools", "Elliptical Marquee Tool"), "M"),
        ]),
        ToolGroup([
            t("lasso", QT_TRANSLATE_NOOP("Tools", "Lasso Tool"), "L"),
            t("polygonal_lasso", QT_TRANSLATE_NOOP("Tools", "Polygonal Lasso Tool"), "L"),
        ]),
        # «Швидке виділення» поки сіре, тож за замовчуванням обрано паличку
        ToolGroup([
            t("quick_selection", QT_TRANSLATE_NOOP("Tools", "Quick Selection Tool"), "W",
              enabled=False),
            t("magic_wand", QT_TRANSLATE_NOOP("Tools", "Magic Wand Tool"), "W"),
        ], active=1),
        ToolGroup([t("crop", QT_TRANSLATE_NOOP("Tools", "Crop Tool"), "C")]),
        ToolGroup([t("eyedropper", QT_TRANSLATE_NOOP("Tools", "Eyedropper Tool"), "I")]),
        ToolGroup([
            t("spot_healing", QT_TRANSLATE_NOOP("Tools", "Spot Healing Brush Tool"), "J"),
            t("healing_brush", QT_TRANSLATE_NOOP("Tools", "Healing Brush Tool"), "J"),
            t("patch", QT_TRANSLATE_NOOP("Tools", "Patch Tool"), "J"),
            t("red_eye", QT_TRANSLATE_NOOP("Tools", "Red Eye Tool"), "J"),
        ]),
        ToolGroup([
            t("brush", QT_TRANSLATE_NOOP("Tools", "Brush Tool"), "B"),
            t("pencil", QT_TRANSLATE_NOOP("Tools", "Pencil Tool"), "B"),
        ]),
        ToolGroup([
            t("clone_stamp", QT_TRANSLATE_NOOP("Tools", "Clone Stamp Tool"), "S"),
            t("pattern_stamp", QT_TRANSLATE_NOOP("Tools", "Pattern Stamp Tool"), "S"),
        ]),
        ToolGroup([t("eraser", QT_TRANSLATE_NOOP("Tools", "Eraser Tool"), "E")]),
        ToolGroup([
            t("gradient", QT_TRANSLATE_NOOP("Tools", "Gradient Tool"), "G"),
            t("paint_bucket", QT_TRANSLATE_NOOP("Tools", "Paint Bucket Tool"), "G"),
        ]),
        # Група розмиття: у CS5 без клавіші (R — «Поворот вигляду»)
        ToolGroup([
            t("blur", QT_TRANSLATE_NOOP("Tools", "Blur Tool"), ""),
            t("sharpen", QT_TRANSLATE_NOOP("Tools", "Sharpen Tool"), ""),
            t("smudge", QT_TRANSLATE_NOOP("Tools", "Smudge Tool"), ""),
        ]),
        ToolGroup([
            t("dodge", QT_TRANSLATE_NOOP("Tools", "Dodge Tool"), "O"),
            t("burn", QT_TRANSLATE_NOOP("Tools", "Burn Tool"), "O"),
            t("sponge", QT_TRANSLATE_NOOP("Tools", "Sponge Tool"), "O"),
        ]),
        # Група T (етап 14). Вертикальний текст і текст-маски — етап 14б (поки сірі)
        ToolGroup([
            t("type_horizontal", QT_TRANSLATE_NOOP("Tools", "Horizontal Type Tool"), "T"),
            t("type_vertical", QT_TRANSLATE_NOOP("Tools", "Vertical Type Tool"), "T", False),
            t("type_mask_horizontal", QT_TRANSLATE_NOOP("Tools", "Horizontal Type Mask Tool"),
              "T", False),
            t("type_mask_vertical", QT_TRANSLATE_NOOP("Tools", "Vertical Type Mask Tool"),
              "T", False),
        ]),
        ToolGroup([t("hand", QT_TRANSLATE_NOOP("Tools", "Hand Tool"), "H")]),
        ToolGroup([t("zoom", QT_TRANSLATE_NOOP("Tools", "Zoom Tool"), "Z")]),
    ]


@dataclass
class ToolBox:
    """Набір інструментів і поточний вибір."""

    groups: list[ToolGroup] = field(default_factory=_default_groups)
    _current_group: int = 0
    # «Shift для перемикання інструментів» (Налаштування → Основні, як у CS5).
    # Вимкнено — повторне натискання тієї самої клавіші перемикає інструмент у групі.
    shift_switch: bool = True
    _listeners: list[Callable[[Tool], None]] = field(default_factory=list)

    @property
    def current(self) -> Tool:
        return self.groups[self._current_group].current

    def add_listener(self, callback: Callable[[Tool], None]) -> None:
        """Підписатися на зміну інструмента."""
        self._listeners.append(callback)

    def find(self, tool_id: str) -> tuple[int, int]:
        """Повертає (номер групи, номер у групі) для інструмента."""
        for g, group in enumerate(self.groups):
            for i, tool in enumerate(group.tools):
                if tool.id == tool_id:
                    return g, i
        raise KeyError(tool_id)

    def select(self, tool_id: str) -> None:
        """Обрати інструмент за його id."""
        g, i = self.find(tool_id)
        if not self.groups[g].tools[i].enabled:
            return
        self._set(g, i)

    def handle_key(self, key: str, shift: bool = False) -> bool:
        """Обробити гарячу клавішу.

        Клавіша без Shift обирає групу (останній використаний у ній інструмент),
        з Shift — перемикає на наступний інструмент у групі. Якщо shift_switch
        вимкнено, наступний інструмент дає й сама клавіша, коли група вже вибрана.
        Повертає True, якщо клавіша належить якійсь групі.
        """
        key = key.upper()
        if not key:
            return False   # група без клавіші (як розмиття в CS5)
        for g, group in enumerate(self.groups):
            if group.key != key:
                continue
            index = group.active
            cycle = shift or not self.shift_switch
            if cycle and g == self._current_group:
                # наступний доступний інструмент групи (сірі пропускаються)
                for step in range(1, len(group.tools) + 1):
                    index = (group.active + step) % len(group.tools)
                    if group.tools[index].enabled:
                        break
            self._set(g, index)
            return True
        return False

    def _set(self, group_index: int, tool_index: int) -> None:
        before = self.current
        self._current_group = group_index
        self.groups[group_index].active = tool_index
        if self.current != before:
            for callback in self._listeners:
                callback(self.current)
