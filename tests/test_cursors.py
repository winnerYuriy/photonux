"""Курсори інструментів: правила як у CS5 і їхній показ на полотні."""

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from photonux.core.tools import ToolBox
from photonux.core.zoom import ZOOM_LEVELS
from photonux.ui import cursors
from photonux.ui.cursor_rules import Cursor, CursorPrefs, CursorState, resolve
from photonux.ui.new_dialog import NewDocumentParams


@pytest.fixture(autouse=True)
def _reset_modifiers():
    """Штучні події клавіш лишають у Qt «натиснуті» модифікатори — скидаємо їх,
    щоб тести не впливали один на одного."""
    yield
    widget = QWidget()
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier))
    widget.deleteLater()


def shape(tool, **kw):
    return resolve(CursorState(tool=tool, **kw)).shape


# --- правила ------------------------------------------------------------------


@pytest.mark.parametrize("tool, expected", [
    ("move", "move"),
    ("rect_marquee", "crosshair"),
    ("elliptical_marquee", "crosshair"),
    ("lasso", "lasso"),
    ("polygonal_lasso", "polygonal_lasso"),
    ("magic_wand", "magic_wand"),
    ("crop", "crop"),
    ("eyedropper", "eyedropper"),
    ("patch", "patch"),
    ("red_eye", "red_eye"),
    ("paint_bucket", "paint_bucket"),
    ("hand", "hand_open"),
    ("zoom", "zoom_in"),
])
def test_each_tool_has_its_own_shape(tool, expected):
    assert shape(tool) == expected


def test_every_enabled_tool_has_a_drawable_cursor():
    for group in ToolBox().groups:
        for tool in group.tools:
            if not tool.enabled:
                continue
            spec = resolve(CursorState(tool=tool.id, brush_size=50))
            assert spec.shape != "arrow", tool.id
            assert spec.shape in cursors.SHAPES or spec.shape in cursors.QT_SHAPES, tool.id


@pytest.mark.parametrize("tool", ["brush", "pencil", "eraser", "clone_stamp", "pattern_stamp",
                                  "spot_healing",
                                  "healing_brush", "dodge", "burn", "sponge", "blur",
                                  "sharpen", "smudge"])
def test_painting_tools_show_brush_tip_or_precise_when_small(tool):
    assert shape(tool, brush_size=30) == "brush_tip"
    assert shape(tool, brush_size=3) == "precise"           # коло було б замале
    assert shape(tool, brush_size=3, zoom=4.0) == "brush_tip"  # на екрані вже 12 пікс.


def test_precise_painting_preference():
    state = CursorState(tool="brush", brush_size=40)
    assert resolve(state, CursorPrefs(painting="precise")).shape == "precise"
    assert resolve(CursorState(tool="eyedropper"), CursorPrefs(other="precise")).shape == "precise"


@pytest.mark.parametrize("tool", ["brush", "pencil", "eraser", "paint_bucket"])
def test_alt_with_paint_tools_is_eyedropper(tool):
    assert shape(tool, alt=True, brush_size=30) == "eyedropper"


@pytest.mark.parametrize("tool", ["clone_stamp", "healing_brush"])
def test_alt_with_clone_tools_is_target(tool):
    assert shape(tool, alt=True, brush_size=30) == "target"


def test_alt_with_retouch_tools_keeps_brush_tip():
    # Alt з освітлювачем перемикає на затемнювач, а не на піпетку
    assert shape("dodge", alt=True, brush_size=30) == "brush_tip"


def test_ctrl_turns_tools_into_move():
    for tool in ("brush", "eyedropper", "rect_marquee", "lasso", "magic_wand", "patch"):
        assert shape(tool, ctrl=True, brush_size=30) == "move", tool
    assert shape("crop", ctrl=True) == "crop"   # з обрізанням Ctrl не переміщує
    assert shape("zoom", ctrl=True) == "zoom_in"


def test_space_is_hand_and_pressed_hand_is_closed():
    assert shape("brush", space=True, brush_size=30) == "hand_open"
    assert shape("brush", space=True, pressed=True) == "hand_closed"
    assert shape("hand", pressed=True) == "hand_closed"


@pytest.mark.parametrize("tool", ["rect_marquee", "lasso", "polygonal_lasso", "magic_wand"])
def test_selection_badges_follow_modifiers_and_options_bar(tool):
    assert resolve(CursorState(tool=tool)).badge is None
    assert resolve(CursorState(tool=tool, shift=True)).badge == "add"
    assert resolve(CursorState(tool=tool, alt=True)).badge == "subtract"
    assert resolve(CursorState(tool=tool, shift=True, alt=True)).badge == "intersect"
    assert resolve(CursorState(tool=tool, selection_op="subtract")).badge == "subtract"


def test_selection_badge_stays_while_dragging():
    # Shift посеред перетягування — квадрат, а не «додати»: значок не змінюється
    state = CursorState(tool="rect_marquee", shift=True, pressed=True, selection_op_locked="new")
    assert resolve(state).badge is None


def test_marquee_inside_selection_moves_it():
    assert shape("rect_marquee", over_selection=True) == "move_selection"
    assert shape("rect_marquee", over_selection=True, shift=True) == "crosshair"
    assert shape("rect_marquee", moving_selection=True, pressed=True) == "move_selection"
    assert shape("lasso", over_selection=True) == "lasso"   # ласо виділення не пересуває


def test_zoom_alt_and_limits():
    assert shape("zoom", alt=True) == "zoom_out"
    assert shape("zoom", zoom=ZOOM_LEVELS[-1]) == "zoom_limit"
    assert shape("zoom", alt=True, zoom=ZOOM_LEVELS[0]) == "zoom_limit"


def test_crop_box_handles():
    assert resolve(CursorState(tool="crop", crop_active=True, crop_hit="e")) == Cursor("resize", angle=0)
    assert resolve(CursorState(tool="crop", crop_active=True, crop_hit="n")).angle == 90
    assert resolve(CursorState(tool="crop", crop_active=True, crop_hit="ne")).angle == 45
    assert resolve(CursorState(tool="crop", crop_active=True, crop_hit="se")).angle == 135
    assert shape("crop", crop_active=True, crop_hit="inside") == "pointer"
    assert shape("crop", crop_active=True, crop_hit=None) == "crop"


def test_transform_box_cursors_follow_rotation():
    assert shape("brush", transform_hit="inside") == "pointer"
    assert shape("brush", transform_hit="outside") == "rotate"
    assert resolve(CursorState(tool="move", transform_hit="e")).angle == 0
    # Рамку повернуто на 30° за годинниковою стрілкою — стрілка теж
    assert resolve(CursorState(tool="move", transform_hit="e", transform_angle=30)).angle == 150
    assert resolve(CursorState(tool="move", transform_hit="n", transform_angle=90)).angle == 0


def test_stroke_in_progress_keeps_brush_tip_with_alt():
    assert shape("brush", alt=True, stroke=True, brush_size=30) == "brush_tip"


# --- малювання ------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(cursors.SHAPES))
def test_cursor_images_are_drawn_with_hotspot_inside(name):
    for dpr in (1.0, 2.0):
        pixmap, (hx, hy) = cursors.render(Cursor(name), dpr)
        assert pixmap.devicePixelRatio() == dpr
        assert pixmap.width() == round(32 * dpr)
        assert 0 <= hx < 32 and 0 <= hy < 32
        image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        alphas = {image.pixelColor(x, y).alpha() for x in range(0, image.width(), 2)
                  for y in range(0, image.height(), 2)}
        assert max(alphas) == 255, name   # щось намальовано
        assert min(alphas) == 0, name     # тло прозоре


def test_hotspots_sit_on_the_working_point():
    # Гаряча точка там, де інструмент «торкається» фото
    def hot(name):
        return cursors.render(Cursor(name))[1]

    assert hot("eyedropper") == (1, 30)   # кінчик піпетки
    assert hot("lasso") == (1, 30)        # кінець мотузки
    assert hot("crosshair") == hot("precise") == hot("target") == (15, 15)
    assert hot("move") == hot("pointer") == (1, 1)
    assert hot("zoom_in") == (11, 11)     # центр скла


def test_eyedropper_tip_is_opaque_at_hotspot():
    pixmap, (hx, hy) = cursors.render(Cursor("eyedropper"), 1.0)
    assert pixmap.toImage().pixelColor(hx + 1, hy - 1).alpha() > 0


def test_cursor_cache_and_hidpi():
    a = cursors.cursor(Cursor("lasso", "add"), 2.0)
    assert cursors.cursor(Cursor("lasso", "add"), 2.0) is a
    assert a.pixmap().devicePixelRatio() == 2.0
    assert cursors.cursor("brush_tip").shape() == Qt.CursorShape.BlankCursor


# --- полотно ------------------------------------------------------------------


def new_canvas(window):
    canvas = window.create_document(NewDocumentParams(width=100, height=60))
    canvas.set_zoom(1.0)
    canvas.centerOn(canvas.document_rect().center())
    return canvas


def move_to(canvas, x, y, modifiers=Qt.KeyboardModifier.NoModifier, kind=QEvent.Type.MouseMove,
            buttons=Qt.MouseButton.NoButton):
    pos = canvas.mapFromScene(QPointF(x - 0.5, y - 0.5))
    event = QMouseEvent(kind, QPointF(pos), QPointF(canvas.viewport().mapToGlobal(pos)),
                        Qt.MouseButton.LeftButton, buttons, modifiers)
    QApplication.sendEvent(canvas.viewport(), event)


def key(kind, k, modifiers=Qt.KeyboardModifier.NoModifier, target=None):
    # Як від системи: натискання Ctrl приходить без прапорця, відпускання — з ним
    # (Qt сам перевертає прапорець клавіші-модифікатора)
    QApplication.sendEvent(target or QApplication.instance(), QKeyEvent(kind, k, modifiers))


def test_canvas_shows_tool_cursor(window):
    canvas = new_canvas(window)
    window.toolbox.select("eyedropper")
    assert canvas.cursor_spec.shape == "eyedropper"
    assert canvas.viewport().cursor().shape() == Qt.CursorShape.BitmapCursor
    window.toolbox.select("brush")
    assert canvas.cursor_spec.shape in ("brush_tip", "precise")


def test_modifier_keys_change_cursor_anywhere(window):
    canvas = new_canvas(window)
    window.toolbox.select("brush")
    window.tool_settings.brush_for("brush").size = 30
    canvas.brush_changed()
    move_to(canvas, 50, 30)
    assert canvas.cursor_spec.shape == "brush_tip"
    # Alt натиснуто, коли фокус деінде (панель шарів) — курсор усе одно міняється
    key(QEvent.Type.KeyPress, Qt.Key.Key_Alt, target=window.layers_panel)
    assert canvas.cursor_spec.shape == "eyedropper"
    key(QEvent.Type.KeyRelease, Qt.Key.Key_Alt, Qt.KeyboardModifier.AltModifier, target=window.layers_panel)
    assert canvas.cursor_spec.shape == "brush_tip"
    key(QEvent.Type.KeyPress, Qt.Key.Key_Control, target=canvas)
    assert canvas.cursor_spec.shape == "move"
    key(QEvent.Type.KeyRelease, Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier, target=canvas)
    assert canvas.cursor_spec.shape == "brush_tip"


def test_modifiers_ignored_when_mouse_is_elsewhere(window):
    canvas = new_canvas(window)
    window.toolbox.select("eyedropper")
    key(QEvent.Type.KeyPress, Qt.Key.Key_Control)
    assert canvas.cursor_spec.shape == "eyedropper"
    key(QEvent.Type.KeyRelease, Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier)


def test_brush_circle_hidden_with_alt(window):
    canvas = new_canvas(window)
    window.toolbox.select("brush")
    window.tool_settings.brush_for("brush").size = 30
    move_to(canvas, 50, 30, Qt.KeyboardModifier.AltModifier)
    assert canvas.cursor_spec.shape == "eyedropper"
    move_to(canvas, 50, 30)
    assert canvas.cursor_spec.shape == "brush_tip"


def test_space_hand_cursor_and_drag(window):
    canvas = new_canvas(window)
    window.toolbox.select("lasso")
    move_to(canvas, 50, 30)
    key(QEvent.Type.KeyPress, Qt.Key.Key_Space, target=canvas)
    assert QApplication.keyboardModifiers() == Qt.KeyboardModifier.NoModifier
    assert canvas.cursor_spec.shape == "hand_open"
    move_to(canvas, 50, 30, kind=QEvent.Type.MouseButtonPress, buttons=Qt.MouseButton.LeftButton)
    assert canvas.cursor_spec.shape == "hand_closed"
    # Qt ставить свою руку під час перетягування — у нас лишається наша
    assert canvas.viewport().cursor().shape() == Qt.CursorShape.BitmapCursor
    move_to(canvas, 50, 30, kind=QEvent.Type.MouseButtonRelease)
    assert canvas.cursor_spec.shape == "hand_open"
    key(QEvent.Type.KeyRelease, Qt.Key.Key_Space, target=canvas)
    assert canvas.cursor_spec.shape == "lasso"


def test_marquee_over_selection_and_modes(window):
    canvas = new_canvas(window)
    window.toolbox.select("rect_marquee")
    window.select_all()
    move_to(canvas, 50, 30)
    assert canvas.cursor_spec.shape == "move_selection"
    move_to(canvas, 50, 30, Qt.KeyboardModifier.ShiftModifier)
    assert canvas.cursor_spec == Cursor("crosshair", "add")
    window.tool_settings.selection_op = "intersect"
    move_to(canvas, 50, 30)
    assert canvas.cursor_spec == Cursor("crosshair", "intersect")


def test_zoom_tool_limit(window):
    canvas = new_canvas(window)
    window.toolbox.select("zoom")
    assert canvas.cursor_spec.shape == "zoom_in"
    canvas.set_zoom(ZOOM_LEVELS[-1])
    assert canvas.cursor_spec.shape == "zoom_limit"


def test_crop_handles_on_canvas(window):
    canvas = new_canvas(window)
    window.toolbox.select("crop")
    for kind, buttons in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton), (QEvent.Type.MouseMove, Qt.MouseButton.LeftButton),
                          (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        x, y = (10, 10) if kind == QEvent.Type.MouseButtonPress else (80, 50)
        move_to(canvas, x, y, kind=kind, buttons=buttons)
    assert window.tool_controller.cropping.active()
    move_to(canvas, 40, 30)
    assert canvas.cursor_spec.shape == "pointer"
    move_to(canvas, 80, 30)
    assert canvas.cursor_spec == Cursor("resize", angle=0)
    move_to(canvas, 95, 58)
    assert canvas.cursor_spec.shape == "crop"


def test_dialog_override(window):
    canvas = new_canvas(window)
    window.toolbox.select("brush")
    override = cursors.cursor("eyedropper")
    canvas.set_cursor_override(override)
    move_to(canvas, 50, 30)
    assert canvas.viewport().cursor().pixmap().cacheKey() == override.pixmap().cacheKey()
    canvas.set_cursor_override(None)
    assert canvas.cursor_spec.shape in ("brush_tip", "precise")
