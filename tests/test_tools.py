"""Тести списку інструментів і гарячих клавіш (без інтерфейсу)."""

from photonux.core.tools import ToolBox


def test_default_tool_is_move():
    box = ToolBox()
    assert box.current.id == "move"


def test_tools_follow_cs5_order():
    box = ToolBox()
    first_in_groups = [group.tools[0].id for group in box.groups]
    assert first_in_groups == [
        "move", "rect_marquee", "lasso", "crop", "eyedropper", "spot_healing",
        "brush", "clone_stamp", "eraser", "paint_bucket", "hand", "zoom",
    ]


def test_letter_selects_group():
    box = ToolBox()
    for key, tool_id in [("B", "brush"), ("S", "clone_stamp"), ("E", "eraser"),
                         ("M", "rect_marquee"), ("Z", "zoom"), ("V", "move")]:
        assert box.handle_key(key) is True
        assert box.current.id == tool_id


def test_j_group_like_cs5():
    """Група J (етап 9а): точковий, відновлювальний пензель, латка, червоні очі."""
    box = ToolBox()
    assert box.handle_key("J") is True
    assert box.current.id == "spot_healing"
    seen = [box.current.id]
    for _ in range(4):
        box.handle_key("J", shift=True)
        seen.append(box.current.id)
    assert seen == ["spot_healing", "healing_brush", "patch", "red_eye", "spot_healing"]


def test_shift_cycles_inside_group():
    box = ToolBox()
    box.handle_key("M")
    box.handle_key("M", shift=True)
    assert box.current.id == "elliptical_marquee"
    box.handle_key("M", shift=True)
    assert box.current.id == "rect_marquee"


def test_group_remembers_last_used_tool():
    box = ToolBox()
    box.handle_key("M")
    box.handle_key("M", shift=True)  # овальне виділення
    box.handle_key("B")
    box.handle_key("M")
    assert box.current.id == "elliptical_marquee"


def test_unknown_key_does_nothing():
    box = ToolBox()
    assert box.handle_key("Q") is False
    assert box.current.id == "move"


def test_listener_is_called_on_change():
    box = ToolBox()
    seen = []
    box.add_listener(lambda tool: seen.append(tool.id))
    box.select("brush")
    box.select("brush")  # той самий інструмент — без повторного сповіщення
    assert seen == ["brush"]
