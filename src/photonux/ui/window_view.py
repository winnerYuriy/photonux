"""Частина головного вікна: лінійки, сітка й напрямні з меню «Перегляд» (як у CS5).

Що показано і до чого прив'язувати — спільне для всіх вікон документів і
запам'ятовується між запусками (core/preferences.py, ViewOptions). Самі
напрямні належать документу, тож «Нова напрямна» й «Видалити напрямні» — кроки
«Історії» поточного документа.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import QDialog

from photonux.core import guides as gd
from photonux.core import preferences as pf
from photonux.ui import app_preferences
from photonux.ui.new_guide_dialog import NewGuideDialog

# Перемикач меню → поле ViewOptions
_TOGGLES = {
    "toggle_rulers": "rulers", "toggle_grid": "grid", "toggle_guides": "guides",
    "toggle_snap": "snap", "toggle_lock_guides": "lock_guides",
    "snap_to:guides": "snap_guides", "snap_to:grid": "snap_grid",
    "snap_to:bounds": "snap_bounds",
}
_SNAP_TARGETS = ("snap_guides", "snap_grid", "snap_bounds")


class ViewMixin:
    """Методи меню «Перегляд» для лінійок, сітки й напрямних."""

    def _set_view(self, **changes) -> None:
        app_preferences.store_view(replace(app_preferences.view_options(), **changes))
        self.reload_overlays()
        self.update_actions()

    def reload_overlays(self) -> None:
        """Перечитати налаштування лінійок, сітки й напрямних в усіх вікнах документів."""
        for i in range(self.tabs.count()):
            self.tabs.widget(i).overlay.reload()

    def _flip(self, name: str) -> None:
        view = app_preferences.view_options()
        self._set_view(**{name: not getattr(view, name)})

    def toggle_rulers(self) -> None:
        """Перегляд → Лінійки (Ctrl+R)."""
        self._flip("rulers")

    def toggle_grid(self) -> None:
        """Перегляд → Показати → Сітка (Ctrl+')."""
        self._flip("grid")

    def toggle_guides(self) -> None:
        """Перегляд → Показати → Напрямні (Ctrl+;)."""
        self._flip("guides")

    def toggle_snap(self) -> None:
        """Перегляд → Прив'язка (Shift+Ctrl+;)."""
        self._flip("snap")

    def toggle_lock_guides(self) -> None:
        """Перегляд → Закріпити напрямні (Alt+Ctrl+;)."""
        self._flip("lock_guides")

    def snap_to(self, target: str) -> None:
        """Перегляд → Прив'язати до → Напрямних / Сітки / Меж документа / Усього / Нічого."""
        if target in ("all", "none"):
            self._set_view(**{name: target == "all" for name in _SNAP_TARGETS})
        else:
            self._flip(_TOGGLES[f"snap_to:{target}"])

    def clear_guides(self) -> None:
        """Перегляд → Видалити напрямні."""
        canvas = self.current_canvas()
        if canvas is not None and canvas.document.guides:
            canvas.history.push(gd.clear_guides(canvas.document))
            canvas.viewport().update()

    def ask_new_guide(self, doc) -> gd.Guide | None:
        """Вікно «Нова напрямна»; None — «Скасувати»."""
        dialog = NewGuideDialog(doc.width, doc.height, doc.resolution,
                                app_preferences.stored().ruler_units, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.guide()

    def new_guide(self) -> None:
        """Перегляд → Нова напрямна…"""
        canvas = self.current_canvas()
        if canvas is None:
            return
        guide = self.ask_new_guide(canvas.document)
        if guide is not None:
            canvas.history.push(gd.add_guide(canvas.document, guide))
            canvas.viewport().update()

    def _update_view_checks(self) -> None:
        """Позначки біля перемикачів «Перегляду»; «Прив'язати до…» — лише з «Прив'язкою»."""
        view: pf.ViewOptions = app_preferences.view_options()
        for handler, name in _TOGGLES.items():
            action = self.menu_actions[handler]
            action.setCheckable(True)
            action.setChecked(getattr(view, name))
        if not view.snap:
            for handler in ("snap_to:guides", "snap_to:grid", "snap_to:bounds",
                            "snap_to:all", "snap_to:none"):
                self.menu_actions[handler].setEnabled(False)
