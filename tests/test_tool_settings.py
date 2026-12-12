"""Тести параметрів інструментів (розмір пензля клавішами [ ], непрозорість цифрами)."""

from photonux.core.tool_settings import ToolSettings, next_size


def test_size_steps_like_cs5():
    assert next_size(5, True) == 6
    assert next_size(10, True) == 20
    assert next_size(100, True) == 125
    assert next_size(200, True) == 250
    assert next_size(300, True) == 400
    assert next_size(2500, True) == 2500
    assert next_size(20, False) == 10
    assert next_size(1, False) == 1


def test_bracket_keys_change_size_and_hardness():
    s = ToolSettings()
    s.change_size("brush", True)
    assert s.brush.size == 20
    s.change_hardness("brush", False)
    assert s.brush.hardness == 0.75
    s.change_hardness("brush", True)
    s.change_hardness("brush", True)
    assert s.brush.hardness == 1.0


def test_digits_set_tool_opacity():
    s = ToolSettings()
    assert s.set_opacity("brush", 0.3)
    assert s.brush.opacity == 0.3
    assert s.set_opacity("paint_bucket", 0.5)
    assert s.fill.opacity == 0.5
    assert not s.set_opacity("move", 0.5)


def test_eraser_modes():
    s = ToolSettings()
    s.eraser_mode = "block"
    assert s.brush_for("eraser").block
    s.eraser_mode = "pencil"
    b = s.brush_for("eraser")
    assert b.pencil and not b.block
    s.eraser_mode = "brush"
    b = s.brush_for("eraser")
    assert not b.pencil and not b.block


def test_pencil_is_hard():
    s = ToolSettings()
    assert s.brush_for("pencil").pencil
