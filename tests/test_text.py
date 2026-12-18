"""Тести опису тексту (етап 14, core/text.py): відрізки стилів, абзаци, межі CS5, PNX-опис."""

import pytest

from photonux.core import text as tx


def typed(text: str, **style) -> tx.TextContent:
    content = tx.TextContent()
    if style:
        content.set_char_style(0, 0, **style)
    content.insert(0, text)
    return content


def test_empty_text_keeps_typing_style():
    content = tx.TextContent()
    content.set_char_style(0, 0, size=36, color=(255, 0, 0))
    assert content.runs == [(0, tx.CharStyle(size=36, color=(255, 0, 0)))]
    content.insert(0, "Ab")
    assert content.runs == [(2, tx.CharStyle(size=36, color=(255, 0, 0)))]


def test_insert_takes_style_of_character_on_the_left():
    content = typed("abcd")
    content.set_char_style(1, 3, size=30)              # "bc"
    content.insert(3, "X")                             # після "c" — стиль "c"
    assert content.text == "abcXd"
    assert content.char_styles()[3].size == 30
    content.insert(0, "Y")                             # на початку — стиль першого символу
    assert content.char_styles()[0].size == tx.DEFAULT_SIZE


def test_runs_are_merged_and_cover_text():
    content = typed("abcdef")
    content.set_char_style(0, 3, tracking=100)
    content.set_char_style(3, 6, tracking=100)
    assert content.runs == [(6, tx.CharStyle(tracking=100))]
    content.set_char_style(2, 4, underline=True)
    assert [length for length, _ in content.runs] == [2, 2, 2]
    assert sum(length for length, _ in content.runs) == len(content.text)


def test_delete_merges_paragraphs_with_first_style():
    content = typed("one\ntwo\nthree")
    content.set_paragraph_style(5, 5, alignment=tx.ALIGN_CENTER)    # другий абзац
    content.set_paragraph_style(10, 10, alignment=tx.ALIGN_RIGHT)   # третій
    assert [p.alignment for p in content.paragraphs] == ["left", "center", "right"]
    content.delete(3, 8)                                            # "\ntwo\n"
    assert content.text == "onethree"
    assert [p.alignment for p in content.paragraphs] == ["left"]


def test_new_paragraph_inherits_paragraph_style():
    content = typed("abc")
    content.set_paragraph_style(0, 0, alignment=tx.ALIGN_RIGHT, indent_left=5)
    content.insert(1, "\n\n")
    assert len(content.paragraphs) == 3
    assert all(p.alignment == tx.ALIGN_RIGHT and p.indent_left == 5 for p in content.paragraphs)


def test_delete_everything_keeps_style_for_typing():
    content = typed("abc")
    content.set_char_style(0, 3, size=50)
    content.delete(0, 3)
    assert content.text == "" and content.runs == [(0, tx.CharStyle(size=50))]


def test_replace_selection_uses_style_of_first_selected_character():
    content = typed("abcd")
    content.set_char_style(1, 2, size=40)          # "b"
    content.replace_text(1, 3, "ZZ")
    assert content.text == "aZZd"
    assert [s.size for s in content.char_styles()] == [12, 40, 40, 12]


def test_crlf_becomes_paragraph_breaks():
    content = typed("a\r\nb\rc")
    assert content.text == "a\nb\nc" and len(content.paragraphs) == 3


def test_limits_are_clamped_like_cs5():
    style = tx.CharStyle(size=5000, tracking=99999, h_scale=-5, leading=0,
                         kerning=-5000, baseline_shift=-9999).checked()
    assert style.size == tx.SIZE_MAX
    assert style.tracking == tx.TRACKING_MAX
    assert style.h_scale == tx.SCALE_MIN
    assert style.leading == tx.LEADING_MIN
    assert style.kerning == tx.KERNING_MIN
    assert style.baseline_shift == tx.BASELINE_MIN
    assert tx.CharStyle(size=0.001).checked().size == tx.SIZE_MIN


@pytest.mark.parametrize("bad", [
    {"position": "middle"}, {"kerning": "auto"}, {"kerning": True}, {"color": (0, 0, 300)},
    {"size": float("nan")}, {"tracking": float("inf")},
])
def test_bad_char_values_are_errors_not_silently_fixed(bad):
    content = typed("ab")
    with pytest.raises(ValueError):
        content.set_char_style(0, 2, **bad)


def test_bad_paragraph_and_content_values_are_errors():
    content = typed("ab")
    with pytest.raises(ValueError):
        content.set_paragraph_style(0, 0, alignment="middle")
    with pytest.raises(ValueError):
        tx.TextContent(text="abc")                         # відрізки не покривають текст
    with pytest.raises(ValueError):
        tx.TextContent(text="a\nb", runs=[(3, tx.CharStyle())])   # бракує стилю абзацу
    with pytest.raises(ValueError):
        tx.TextContent(kind=tx.PARAGRAPH)                  # абзацний текст без рамки
    with pytest.raises(ValueError):
        tx.TextContent(antialias="blurry")
    with pytest.raises(ValueError):
        tx.TextContent(matrix=(1, 0, 0, 1, float("nan"), 0))


def test_styles_in_range_for_palette():
    content = typed("abcd")
    content.set_char_style(2, 4, size=20)
    assert [s.size for s in content.styles_in(0, 4)] == [12, 20]
    assert [s.size for s in content.styles_in(2, 4)] == [20]
    assert [s.size for s in content.styles_in(3, 3)] == [20]      # курсор: стиль ліворуч


def test_copy_is_independent():
    content = typed("ab\ncd")
    copy = content.copy()
    copy.insert(0, "zz")
    copy.set_paragraph_style(0, 0, alignment=tx.ALIGN_CENTER)
    assert content.text == "ab\ncd"
    assert content.paragraphs[0].alignment == tx.ALIGN_LEFT
    assert copy.runs is not content.runs and copy.paragraphs is not content.paragraphs


def test_translated_keeps_coordinates_outside_canvas():
    content = typed("ab")
    content.matrix = (1.0, 0.0, 0.0, 1.0, 10.0, 20.0)
    moved = content.translated(-500, -30.5)
    assert moved.matrix[4:] == (-490.0, -10.5)
    assert content.matrix[4:] == (10.0, 20.0)
    back = moved.translated(500, 30.5)
    assert back.matrix == content.matrix


def test_dict_round_trip():
    content = tx.TextContent(kind=tx.PARAGRAPH, box=(120.0, 40.5), antialias=tx.ANTIALIAS_SMOOTH,
                             matrix=(0.5, 0.1, -0.1, 0.5, -20.0, 300.0))
    content.insert(0, "Привіт\nсвіт")
    content.set_char_style(0, 3, family="DejaVu Serif", size=33.5, leading=40, kerning=-25,
                           color=(1, 2, 3), faux_bold=True, position=tx.POSITION_SUPER,
                           all_caps=True)
    content.set_paragraph_style(8, 8, alignment=tx.JUSTIFY_ALL, indent_first=7.5,
                                word_spacing=(70, 90, 150))
    data = content.to_dict()
    restored = tx.TextContent.from_dict(data)
    assert restored == content
    assert restored.to_dict() == data


def test_dict_with_defaults_is_short():
    data = typed("a").to_dict()
    assert data["runs"] == [[1, {}]] and data["paragraphs"] == [{}]
    assert "box" not in data


def test_dict_from_damaged_file_is_error():
    data = typed("abc").to_dict()
    data["runs"] = [[2, {}]]
    with pytest.raises(ValueError):
        tx.TextContent.from_dict(data)
    with pytest.raises(ValueError):
        tx.TextContent.from_dict({"text": "a"})
    with pytest.raises(ValueError):
        tx.TextContent.from_dict({"text": "a", "runs": [[1, {"size": "big"}]],
                                  "paragraphs": [{}]})


def test_unknown_style_keys_from_newer_file_are_ignored():
    data = typed("a").to_dict()
    data["runs"][0][1]["future_option"] = 1
    assert tx.TextContent.from_dict(data).text == "a"


def test_layer_name_from_text():
    assert typed("  Перший\n\nрядок  тексту ").layer_name() == "Перший рядок тексту"
    assert len(typed("x" * 100).layer_name()) == tx.NAME_LENGTH
    assert typed("").layer_name() == ""


def test_points_to_pixels():
    assert tx.points_to_pixels(12, 72) == 12
    assert tx.points_to_pixels(12, 300) == pytest.approx(50)


def test_vertical_upright_defaults_and_round_trip():
    """Латиниця у вертикальному тексті за замовчуванням стоїть прямо (14б)."""
    assert tx.CharStyle().vertical_upright is True
    assert "vertical_upright" not in tx.CharStyle().to_dict()
    style = tx.CharStyle(vertical_upright=False)
    assert style.to_dict()["vertical_upright"] is False
    assert tx.CharStyle.from_dict(style.to_dict()) == style
