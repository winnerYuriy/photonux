"""Лінійки, сітка й напрямні на полотні та в меню «Перегляд» (як у CS5)."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QKeySequence, QMouseEvent
from PySide6.QtWidgets import QApplication

from photonux.core import guides as gd
from photonux.core import preferences as pf
from photonux.ui import app_preferences
from photonux.ui.guides_overlay import RULER_SIZE
from photonux.ui.new_guide_dialog import NewGuideDialog

from test_painting_ui import drag, new_canvas


def ruler_drag(canvas, ruler, x, y):
    """Потягти з лінійки на полотно й відпустити над точкою документа (x, y)."""
    viewport = canvas.viewport()
    target = viewport.mapToGlobal(canvas.mapFromScene(QPointF(x, y)))
    start = ruler.mapToGlobal(ruler.rect().center())
    for kind, global_pos in ((QMouseEvent.Type.MouseButtonPress, start),
                             (QMouseEvent.Type.MouseMove, target),
                             (QMouseEvent.Type.MouseButtonRelease, target)):
        local = ruler.mapFromGlobal(global_pos)
        released = kind == QMouseEvent.Type.MouseButtonRelease
        buttons = Qt.MouseButton.NoButton if released else Qt.MouseButton.LeftButton
        event = QMouseEvent(kind, QPointF(local), QPointF(global_pos),
                            Qt.MouseButton.LeftButton, buttons,
                            Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(ruler, event)


# --- меню «Перегляд» -----------------------------------------------------------------


def test_view_menu_has_cs5_items_and_shortcuts(window):
    actions = window.menu_actions
    assert actions["toggle_rulers"].shortcut().toString() == "Ctrl+R"
    assert actions["toggle_grid"].shortcut().toString() == "Ctrl+'"
    assert actions["toggle_guides"].shortcut().toString() == "Ctrl+;"
    assert actions["toggle_snap"].shortcut() == QKeySequence("Shift+Ctrl+;")
    assert actions["toggle_lock_guides"].shortcut() == QKeySequence("Alt+Ctrl+;")
    for name in ("snap_to:guides", "snap_to:grid", "snap_to:bounds", "clear_guides",
                 "new_guide"):
        assert name in actions
    # Без документа пункти сірі, як у CS5
    assert not actions["toggle_rulers"].isEnabled()
    assert not actions["new_guide"].isEnabled()


def test_toggles_are_checked_and_remembered(window):
    new_canvas(window)
    actions = window.menu_actions
    assert actions["toggle_guides"].isChecked()
    assert not actions["toggle_rulers"].isChecked()
    actions["toggle_rulers"].trigger()
    actions["snap_to:grid"].trigger()
    assert actions["toggle_rulers"].isChecked()
    assert not actions["snap_to:grid"].isChecked()
    view = app_preferences.view_options()
    assert view.rulers and not view.snap_grid
    # Без «Прив'язки» пункти «Прив'язати до…» сірі
    actions["toggle_snap"].trigger()
    assert not actions["snap_to:guides"].isEnabled()


def test_rulers_take_room_on_every_open_canvas(window):
    first = new_canvas(window)
    second = new_canvas(window)
    window.toggle_rulers()
    for canvas in (first, second):
        assert canvas.viewportMargins().left() == RULER_SIZE
        assert canvas.viewportMargins().top() == RULER_SIZE
        assert canvas.overlay.top.isVisibleTo(canvas)
    window.toggle_rulers()
    assert first.viewportMargins().left() == 0
    assert not first.overlay.top.isVisibleTo(first)


def test_clear_guides_is_one_step_and_needs_guides(window):
    canvas = new_canvas(window)
    assert not window.menu_actions["clear_guides"].isEnabled()
    canvas.history.push(gd.add_guide(canvas.document, gd.Guide(gd.VERTICAL, 20)))
    window.update_actions()
    assert window.menu_actions["clear_guides"].isEnabled()
    window.menu_actions["clear_guides"].trigger()
    assert canvas.document.guides == []
    assert canvas.history.names()[-1] == "Видалити напрямні"
    window.menu_actions["toggle_undo"].trigger()
    assert canvas.document.guides == [gd.Guide(gd.VERTICAL, 20)]


def test_new_guide_dialog_converts_units(qtbot):
    dialog = NewGuideDialog(width=200, height=100, resolution=254)
    qtbot.addWidget(dialog)
    dialog.vertical.setChecked(True)
    dialog.set_position(1.0, "cm")
    assert dialog.guide() == gd.Guide(gd.VERTICAL, 100)
    dialog.horizontal.setChecked(True)
    dialog.set_position(50, "percent")
    assert dialog.guide() == gd.Guide(gd.HORIZONTAL, 50)


def test_new_guide_menu_adds_a_step(window):
    canvas = new_canvas(window)
    window.ask_new_guide = lambda doc: gd.Guide(gd.HORIZONTAL, 30)
    window.menu_actions["new_guide"].trigger()
    assert canvas.document.guides == [gd.Guide(gd.HORIZONTAL, 30)]
    assert canvas.history.names()[-1] == "Нова напрямна"
    window.ask_new_guide = lambda doc: None   # «Скасувати»
    window.new_guide()
    assert len(canvas.history.steps) == 1


# --- напрямні мишею ------------------------------------------------------------------


def test_drag_from_ruler_makes_a_guide(window):
    canvas = new_canvas(window)
    window.toggle_rulers()
    ruler_drag(canvas, canvas.overlay.top, 50, 25)
    ruler_drag(canvas, canvas.overlay.left, 70, 10)
    assert canvas.document.guides == [gd.Guide(gd.HORIZONTAL, 25), gd.Guide(gd.VERTICAL, 70)]
    assert canvas.history.names()[-1] == "Нова напрямна"


def test_move_tool_drags_a_guide_and_off_canvas_deletes_it(window):
    canvas = new_canvas(window)
    canvas.history.push(gd.add_guide(canvas.document, gd.Guide(gd.VERTICAL, 20)))
    window.toolbox.select("move")
    drag(canvas, [(20.5, 30), (40.5, 30)])
    assert canvas.document.guides == [gd.Guide(gd.VERTICAL, 40)]
    assert canvas.history.names()[-1] == "Перемістити напрямну"
    # Закріплені напрямні не рухаються (і «Переміщення» тягне шар)
    window.toggle_lock_guides()
    drag(canvas, [(40.5, 30), (60.5, 30)])
    assert canvas.document.guides == [gd.Guide(gd.VERTICAL, 40)]


def test_marquee_snaps_to_guides(window):
    canvas = new_canvas(window)
    canvas.history.push(gd.add_guide(canvas.document, gd.Guide(gd.VERTICAL, 30)))
    canvas.history.push(gd.add_guide(canvas.document, gd.Guide(gd.HORIZONTAL, 20)))
    window.toolbox.select("rect_marquee")
    drag(canvas, [(28, 22), (45, 40), (60, 40)])
    assert canvas.document.selection.bounds() == (30, 20, 30, 20)
    # Без прив'язки — точно там, де мишею
    window.toggle_snap()
    drag(canvas, [(28, 22), (60, 40)])
    assert canvas.document.selection.bounds() == (28, 22, 32, 18)


def test_grid_and_guides_use_preferences_colors(window):
    app_preferences.store(pf.Preferences(guide_color="#ff00ff", grid_every=10,
                                         grid_units="px"))
    canvas = new_canvas(window)
    window.toggle_grid()
    overlay = canvas.overlay
    assert overlay.prefs.guide_color == "#ff00ff"
    assert overlay.grid_spacing(canvas.document.width) == 10
    # Сітка: рамка притягується до найближчої лінії
    window.toolbox.select("rect_marquee")
    drag(canvas, [(12, 12), (40, 40), (48, 48)])
    assert canvas.document.selection.bounds() == (10, 10, 40, 40)
    # Лише видимий результат: полотно малюється без помилок
    canvas.grab()
