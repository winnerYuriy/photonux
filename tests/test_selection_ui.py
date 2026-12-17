"""Інструменти виділення на полотні, меню «Виділення», «Очистити» і заливка."""

from PySide6.QtCore import Qt

from test_painting_ui import drag, new_canvas


def test_rect_marquee_drag_selects(window):
    canvas = new_canvas(window)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (30, 20), (50, 40)])
    sel = canvas.document.selection
    assert sel is not None and sel.bounds() == (10, 10, 40, 30)
    assert canvas.history.names()[-1] == "Прямокутне виділення"


def test_click_without_drag_deselects(window):
    canvas = new_canvas(window)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (50, 40)])
    drag(canvas, [(80, 50)])
    assert canvas.document.selection is None


def test_shift_adds_alt_subtracts(window):
    canvas = new_canvas(window)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (30, 30)])
    drag(canvas, [(50, 10), (70, 30)], Qt.KeyboardModifier.ShiftModifier)
    sel = canvas.document.selection
    assert sel.contains(20, 20) and sel.contains(60, 20)
    drag(canvas, [(15, 15), (25, 25)], Qt.KeyboardModifier.AltModifier)
    assert not canvas.document.selection.contains(20, 20)


def test_drag_inside_moves_selection(window):
    canvas = new_canvas(window)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (30, 30)])
    drag(canvas, [(20, 20), (30, 25), (40, 30)])
    assert canvas.document.selection.bounds() == (30, 20, 20, 20)


def test_ellipse_and_lasso(window):
    canvas = new_canvas(window)
    window.toolbox.select("elliptical_marquee")
    drag(canvas, [(10, 10), (50, 50)])
    sel = canvas.document.selection
    assert sel.contains(30, 30) and not sel.contains(11, 11)
    window.toolbox.select("lasso")
    drag(canvas, [(60, 10), (90, 10), (90, 50), (60, 50)])
    sel = canvas.document.selection
    assert sel.contains(75, 30) and not sel.contains(30, 30)


def test_polygonal_lasso_double_click_closes(window):
    canvas = new_canvas(window)
    window.toolbox.select("polygonal_lasso")
    for p in [(10, 10), (60, 10), (60, 50)]:
        drag(canvas, [p])
    assert canvas.document.selection is None
    window.tool_controller.double_click(canvas, 10, 50)
    sel = canvas.document.selection
    assert sel is not None and sel.contains(50, 20)


def test_select_menu(window):
    canvas = new_canvas(window)
    doc = canvas.document
    window.select_all()
    assert doc.selection.bounds() == (0, 0, doc.width, doc.height)
    window.deselect()
    assert doc.selection is None
    window.reselect()
    assert doc.selection is not None
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (30, 30)])
    window.select_inverse()
    assert not doc.selection.contains(20, 20) and doc.selection.contains(5, 5)
    window.toggle_undo()
    assert doc.selection.contains(20, 20)


def test_brush_only_inside_selection(window):
    canvas = new_canvas(window)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (50, 50)])
    window.toolbox.select("brush")
    window.colors.set_foreground((255, 0, 0))
    drag(canvas, [(5.5, 30.5), (90.5, 30.5)])
    px = canvas.document.layers[0].pixels
    assert tuple(px[30, 30, :3]) == (255, 0, 0)
    assert tuple(px[30, 70, :3]) == (255, 255, 255)


def test_delete_on_layer_clears_and_on_background_fills(window):
    canvas = new_canvas(window)
    doc = canvas.document
    window.colors.set_background((0, 0, 255))
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (30, 30)])
    window.clear_selection()
    assert tuple(doc.layers[0].pixels[20, 20]) == (0, 0, 255, 255)
    window.layer_via_copy()     # шар-копія виділеного
    layer = doc.layers[doc.active]
    window.clear_selection()
    assert layer.pixels[20, 20, 3] == 0


def test_alt_backspace_fills_foreground(window):
    canvas = new_canvas(window)
    window.colors.set_foreground((0, 255, 0))
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (30, 30)])
    window.fill_with_color(True)
    px = canvas.document.layers[0].pixels
    assert tuple(px[20, 20, :3]) == (0, 255, 0) and tuple(px[40, 40, :3]) == (255, 255, 255)
    assert canvas.history.names()[-1] == "Заливка"


# --- «Переміщення» -----------------------------------------------------------

def _square_layer(window, canvas):
    window.new_layer()
    canvas.document.layers[1].pixels[10:20, 10:20] = (255, 0, 0, 255)
    canvas.document.layers[1].touch()


def test_move_tool_drags_layer(window):
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.toolbox.select("move")
    drag(canvas, [(15, 15), (25, 20), (35, 25)])
    px = canvas.document.layers[1].pixels
    assert tuple(px[25, 35]) == (255, 0, 0, 255) and px[15, 15, 3] == 0
    assert canvas.history.names()[-1] == "Переміщення"


def test_move_tool_duplicate_out_of_canvas_and_back(window):
    """Дублікат шару, пересунутий за край полотна, повертається цілим (як у CS5)."""
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.duplicate_layer()
    window.toolbox.select("move")
    drag(canvas, [(15, 15), (60, 15), (100, 15)])     # квадрат: x від 95 до 105
    layer = canvas.document.layers[2]
    assert (layer.pixels[..., 3] > 0).sum() == 5 * 10
    drag(canvas, [(50, 30), (30, 30), (10, 30)])      # назад на 40
    assert (layer.pixels[..., 3] > 0).sum() == 100
    assert tuple(layer.pixels[15, 64]) == (255, 0, 0, 255)


def test_move_background_without_selection_is_locked(window, monkeypatch):
    canvas = new_canvas(window)
    errors = []
    monkeypatch.setattr(window, "show_error", errors.append)
    window.toolbox.select("move")
    drag(canvas, [(15, 15), (35, 25)])
    assert errors and "закріплено" in errors[0]


def test_move_selected_pixels_with_selection(window):
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (15, 20)])
    before = canvas.document.selection.bounds()
    window.toolbox.select("move")
    drag(canvas, [(12, 12), (32, 12)])
    doc = canvas.document
    assert doc.selection.bounds() == (before[0] + 20,) + before[1:]
    assert tuple(doc.layers[1].pixels[12, 32]) == (255, 0, 0, 255)
    assert doc.layers[1].pixels[12, 12, 3] == 0


def test_ctrl_temporarily_moves(window):
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.toolbox.select("brush")
    drag(canvas, [(15, 15), (25, 15)], Qt.KeyboardModifier.ControlModifier)
    assert tuple(canvas.document.layers[1].pixels[15, 25]) == (255, 0, 0, 255)
    assert window.toolbox.current.id == "brush"


def test_arrows_nudge(window):
    from PySide6.QtTest import QTest
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.toolbox.select("move")
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Right)
    QTest.keyClick(canvas, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    px = canvas.document.layers[1].pixels
    assert tuple(px[20, 11]) == (255, 0, 0, 255) and px[19, 10, 3] == 0
    assert canvas.history.names()[-2:] == ["Переміщення", "Переміщення"]


def test_auto_select_picks_layer(window):
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.new_layer()                      # порожній шар зверху, вибраний
    window.toolbox.select("move")
    window.options_bar.panels["move"].auto_select.setChecked(True)
    drag(canvas, [(15, 15), (20, 15)])
    assert canvas.document.active == 1
    assert tuple(canvas.document.layers[1].pixels[15, 24]) == (255, 0, 0, 255)


def test_arrows_move_selection_outline(window):
    from PySide6.QtTest import QTest
    canvas = new_canvas(window)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (20, 20)])
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Left)
    assert canvas.document.selection.bounds() == (9, 10, 10, 10)
    assert tuple(canvas.document.layers[0].pixels[15, 9]) == (255, 255, 255, 255)


# --- буфер обміну --------------------------------------------------------------

def test_copy_paste_new_layer(window):
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (20, 20)])
    window.copy()
    window.deselect()                   # без виділення — по центру полотна
    window.paste()
    doc = canvas.document
    assert len(doc.layers) == 3 and doc.selection is None
    layer = doc.layers[2]
    ys, xs = (layer.pixels[..., 3] > 0).nonzero()
    assert abs((xs.min() + xs.max()) / 2 - 50) <= 1          # по центру полотна
    assert canvas.history.names()[-1] == "Вставити"


def test_paste_in_place_and_cut(window):
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (20, 20)])
    window.cut()
    doc = canvas.document
    assert doc.layers[1].pixels[15, 15, 3] == 0
    assert canvas.history.names()[-1] == "Вирізати"
    window.paste_in_place()
    assert tuple(doc.layers[2].pixels[15, 15]) == (255, 0, 0, 255)


def test_copy_merged(window):
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(5, 5), (15, 15)])
    window.copy_merged()
    rgba, origin = window.clipboard_image()
    assert tuple(rgba[0, 0]) == (255, 255, 255, 255)        # фон
    assert tuple(rgba[-1, -1]) == (255, 0, 0, 255)          # квадрат


def test_ctrl_j_with_selection_and_shift_ctrl_j(window):
    canvas = new_canvas(window)
    _square_layer(window, canvas)
    window.toolbox.select("rect_marquee")
    drag(canvas, [(10, 10), (15, 20)])
    window.layer_via_copy()
    doc = canvas.document
    assert len(doc.layers) == 3 and doc.layers[2].pixels[15, 18, 3] == 0
    assert doc.layers[2].pixels[15, 12, 3] == 255
    window.toggle_undo()
    window.layer_via_cut()
    assert doc.layers[1].pixels[15, 12, 3] == 0
    assert canvas.history.names()[-1] == "Шар через вирізання"


def test_paste_image_from_other_program(window):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
    canvas = new_canvas(window)
    image = QImage(4, 2, QImage.Format.Format_RGB32)
    image.fill(QColor(0, 128, 255))
    QApplication.clipboard().setImage(image)
    window.paste()
    layer = canvas.document.layers[-1]
    assert tuple(layer.pixels[30, 50]) == (0, 128, 255, 255)
