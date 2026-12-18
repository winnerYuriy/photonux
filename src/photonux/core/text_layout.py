"""Розкладка й малювання тексту (етап 14).

Єдиний модуль Core, що залежить від QtGui (погоджено 2026-12-18, план
етапу 14, питання 2): рядки, кернінг, шрифти й підміну символів, яких немає
у шрифті, робить Qt (QTextLayout), щоб текст малювався тими самими
шрифтами, що показує список гарнітур. Решта Core працює з описом
core.text.TextContent і отримує звідси лише числа й масиви NumPy.

Потрібен уже створений QGuiApplication (без нього Qt не знає шрифтів).

Розміри: кегль у пт множиться на resolution / 72, як у CS5, і задається Qt так,
щоб шрифт мав рівно стільки пікселів документа (див. _point_scale).

Відомі відмінності від CS5 (вимушені, перелічено в PR):
- кнопки «за шириною» з останнім рядком по центру / праворуч і «повне
  вирівнювання» поки вирівнюють останній рядок ліворуч (так уміє Qt);
- «Оптичний» кернінг працює як «Метричний»;
- «Без розриву» й «Дробові ширини» лише зберігаються.
"""

from __future__ import annotations

import math
import unicodedata

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QImage, QPainter,
    QPen, QTextCharFormat, QTextLayout, QTextLine, QTextOption, QTransform,
)

from photonux.core import text as tx

# Розмір і зсув індексів, як у CS5 («Текст» у «Установках»): 58,3 % кегля,
# верхній піднято на 33,3 % кегля, нижній опущено на 33,3 %
SCRIPT_SIZE = 0.583
SUPER_POSITION = 0.333
SUB_POSITION = 0.333

# Товщина обведення «Напівжирного» (синтетичного) і «Насиченого» згладжування, частка кегля
FAUX_BOLD_WIDTH = 0.04
STRONG_WIDTH = 0.012

_ALIGN = {
    tx.ALIGN_LEFT: Qt.AlignmentFlag.AlignLeft,
    tx.ALIGN_CENTER: Qt.AlignmentFlag.AlignHCenter,
    tx.ALIGN_RIGHT: Qt.AlignmentFlag.AlignRight,
    tx.JUSTIFY_LEFT: Qt.AlignmentFlag.AlignJustify,
    tx.JUSTIFY_CENTER: Qt.AlignmentFlag.AlignJustify,
    tx.JUSTIFY_RIGHT: Qt.AlignmentFlag.AlignJustify,
    tx.JUSTIFY_ALL: Qt.AlignmentFlag.AlignJustify,
}

_HINTING = {
    tx.ANTIALIAS_NONE: QFont.HintingPreference.PreferFullHinting,
    tx.ANTIALIAS_SHARP: QFont.HintingPreference.PreferFullHinting,
    tx.ANTIALIAS_CRISP: QFont.HintingPreference.PreferVerticalHinting,
    tx.ANTIALIAS_STRONG: QFont.HintingPreference.PreferVerticalHinting,
    tx.ANTIALIAS_SMOOTH: QFont.HintingPreference.PreferNoHinting,
}

def _point_scale() -> float:
    """У скільки разів «пункт» Qt менший за піксель: setPointSizeF(px × це) дає
    шрифт висотою px пікселів документа.

    Розкладаємо без власного пристрою малювання: з пристроєм Qt 6.12 губить
    трекінг (letterSpacing) шрифту. Тож Qt рахує пункти за своїм типовим
    dpi (екран), а ми переводимо їх так, щоб розмір у пікселях був точним.
    Міряємо великим кеглем, щоб хінтинг не вносив похибки.
    """
    if QGuiApplication.instance() is None:
        raise RuntimeError("text layout needs a QGuiApplication")
    screen = QGuiApplication.primaryScreen()
    key = None if screen is None else screen.logicalDotsPerInchY()
    if key not in _scales:
        _scales[key] = _measure_point_scale()
    return _scales[key]


_scales: dict = {}   # dpi екрана → _point_scale (міряємо раз на кожен dpi)


def _measure_point_scale() -> float:
    by_pixels, by_points = QFont(), QFont()
    by_pixels.setPixelSize(1000)
    by_points.setPointSizeF(1000.0)
    sample = "M" * 10
    pixels = QFontMetricsF(by_pixels).horizontalAdvance(sample)
    points = QFontMetricsF(by_points).horizontalAdvance(sample)
    if pixels <= 0 or points <= 0:
        raise RuntimeError("no usable font for text layout")
    return pixels / points


def make_font(style: tx.CharStyle, size_px: float, antialias: str) -> QFont:
    """QFont для стилю символів (кегль size_px у пікселях документа)."""
    font = QFontDatabase.font(style.family, style.style, 12)
    if font.family() != style.family:
        font = QFont(style.family)    # гарнітури немає: Qt підставить схожу
    font.setPointSizeF(max(size_px, 0.01) * _point_scale())
    if style.faux_italic:
        font.setStyle(QFont.Style.StyleOblique)
    font.setKerning(style.kerning in (tx.KERN_METRICS, tx.KERN_OPTICAL))
    if style.all_caps:
        font.setCapitalization(QFont.Capitalization.AllUppercase)
    elif style.small_caps:
        font.setCapitalization(QFont.Capitalization.SmallCaps)
    font.setHintingPreference(_HINTING[antialias])
    if antialias == tx.ANTIALIAS_NONE:
        font.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
    else:
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def _char_format(style: tx.CharStyle, resolution: float, antialias: str) -> QTextCharFormat:
    size = tx.points_to_pixels(style.size, resolution)
    if style.position != tx.POSITION_NORMAL:
        glyph = size * SCRIPT_SIZE
    else:
        glyph = size
    v = style.v_scale / 100.0
    h = style.h_scale / 100.0
    font = make_font(style, glyph * max(v, 0.001), antialias)
    if v > 0 and abs(h - v) > 1e-6:
        # Qt має лише «ширину» шрифту: висоту дає кегль, а ширину — відношення масштабів
        font.setStretch(max(1, min(4000, round(h / v * 100))))
    # Трекінг і числовий кернінг — 1/1000 em, додаються після символу
    extra = style.tracking
    if style.kerning not in (tx.KERN_METRICS, tx.KERN_OPTICAL):
        extra += style.kerning
    if extra:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, extra / 1000.0 * size)
    fmt = QTextCharFormat()
    fmt.setFont(font)
    color = QColor(*style.color)
    fmt.setForeground(color)
    fmt.setFontUnderline(style.underline)
    fmt.setFontStrikeOut(style.strikethrough)
    shift = tx.points_to_pixels(style.baseline_shift, resolution)
    if style.position == tx.POSITION_SUPER:
        shift += size * SUPER_POSITION
    elif style.position == tx.POSITION_SUB:
        shift -= size * SUB_POSITION
    if shift:
        height = QFontMetricsF(font).height()
        if height > 0:
            fmt.setBaselineOffset(shift / height * 100.0)
    outline = 0.0
    if style.faux_bold:
        outline += size * FAUX_BOLD_WIDTH
    if antialias == tx.ANTIALIAS_STRONG:
        outline += size * STRONG_WIDTH
    if outline > 0:
        fmt.setTextOutline(QPen(color, outline))
    return fmt


class _Line:
    """Один рядок розкладки: QTextLine, його абзац і базова лінія (локально)."""

    __slots__ = ("layout", "line", "start", "baseline", "visible")

    def __init__(self, layout: QTextLayout, line: QTextLine, start: int, baseline: float):
        self.layout = layout      # QTextLayout абзацу (тримаємо, щоб рядок жив)
        self.line = line
        self.start = start        # позиція першого символу абзацу в усьому тексті
        self.baseline = baseline
        self.visible = True

    @property
    def text_start(self) -> int:
        return self.start + self.line.textStart()

    @property
    def text_end(self) -> int:
        return self.text_start + self.line.textLength()

    @property
    def top(self) -> float:
        return self.baseline - self.line.ascent()

    @property
    def bottom(self) -> float:
        return self.baseline + self.line.descent()


class _Cell:
    """Один символ вертикального тексту: його рядок Qt і місце в стовпці.

    top — верх клітинки символу (локально), advance — її висота (крок по
    вертикалі разом із трекінгом), upright — символ стоїть прямо (інакше лежить
    на боці, повернутий на 90° за годинниковою стрілкою)."""

    __slots__ = ("pos", "layout", "line", "upright", "advance", "width", "top", "axis",
                 "leading", "extent")

    def __init__(self, pos: int, layout: QTextLayout, line: QTextLine, upright: bool,
                 advance: float, width: float, leading: float, extent: float):
        self.pos = pos
        self.layout = layout
        self.line = line
        self.upright = upright
        self.advance = advance
        self.width = width        # ширина символу впоперек стовпця
        self.leading = leading    # інтерліньяж символу (відстань між стовпцями)
        self.extent = extent      # висота клітинки без трекінгу (для курсора)
        self.top = 0.0
        self.axis = 0.0           # x осі стовпця (центр символів)


class _Column:
    """Стовпець вертикального тексту: символи [text_start, text_end) і вісь x."""

    __slots__ = ("cells", "text_start", "text_end", "axis", "top", "bottom", "width",
                 "visible", "paragraph")

    def __init__(self, paragraph: int, text_start: int):
        self.cells: list[_Cell] = []
        self.paragraph = paragraph
        self.text_start = text_start
        self.text_end = text_start
        self.axis = 0.0
        self.top = 0.0
        self.bottom = 0.0
        self.width = 0.0          # ширина стовпця (найбільший кегль)
        self.visible = True

    @property
    def left(self) -> float:
        return self.axis - self.width / 2.0

    @property
    def right(self) -> float:
        return self.axis + self.width / 2.0


def _always_upright(ch: str) -> bool:
    """Символи CJK повної ширини стоять прямо завжди (як у CS5)."""
    return unicodedata.east_asian_width(ch) in ("W", "F")


class TextLayout:
    """Розкладений текст одного шару: межі, курсор, виділення, пікселі.

    Локальні координати — до матриці шару: для точкового тексту (0, 0) —
    початок базової лінії першого рядка, для абзацного — лівий верхній кут рамки.

    Рядки розставляємо самі (QTextLayout на кожен абзац), щоб інтерліньяж був
    як у CS5: відстань від базової лінії рядка до базової лінії рядка вище,
    найбільший інтерліньяж серед символів рядка. Перша базова лінія абзацного
    тексту — на висоті «верхнього виносного елемента» від верху рамки.
    """

    def __init__(self, content: tx.TextContent, resolution: float) -> None:
        self.content = content
        self.resolution = float(resolution)
        self.vertical = content.orientation == tx.VERTICAL
        self.lines: list[_Line] = []
        self.columns: list[_Column] = []
        self.overflow = False
        self._layouts: list[QTextLayout] = []
        if self.vertical:
            self._build_vertical()
        else:
            self._build()

    # --- вертикальний текст (етап 14б) ---------------------------------------
    #
    # Символи йдуть стовпцями згори вниз, стовпці — справа наліво. Локальні
    # координати: для точкового тексту (0, 0) — верх осі першого стовпця (місце
    # кліку), для абзацного — лівий верхній кут рамки. Вирівнювання абзацу:
    # «ліворуч» — угору, «по центру» — по центру, «праворуч» — донизу; відступи
    # «ліворуч / праворуч» — зверху / знизу. Інтерліньяж — відстань між осями
    # стовпців. Кернінг пар Qt між символами вертикального тексту не діє.

    def _cell(self, pos: int, style: tx.CharStyle) -> _Cell:
        ch = self.content.text[pos]
        fmt = self._format(style)
        layout = QTextLayout(ch, fmt.font())
        item = QTextLayout.FormatRange()
        item.start, item.length, item.format = 0, 1, fmt
        layout.setFormats([item])
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.NoWrap)
        layout.setTextOption(option)
        layout.beginLayout()
        line = layout.createLine()
        line.setLineWidth(1.0e7)
        layout.endLayout()
        self._layouts.append(layout)
        size = self._px(style.size)
        upright = style.vertical_upright or _always_upright(ch)
        natural = line.naturalTextWidth()
        extra = style.tracking
        if style.kerning not in (tx.KERN_METRICS, tx.KERN_OPTICAL):
            extra += style.kerning
        spacing = extra / 1000.0 * size
        if upright:
            # Клітинка — квадрат кегля, розтягнутий вертикальним масштабом
            extent = size * style.v_scale / 100.0
            width = max(natural - (spacing if extra else 0.0), 0.0)
        else:
            extent = max(natural - (spacing if extra else 0.0), 0.0)
            width = line.ascent() + line.descent()
        leading = self._px(style.leading if style.leading is not None
                           else style.size * self.content.paragraphs[
                               self.content.paragraph_index(pos)].auto_leading)
        return _Cell(pos, layout, line, upright, extent + spacing, width, leading, extent)

    def _build_vertical(self) -> None:
        content = self.content
        point = content.kind == tx.POINT
        box_w, box_h = content.box
        axis: float | None = None
        previous: _Column | None = None
        ranges = content.paragraph_ranges()
        styles = content.char_styles()
        for number, ((start, end), paragraph) in enumerate(
                zip(ranges, content.paragraphs, strict=True)):
            top_indent = self._px(paragraph.indent_left)
            bottom_indent = self._px(paragraph.indent_right)
            first_indent = self._px(paragraph.indent_first)
            cells = [self._cell(pos, styles[pos]) for pos in range(start, end)]
            columns: list[_Column] = []
            column = _Column(number, start)
            limit = None if point else box_h - bottom_indent
            y = top_indent + first_indent
            space_break = -1            # остання клітинка-пробіл у стовпці
            i = 0
            while i < len(cells):
                cell = cells[i]
                if (limit is not None and column.cells and y + cell.extent > limit + 1e-6
                        and not content.text[cell.pos].isspace()):
                    # Перенос: після останнього пробілу стовпця, інакше — перед символом
                    keep = space_break + 1 if space_break >= 0 else len(column.cells)
                    moved = column.cells[keep:]
                    column.cells = column.cells[:keep]
                    column.text_end = column.cells[-1].pos + 1 if column.cells else column.text_start
                    columns.append(column)
                    column = _Column(number, column.text_end)
                    y = top_indent
                    space_break = -1
                    for item in moved:
                        item.top = y
                        y += item.advance
                        column.cells.append(item)
                        if content.text[item.pos].isspace():
                            space_break = len(column.cells) - 1
                    continue
                cell.top = y
                y += cell.advance
                column.cells.append(cell)
                column.text_end = cell.pos + 1
                if content.text[cell.pos].isspace():
                    space_break = len(column.cells) - 1
                i += 1
            columns.append(column)
            for col in columns:
                self._place_column(col, paragraph, point, box_h, top_indent, bottom_indent,
                                   first_indent if col is columns[0] else 0.0)
                size = max((c.width for c in col.cells), default=0.0)
                fallback = self._px(content.style_at(col.text_start).size)
                col.width = max(size, fallback)
                lead = max((c.leading for c in col.cells), default=self._px(
                    content.style_at(col.text_start).size * paragraph.auto_leading))
                if axis is None:
                    axis = 0.0 if point else box_w - col.width / 2.0
                else:
                    axis -= lead
                    if previous is not None and previous.paragraph != number and col is columns[0]:
                        axis -= self._px(content.paragraphs[number - 1].space_after)
                        axis -= self._px(paragraph.space_before)
                col.axis = axis
                for c in col.cells:
                    c.axis = axis
                self.columns.append(col)
                previous = col
        if not point:
            # Стовпці, що не вмістилися в рамку, не показуються (як у CS5)
            for col in self.columns:
                if col.left < -1e-6:
                    col.visible = False
                    self.overflow = True

    @staticmethod
    def _place_column(col: _Column, paragraph: tx.ParagraphStyle, point: bool, box_h: float,
                      top_indent: float, bottom_indent: float, first_indent: float) -> None:
        """Вертикальне вирівнювання стовпця (угору, по центру, донизу)."""
        if col.cells:
            used = col.cells[-1].top + col.cells[-1].extent - col.cells[0].top
        else:
            used = 0.0
        alignment = paragraph.alignment
        start = top_indent + first_indent
        if point:
            if alignment == tx.ALIGN_CENTER:
                start = -used / 2.0
            elif alignment == tx.ALIGN_RIGHT:
                start = -used - bottom_indent
        else:
            room = box_h - top_indent - first_indent - bottom_indent
            if alignment == tx.ALIGN_CENTER:
                start += (room - used) / 2.0
            elif alignment == tx.ALIGN_RIGHT:
                start += room - used
        shift = start - (col.cells[0].top if col.cells else 0.0)
        for cell in col.cells:
            cell.top += shift
        col.top = start
        col.bottom = start + used

    def _draw_cells(self, painter: QPainter) -> None:
        base = painter.transform()
        for col in self.columns:
            if not col.visible:
                continue
            for cell in col.cells:
                line = cell.line
                if cell.upright:
                    # Базова лінія — так, щоб висота шрифту стала по центру клітинки
                    height = line.ascent() + line.descent()
                    baseline = cell.top + (cell.extent - height) / 2.0 + line.ascent()
                    x = cell.axis - line.naturalTextWidth() / 2.0
                    painter.setTransform(QTransform.fromTranslate(x, baseline - line.ascent())
                                         * base)
                else:
                    offset = (line.ascent() - line.descent()) / 2.0
                    turn = QTransform()
                    turn.translate(cell.axis - offset, cell.top)
                    turn.rotate(90)
                    painter.setTransform(QTransform.fromTranslate(0, -line.ascent()) * turn
                                         * base)
                line.draw(painter, QPointF(0, 0))
        painter.setTransform(base)

    def _column_for(self, pos: int) -> _Column:
        for index, col in enumerate(self.columns):
            if col.text_start <= pos <= col.text_end:
                if pos == col.text_end and index + 1 < len(self.columns):
                    following = self.columns[index + 1]
                    if following.paragraph == col.paragraph and following.text_start == pos:
                        continue
                return col
        return self.columns[-1]

    @staticmethod
    def _cursor_y(col: _Column, pos: int) -> float:
        for cell in col.cells:
            if cell.pos >= pos:
                return cell.top
        if col.cells:
            last = col.cells[-1]
            return last.top + last.advance
        return col.top

    def _vertical_hit(self, local: QPointF) -> int:
        cols = [c for c in self.columns if c.visible] or self.columns[:1]
        best = min(cols, key=lambda c: abs(local.x() - c.axis))
        for cell in best.cells:
            if local.y() < cell.top + cell.advance / 2.0:
                return cell.pos
        return best.text_end

    def _px(self, points: float) -> float:
        return tx.points_to_pixels(points, self.resolution)

    def _format(self, style: tx.CharStyle) -> QTextCharFormat:
        return _char_format(style, self.resolution, self.content.antialias)

    def _line_leading(self, start: int, end: int, paragraph: tx.ParagraphStyle) -> float:
        content = self.content
        styles = content.styles_in(start, end) if end > start else [content.style_at(start)]
        return self._px(max(style.leading if style.leading is not None
                            else style.size * paragraph.auto_leading for style in styles))

    def _build(self) -> None:
        content = self.content
        point = content.kind == tx.POINT
        box_w, box_h = content.box
        baseline: float | None = None
        ranges = content.paragraph_ranges()
        for number, ((start, end), paragraph) in enumerate(
                zip(ranges, content.paragraphs, strict=True)):
            first_style = content.style_at(start + 1 if end > start else start)
            layout = QTextLayout(content.text[start:end], self._format(first_style).font())
            formats = []
            pos = 0
            for length, style in content.runs:
                a, b = max(pos, start), min(pos + length, end)
                if a < b:
                    item = QTextLayout.FormatRange()
                    item.start, item.length, item.format = a - start, b - a, self._format(style)
                    formats.append(item)
                pos += length
            layout.setFormats(formats)
            option = QTextOption()
            if point:
                option.setWrapMode(QTextOption.WrapMode.NoWrap)
                option.setAlignment(Qt.AlignmentFlag.AlignLeft)
            else:
                option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
                option.setAlignment(_ALIGN[paragraph.alignment])
            layout.setTextOption(option)
            left, right = self._px(paragraph.indent_left), self._px(paragraph.indent_right)
            first_indent = self._px(paragraph.indent_first)
            if number > 0 and baseline is not None:
                baseline += self._px(content.paragraphs[number - 1].space_after)
                baseline += self._px(paragraph.space_before)
            layout.beginLayout()
            first = True
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                indent = left + (first_indent if first else 0.0)
                if point:
                    line.setLineWidth(1.0e7)
                else:
                    line.setLineWidth(max(box_w - indent - right, 1.0))
                a = start + line.textStart()
                leading = self._line_leading(a, a + line.textLength(), paragraph)
                if baseline is None:
                    baseline = 0.0 if point else line.ascent()
                else:
                    baseline += leading
                if point:
                    width = line.naturalTextWidth()
                    if paragraph.alignment == tx.ALIGN_CENTER:
                        x = (indent - right - width) / 2.0
                    elif paragraph.alignment == tx.ALIGN_RIGHT:
                        x = -width - right
                    else:
                        x = indent
                else:
                    x = indent
                line.setPosition(QPointF(x, baseline - line.ascent()))
                self.lines.append(_Line(layout, line, start, baseline))
                first = False
            layout.endLayout()
            self._layouts.append(layout)
        if not point:
            # Рядки, що не вмістилися в рамку, не показуються (як у CS5)
            for item in self.lines:
                if item.bottom > box_h + 1e-6:
                    item.visible = False
                    self.overflow = True

    # --- геометрія ---------------------------------------------------------

    def transform(self) -> QTransform:
        """Локальні координати → координати документа (матриця шару)."""
        xx, xy, yx, yy, dx, dy = self.content.matrix
        return QTransform(xx, xy, yx, yy, dx, dy)

    def local_rect(self) -> QRectF:
        """Межі рядків (для абзацного тексту — рамка) у локальних координатах."""
        if self.content.kind == tx.PARAGRAPH:
            return QRectF(0, 0, *self.content.box)
        rect = QRectF()
        if self.vertical:
            for col in self.columns:
                col_rect = QRectF(col.left, col.top, col.width, max(col.bottom - col.top, 1.0))
                rect = col_rect if rect.isNull() else rect.united(col_rect)
            return rect
        for item in self.lines:
            line_rect = QRectF(item.line.x(), item.top,
                               item.line.naturalTextWidth(), item.bottom - item.top)
            rect = line_rect if rect.isNull() else rect.united(line_rect)
        return rect

    def bounds(self) -> tuple[int, int, int, int]:
        """Прямокутник (x0, y0, x1, y1) у пікселях документа, що вміщує текст
        (з запасом на курсив, обведення, зсув базової лінії). Може виходити за полотно."""
        pad = self._ink_pad()
        rect = self.local_rect().adjusted(-pad, -pad, pad, pad)
        mapped = self.transform().mapRect(rect)
        return (math.floor(mapped.left()), math.floor(mapped.top()),
                math.ceil(mapped.right()), math.ceil(mapped.bottom()))

    def _ink_pad(self) -> float:
        sizes = [self._px(style.size) * max(style.v_scale, style.h_scale, 100.0) / 100.0
                 + abs(self._px(style.baseline_shift))
                 for _, style in self.content.runs]
        return max(sizes) * 0.5 + 2.0

    def to_local(self, x: float, y: float) -> QPointF | None:
        inverse, ok = self.transform().inverted()
        if not ok:
            return None
        return inverse.map(QPointF(x, y))

    def hit_test(self, x: float, y: float) -> int:
        """Позиція курсора для точки (x, y) документа (клік текстовим інструментом)."""
        local = self.to_local(x, y)
        if self.vertical:
            if local is None or not self.columns:
                return 0
            return max(0, min(self._vertical_hit(local), len(self.content.text)))
        lines = [item for item in self.lines if item.visible] or self.lines[:1]
        if local is None or not lines:
            return 0
        best = lines[-1]
        for item in lines:
            if local.y() <= item.bottom:
                best = item
                break
        offset = best.line.xToCursor(local.x() - best.line.x())
        return max(0, min(best.start + offset, len(self.content.text)))

    def _line_for(self, pos: int) -> _Line:
        for item in self.lines:
            if item.text_start <= pos <= item.text_end:
                # на межі переносу курсор — на початку наступного рядка
                if pos == item.text_end and item is not self.lines[-1]:
                    following = self.lines[self.lines.index(item) + 1]
                    if following.start == item.start and following.text_start == pos:
                        continue
                return item
        return self.lines[-1]

    @staticmethod
    def _cursor_x(item: _Line, pos: int) -> float:
        value = item.line.cursorToX(pos - item.start)
        x = value[0] if isinstance(value, tuple) else value
        return x

    def caret(self, pos: int) -> tuple[tuple[float, float], tuple[float, float]]:
        """Курсор у позиції pos: верхня й нижня точки в координатах документа
        (для вертикального тексту — ліва й права точки горизонтальної риски)."""
        pos = max(0, min(pos, len(self.content.text)))
        if self.vertical:
            col = self._column_for(pos)
            y = self._cursor_y(col, pos)
            matrix = self.transform()
            a = matrix.map(QPointF(col.left, y))
            b = matrix.map(QPointF(col.right, y))
            return (a.x(), a.y()), (b.x(), b.y())
        item = self._line_for(pos)
        x = self._cursor_x(item, pos)
        matrix = self.transform()
        a = matrix.map(QPointF(x, item.top))
        b = matrix.map(QPointF(x, item.bottom))
        return (a.x(), a.y()), (b.x(), b.y())

    def selection_polygons(self, start: int, end: int) -> list[list[tuple[float, float]]]:
        """Підсвічування виділення [start, end): чотирикутник на кожен рядок."""
        start, end = sorted((start, end))
        out = []
        matrix = self.transform()
        if self.vertical:
            for col in self.columns:
                a, b = max(start, col.text_start), min(end, col.text_end)
                if a >= b or not col.visible:
                    continue
                y0, y1 = self._cursor_y(col, a), self._cursor_y(col, b)
                corners = [QPointF(col.left, y0), QPointF(col.right, y0),
                           QPointF(col.right, y1), QPointF(col.left, y1)]
                out.append([(p.x(), p.y()) for p in (matrix.map(c) for c in corners)])
            return out
        for item in self.lines:
            a, b = max(start, item.text_start), min(end, item.text_end)
            if a >= b or not item.visible:
                continue
            x0, x1 = self._cursor_x(item, a), self._cursor_x(item, b)
            corners = [QPointF(x0, item.top), QPointF(x1, item.top),
                       QPointF(x1, item.bottom), QPointF(x0, item.bottom)]
            out.append([(p.x(), p.y()) for p in (matrix.map(c) for c in corners)])
        return out

    def line_index(self, pos: int) -> int:
        """Номер рядка (у вертикальному тексті — стовпця), у якому стоїть курсор pos."""
        if self.vertical:
            return self.columns.index(self._column_for(max(0, min(pos, len(self.content.text)))))
        return self.lines.index(self._line_for(max(0, min(pos, len(self.content.text)))))

    def vertical_move(self, pos: int, delta: int) -> int:
        """Курсор на рядок вище (delta = -1) чи нижче (+1), у тому самому місці по x
        (↑ / ↓ під час набору). За першим рядком — початок, за останнім — кінець."""
        index = self.line_index(pos)
        target = index + delta
        count = len(self.columns) if self.vertical else len(self.lines)
        if target < 0:
            return 0
        if target >= count:
            return len(self.content.text)
        if self.vertical:
            # Сусідній стовпець, той самий рівень по y (←/→ у вертикальному тексті)
            y = self._cursor_y(self.columns[index], pos)
            col = self.columns[target]
            for cell in col.cells:
                if y < cell.top + cell.advance / 2.0:
                    return cell.pos
            return col.text_end
        x = self._cursor_x(self.lines[index], pos)
        item = self.lines[target]
        offset = item.line.xToCursor(x - item.line.x())
        return max(item.text_start, min(item.start + offset, item.text_end))

    def line_bounds(self, pos: int) -> tuple[int, int]:
        """Початок і кінець рядка з курсором pos (Home / End, потрійний клік)."""
        if self.vertical:
            col = self._column_for(max(0, min(pos, len(self.content.text))))
            return col.text_start, col.text_end
        item = self._line_for(max(0, min(pos, len(self.content.text))))
        return item.text_start, item.text_end

    def contains(self, x: float, y: float, pad: float = 4.0) -> bool:
        """Точка документа над текстом (клік текстовим інструментом — правка шару)."""
        local = self.to_local(x, y)
        if local is None:
            return False
        rect = self.local_rect().adjusted(-pad, -pad, pad, pad)
        return rect.contains(local)

    def paint(self, painter: QPainter) -> None:
        """Намалювати текст painter'ом у координатах документа (показ нового
        тексту на полотні, поки його набирають)."""
        painter.save()
        smooth = self.content.antialias != tx.ANTIALIAS_NONE
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, smooth)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, smooth)
        painter.setTransform(self.transform(), True)
        self._draw_lines(painter)
        painter.restore()

    def _draw_lines(self, painter: QPainter) -> None:
        if self.vertical:
            self._draw_cells(painter)
            return
        for item in self.lines:
            if item.visible:
                item.line.draw(painter, QPointF(0, 0))

    # --- пікселі -----------------------------------------------------------

    def render(self, width: int, height: int) -> np.ndarray:
        """Пікселі шару на все полотно width × height (uint8 RGBA, без
        домноження на альфу). Малюється лише частина, що потрапляє на полотно;
        решта масиву — нулі без пам'яті (np.zeros)."""
        out = np.zeros((height, width, 4), np.uint8)
        if not self.content.text:
            return out
        x0, y0, x1, y1 = self.bounds()
        left, top = max(x0, 0), max(y0, 0)
        right, bottom = min(x1, width), min(y1, height)
        if right > left and bottom > top:
            out[top:bottom, left:right] = self._draw(left, top, right, bottom)
        return out

    def render_region(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        """Пікселі прямокутника документа [x0, x1) × [y0, y1), зокрема за полотном
        (для растрування й «Вільного трансформування»)."""
        if x1 <= x0 or y1 <= y0:
            raise ValueError("empty region")
        out = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
        if not self.content.text:
            return out
        bx0, by0, bx1, by1 = self.bounds()
        left, top = max(bx0, x0), max(by0, y0)
        right, bottom = min(bx1, x1), min(by1, y1)
        if right > left and bottom > top:
            out[top - y0:bottom - y0, left - x0:right - x0] = self._draw(left, top, right, bottom)
        return out

    def _draw(self, left: int, top: int, right: int, bottom: int) -> np.ndarray:
        image = QImage(right - left, bottom - top, QImage.Format.Format_RGBA8888_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        smooth = self.content.antialias != tx.ANTIALIAS_NONE
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, smooth)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, smooth)
        painter.setTransform(self.transform() * QTransform.fromTranslate(-left, -top))
        self._draw_lines(painter)
        painter.end()
        return _unpremultiply(image)


def _unpremultiply(image: QImage) -> np.ndarray:
    """QImage RGBA8888_Premultiplied → масив RGBA без домноження на альфу."""
    h, w = image.height(), image.width()
    data = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes())
    rgba = data.reshape(h, image.bytesPerLine())[:, :w * 4].reshape(h, w, 4).astype(np.uint16)
    alpha = rgba[..., 3:4]
    rgb = np.where(alpha > 0, (rgba[..., :3] * 255 + alpha // 2) // np.maximum(alpha, 1), 0)
    return np.concatenate([np.minimum(rgb, 255), alpha], axis=2).astype(np.uint8)


def render(content: tx.TextContent, resolution: float, width: int, height: int) -> np.ndarray:
    """Пікселі текстового шару на все полотно (див. TextLayout.render)."""
    return TextLayout(content, resolution).render(width, height)
