"""Зразки кольорів (палітра «Зразки») — без інтерфейсу.

Як у CS5: список іменованих кольорів, які можна додавати, перейменовувати,
видаляти, відновлювати до стандартного набору, зберігати у файл і
завантажувати з файлу (додати до наявних або замінити їх).

Стандартний набір — власний (не набір Adobe): чисті кольори RGB, сірі
від білого до чорного й 12 відтінків кола кольорів у п'яти варіантах.
Файл зразків — JSON: {"format": "photonux-swatches", "version": 1,
"swatches": [{"name": ..., "rgb": [r, g, b]}, ...]}.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.color_models import hsb_to_rgb

RGB = tuple[int, int, int]
FILE_FORMAT = "photonux-swatches"

# Назви стандартних зразків (контекст "Swatches" для перекладу)
_PRIMARY = [
    (QT_TRANSLATE_NOOP("Swatches", "RGB Red"), (255, 0, 0)),
    (QT_TRANSLATE_NOOP("Swatches", "RGB Yellow"), (255, 255, 0)),
    (QT_TRANSLATE_NOOP("Swatches", "RGB Green"), (0, 255, 0)),
    (QT_TRANSLATE_NOOP("Swatches", "RGB Cyan"), (0, 255, 255)),
    (QT_TRANSLATE_NOOP("Swatches", "RGB Blue"), (0, 0, 255)),
    (QT_TRANSLATE_NOOP("Swatches", "RGB Magenta"), (255, 0, 255)),
]
_GRAYS = [
    QT_TRANSLATE_NOOP("Swatches", "White"),
    QT_TRANSLATE_NOOP("Swatches", "10% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "20% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "30% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "40% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "50% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "60% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "70% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "80% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "90% Gray"),
    QT_TRANSLATE_NOOP("Swatches", "Black"),
]
# Варіанти відтінку: (насиченість %, яскравість %) і назви 12 відтінків у кожному
_VARIANTS = [
    ((100, 100), [
        QT_TRANSLATE_NOOP("Swatches", "Pure Red"), QT_TRANSLATE_NOOP("Swatches", "Pure Orange"),
        QT_TRANSLATE_NOOP("Swatches", "Pure Yellow"),
        QT_TRANSLATE_NOOP("Swatches", "Pure Yellow Green"),
        QT_TRANSLATE_NOOP("Swatches", "Pure Green"),
        QT_TRANSLATE_NOOP("Swatches", "Pure Spring Green"),
        QT_TRANSLATE_NOOP("Swatches", "Pure Cyan"), QT_TRANSLATE_NOOP("Swatches", "Pure Azure"),
        QT_TRANSLATE_NOOP("Swatches", "Pure Blue"), QT_TRANSLATE_NOOP("Swatches", "Pure Violet"),
        QT_TRANSLATE_NOOP("Swatches", "Pure Magenta"), QT_TRANSLATE_NOOP("Swatches", "Pure Rose"),
    ]),
    ((50, 100), [
        QT_TRANSLATE_NOOP("Swatches", "Light Red"), QT_TRANSLATE_NOOP("Swatches", "Light Orange"),
        QT_TRANSLATE_NOOP("Swatches", "Light Yellow"),
        QT_TRANSLATE_NOOP("Swatches", "Light Yellow Green"),
        QT_TRANSLATE_NOOP("Swatches", "Light Green"),
        QT_TRANSLATE_NOOP("Swatches", "Light Spring Green"),
        QT_TRANSLATE_NOOP("Swatches", "Light Cyan"), QT_TRANSLATE_NOOP("Swatches", "Light Azure"),
        QT_TRANSLATE_NOOP("Swatches", "Light Blue"),
        QT_TRANSLATE_NOOP("Swatches", "Light Violet"),
        QT_TRANSLATE_NOOP("Swatches", "Light Magenta"),
        QT_TRANSLATE_NOOP("Swatches", "Light Rose"),
    ]),
    ((100, 65), [
        QT_TRANSLATE_NOOP("Swatches", "Dark Red"), QT_TRANSLATE_NOOP("Swatches", "Dark Orange"),
        QT_TRANSLATE_NOOP("Swatches", "Dark Yellow"),
        QT_TRANSLATE_NOOP("Swatches", "Dark Yellow Green"),
        QT_TRANSLATE_NOOP("Swatches", "Dark Green"),
        QT_TRANSLATE_NOOP("Swatches", "Dark Spring Green"),
        QT_TRANSLATE_NOOP("Swatches", "Dark Cyan"), QT_TRANSLATE_NOOP("Swatches", "Dark Azure"),
        QT_TRANSLATE_NOOP("Swatches", "Dark Blue"), QT_TRANSLATE_NOOP("Swatches", "Dark Violet"),
        QT_TRANSLATE_NOOP("Swatches", "Dark Magenta"), QT_TRANSLATE_NOOP("Swatches", "Dark Rose"),
    ]),
    ((100, 35), [
        QT_TRANSLATE_NOOP("Swatches", "Darker Red"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Orange"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Yellow"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Yellow Green"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Green"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Spring Green"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Cyan"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Azure"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Blue"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Violet"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Magenta"),
        QT_TRANSLATE_NOOP("Swatches", "Darker Rose"),
    ]),
    ((25, 90), [
        QT_TRANSLATE_NOOP("Swatches", "Pastel Red"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Orange"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Yellow"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Yellow Green"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Green"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Spring Green"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Cyan"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Azure"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Blue"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Violet"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Magenta"),
        QT_TRANSLATE_NOOP("Swatches", "Pastel Rose"),
    ]),
]


@dataclass(frozen=True)
class Swatch:
    name: str
    rgb: RGB


def default_swatches() -> list[Swatch]:
    """Стандартний набір (назви англійською — інтерфейс перекладає їх сам)."""
    result = [Swatch(name, rgb) for name, rgb in _PRIMARY]
    for i, name in enumerate(_GRAYS):
        level = round(255 * (1 - i / 10))
        result.append(Swatch(name, (level, level, level)))
    for (sat, bright), names in _VARIANTS:
        for i, name in enumerate(names):
            rgb = hsb_to_rgb((i * 30.0, float(sat), float(bright)))
            result.append(Swatch(name, tuple(int(round(c)) for c in rgb)))
    return result


class SwatchList:
    """Список зразків палітри «Зразки»."""

    def __init__(self, swatches: list[Swatch] | None = None) -> None:
        self.swatches: list[Swatch] = list(default_swatches() if swatches is None else swatches)
        self._listeners: list[Callable[[], None]] = []
        self._counter = 0  # для назв «Зразок 1», «Зразок 2»…

    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def _notify(self) -> None:
        for callback in self._listeners:
            callback()

    def __len__(self) -> int:
        return len(self.swatches)

    def __getitem__(self, index: int) -> Swatch:
        return self.swatches[index]

    def next_number(self) -> int:
        """Номер для назви нового зразка («Зразок N»), як у CS5 — по черзі."""
        self._counter += 1
        return self._counter

    def add(self, name: str, rgb: RGB) -> None:
        self.swatches.append(Swatch(name, tuple(int(c) for c in rgb)))
        self._notify()

    def remove(self, index: int) -> None:
        del self.swatches[index]
        self._notify()

    def rename(self, index: int, name: str) -> None:
        self.swatches[index] = Swatch(name, self.swatches[index].rgb)
        self._notify()

    def reset(self, append: bool = False) -> None:
        """«Відновити зразки»: стандартний набір замість наявних (або додати в кінець)."""
        self.swatches = (self.swatches if append else []) + default_swatches()
        self._notify()

    def replace_all(self, swatches: list[Swatch], append: bool = False) -> None:
        self.swatches = (self.swatches if append else []) + list(swatches)
        self._notify()

    # --- файли ---------------------------------------------------------------

    def to_json(self) -> str:
        return json.dumps({"format": FILE_FORMAT, "version": 1,
                           "swatches": [{"name": s.name, "rgb": list(s.rgb)}
                                        for s in self.swatches]}, ensure_ascii=False)

    def save(self, path: str | Path) -> None:
        from photonux.io.atomic import atomic_write   # тут: io імпортує ядро

        with atomic_write(Path(path)) as tmp:
            tmp.write_text(self.to_json(), encoding="utf-8")


def parse_swatches(text: str) -> list[Swatch]:
    """Зразки з тексту файлу. ValueError — це не файл зразків."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("not a swatches file") from exc
    if not isinstance(data, dict) or data.get("format") != FILE_FORMAT:
        raise ValueError("not a swatches file")
    result = []
    for item in data.get("swatches", []):
        r, g, b = (min(255, max(0, int(c))) for c in item["rgb"])
        result.append(Swatch(str(item.get("name", "")), (r, g, b)))
    return result


def load_swatches(path: str | Path) -> list[Swatch]:
    return parse_swatches(Path(path).read_text(encoding="utf-8"))
