"""Тести розкладки й малювання тексту (етап 14, core/text_layout.py).

Шрифти — системні, тож перевіряємо геометрію з допуском у кілька пікселів,
а не точні пікселі гліфів."""

import numpy as np
import pytest

from photonux.core import text as tx
from photonux.core import text_layout as tl


@pytest.fixture(autouse=True)
def _gui(qapp):
    """Розкладці потрібен QGuiApplication (його створює pytest-qt)."""


def content(text: str, x=50.0, y=150.0, **style) -> tx.TextContent:
    result = tx.TextContent(matrix=(1.0, 0.0, 0.0, 1.0, x, y))
    result.set_char_style(0, 0, **({"size": 100.0} | style))
    result.insert(0, text)
    return result


def ink(pixels: np.ndarray, threshold: int = 128) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(pixels[..., 3] >= threshold)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def test_point_text_sits_on_click_baseline():
    pixels = tl.render(content("H"), 72, 400, 300)
    left, top, right, bottom = ink(pixels)
    assert bottom == pytest.approx(149, abs=1)          # низ «H» — на базовій лінії y = 150
    assert left == pytest.approx(50, abs=15)            # починається від точки кліку
    assert 50 <= bottom - top <= 90                     # висота великої літери ~0,7 кегля


def test_auto_leading_is_120_percent_and_explicit_leading():
    first = ink(tl.render(content("H\nH"), 72, 400, 400))
    assert first[3] == pytest.approx(150 + 120 - 1, abs=1)
    explicit = content("H\nH", leading=200.0)
    assert ink(tl.render(explicit, 72, 400, 500))[3] == pytest.approx(150 + 200 - 1, abs=1)


def test_largest_leading_in_line_wins():
    text = content("Hh\nH")
    text.set_char_style(1, 2, leading=300.0)                 # «h» у першому рядку
    text.set_char_style(3, 4, leading=150.0)                 # другий рядок
    assert ink(tl.render(text, 72, 400, 600))[3] == pytest.approx(150 + 150 - 1, abs=1)


def test_size_follows_resolution():
    at72 = ink(tl.render(content("H", size=12.0), 72, 200, 200))
    at300 = ink(tl.render(content("H", size=12.0), 300, 400, 400))
    h72, h300 = at72[3] - at72[1], at300[3] - at300[1]
    assert h300 / h72 == pytest.approx(300 / 72, rel=0.15)


def test_tracking_adds_thousandths_of_em_after_each_character():
    plain = ink(tl.render(content("HH"), 72, 500, 300))
    tracked = ink(tl.render(content("HH", tracking=500), 72, 500, 300))
    assert (tracked[2] - tracked[0]) - (plain[2] - plain[0]) == pytest.approx(50, abs=2)


def test_numeric_kerning_adds_space():
    plain = ink(tl.render(content("HH"), 72, 500, 300))
    kerned = content("HH")
    kerned.set_char_style(0, 1, kerning=-200)
    tight = ink(tl.render(kerned, 72, 500, 300))
    assert (plain[2] - plain[0]) - (tight[2] - tight[0]) == pytest.approx(20, abs=2)


def test_baseline_shift_and_superscript_move_up():
    shifted = ink(tl.render(content("H", baseline_shift=20.0), 72, 400, 300))
    assert shifted[3] == pytest.approx(129, abs=2)
    text = content("xx")
    text.set_char_style(1, 2, position=tx.POSITION_SUPER)
    # верхній індекс піднятий на третину кегля
    pixels = tl.render(text, 72, 400, 300)
    right_half = pixels[:, 110:]
    assert ink(right_half)[3] == pytest.approx(149 - 33, abs=3)


def test_scales():
    base = ink(tl.render(content("H"), 72, 500, 400))
    wide = ink(tl.render(content("H", h_scale=200.0), 72, 500, 400))
    tall = ink(tl.render(content("H", v_scale=200.0, y=300.0), 72, 500, 400))
    assert (wide[2] - wide[0]) / (base[2] - base[0]) == pytest.approx(2, rel=0.1)
    assert (tall[3] - tall[1]) / (base[3] - base[1]) == pytest.approx(2, rel=0.1)
    assert tall[2] - tall[0] == pytest.approx(base[2] - base[0], abs=2)


def test_faux_bold_is_thicker():
    regular = tl.render(content("l"), 72, 300, 300)[..., 3] > 128
    bold = tl.render(content("l", faux_bold=True), 72, 300, 300)[..., 3] > 128
    assert bold.sum() > regular.sum() * 1.1


def test_color_is_straight_alpha():
    pixels = tl.render(content("H", color=(200, 40, 10)), 72, 400, 300)
    alpha = pixels[..., 3]
    solid = pixels[alpha == 255][:, :3]
    assert len(solid) and (solid == (200, 40, 10)).all()
    soft = pixels[(alpha > 60) & (alpha < 200)][:, :3].astype(int)
    if len(soft):   # краї зі згладжуванням: колір той самий (±1 від округлення)
        assert np.abs(soft - (200, 40, 10)).max() <= 4


def test_antialias_none_gives_hard_edges():
    text = content("O")
    text.antialias = tx.ANTIALIAS_NONE
    alpha = tl.render(text, 72, 400, 300)[..., 3]
    assert set(np.unique(alpha)) <= {0, 255}
    text.antialias = tx.ANTIALIAS_SMOOTH
    assert len(np.unique(tl.render(text, 72, 400, 300)[..., 3])) > 2


@pytest.mark.parametrize("align,check", [
    (tx.ALIGN_LEFT, lambda left, right: abs(left - 200) <= 15),
    (tx.ALIGN_RIGHT, lambda left, right: abs(right - 200) <= 15),
    (tx.ALIGN_CENTER, lambda left, right: abs((left + right) / 2 - 200) <= 15),
])
def test_point_text_alignment_is_relative_to_click(align, check):
    text = content("HHH", x=200.0)
    text.set_paragraph_style(0, 0, alignment=align)
    left, _, right, _ = ink(tl.render(text, 72, 600, 300))
    assert check(left, right)


def test_point_text_mixed_alignment_per_paragraph():
    text = content("HH\nHH", x=300.0)
    text.set_paragraph_style(3, 3, alignment=tx.ALIGN_RIGHT)
    pixels = tl.render(text, 72, 600, 400)
    first = ink(pixels[:160])
    second = ink(pixels[160:])
    assert abs(first[0] - 300) <= 15 and abs(second[2] - 300) <= 15


def paragraph(text: str, box=(300.0, 400.0), **style) -> tx.TextContent:
    result = tx.TextContent(kind=tx.PARAGRAPH, box=box, matrix=(1.0, 0.0, 0.0, 1.0, 20.0, 10.0))
    result.set_char_style(0, 0, **({"size": 40.0} | style))
    result.insert(0, text)
    return result


def test_paragraph_text_wraps_inside_box():
    text = paragraph("one two three four five six seven")
    layout = tl.TextLayout(text, 72)
    assert len(layout.lines) > 1 and not layout.overflow
    left, top, right, bottom = ink(layout.render(600, 600))
    assert left >= 20 and right <= 20 + 300 and top >= 10


def test_paragraph_text_first_baseline_at_ascent_and_justified_alignments():
    text = paragraph("H")
    layout = tl.TextLayout(text, 72)
    assert layout.lines[0].baseline == pytest.approx(layout.lines[0].line.ascent())
    text.set_paragraph_style(0, 0, alignment=tx.ALIGN_RIGHT)
    right = ink(tl.render(text, 72, 600, 600))[2]
    assert right == pytest.approx(20 + 300, abs=6)


def test_overflowing_lines_are_hidden():
    text = paragraph("one two three four five six seven eight nine ten", box=(150.0, 100.0))
    layout = tl.TextLayout(text, 72)
    assert layout.overflow
    assert any(not item.visible for item in layout.lines)
    bottom = ink(layout.render(600, 600), threshold=1)[3]
    assert bottom <= 10 + 100


def test_indents_and_space_before():
    plain = ink(tl.render(paragraph("H\nH"), 72, 600, 600))
    text = paragraph("H\nH")
    text.set_paragraph_style(0, 3, indent_left=30.0)
    text.set_paragraph_style(2, 2, space_before=50.0)
    moved = ink(tl.render(text, 72, 600, 600))
    assert moved[0] - plain[0] == pytest.approx(30, abs=1)
    assert moved[3] - plain[3] == pytest.approx(50, abs=1)


def test_text_partly_outside_canvas_is_clipped_only_in_pixels():
    text = content("HHHH", x=-120.0, y=60.0)
    layout = tl.TextLayout(text, 72)
    x0, _, x1, _ = layout.bounds()
    assert x0 < 0 < x1                                   # межі — за краєм полотна
    pixels = layout.render(200, 100)
    assert pixels.shape == (100, 200, 4)
    assert ink(pixels)[0] == 0                           # видно лише частину на полотні
    assert text.matrix[4] == -120.0                      # опис не змінився


def test_text_fully_outside_canvas_renders_nothing():
    for x, y in ((-1000.0, 50.0), (5000.0, 50.0), (50.0, -500.0), (50.0, 9000.0)):
        assert not tl.render(content("HH", x=x, y=y), 72, 300, 200).any()


def test_matrix_rotates_text():
    text = content("HHHH", x=200.0, y=200.0)
    text.matrix = (0.0, 1.0, -1.0, 0.0, 200.0, 200.0)     # поворот на 90° за годинниковою
    left, top, right, bottom = ink(tl.render(text, 72, 500, 500))
    assert bottom - top > right - left                   # рядок став вертикальним
    assert top >= 190


def test_empty_text_has_caret_but_no_pixels():
    text = content("")
    layout = tl.TextLayout(text, 72)
    assert not layout.render(300, 300).any()
    (x0, y0), (x1, y1) = layout.caret(0)
    assert x0 == pytest.approx(50, abs=1) and y0 < 150 < y1


def test_caret_and_hit_test_round_trip():
    text = content("HHHH\nHH")
    layout = tl.TextLayout(text, 72)
    for pos in range(len(text.text) + 1):
        (x0, y0), (_, y1) = layout.caret(pos)
        assert layout.hit_test(x0, (y0 + y1) / 2) == pos
    assert layout.hit_test(-1000, 140) == 0
    assert layout.hit_test(5000, 140) == 4
    assert layout.hit_test(5000, 1000) == len(text.text)


def test_selection_polygon_per_line():
    text = content("HHHH\nHH")
    layout = tl.TextLayout(text, 72)
    assert len(layout.selection_polygons(1, 6)) == 2
    assert layout.selection_polygons(2, 2) == []
    polygon = layout.selection_polygons(0, 1)[0]
    assert len(polygon) == 4


def test_missing_font_falls_back_and_still_draws():
    pixels = tl.render(content("Ж", family="No Such Font Photonux"), 72, 300, 300)
    assert pixels[..., 3].any()


# --- вертикальний текст (етап 14б) ---------------------------------------------


def vertical(text: str, x=300.0, y=50.0, **style) -> tx.TextContent:
    result = tx.TextContent(orientation=tx.VERTICAL, matrix=(1.0, 0.0, 0.0, 1.0, x, y))
    result.set_char_style(0, 0, **({"size": 40.0} | style))
    result.insert(0, text)
    return result


def vertical_paragraph(text: str, box=(200.0, 200.0), **style) -> tx.TextContent:
    result = tx.TextContent(kind=tx.PARAGRAPH, orientation=tx.VERTICAL, box=box,
                            matrix=(1.0, 0.0, 0.0, 1.0, 20.0, 10.0))
    result.set_char_style(0, 0, **({"size": 40.0} | style))
    result.insert(0, text)
    return result


def test_vertical_characters_stack_downwards_from_click():
    layout = tl.TextLayout(vertical("ABC"), 72)
    assert len(layout.columns) == 1
    tops = [cell.top for cell in layout.columns[0].cells]
    assert tops == [0.0, 40.0, 80.0]               # клітинка — квадрат кегля
    left, top, right, bottom = ink(layout.render(600, 400))
    assert abs((left + right) / 2 - 300) <= 4       # вісь стовпця — точка кліку
    assert top >= 50 and bottom <= 50 + 120
    assert bottom - top > 90                        # три літери одна під одною
    assert right - left < 40                        # а не в рядок


def test_vertical_paragraphs_go_right_to_left():
    layout = tl.TextLayout(vertical("AB\nCD"), 72)
    first, second = layout.columns
    assert first.axis == 0.0 and second.axis == pytest.approx(-48.0)   # «Авто» 120 %
    assert (first.text_start, first.text_end, second.text_start) == (0, 2, 3)


def test_vertical_tracking_and_leading():
    layout = tl.TextLayout(vertical("AB\nC", tracking=500, leading=100.0), 72)
    first, second = layout.columns
    assert first.cells[1].top == pytest.approx(60.0)        # 40 + 500/1000 em
    assert second.axis == pytest.approx(-100.0)


def test_vertical_point_alignment_is_relative_to_click():
    text = vertical("AB")
    text.set_paragraph_style(0, 0, alignment=tx.ALIGN_CENTER)
    centered = tl.TextLayout(text, 72).columns[0]
    assert centered.top == pytest.approx(-40.0)
    text.set_paragraph_style(0, 0, alignment=tx.ALIGN_RIGHT)
    bottom = tl.TextLayout(text, 72).columns[0]
    assert bottom.bottom == pytest.approx(0.0)


def test_vertical_paragraph_wraps_by_box_height_at_spaces():
    layout = tl.TextLayout(vertical_paragraph("ab cd ef"), 72)
    texts = [layout.content.text[c.text_start:c.text_end] for c in layout.columns]
    assert texts == ["ab cd ", "ef"]
    assert layout.columns[0].right == pytest.approx(200.0)  # перший стовпець — біля правого краю
    assert layout.columns[1].axis < layout.columns[0].axis
    assert not layout.overflow


def test_vertical_paragraph_without_spaces_breaks_anywhere():
    layout = tl.TextLayout(vertical_paragraph("abcdefgh"), 72)
    texts = [layout.content.text[c.text_start:c.text_end] for c in layout.columns]
    assert texts == ["abcde", "fgh"]


def test_vertical_paragraph_overflow_hides_columns():
    layout = tl.TextLayout(vertical_paragraph("abcde" * 6, box=(100.0, 200.0)), 72)
    assert layout.overflow
    assert all(c.visible == (c.left >= 0) for c in layout.columns)
    pixels = layout.render(400, 400)
    assert not pixels[:, :20, 3].any()              # ліворуч від рамки нічого


def test_vertical_caret_hit_test_and_selection():
    text = vertical("ABC")
    layout = tl.TextLayout(text, 72)
    (x0, y0), (x1, y1) = layout.caret(1)
    assert y0 == y1 == pytest.approx(90.0)           # горизонтальна риска між A і B
    assert x0 < 300 < x1
    assert layout.hit_test(300, 50 + 55) == 1
    assert layout.hit_test(300, 50 + 65) == 2
    assert layout.hit_test(300, 400) == 3
    (polygon,) = layout.selection_polygons(0, 2)
    ys = [p[1] for p in polygon]
    assert min(ys) == pytest.approx(50.0) and max(ys) == pytest.approx(130.0)
    assert layout.line_bounds(1) == (0, 3)


def test_vertical_move_goes_between_columns():
    layout = tl.TextLayout(vertical("ABC\nDEF"), 72)
    assert layout.vertical_move(1, 1) == 5           # у наступний стовпець ліворуч
    assert layout.vertical_move(5, -1) == 1
    assert layout.vertical_move(1, -1) == 0
    assert layout.vertical_move(5, 1) == 7


def test_sideways_roman_lies_on_its_side():
    upright = tl.TextLayout(vertical("WWW"), 72)
    sideways = tl.TextLayout(vertical("WWW", vertical_upright=False), 72)
    a = ink(upright.render(600, 400))
    b = ink(sideways.render(600, 400))
    # Повернута «W» вужча впоперек стовпця й займає по вертикалі свою ширину
    assert (b[2] - b[0]) < (a[2] - a[0])
    assert sideways.columns[0].cells[1].top == pytest.approx(
        sideways.columns[0].cells[0].advance)


def test_cjk_is_always_upright():
    layout = tl.TextLayout(vertical("中", vertical_upright=False), 72)
    assert layout.columns[0].cells[0].upright


def test_empty_vertical_text_has_column_for_caret():
    layout = tl.TextLayout(vertical(""), 72)
    assert len(layout.columns) == 1
    (x0, _y0), (x1, _y1) = layout.caret(0)
    assert x0 < x1
    assert not layout.render(100, 100)[..., 3].any()


def test_vertical_text_outside_canvas_renders_partly():
    layout = tl.TextLayout(vertical("ABCDE", x=5.0, y=-60.0), 72)
    region = layout.render_region(-40, -100, 60, 200)
    pixels = layout.render(100, 100)
    assert region[..., 3].any() and pixels[..., 3].any()
    # Частина над полотном є в region, але не на полотні
    assert region[:100, :, 3].any()


def test_horizontal_layout_has_no_columns():
    layout = tl.TextLayout(content("H"), 72)
    assert not layout.vertical and not layout.columns and layout.lines


def test_unpremultiply():
    from PySide6.QtGui import QColor, QImage
    image = QImage(2, 1, QImage.Format.Format_RGBA8888_Premultiplied)
    image.setPixelColor(0, 0, QColor(200, 100, 50, 128))
    image.setPixelColor(1, 0, QColor(0, 0, 0, 0))
    out = tl._unpremultiply(image)
    assert out[0, 1].tolist() == [0, 0, 0, 0]
    assert out[0, 0, 3] == 128
    assert np.abs(out[0, 0, :3].astype(int) - (200, 100, 50)).max() <= 2
