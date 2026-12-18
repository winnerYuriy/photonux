"""Тести списку інструментів і гарячих клавіш (без інтерфейсу)."""

from photonux.core.tools import ToolBox


def test_default_tool_is_move():
    box = ToolBox()
    assert box.current.id == "move"


def test_tools_follow_cs5_order():
    box = ToolBox()
    first_in_groups = [group.tools[0].id for group in box.groups]
    assert first_in_groups == [
        "move", "rect_marquee", "lasso", "quick_selection", "crop", "eyedropper", "spot_healing",
        "brush", "clone_stamp", "eraser", "gradient", "blur", "dodge", "type_horizontal", "hand", "zoom",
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


def test_o_group_like_cs5():
    """Група O (етап 13а): освітлювач, затемнювач, губка."""
    box = ToolBox()
    assert box.handle_key("O") is True
    seen = [box.current.id]
    for _ in range(3):
        box.handle_key("O", shift=True)
        seen.append(box.current.id)
    assert seen == ["dodge", "burn", "sponge", "dodge"]


def test_blur_group_has_no_key_like_cs5():
    """Розмиття, різкість, палець — у CS5 без клавіші (R — «Поворот вигляду»)."""
    box = ToolBox()
    g, _ = box.find("blur")
    assert [t.id for t in box.groups[g].tools] == ["blur", "sharpen", "smudge"]
    assert box.groups[g].key == ""
    assert box.handle_key("") is False
    assert box.handle_key("R") is False


def test_w_group_like_cs5():
    box = ToolBox()
    g, _ = box.find("magic_wand")
    assert [t.id for t in box.groups[g].tools] == ["quick_selection", "magic_wand"]
    assert not box.groups[g].tools[0].enabled     # «Швидке виділення» поки сіре
    assert box.handle_key("W") and box.current.id == "magic_wand"
