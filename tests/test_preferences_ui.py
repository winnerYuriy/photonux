"""Вікно «Налаштування» (Ctrl+K) і те, як налаштування діють у програмі."""

from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QDialog

from photonux.core import preferences as pf
from photonux.core import print_layout as pl
from photonux.core import resize as rs
from photonux.ui import app_preferences
from photonux.ui import preferences_dialog as prd
from photonux.ui.image_size_dialog import ImageSizeDialog
from photonux.ui.print_dialog import settings_for

from test_painting_ui import new_canvas


def set_prefs(**values):
    app_preferences.store(pf.Preferences(**values))


def accept_with(monkeypatch, change):
    """Підмінити показ вікна: change(dialog) змінює поля, потім «Гаразд»."""
    seen = {}

    def fake_exec(dialog):
        seen["section"] = dialog.current_section()
        change(dialog)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(prd.PreferencesDialog, "exec", fake_exec)
    return seen


# --- меню ---------------------------------------------------------------------------


def test_menu_is_cs5_submenu_with_ctrl_k_on_general(window):
    actions = window.menu_actions
    general = actions["preferences:general"]
    assert general.shortcut().toString() == "Ctrl+K"
    assert general.text() == "&Основні..."
    for key in ("file_handling", "performance", "units", "guides", "print"):
        assert f"preferences:{key}" in actions
    # Як у CS5, «Налаштування» працюють і без відкритого документа
    assert all(actions[f"preferences:{key}"].isEnabled() for key in prd.SECTIONS)


def test_menu_opens_the_chosen_section(window, monkeypatch):
    seen = accept_with(monkeypatch, lambda d: None)
    window.menu_actions["preferences:print"].trigger()
    assert seen["section"] == prd.PRINT
    window.menu_actions["preferences:general"].trigger()
    assert seen["section"] == prd.GENERAL


# --- вікно ---------------------------------------------------------------------------


def test_dialog_shows_stored_values(qtbot):
    set_prefs(interpolation=rs.BILINEAR, recent_files=4, history_states=55,
              psd_compatibility=pf.PSD_NEVER, autosave=False, print_units="cm",
              print_printer=pl.PDF_PRINTER, preview=False)
    d = prd.PreferencesDialog(app_preferences.stored())
    qtbot.addWidget(d)
    assert d.windowTitle() == "Налаштування"
    assert d.interpolation.currentData() == rs.BILINEAR
    assert d.recent_files.value() == 4
    assert d.history_states.value() == 55
    assert d.psd_compatibility.currentData() == pf.PSD_NEVER
    assert not d.autosave.isChecked() and not d.autosave_minutes.isEnabled()
    assert d.print_units.currentData() == "cm"
    assert d.print_printer.currentData() == pl.PDF_PRINTER
    assert not d.preview.isChecked()
    assert d.preferences() == app_preferences.stored()


def test_prev_next_walk_sections(qtbot):
    d = prd.PreferencesDialog(pf.Preferences())
    qtbot.addWidget(d)
    assert d.current_section() == prd.GENERAL and not d.prev_button.isEnabled()
    d.next_button.click()
    assert d.current_section() == prd.FILE_HANDLING
    for _ in range(4):
        d.next_button.click()
    assert d.current_section() == prd.PRINT and not d.next_button.isEnabled()
    d.prev_button.click()
    assert d.current_section() == prd.GUIDES


def test_missing_printer_is_kept(qtbot):
    d = prd.PreferencesDialog(pf.Preferences(print_printer="Office-Laser"))
    qtbot.addWidget(d)
    assert d.print_printer.currentData() == "Office-Laser"


def test_cancel_changes_nothing(window, monkeypatch):
    monkeypatch.setattr(prd.PreferencesDialog, "exec",
                        lambda d: QDialog.DialogCode.Rejected)
    assert not prd.show_preferences(window)
    assert QSettings().value(pf.KEY_HISTORY_STATES) is None


# --- налаштування діють -------------------------------------------------------------------


def test_ok_stores_and_applies_to_open_window(window, monkeypatch):
    canvas = new_canvas(window)

    def change(d):
        d.history_states.setValue(7)
        d.autosave_minutes.setCurrentIndex(d.autosave_minutes.findData(15))
        d.shift_tool_switch.setChecked(False)

    accept_with(monkeypatch, change)
    window.preferences("performance")
    stored = app_preferences.stored()
    assert stored.history_states == 7 and stored.autosave_minutes == 15
    # Відкритий документ і нові документи
    assert canvas.history.limit == 7
    assert new_canvas(window).history.limit == 7
    # Автозбереження перезапущено з новим інтервалом
    assert window.autosaver.timer.interval() == 15 * 60 * 1000
    # Перемикання інструментів без Shift
    assert window.toolbox.shift_switch is False


def test_history_keeps_only_chosen_number_of_states(window):
    set_prefs(history_states=3)
    canvas = new_canvas(window)
    for _ in range(6):
        window.new_layer()
    # Знімок + 3 кроки
    assert len(canvas.history.names()) == 4


def test_autosave_can_be_turned_off(window, monkeypatch):
    accept_with(monkeypatch, lambda d: d.autosave.setChecked(False))
    window.preferences("file_handling")
    assert not window.autosaver.timer.isActive()


def test_recent_file_list_length(window, tmp_path):
    set_prefs(recent_files=2)
    for name in ("a.png", "b.png", "c.png"):
        path = tmp_path / name
        Image.new("RGB", (8, 8)).save(path)
        window.open_path(path)
    assert [p.rsplit("/", 1)[-1] for p in window.recent_files()] == ["c.png", "b.png"]
    window._fill_recent_menu()
    assert [a.text() for a in window.recent_menu.actions()] == ["c.png", "b.png"]
    set_prefs(recent_files=0)
    window._fill_recent_menu()
    assert not window.recent_menu.actions()[0].isEnabled()   # «(порожньо)»


def test_psd_choice_skips_question(window, monkeypatch):
    from photonux.ui.psd_dialog import remembered_choice
    assert remembered_choice() is None          # «Питати»
    set_prefs(psd_compatibility=pf.PSD_NEVER)
    assert remembered_choice() is False
    set_prefs(psd_compatibility=pf.PSD_ALWAYS)
    assert remembered_choice() is True


def test_image_size_uses_interpolation(window):
    canvas = new_canvas(window)
    set_prefs(interpolation=rs.NEAREST)
    d = ImageSizeDialog(canvas.document, window)
    assert d.method.currentData() == rs.NEAREST
    d.reject()


def test_first_print_uses_print_preferences(window):
    canvas = new_canvas(window)
    set_prefs(print_printer=pl.PDF_PRINTER, print_units="in", print_landscape=True,
              print_center=False, print_fit_media=True, print_bounding_box=True)
    s = settings_for(canvas.document)
    assert (s.printer, s.units, s.landscape, s.center, s.fit_media, s.bounding_box) == (
        pl.PDF_PRINTER, "in", True, False, True, True)
    # Далі документ пам'ятає власні налаштування, як у CS5
    set_prefs()
    assert settings_for(canvas.document).units == "in"


def test_preview_off_in_adjustment_and_filter_dialogs(window):
    from photonux.core import filters as fl
    new_canvas(window)
    set_prefs(preview=False)
    dialog = window.curves()
    assert not dialog.preview_check.isChecked()
    dialog.reject()
    dialog = window.apply_filter(fl.GAUSSIAN_BLUR)
    assert not dialog.preview_check.isChecked()
    dialog.reject()


def wheel(canvas, delta=120, modifiers=Qt.KeyboardModifier.NoModifier):
    center = QPointF(canvas.viewport().rect().center())
    event = QWheelEvent(center, QPointF(canvas.mapToGlobal(center.toPoint())), QPoint(0, 0),
                        QPoint(0, delta), Qt.MouseButton.NoButton, modifiers,
                        Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(canvas.viewport(), event)


def test_zoom_with_scroll_wheel(window):
    canvas = new_canvas(window, 2000, 2000)
    zoom = canvas.zoom
    wheel(canvas)
    assert canvas.zoom == zoom                  # як у CS5 за замовчуванням: прокрутка
    set_prefs(zoom_with_wheel=True)
    wheel(canvas)
    assert canvas.zoom > zoom


# --- «Одиниці й лінійки», «Напрямні, сітка й фрагменти» ------------------------------


def test_units_and_guides_sections_round_trip(qtbot):
    prefs = pf.Preferences(ruler_units="px", guide_color=pf.COLOR_PRESETS["magenta"],
                           guide_style="dashed", grid_color="#123456", grid_style="dots",
                           grid_every=20, grid_units="mm", grid_subdivisions=5)
    d = prd.PreferencesDialog(prefs, prd.UNITS)
    qtbot.addWidget(d)
    assert d.current_section() == prd.UNITS
    assert d.ruler_units.currentData() == "px"
    assert d.guide_color.color() == pf.COLOR_PRESETS["magenta"]
    assert d.guide_color.combo.currentData() == "magenta"
    # Колір не зі списку CS5 — «Власний»
    assert d.grid_color.combo.currentData() == prd.CUSTOM
    assert d.grid_style.currentData() == "dots"
    assert d.grid_every.value() == 20 and d.grid_units.currentData() == "mm"
    assert d.grid_subdivisions.value() == 5
    assert d.preferences() == prefs.normalized()


def test_color_choice_presets_and_custom(qtbot):
    d = prd.PreferencesDialog(pf.Preferences(), prd.GUIDES)
    qtbot.addWidget(d)
    choice = d.guide_color
    choice.combo.setCurrentIndex(choice.combo.findData("yellow"))
    assert d.preferences().guide_color == pf.COLOR_PRESETS["yellow"]
    # «Власний…» відкриває вибір кольору; «Скасувати» лишає попередній
    choice.ask_color = lambda rgb, title: None
    choice.combo.setCurrentIndex(choice.combo.findData(prd.CUSTOM))
    assert d.preferences().guide_color == pf.COLOR_PRESETS["yellow"]
    assert choice.combo.currentData() == "yellow"
    choice.ask_color = lambda rgb, title: (1, 2, 3)
    choice.swatch.click()
    assert d.preferences().guide_color == "#010203"
    assert choice.combo.currentData() == prd.CUSTOM


def test_guides_preferences_reach_open_canvases(window, monkeypatch):
    canvas = new_canvas(window)

    def change(dialog):
        dialog.ruler_units.setCurrentIndex(dialog.ruler_units.findData("px"))
        dialog.guide_color.combo.setCurrentIndex(dialog.guide_color.combo.findData("green"))

    accept_with(monkeypatch, change)
    assert prd.show_preferences(window, prd.UNITS)
    assert canvas.overlay.prefs.ruler_units == "px"
    assert canvas.overlay.prefs.guide_color == pf.COLOR_PRESETS["green"]
