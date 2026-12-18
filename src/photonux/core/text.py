"""Текст (етап 14): опис текстового шару, як у CS5.

Текстовий шар не має власних пікселів, які можна малювати. Його вміст —
опис (TextContent): сам текст, стилі символів («Символ») відрізками, стилі
абзаців («Абзац»), вид тексту (точковий чи абзацний), рамка й матриця
трансформування. Пікселі рахує core.text_layout, як для шару-заливки.

Цей модуль — лише дані, без Qt-GUI: його читають PNX і PSD, команди
«Історії» й палітри. Абзаци розділяє "\\n" (у PSD це "\\r", перетворює I/O).

Геометрія (погоджено 2026-12-18, план етапу 14, питання 3): положення тексту —
матриця (xx, xy, yx, yy, tx, ty) у координатах документа, як у блоці TySh
PSD. (tx, ty) може бути від'ємним або за межами полотна: опис нічого не
обрізає. Для точкового тексту (tx, ty) — початок базової лінії першого рядка
(місце кліку), для абзацного — лівий верхній кут рамки.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, fields, replace

# Вид тексту
POINT = "point"          # клік: рядок без меж
PARAGRAPH = "paragraph"  # перетягування: рамка з переносом рядків
KINDS = (POINT, PARAGRAPH)

# Орієнтація (вертикальна — етап 14б)
HORIZONTAL = "horizontal"
VERTICAL = "vertical"
ORIENTATIONS = (HORIZONTAL, VERTICAL)

# Метод згладжування (панель параметрів, «Шар → Текст»), як у CS5
ANTIALIAS_NONE = "none"
ANTIALIAS_SHARP = "sharp"
ANTIALIAS_CRISP = "crisp"
ANTIALIAS_STRONG = "strong"
ANTIALIAS_SMOOTH = "smooth"
ANTIALIAS = (ANTIALIAS_NONE, ANTIALIAS_SHARP, ANTIALIAS_CRISP, ANTIALIAS_STRONG,
             ANTIALIAS_SMOOTH)

# Вирівнювання абзацу: сім кнопок палітри «Абзац»
ALIGN_LEFT = "left"
ALIGN_CENTER = "center"
ALIGN_RIGHT = "right"
JUSTIFY_LEFT = "justify_left"      # за шириною, останній рядок ліворуч
JUSTIFY_CENTER = "justify_center"  # за шириною, останній рядок по центру
JUSTIFY_RIGHT = "justify_right"    # за шириною, останній рядок праворуч
JUSTIFY_ALL = "justify_all"        # повне вирівнювання
ALIGNMENTS = (ALIGN_LEFT, ALIGN_CENTER, ALIGN_RIGHT, JUSTIFY_LEFT, JUSTIFY_CENTER,
              JUSTIFY_RIGHT, JUSTIFY_ALL)

# Кернінг: «Метричний», «Оптичний» або число (1/1000 em)
KERN_METRICS = "metrics"
KERN_OPTICAL = "optical"

# Положення символу (кнопки «Верхній індекс» / «Нижній індекс»)
POSITION_NORMAL = "normal"
POSITION_SUPER = "superscript"
POSITION_SUB = "subscript"
POSITIONS = (POSITION_NORMAL, POSITION_SUPER, POSITION_SUB)

# Межі полів, як у CS5. Кегль, інтерліньяж, зсув базової лінії, відступи — пункти;
# кернінг і трекінг — 1/1000 em; масштаби — відсотки.
SIZE_MIN, SIZE_MAX = 0.01, 1296.0
LEADING_MIN, LEADING_MAX = 0.01, 5000.0
TRACKING_MIN, TRACKING_MAX = -1000, 10000
KERNING_MIN, KERNING_MAX = -1000, 10000
SCALE_MIN, SCALE_MAX = 0.0, 1000.0
BASELINE_MIN, BASELINE_MAX = -1296.0, 1296.0
INDENT_MIN, INDENT_MAX = -1296.0, 1296.0
SPACE_MIN, SPACE_MAX = -1296.0, 1296.0

AUTO_LEADING = 1.2  # «Авто» інтерліньяж: 120 % кегля (Абзац → Вирівнювання…)

# Шрифт за замовчуванням. У CS5 — Myriad Pro (шрифт Adobe, його не постачаємо):
# беремо загальну назву без засічок, Qt підставить системний шрифт (відхилення).
DEFAULT_FAMILY = "Noto Sans"
DEFAULT_STYLE = "Regular"
DEFAULT_SIZE = 12.0

# Скільки символів тексту бере назва шару, як у CS5 (далі текст обрізається)
NAME_LENGTH = 30


def _clamp(value: float, low: float, high: float) -> float:
    if not math.isfinite(value):
        raise ValueError(f"not a finite number: {value!r}")
    return min(max(value, low), high)


def _check(value, allowed: tuple, what: str):
    if value not in allowed:
        raise ValueError(f"unknown {what}: {value!r}")
    return value


@dataclass(frozen=True)
class CharStyle:
    """Стиль символів — поля палітри «Символ».

    size — кегль, пт; leading — інтерліньяж, пт (None — «Авто»);
    kerning — KERN_METRICS, KERN_OPTICAL або число 1/1000 em (між цим символом
    і наступним); tracking — 1/1000 em; h_scale, v_scale — масштаб, %;
    baseline_shift — зсув базової лінії, пт; color — (r, g, b);
    faux_bold, faux_italic — синтетичні «Напівжирний» і «Курсив»;
    language — мова (для словників; поки лише зберігається);
    vertical_upright — латиниця у вертикальному тексті стоїть прямо (False — на боці).
    """
    family: str = DEFAULT_FAMILY
    style: str = DEFAULT_STYLE
    size: float = DEFAULT_SIZE
    leading: float | None = None
    kerning: object = KERN_METRICS
    tracking: int = 0
    h_scale: float = 100.0
    v_scale: float = 100.0
    baseline_shift: float = 0.0
    color: tuple = (0, 0, 0)
    faux_bold: bool = False
    faux_italic: bool = False
    all_caps: bool = False
    small_caps: bool = False
    position: str = POSITION_NORMAL
    underline: bool = False
    strikethrough: bool = False
    fractional_widths: bool = True
    no_break: bool = False
    language: str = "uk"
    # Латиниця й цифри у вертикальному тексті: True — стоять прямо одна під одною,
    # False — лежать на боці (повернуті на 90°). Пункт меню «Символу» «Стандартне
    # вертикальне вирівнювання латиниці». За замовчуванням — прямо (погоджено 2026-12-18)
    vertical_upright: bool = True

    def checked(self) -> "CharStyle":
        """Той самий стиль зі значеннями в межах CS5; невідомі ключі — помилка."""
        kerning = self.kerning
        if kerning not in (KERN_METRICS, KERN_OPTICAL):
            if isinstance(kerning, bool) or not isinstance(kerning, (int, float)):
                raise ValueError(f"unknown kerning: {kerning!r}")
            kerning = int(round(_clamp(kerning, KERNING_MIN, KERNING_MAX)))
        color = tuple(int(c) for c in self.color)
        if len(color) != 3 or not all(0 <= c <= 255 for c in color):
            raise ValueError(f"bad color: {self.color!r}")
        return replace(
            self,
            family=str(self.family) or DEFAULT_FAMILY,
            style=str(self.style),
            size=_clamp(float(self.size), SIZE_MIN, SIZE_MAX),
            leading=(None if self.leading is None
                     else _clamp(float(self.leading), LEADING_MIN, LEADING_MAX)),
            kerning=kerning,
            tracking=int(round(_clamp(self.tracking, TRACKING_MIN, TRACKING_MAX))),
            h_scale=_clamp(float(self.h_scale), SCALE_MIN, SCALE_MAX),
            v_scale=_clamp(float(self.v_scale), SCALE_MIN, SCALE_MAX),
            baseline_shift=_clamp(float(self.baseline_shift), BASELINE_MIN, BASELINE_MAX),
            color=color,
            position=_check(self.position, POSITIONS, "position"),
        )

    def to_dict(self) -> dict:
        """Лише поля, що відрізняються від типових (коротший document.json)."""
        default = CharStyle()
        out = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if value != getattr(default, f.name):
                out[f.name] = list(value) if isinstance(value, tuple) else value
        return out

    @classmethod
    def from_dict(cls, data: dict) -> "CharStyle":
        known = {f.name for f in fields(cls)}
        values = {key: value for key, value in data.items() if key in known}
        if "color" in values:
            values["color"] = tuple(values["color"])
        return cls(**values).checked()


@dataclass(frozen=True)
class ParagraphStyle:
    """Стиль абзацу — поля палітри «Абзац» (відступи й інтервали — пункти).

    hyphenate — прапорець «Перенесення»: зберігається, але поки нічого не
    переносить (план етапу 14, питання 6 — на потім).
    word_spacing, letter_spacing — «Вирівнювання…»: (мінімум, бажаний, максимум), %.
    """
    alignment: str = ALIGN_LEFT
    indent_left: float = 0.0
    indent_right: float = 0.0
    indent_first: float = 0.0
    space_before: float = 0.0
    space_after: float = 0.0
    hyphenate: bool = True
    hanging_punctuation: bool = False
    word_spacing: tuple = (80.0, 100.0, 133.0)
    letter_spacing: tuple = (0.0, 0.0, 0.0)
    auto_leading: float = AUTO_LEADING

    def checked(self) -> "ParagraphStyle":
        return replace(
            self,
            alignment=_check(self.alignment, ALIGNMENTS, "alignment"),
            indent_left=_clamp(float(self.indent_left), INDENT_MIN, INDENT_MAX),
            indent_right=_clamp(float(self.indent_right), INDENT_MIN, INDENT_MAX),
            indent_first=_clamp(float(self.indent_first), INDENT_MIN, INDENT_MAX),
            space_before=_clamp(float(self.space_before), SPACE_MIN, SPACE_MAX),
            space_after=_clamp(float(self.space_after), SPACE_MIN, SPACE_MAX),
            word_spacing=tuple(float(v) for v in self.word_spacing),
            letter_spacing=tuple(float(v) for v in self.letter_spacing),
            auto_leading=_clamp(float(self.auto_leading), 0.0, 5.0),
        )

    def to_dict(self) -> dict:
        default = ParagraphStyle()
        out = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if value != getattr(default, f.name):
                out[f.name] = list(value) if isinstance(value, tuple) else value
        return out

    @classmethod
    def from_dict(cls, data: dict) -> "ParagraphStyle":
        known = {f.name for f in fields(cls)}
        values = {key: value for key, value in data.items() if key in known}
        for key in ("word_spacing", "letter_spacing"):
            if key in values:
                values[key] = tuple(values[key])
        return cls(**values).checked()


IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


@dataclass
class TextContent:
    """Опис текстового шару.

    runs       — відрізки стилів символів [(довжина, CharStyle), …]; сума довжин
                 дорівнює len(text). У порожнього тексту — один відрізок довжини 0:
                 він задає стиль, яким друкуватиметься текст;
    paragraphs — стиль кожного абзацу (абзаців на один більше, ніж "\\n" у тексті);
    kind       — POINT чи PARAGRAPH; box — (ширина, висота) рамки абзацного тексту
                 в пікселях документа (до матриці);
    matrix     — (xx, xy, yx, yy, tx, ty): положення й трансформування в документі;
    warp       — деформація (етап 14б), None — немає.
    """
    text: str = ""
    runs: list = field(default_factory=lambda: [(0, CharStyle())])
    paragraphs: list = field(default_factory=lambda: [ParagraphStyle()])
    kind: str = POINT
    box: tuple = (0.0, 0.0)
    orientation: str = HORIZONTAL
    antialias: str = ANTIALIAS_SHARP
    matrix: tuple = IDENTITY
    warp: object = None

    def __post_init__(self) -> None:
        self.validate()

    # --- перевірка ---------------------------------------------------------

    def validate(self) -> None:
        """Перевірити узгодженість (кидає ValueError, нічого не виправляє мовчки)."""
        _check(self.kind, KINDS, "text kind")
        _check(self.orientation, ORIENTATIONS, "orientation")
        _check(self.antialias, ANTIALIAS, "anti-aliasing")
        if not self.runs:
            raise ValueError("text has no style runs")
        if any(length < 0 for length, _ in self.runs):
            raise ValueError("negative run length")
        if sum(length for length, _ in self.runs) != len(self.text):
            raise ValueError("style runs do not cover the text")
        if len(self.paragraphs) != self.text.count("\n") + 1:
            raise ValueError("paragraph styles do not match the text")
        if len(self.matrix) != 6 or not all(math.isfinite(v) for v in self.matrix):
            raise ValueError(f"bad matrix: {self.matrix!r}")
        if len(self.box) != 2 or not all(math.isfinite(v) and v >= 0 for v in self.box):
            raise ValueError(f"bad box: {self.box!r}")
        if self.kind == PARAGRAPH and (self.box[0] <= 0 or self.box[1] <= 0):
            raise ValueError("paragraph text needs a box")

    def copy(self) -> "TextContent":
        """Незалежна копія (стилі незмінні, тож спільні — це безпечно)."""
        return TextContent(self.text, list(self.runs), list(self.paragraphs), self.kind,
                           tuple(self.box), self.orientation, self.antialias,
                           tuple(self.matrix), self.warp)

    # --- стилі символів ----------------------------------------------------

    def style_at(self, pos: int) -> CharStyle:
        """Стиль, яким надрукується символ, вставлений у позицію pos
        (як у CS5 — стиль символу ліворуч, на початку — першого символу)."""
        pos = max(0, min(pos, len(self.text)))
        index = max(pos - 1, 0)          # символ ліворуч (на початку — перший)
        start = 0
        for length, style in self.runs:
            if start <= index < start + length:
                return style
            start += length
        return self.runs[0][1]           # порожній текст: стиль для набору

    def styles_in(self, start: int, end: int) -> list[CharStyle]:
        """Різні стилі в діапазоні [start, end) (для палітри: порожнє поле, якщо їх кілька)."""
        if start >= end:
            return [self.style_at(start)]
        out: list[CharStyle] = []
        pos = 0
        for length, style in self.runs:
            if length and pos < end and pos + length > start and style not in out:
                out.append(style)
            pos += length
        return out

    def char_styles(self) -> list[CharStyle]:
        """Стиль кожного символу окремо."""
        out: list[CharStyle] = []
        for length, style in self.runs:
            out.extend([style] * length)
        return out

    def _set_runs(self, styles: list[CharStyle], empty_style: CharStyle) -> None:
        runs: list = []
        for style in styles:
            if runs and runs[-1][1] == style:
                runs[-1] = (runs[-1][0] + 1, style)
            else:
                runs.append((1, style))
        self.runs = runs or [(0, empty_style)]

    def set_char_style(self, start: int, end: int, **changes) -> None:
        """Змінити поля стилю символів у [start, end). Порожній діапазон змінює
        стиль, яким друкуватиметься текст (у порожнього тексту — єдиний відрізок)."""
        start, end = sorted((max(0, start), min(end, len(self.text))))
        if not self.text:
            self.runs = [(0, replace(self.runs[0][1], **changes).checked())]
            return
        styles = self.char_styles()
        cache: dict = {}
        for i in range(start, end):
            old = styles[i]
            if old not in cache:
                cache[old] = replace(old, **changes).checked()
            styles[i] = cache[old]
        self._set_runs(styles, self.runs[0][1])

    # --- правка тексту -----------------------------------------------------

    def insert(self, pos: int, text: str, style: CharStyle | None = None) -> None:
        """Вставити текст у позицію pos. style — стиль нових символів
        (None — стиль символу ліворуч, як у CS5). Новий абзац бере стиль
        абзацу, в якому його розірвано."""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if not text:
            return
        pos = max(0, min(pos, len(self.text)))
        style = (style or self.style_at(pos)).checked()
        styles = self.char_styles()
        styles[pos:pos] = [style] * len(text)
        index = self.paragraph_index(pos)
        new = text.count("\n")
        self.paragraphs[index + 1:index + 1] = [self.paragraphs[index]] * new
        self.text = self.text[:pos] + text + self.text[pos:]
        self._set_runs(styles, style)
        self.validate()

    def delete(self, start: int, end: int) -> None:
        """Видалити [start, end). Абзаци, що злилися, беруть стиль першого (як у CS5)."""
        start, end = sorted((max(0, start), min(end, len(self.text))))
        if start == end:
            return
        keep = self.style_at(start + 1)   # стиль, яким друкуватиметься на місці видаленого
        first = self.paragraph_index(start)
        removed = self.text.count("\n", start, end)
        del self.paragraphs[first + 1:first + 1 + removed]
        styles = self.char_styles()
        del styles[start:end]
        self.text = self.text[:start] + self.text[end:]
        self._set_runs(styles, keep)
        self.validate()

    def replace_text(self, start: int, end: int, text: str,
                     style: CharStyle | None = None) -> None:
        """Замінити [start, end) на text (набір поверх виділення)."""
        start, end = sorted((start, end))
        style = style or self.style_at(start + 1 if end > start else start)
        self.delete(start, end)
        self.insert(start, text, style)

    # --- абзаци ------------------------------------------------------------

    def paragraph_index(self, pos: int) -> int:
        """Номер абзацу, якому належить позиція pos."""
        return self.text.count("\n", 0, max(0, min(pos, len(self.text))))

    def paragraph_ranges(self) -> list[tuple[int, int]]:
        """Межі абзаців [(початок, кінець без "\\n"), …]."""
        out = []
        start = 0
        for part in self.text.split("\n"):
            out.append((start, start + len(part)))
            start += len(part) + 1
        return out

    def set_paragraph_style(self, start: int, end: int, **changes) -> None:
        """Змінити стиль абзаців, яких торкається [start, end] (як у CS5:
        достатньо, щоб курсор стояв в абзаці)."""
        start, end = sorted((start, end))
        first, last = self.paragraph_index(start), self.paragraph_index(end)
        for i in range(first, last + 1):
            self.paragraphs[i] = replace(self.paragraphs[i], **changes).checked()

    # --- інше --------------------------------------------------------------

    def layer_name(self) -> str:
        """Назва текстового шару з тексту (як у CS5: перші символи, абзаци через пробіл)."""
        name = " ".join(self.text.split())
        return name[:NAME_LENGTH]

    def translated(self, dx: float, dy: float) -> "TextContent":
        """Копія, зсунута на (dx, dy) пікселів документа («Переміщення»)."""
        copy = self.copy()
        xx, xy, yx, yy, tx, ty = self.matrix
        copy.matrix = (xx, xy, yx, yy, tx + dx, ty + dy)
        return copy

    def transformed(self, affine) -> "TextContent":
        """Копія, до якої застосовано перетворення документа affine (3×3:
        точка документа → нова точка документа), наприклад поворот полотна,
        кадрування чи «Вільне трансформування». Текст лишається редагованим."""
        copy = self.copy()
        copy.matrix = _from_array(_matmul(_as_array(affine), matrix_array(self.matrix)))
        return copy

    def scaled_locally(self, factor: float) -> "TextContent":
        """Копія, у якої текст масштабовано навколо власної точки прив'язки
        (зміна роздільної здатності без зміни розміру в пікселях)."""
        copy = self.copy()
        local = [[factor, 0.0, 0.0], [0.0, factor, 0.0], [0.0, 0.0, 1.0]]
        copy.matrix = _from_array(_matmul(matrix_array(self.matrix), local))
        return copy

    def to_dict(self) -> dict:
        """Опис для document.json (PNX)."""
        out = {
            "text": self.text,
            "runs": [[length, style.to_dict()] for length, style in self.runs],
            "paragraphs": [style.to_dict() for style in self.paragraphs],
            "kind": self.kind,
            "orientation": self.orientation,
            "antialias": self.antialias,
            "matrix": list(self.matrix),
        }
        if self.kind == PARAGRAPH:
            out["box"] = list(self.box)
        return out

    @classmethod
    def from_dict(cls, data: dict) -> "TextContent":
        """Опис із document.json. Пошкоджений опис — ValueError, без мовчазних виправлень."""
        try:
            runs = [(int(length), CharStyle.from_dict(style)) for length, style in data["runs"]]
            paragraphs = [ParagraphStyle.from_dict(style) for style in data["paragraphs"]]
            return cls(
                text=str(data["text"]),
                runs=runs,
                paragraphs=paragraphs,
                kind=data.get("kind", POINT),
                box=tuple(float(v) for v in data.get("box", (0.0, 0.0))),
                orientation=data.get("orientation", HORIZONTAL),
                antialias=data.get("antialias", ANTIALIAS_SHARP),
                matrix=tuple(float(v) for v in data.get("matrix", IDENTITY)),
            )
        except (KeyError, TypeError) as error:
            raise ValueError(f"bad text description: {error}") from error


def points_to_pixels(points: float, resolution: float) -> float:
    """Пункти → пікселі документа (1 пт = 1/72 дюйма, як у CS5)."""
    return points * resolution / 72.0


def matrix_array(matrix) -> list[list[float]]:
    """(xx, xy, yx, yy, tx, ty) → 3×3 (x' = xx·x + yx·y + tx, y' = xy·x + yy·y + ty),
    як QTransform і блок TySh PSD."""
    xx, xy, yx, yy, tx, ty = (float(v) for v in matrix)
    return [[xx, yx, tx], [xy, yy, ty], [0.0, 0.0, 1.0]]


def _as_array(affine) -> list[list[float]]:
    rows = [[float(v) for v in row] for row in affine]
    if len(rows) != 3 or any(len(row) != 3 for row in rows):
        raise ValueError("affine must be 3x3")
    if abs(rows[2][0]) > 1e-12 or abs(rows[2][1]) > 1e-12 or abs(rows[2][2] - 1.0) > 1e-12:
        # Текст не можна спотворити перспективою (у CS5 ці пункти для тексту сірі)
        raise ValueError("text accepts only affine transforms")
    return rows


def _matmul(a, b) -> list[list[float]]:
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _from_array(m) -> tuple:
    return (m[0][0], m[1][0], m[0][1], m[1][1], m[0][2], m[1][2])
