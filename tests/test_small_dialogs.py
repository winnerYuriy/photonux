"""Невеликі діалоги, які досі не мали тестів (аудит: покриття)."""

from types import SimpleNamespace

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QSpinBox

from photonux.ui.layer_properties_dialog import LayerPropertiesDialog, LockGroupDialog
from photonux.ui.quick_mask_dialog import QuickMaskDialog
from photonux.ui.select_modify_dialog import ModifyDialog


# --- «Властивості шару» / «Властивості групи» -----------------------------------

def test_layer_properties_returns_trimmed_name_and_color(qtbot):
    dialog = LayerPropertiesDialog("Шар 1", "red")
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Властивості шару"
    assert dialog.values() == ("Шар 1", "red")
    dialog.name.setText("  Небо  ")
    dialog.color.setCurrentIndex(dialog.color.findData("blue"))
    assert dialog.values() == ("Небо", "blue")


def test_group_properties_title_and_unknown_color(qtbot):
    dialog = LayerPropertiesDialog("Група 1", "no-such-color", group=True)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Властивості групи"
    assert dialog.values()[1] == "none"   # невідомий колір — перший у списку, «Немає»


def test_layer_properties_buttons_accept_and_reject(qtbot):
    dialog = LayerPropertiesDialog("Шар 1", "none")
    qtbot.addWidget(dialog)
    box = dialog.findChild(QDialogButtonBox)
    box.button(QDialogButtonBox.StandardButton.Ok).click()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog = LayerPropertiesDialog("Шар 1", "none")
    qtbot.addWidget(dialog)
    dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Cancel).click()
    assert dialog.result() == QDialog.DialogCode.Rejected


# --- «Заблокувати всі шари в групі» -------------------------------------------------

def test_lock_group_defaults_to_lock_all(qtbot):
    dialog = LockGroupDialog()
    qtbot.addWidget(dialog)
    assert dialog.values() == (False, True)
    # «Зображення» й «Положення» Photonux ще не вміє — ці замки сірі
    assert not dialog.image.isEnabled() and not dialog.position.isEnabled()


def test_lock_group_values_follow_checkboxes(qtbot):
    dialog = LockGroupDialog()
    qtbot.addWidget(dialog)
    dialog.transparency.setChecked(True)
    dialog.all.setChecked(False)
    assert dialog.values() == (True, False)


# --- «Параметри швидкої маски» -------------------------------------------------------

def _settings(**changes):
    values = dict(quick_mask_color=(255, 0, 0), quick_mask_opacity=0.5,
                  quick_mask_masked_areas=True)
    values.update(changes)
    return SimpleNamespace(**values)


def test_quick_mask_dialog_shows_current_settings(qtbot):
    dialog = QuickMaskDialog(_settings(quick_mask_masked_areas=False, quick_mask_opacity=0.37))
    qtbot.addWidget(dialog)
    assert dialog.selected.isChecked() and not dialog.masked.isChecked()
    assert dialog.opacity.value() == 37
    assert "rgb(255, 0, 0)" in dialog.color_button.styleSheet()


def test_quick_mask_apply_writes_settings(qtbot):
    settings = _settings()
    dialog = QuickMaskDialog(settings)
    qtbot.addWidget(dialog)
    dialog.selected.setChecked(True)
    dialog.opacity.setValue(80)
    dialog.apply()
    assert settings.quick_mask_masked_areas is False
    assert settings.quick_mask_opacity == 0.8
    assert settings.quick_mask_color == (255, 0, 0)


def test_quick_mask_cancel_leaves_settings(qtbot):
    settings = _settings()
    dialog = QuickMaskDialog(settings)
    qtbot.addWidget(dialog)
    dialog.opacity.setValue(10)
    dialog.reject()   # без apply() параметри не змінюються
    assert settings.quick_mask_opacity == 0.5


def test_quick_mask_color_from_picker(qtbot, monkeypatch):
    from photonux.ui import color_picker

    class Picker:
        def __init__(self, color, title, parent):
            assert title == "Виберіть колір швидкої маски:"

        def exec(self):
            return QDialog.DialogCode.Accepted

        def color(self):
            return (10.0, 20.0, 30.0, 255)

    monkeypatch.setattr(color_picker, "ColorPickerDialog", Picker)
    settings = _settings()
    dialog = QuickMaskDialog(settings)
    qtbot.addWidget(dialog)
    dialog.color_button.click()
    assert dialog.color == (10, 20, 30)
    assert "rgb(10, 20, 30)" in dialog.color_button.styleSheet()
    dialog.apply()
    assert settings.quick_mask_color == (10, 20, 30)


def test_quick_mask_color_picker_cancel_keeps_color(qtbot, monkeypatch):
    from photonux.ui import color_picker

    class Picker:
        def __init__(self, *args):
            pass

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(color_picker, "ColorPickerDialog", Picker)
    dialog = QuickMaskDialog(_settings())
    qtbot.addWidget(dialog)
    dialog.color_button.click()
    assert dialog.color == (255, 0, 0)


# --- «Виділення → Модифікація» ---------------------------------------------------------

def test_modify_dialog_whole_pixels(qtbot):
    dialog = ModifyDialog("Розширити виділення", "Розширити на:", 1, 100, 5)
    qtbot.addWidget(dialog)
    assert isinstance(dialog.field, QSpinBox)
    assert dialog.windowTitle() == "Розширити виділення"
    assert dialog.value() == 5
    dialog.field.setValue(500)   # більше за межу — обрізається
    assert dialog.value() == 100


def test_modify_dialog_with_decimals(qtbot):
    dialog = ModifyDialog("Розтушовка", "Радіус:", 0.2, 250, 2.5, decimals=1)
    qtbot.addWidget(dialog)
    assert isinstance(dialog.field, QDoubleSpinBox)
    assert dialog.value() == 2.5
    dialog.field.setValue(0.0)
    assert dialog.value() == 0.2


# --- запуск програми ---------------------------------------------------------------------

def test_version_flag_prints_version(monkeypatch, capsys):
    import sys

    from photonux import __version__, app
    monkeypatch.setattr(sys, "argv", ["photonux", "--version"])
    assert app.main() == 0
    assert capsys.readouterr().out.strip() == f"Photonux {__version__}"
