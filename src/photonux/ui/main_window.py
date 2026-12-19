"""Головне вікно Photonux: меню, інструменти, панелі, полотно."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import ClassVar

import numpy as np
from PySide6.QtCore import QCoreApplication, QMimeData, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QImage, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QDialog, QDockWidget, QFileDialog, QLabel, QMainWindow, QMenu, QMessageBox,
    QScrollArea, QTabBar, QTabWidget, QWidget,
)

from photonux import __version__
from photonux.core.i18n import QT_TRANSLATE_NOOP, fill
from photonux.core import adjust as aj
from photonux.core.availability import EditorState, action_states, undo_label
from photonux.core import adjust_layer as al
from photonux.core.adjust import AutoOptions
from photonux.core.colors import ColorPair
from photonux.core import layer_commands as lc
from photonux.core import group_commands as gc
from photonux.core import groups as gr
from photonux.core import text as tx
from photonux.core import text_layer
from photonux.core.clipboard import (
    CUT_NAME, PASTE_NAME, VIA_COPY_NAME, VIA_CUT_NAME, NewLayerFromPixelsCommand,
    merged_pixels, paste_position, selected_pixels,
)
from photonux.core.commands import Command, FlipCommand, RotateCommand
from photonux.core import fill as fill_core
from photonux.core.fill import fill_selection
from photonux.core import filters as fl
from photonux.core.quick_mask import (CHANNEL_NAME as QUICK_MASK_CHANNEL,
                                      EnterQuickMaskCommand, ExitQuickMaskCommand)
from photonux.core import mask as mk
from photonux.core.mask import (current_mask, editing_mask, gray_color, gray_to_rgba,
                                paste_into_mask, patch_for, proxy_for)
from photonux.core import select_modify as sm
from photonux.core.select_color import ColorRange, grow_mask
from photonux.core.selection import SelectCommand, Selection
from photonux.core.document import Document
from photonux.core.brush_presets import PresetList, parse_presets
from photonux.core import style_commands as sc
from photonux.core.gradient_presets import GradientLibrary
from photonux.core.style_library import StyleLibrary
from photonux.core.swatches import SwatchList, parse_swatches
from photonux.core.tool_settings import ToolSettings
from photonux.core.tools import Tool, ToolBox
from photonux.io import limits

from photonux.ui.autosave import Autosaver
from photonux.ui.background import Cancelled, busy_cursor, run_in_background
from photonux.ui.brush_panel import BrushPanel, BrushPresetsPanel
from photonux.ui.canvas_view import CanvasView
from photonux.ui.color_panel import ColorPanel
from photonux.ui.color_picker import ColorPickerDialog
from photonux.ui.file_controller import FileController
from photonux.ui.history_panel import HistoryPanel
from photonux.ui.icons import app_icon, icon
from photonux.ui.adjustments_panel import AdjustmentsPanel
from photonux.ui.layers_panel import LayersPanel
from photonux.ui.clone_source_panel import CloneSourcePanel
from photonux.ui.masks_panel import MasksPanel
from photonux.ui.color_range_dialog import ColorRangeDialog
from photonux.ui.quick_mask_dialog import QuickMaskDialog
from photonux.ui.select_modify_dialog import ModifyDialog
from photonux.ui.options_bar import OptionsBar
from photonux.ui.painting import ToolController
from photonux.ui.styles_panel import StylesPanel
from photonux.ui.swatches_panel import SwatchesPanel
from photonux.ui.menus import (
    MENUS, MENU_ICONS, SHORTCUT_VARIANTS, MASK_ENABLE, MASK_DISABLE, MASK_LINK, MASK_UNLINK,
    HIDE_EFFECTS_TEXT, SHOW_EFFECTS_TEXT, DUPLICATE_LAYER_TEXT, DUPLICATE_GROUP_TEXT,
    DUPLICATE_LAYERS_TEXT, DELETE_LAYER_TEXT, DELETE_GROUP_TEXT, DELETE_LAYERS_TEXT,
    CLIP_CREATE_TEXT, CLIP_RELEASE_TEXT, HIDE_LAYERS_TEXT, SHOW_LAYERS_TEXT, MERGE_DOWN_TEXT,
    MERGE_LAYERS_TEXT, MERGE_GROUP_TEXT, MERGE_CLIPPING_TEXT, UNDO_TEXT, REDO_TEXT,
    CANT_UNDO_TEXT, LAST_FILTER_TEXT,
)
from photonux.ui.toolbox import ToolboxWidget, tool_name
from photonux.ui.type_tool import MASK_TOOLS, TYPE_TOOLS, VERTICAL_TOOLS, TypeState
from photonux.ui.character_panel import CharacterPanel
from photonux.ui.paragraph_panel import ParagraphPanel
from photonux.ui.window_files import FilesMixin
from photonux.ui.window_view import ViewMixin

# Інструменти, для яких цифри 1–0 задають непрозорість самого інструмента, а не шару
PAINT_TOOLS = {"brush", "pencil", "clone_stamp", "pattern_stamp", "eraser", "paint_bucket"}

# Збільшуйте, коли розкладка панелей змінюється несумісно:
# тоді збережена у користувача розкладка просто ігнорується.
LAYOUT_VERSION = 6  # 2 — «Зразки», «Пензель», «Набори пензлів»; 3 — «Маски»;
# 4 — «Джерело клонування»; 5 — «Коригування»; 6 — «Стилі»

TR = "MainWindow"
CLIPBOARD_ORIGIN = "application/x-photonux-origin"   # звідки скопійовано (для «Вставити на місце»)

def tr(text: str) -> str:
    return QCoreApplication.translate(TR, text)


class MainWindow(FilesMixin, ViewMixin, QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._busy = False   # іде робота з файлом у фоновому потоці (див. run_task)
        self.files = FileController(self)   # відкрити, зберегти, закрити — без віджетів
        self.autosaver = Autosaver(self)
        self.setObjectName("main_window")
        self.setWindowTitle("Photonux")
        self.setWindowIcon(app_icon())
        self.resize(1400, 900)

        self.toolbox = ToolBox()
        self.colors = ColorPair()
        self.tool_settings = ToolSettings()
        # Корекції: останні значення (Alt+Ctrl+M / Alt+Ctrl+L) і параметри «Авто»
        self.adjust_settings: dict = {}
        # «Модифікація» і «Колірний діапазон» пам'ятають останні значення (як у CS5)
        self.modify_values: dict = {}
        self.color_range_state = ColorRange()
        self.auto_options = AutoOptions()
        self.adjust_dialog = None
        # Фільтри: останній (Ctrl+F) і останні параметри кожного вікна фільтра
        self.last_filter: tuple[str, dict] | None = None
        self.filter_settings: dict[str, dict] = {}
        from photonux.ui.fill_dialog import FillOptions
        self.fill_options = FillOptions()   # останні значення «Виконати заливку»
        self.brush_presets = load_saved_presets()
        self.brush_presets.add_listener(lambda: save_presets_setting(self.brush_presets))
        # Набір градієнтів (етап 12а): спільний для інструмента, шарів-заливок і стилів
        self.gradient_library = load_saved_gradients()
        self.gradient_library.add_listener(
            lambda: save_gradients_setting(self.gradient_library))
        self.tool_controller = ToolController(self)
        self._untitled_counter = 0

        self.menu_actions: dict[str, QAction] = {}
        self.style_clipboard: dict | None = None   # «Копіювати стиль шару»
        self._build_central()
        self._build_options_bar()
        self._build_docks()
        self._build_status_bar()
        self._build_menus()
        self._build_shortcuts()

        self.toolbox.add_listener(self._on_tool_changed)
        self._on_tool_changed(self.toolbox.current)

        # Початкова розкладка — для «Скинути робоче середовище»
        self._default_state = self.saveState(LAYOUT_VERSION)
        self._restore_layout()

    # --- побудова вікна ---------------------------------------------------

    def _build_central(self) -> None:
        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(lambda _i: self._current_tab_changed())
        self.setCentralWidget(self.tabs)
        self.setAcceptDrops(True)

    def _build_options_bar(self) -> None:
        self.options_bar = OptionsBar(self.tool_settings, self)
        for panel in self.options_bar.panels.values():
            picker = getattr(panel, "picker", None)
            if picker is not None:
                picker.set_presets(self.brush_presets)
                picker.changed.connect(self._brush_changed)
        self.options_bar.panels["gradient"].attach(
            self.gradient_library, self.current_colors, self.ask_color)
        crop = self.options_bar.panels["crop"]
        crop.is_active = lambda: self.tool_controller.cropping.active()
        crop.document = self._document
        crop.ask_color = lambda color: self.ask_color(color, self.tr("Select shield color"))
        crop.window_update = self._update_canvas_overlay
        transform = self.options_bar.transform
        transform.commit_requested.connect(lambda: self.tool_controller.transforming.commit())
        transform.cancel_requested.connect(lambda: self.tool_controller.transforming.cancel())
        transform.edited.connect(self._update_canvas_overlay)
        clone = self.options_bar.panels["clone_stamp"]
        clone.brush_panel_requested.connect(lambda: self.toggle_brush_panel())
        clone.clone_source_requested.connect(lambda: self.toggle_clone_panel())
        healing = self.options_bar.panels["healing_brush"]
        healing.clone_source_requested.connect(lambda: self.toggle_clone_panel())
        self.options_bar.panels["patch"].use_pattern_requested.connect(self.patch_use_pattern)
        stamp = self.options_bar.panels["pattern_stamp"]
        stamp.brush_panel_requested.connect(lambda: self.toggle_brush_panel())
        for tool_id in TYPE_TOOLS:
            type_panel = self.options_bar.panels[tool_id]
            type_panel.state = self.type_state
            type_panel.changed.connect(self._type_panel_changed)
            type_panel.commit_requested.connect(lambda: self.tool_controller.typing.commit())
            type_panel.cancel_requested.connect(lambda: self.tool_controller.typing.cancel())
            type_panel.color_requested.connect(self._pick_type_color)
            type_panel.panels_requested.connect(lambda: self.toggle_type_panels())
            type_panel.orientation_requested.connect(lambda: self.toggle_type_orientation())
        crop.commit_requested.connect(lambda: self._crop_action(commit=True))
        crop.cancel_requested.connect(lambda: self._crop_action(commit=False))
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.options_bar)

    def free_transform(self) -> None:
        """Редагування → Вільне трансформування (Ctrl+T)."""
        canvas = self.current_canvas()
        if canvas is not None:
            self.tool_controller.transforming.start(canvas)

    def _update_canvas_overlay(self) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.viewport().update()

    def _crop_action(self, commit: bool) -> None:
        canvas = self.current_canvas()
        cropping = self.tool_controller.cropping
        if canvas is None:
            cropping.cancel()
        elif commit:
            cropping.commit(canvas)
        else:
            cropping.cancel(canvas)

    def _make_dock(self, object_name: str, title: str, widget: QWidget,
                   area: Qt.DockWidgetArea) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(object_name)
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable | QDockWidget.DockWidgetFeature.DockWidgetMovable
                         | QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.addDockWidget(area, dock)
        return dock

    def _build_docks(self) -> None:
        self.toolbox_widget = ToolboxWidget(self.toolbox, self.colors)
        self.toolbox_widget.swatches.pick_requested.connect(self.pick_color)
        self.toolbox_widget.quick_mask_clicked.connect(self.toggle_quick_mask)
        self.toolbox_widget.quick_mask_options.connect(self.quick_mask_options)
        self.tools_dock = self._make_dock("tools_dock", self.tr("Tools"),
                                          self.toolbox_widget, Qt.DockWidgetArea.LeftDockWidgetArea)

        self.color_panel = ColorPanel(self.colors)
        self.color_panel.pick_requested.connect(self.pick_color)
        self.color_dock = self._make_dock(
            "color_dock", self.tr("Color"), self.color_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        self.swatch_list = load_saved_swatches()
        self.swatch_list.add_listener(lambda: save_swatches_setting(self.swatch_list))
        self.swatches_panel = SwatchesPanel(self.swatch_list, self.colors)
        self.swatches_dock = self._make_dock(
            "swatches_dock", self.tr("Swatches"), self.swatches_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        # Як у CS5: «Колір» і «Зразки» — вкладки однієї групи, спереду «Колір»
        self.tabifyDockWidget(self.color_dock, self.swatches_dock)
        self.color_dock.raise_()
        self.history_panel = HistoryPanel()
        self.history_dock = self._make_dock(
            "history_dock", self.tr("History"), self.history_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        # «Пензель» (F5) і «Набори пензлів» — одна група вкладок поруч з «Історією»
        self.brush_panel = BrushPanel(self.current_brush, self.brush_presets)
        self.brush_panel.changed.connect(self._brush_changed)
        # Палітра «Пензель» висока: у прокрутці, щоб її група не забирала місце «Масок» і «Шарів»
        brush_scroll = QScrollArea()
        brush_scroll.setWidget(self.brush_panel)
        brush_scroll.setWidgetResizable(True)
        brush_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.brush_dock = self._make_dock(
            "brush_dock", self.tr("Brush"), brush_scroll, Qt.DockWidgetArea.RightDockWidgetArea)
        self.brush_presets_panel = BrushPresetsPanel(self.current_brush, self.brush_presets)
        self.brush_presets_panel.changed.connect(self._brush_changed)
        self.brush_presets_dock = self._make_dock(
            "brush_presets_dock", self.tr("Brush Presets"), self.brush_presets_panel,
            Qt.DockWidgetArea.RightDockWidgetArea)
        # «Джерело клонування» — вкладка тієї ж групи (як у CS5 поруч з «Пензлем»)
        self.clone_panel = CloneSourcePanel(self.tool_settings)
        self.clone_panel.changed.connect(self._update_canvas_overlay)
        self.clone_dock = self._make_dock(
            "clone_dock", self.tr("Clone Source"), self.clone_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        self.tabifyDockWidget(self.history_dock, self.brush_dock)
        self.tabifyDockWidget(self.history_dock, self.brush_presets_dock)
        self.tabifyDockWidget(self.history_dock, self.clone_dock)
        self.history_dock.raise_()
        self.brush_panel.presets_requested.connect(lambda: self._show_dock(
            self.brush_presets_dock))
        self.brush_presets_panel.brush_panel_requested.connect(self.toggle_brush_panel)
        # Як у CS5: палітра «Маски» — окрема група над «Шарами»
        self.masks_panel = MasksPanel()
        self.masks_panel.mask_changed.connect(self._mask_target_changed)
        self.masks_dock = self._make_dock(
            "masks_dock", self.tr("Masks"), self.masks_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        # Як у CS5: «Коригування» і «Маски» — вкладки однієї групи
        self.adjustments_panel = AdjustmentsPanel(self)
        self.adjustments_dock = self._make_dock(
            "adjustments_dock", self.tr("Adjustments"), self.adjustments_panel,
            Qt.DockWidgetArea.RightDockWidgetArea)
        self.tabifyDockWidget(self.masks_dock, self.adjustments_dock)
        self.adjustments_dock.raise_()
        self.layers_panel = LayersPanel()
        self.layers_panel.target_changed.connect(self._mask_target_changed)
        self.layers_panel.adjustment_requested.connect(
            lambda kind: self.new_adjustment_layer(kind, ask=False))
        self.layers_panel.fill_requested.connect(
            lambda kind: self.new_fill_layer(kind, ask=False))
        self.layers_panel.adjustment_edit_requested.connect(self.layer_content_options)
        self.layers_panel.type_edit_requested.connect(self.edit_type_layer)
        self.layers_panel.new_group_requested.connect(
            lambda ask: self.new_group_dialog() if ask else self.new_group())
        self.layers_panel.delete_requested.connect(self.delete_layer)
        self.layers_panel.properties_requested.connect(self.layer_properties)
        self.layers_panel.style_requested.connect(self.layer_style_at)
        self.layers_panel.style_moved.connect(self._style_moved)
        self.layers_dock = self._make_dock(
            "layers_dock", self.tr("Layers"), self.layers_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        # «Стилі» — вкладка групи «Колір» / «Зразки», як у CS5
        self.style_library = load_saved_styles()
        self.style_library.add_listener(lambda: save_styles_setting(self.style_library))
        self.styles_panel = StylesPanel(self.style_library)
        self.styles_panel.apply_requested.connect(self.apply_style_preset)
        self.styles_panel.clear_requested.connect(self.clear_layer_style)
        self.styles_panel.new_requested.connect(self.new_style_from_layer)
        self.styles_panel.file_requested.connect(self.styles_file)
        self.styles_dock = self._make_dock(
            "styles_dock", self.tr("Styles"), self.styles_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        self.tabifyDockWidget(self.color_dock, self.styles_dock)
        self.color_dock.raise_()
        # «Символ» і «Абзац»: у CS5 («Основне») вони згорнуті,
        # тому за замовчуванням сховані й відкриваються з «Вікна» чи кнопкою панелі параметрів
        self.character_panel = CharacterPanel()
        self.character_panel.state = self.type_state
        self.character_panel.changed.connect(self._type_panel_changed)
        self.character_panel.color_requested.connect(self._pick_type_color)
        self.character_dock = self._make_dock(
            "character_dock", self.tr("Character"), self._scrolled(self.character_panel),
            Qt.DockWidgetArea.RightDockWidgetArea)
        self.paragraph_panel = ParagraphPanel()
        self.paragraph_panel.state = self.type_state
        self.paragraph_panel.changed.connect(self._type_panel_changed)
        self.paragraph_dock = self._make_dock(
            "paragraph_dock", self.tr("Paragraph"), self._scrolled(self.paragraph_panel),
            Qt.DockWidgetArea.RightDockWidgetArea)
        # Вкладки групи «Історія» / «Пензель»: окремий ряд палітр зробив би стовпчик вищим за екран
        self.tabifyDockWidget(self.history_dock, self.character_dock)
        self.tabifyDockWidget(self.history_dock, self.paragraph_dock)
        self.history_dock.raise_()
        for dock in self.type_docks():
            dock.hide()
            dock.visibilityChanged.connect(lambda _v: self.type_state_changed())

    def right_docks(self) -> list[QDockWidget]:
        return [self.color_dock, self.swatches_dock, self.styles_dock, self.history_dock,
                self.brush_dock, self.brush_presets_dock, self.clone_dock, self.adjustments_dock,
                self.masks_dock, self.layers_dock]

    @staticmethod
    def _scrolled(widget: QWidget) -> QScrollArea:
        """Палітра в прокрутці: її висота не розтягує стовпчик палітр і вікно."""
        scroll = QScrollArea()
        scroll.setWidget(widget)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        return scroll

    def type_docks(self) -> list[QDockWidget]:
        return [self.character_dock, self.paragraph_dock]

    def toggle_type_panels(self) -> None:
        """Кнопка панелі параметрів «Тексту»: показати або сховати «Символ» і «Абзац»."""
        if any(d.isVisible() and not d.visibleRegion().isEmpty() for d in self.type_docks()):
            for dock in self.type_docks():
                dock.hide()
        else:
            self.paragraph_dock.show()
            self._show_dock(self.character_dock)

    def _show_dock(self, dock: QDockWidget) -> None:
        dock.show()
        dock.raise_()

    def toggle_clone_panel(self) -> None:
        """Кнопка штампа на панелі параметрів — показати або сховати «Джерело клонування»."""
        if self.clone_dock.isVisible() and not self.clone_dock.visibleRegion().isEmpty():
            self.clone_dock.hide()
        else:
            self._show_dock(self.clone_dock)

    def clone_source_changed(self) -> None:
        """Джерело штампа задано або змінено — оновити палітру й накладання."""
        panel = getattr(self, "clone_panel", None)
        if panel is not None:
            panel.refresh()
        self._update_canvas_overlay()

    def toggle_brush_panel(self) -> None:
        """F5 — показати або сховати палітру «Пензель», як у CS5."""
        if self.brush_dock.isVisible() and not self.brush_dock.visibleRegion().isEmpty():
            self.brush_dock.hide()
        else:
            self._show_dock(self.brush_dock)

    def current_brush(self):
        """Пензель вибраного інструмента для палітр (None — інструмент без пензля)."""
        tool_id = self.toolbox.current.id
        if tool_id == "eraser" and self.tool_settings.eraser_mode == "block":
            return None
        return self.tool_settings.settings_for(tool_id)

    def _build_status_bar(self) -> None:
        self.zoom_label = QLabel(self)
        self.size_label = QLabel(self)
        self.statusBar().addWidget(self.zoom_label)
        self.statusBar().addWidget(self.size_label)

    def _build_menus(self) -> None:
        self._menus: list[QMenu] = []   # меню, чиї пункти вмикаються за станом
        for title, items in MENUS:
            menu = self.menuBar().addMenu(tr(title))
            if items is None:
                self._fill_window_menu(menu)
            else:
                self._fill_menu(menu, items)
                self._menus.append(menu)
                # Перед показом меню ще раз звірити стан (на випадок, якщо щось
                # змінилося без сигналу, наприклад буфер обміну іншої програми)
                menu.aboutToShow.connect(self.update_actions)
            if title == "&Layer":
                self.layer_menu = menu
        # Вставити можна лише зображення з буфера: стежимо за його змінами
        QApplication.clipboard().dataChanged.connect(self.update_actions)
        self.update_actions()

    def _fill_menu(self, menu: QMenu, items: list) -> None:
        for item in items:
            if item == "-":
                menu.addSeparator()
                continue
            text, second, *rest = item
            if isinstance(second, list):  # підменю
                self._fill_menu(menu.addMenu(tr(text)), second)
                continue
            if second == "recent":
                self.recent_menu = menu.addMenu(tr(text))
                self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
                continue
            shortcut, handler = second, rest[0]
            action = menu.addAction(tr(text))
            if shortcut:
                action.setShortcuts([QKeySequence(k) for k in SHORTCUT_VARIANTS.get(
                    shortcut, [shortcut])])
            if handler:
                self.menu_actions[handler] = action
            if handler in MENU_ICONS:
                action.setIcon(icon(MENU_ICONS[handler]))
            if handler:
                # "метод:аргумент" — один метод для кількох пунктів
                name, _, arg = handler.partition(":")
                action.triggered.connect(
                    lambda _=False, n=name, a=arg: getattr(self, n)(a) if a else getattr(self, n)())
            else:
                action.setEnabled(False)

    def _fill_window_menu(self, menu: QMenu) -> None:
        workspace = menu.addMenu(self.tr("&Workspace"))
        reset = workspace.addAction(self.tr("&Reset Workspace"))
        reset.triggered.connect(self.reset_workspace)
        menu.addSeparator()
        for widget in (self.tools_dock, self.options_bar, *self.right_docks(),
                       *self.type_docks()):
            action = widget.toggleViewAction()
            if widget is self.brush_dock:
                # F5 — як у CS5 (через окрему дію, бо вкладку треба ще й вивести наперед)
                action = QAction(widget.windowTitle(), self)
                action.setShortcut(QKeySequence("F5"))
                action.triggered.connect(self.toggle_brush_panel)
                self.brush_panel_action = action
            menu.addAction(action)

    def _build_shortcuts(self) -> None:
        """Однолітерні клавіші інструментів (V, M, B…) і кольорів (D, X)."""
        keys = sorted({group.key for group in self.toolbox.groups if group.key})
        for key in keys:
            for shift in (False, True):
                action = QAction(self)
                action.setShortcut(QKeySequence(("Shift+" if shift else "") + key))
                action.triggered.connect(
                    lambda _=False, k=key, s=shift: self.toolbox.handle_key(k, s))
                self.addAction(action)
        # Заливка виділення: Alt+Backspace — основним, Ctrl+Backspace — фоновим кольором
        for key, foreground in (("Alt+Backspace", True), ("Ctrl+Backspace", False)):
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(lambda _=False, f=foreground: self.fill_with_color(f))
            self.addAction(action)
        # Alt+Ctrl+M / Alt+Ctrl+L — «Криві» / «Рівні» з останніми значеннями (як у CS5)
        for key, method in (("Alt+Ctrl+M", self.curves), ("Alt+Ctrl+L", self.levels),
                            ("Alt+Ctrl+U", self.hue_saturation)):
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(lambda _=False, m=method: m(last=True))
            self.addAction(action)
        # Shift+Backspace — «Виконати заливку…» (як Shift+F5, у CS5 обидві клавіші)
        action = QAction(self)
        action.setShortcut(QKeySequence("Shift+Backspace"))
        action.triggered.connect(
            lambda _=False: self.menu_actions["fill_dialog"].isEnabled() and self.fill_dialog())
        self.addAction(action)
        # Alt+Ctrl+F — останній фільтр із вікном параметрів (як у CS5)
        action = QAction(self)
        action.setShortcut(QKeySequence("Alt+Ctrl+F"))
        action.triggered.connect(lambda _=False: self.last_filter_again(dialog=True))
        self.addAction(action)
        # Вибір шару вище/нижче (Alt+] / Alt+[), як у CS5
        for key, step in (("Alt+]", 1), ("Alt+[", -1)):
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(lambda _=False, s=step: self.select_layer_step(s))
            self.addAction(action)
        # Цифри: непрозорість шару 1 = 10% … 9 = 90%, 0 = 100%
        for digit in range(10):
            action = QAction(self)
            action.setShortcut(QKeySequence(str(digit)))
            action.triggered.connect(lambda _=False, d=digit: self.opacity_from_digit(d))
            self.addAction(action)
        # [ ] — розмір пензля, Shift+[ ] — жорсткість (як у CS5)
        for keys, method, arg in (
            (["]"], self.change_brush_size, True), (["["], self.change_brush_size, False),
            (["Shift+]", "}"], self.change_brush_hardness, True),
            (["Shift+[", "{"], self.change_brush_hardness, False),
        ):
            action = QAction(self)
            action.setShortcuts([QKeySequence(k) for k in keys])
            action.triggered.connect(lambda _=False, m=method, a=arg: m(a))
            self.addAction(action)
        # Маски, як у CS5: \ — червона плівка, Ctrl+\ — вибрати маску, Ctrl+2 — зображення
        for key, method in (("\\", self.toggle_mask_overlay),
                            ("Ctrl+\\", lambda: self.target_mask(True)),
                            ("Ctrl+2", lambda: self.target_mask(False))):
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(method)
            self.addAction(action)
        for key, method in (("D", self.colors.reset), ("X", self.colors.swap),
                            ("Q", self.toggle_quick_mask)):
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(method)
            self.addAction(action)

    # --- інструменти ------------------------------------------------------

    def _on_tool_changed(self, tool: Tool) -> None:
        self.tool_controller.tool_changed()
        self.options_bar.show_tool(tool)
        self.brush_panel.refresh()
        self.brush_presets_panel.refresh()
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_tool(tool.id)

    def tool_title(self, tool_id: str) -> str:
        """Назва інструмента для повідомлень («Пензель»)."""
        g, i = self.toolbox.find(tool_id)
        return tool_name(self.toolbox.groups[g].tools[i])

    def change_brush_size(self, bigger: bool) -> None:
        if self.tool_settings.change_size(self.toolbox.current.id, bigger):
            self._brush_changed()

    def change_brush_hardness(self, harder: bool) -> None:
        if self.tool_settings.change_hardness(self.toolbox.current.id, harder):
            self._brush_changed()

    def _brush_changed(self) -> None:
        self.options_bar.refresh()
        self.brush_panel.refresh()
        self.brush_presets_panel.refresh()
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.brush_changed()

    # --- документи --------------------------------------------------------

    def current_canvas(self) -> CanvasView | None:
        return self.tabs.currentWidget()

    def current_colors(self) -> tuple:
        """Основний і фоновий кольори (для градієнтів з такими точками)."""
        return tuple(self.colors.foreground), tuple(self.colors.background)

    def ask_color(self, color: tuple[int, int, int], title: str):
        """Діалог «Вибір кольору». None — скасовано."""
        dialog = ColorPickerDialog(color, title, self, swatches=self.swatch_list)
        return dialog.color() if dialog.exec() == QDialog.DialogCode.Accepted else None

    def pick_color(self, foreground: bool) -> None:
        """Клік по квадрату основного (foreground) чи фонового кольору."""
        if foreground:
            color = self.ask_color(self.colors.foreground,
                                   self.tr("Color Picker (Foreground Color)"))
            if color is not None:
                self.colors.set_foreground(color)
        else:
            color = self.ask_color(self.colors.background,
                                   self.tr("Color Picker (Background Color)"))
            if color is not None:
                self.colors.set_background(color)

    # --- історія та дії ---------------------------------------------------

    def _run(self, command: Command) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.history.push(command)

    def rotate_180(self) -> None:
        self._run(RotateCommand(180))

    def rotate_cw(self) -> None:
        self._run(RotateCommand(90))

    def rotate_ccw(self) -> None:
        self._run(RotateCommand(-90))

    def flip_horizontal(self) -> None:
        self._run(FlipCommand(horizontal=True))

    def flip_vertical(self) -> None:
        self._run(FlipCommand(horizontal=False))

    def _end_transform(self) -> bool:
        """Ctrl+Z під час трансформування спершу скасовує його. True — скасовано.
        Під час набору тексту — скасовує останню правку тексту (або сам набір)."""
        typing = self.tool_controller.typing
        if typing.active():
            if typing._undo:
                typing.undo()
            else:
                typing.cancel()
            return True
        if self.tool_controller.transforming.active():
            self.tool_controller.transforming.cancel()
            return True
        return False

    def toggle_undo(self) -> None:
        if self._end_transform():
            return
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.history.toggle_undo()

    def step_backward(self) -> None:
        if self._end_transform():
            return
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.history.undo()

    def step_forward(self) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.history.redo()

    def _history_changed(self, canvas: CanvasView) -> None:
        canvas.refresh()
        self._update_tab_title(canvas)
        if canvas is self.current_canvas():
            self.history_panel.refresh()
            self.layers_panel.refresh()
            self._mask_target_changed()
            self.update_actions()

    def _current_tab_changed(self) -> None:
        canvas = self.current_canvas()
        self.history_panel.set_history(canvas.history if canvas else None)
        self.layers_panel.set_canvas(canvas)
        self.masks_panel.set_canvas(canvas)
        self.adjustments_panel.set_canvas(canvas)
        self._mask_target_changed()
        self._update_status()
        self.update_actions()

    # --- меню «Виділення» і заливка виділення --------------------------

    def _select(self, name: str, selection) -> None:
        canvas = self.current_canvas()
        if canvas is not None and selection is not canvas.document.selection:
            canvas.history.push(SelectCommand(name, selection))

    def select_all(self) -> None:
        doc = self._document()
        if doc is not None:
            self._select(QT_TRANSLATE_NOOP("Commands", "Select All"),
                         Selection.all(doc.width, doc.height))

    def deselect(self) -> None:
        doc = self._document()
        if doc is not None and doc.selection is not None:
            self._select(QT_TRANSLATE_NOOP("Commands", "Deselect"), None)

    def reselect(self) -> None:
        doc = self._document()
        if doc is not None and doc.last_selection is not None:
            self._select(QT_TRANSLATE_NOOP("Commands", "Reselect"), doc.last_selection)

    def select_inverse(self) -> None:
        doc = self._document()
        if doc is not None and doc.selection is not None:
            self._select(QT_TRANSLATE_NOOP("Commands", "Inverse"),
                         doc.selection.inverse(doc.width, doc.height))

    # --- «Колірний діапазон», «Модифікація», «Розширити», «Подібні відтінки» ----

    MODIFY: ClassVar[dict] = {
        # дія: (назва вікна, підпис поля, межі, крок історії)
        "border": (QT_TRANSLATE_NOOP("MainWindow", "Border Selection"),
                   QT_TRANSLATE_NOOP("MainWindow", "Width:"), sm.BORDER_RANGE,
                   QT_TRANSLATE_NOOP("Commands", "Border")),
        "smooth": (QT_TRANSLATE_NOOP("MainWindow", "Smooth Selection"),
                   QT_TRANSLATE_NOOP("MainWindow", "Sample Radius:"), sm.SMOOTH_RANGE,
                   QT_TRANSLATE_NOOP("Commands", "Smooth")),
        "expand": (QT_TRANSLATE_NOOP("MainWindow", "Expand Selection"),
                   QT_TRANSLATE_NOOP("MainWindow", "Expand By:"), sm.EXPAND_RANGE,
                   QT_TRANSLATE_NOOP("Commands", "Expand")),
        "contract": (QT_TRANSLATE_NOOP("MainWindow", "Contract Selection"),
                     QT_TRANSLATE_NOOP("MainWindow", "Contract By:"), sm.CONTRACT_RANGE,
                     QT_TRANSLATE_NOOP("Commands", "Contract")),
        "feather": (QT_TRANSLATE_NOOP("MainWindow", "Feather Selection"),
                    QT_TRANSLATE_NOOP("MainWindow", "Feather Radius:"), sm.FEATHER_RANGE,
                    QT_TRANSLATE_NOOP("Commands", "Feather")),
    }

    def modify_selection(self, kind: str, value=None) -> None:
        """«Виділення → Модифікація»: вікно з одним полем, потім крок історії."""
        doc = self._document()
        if doc is None or doc.selection is None:
            return
        title, label, (low, high), step = self.MODIFY[kind]
        if value is None:
            last = self.modify_values.get(kind, low)
            dialog = ModifyDialog(tr(title), tr(label), low, high, last,
                                  decimals=1 if kind == "feather" else 0, parent=self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            value = dialog.value()
        self.modify_values[kind] = value
        mask = doc.selection.full_mask(doc.width, doc.height)
        with busy_cursor():
            func = {"border": sm.border, "smooth": sm.smooth, "expand": sm.expand,
                    "contract": sm.contract, "feather": sm.feather}[kind]
            result = func(mask, value)
        if kind == "feather" and not sm.has_visible_outline(result):
            # Як у CS5: попередити, але виділення все одно змінити
            self.show_error(self.tr("Warning: No pixels are more than 50% selected. "
                                    "The selection edges will not be visible."))
        self._select(step, Selection._finish(0, 0, result, doc.width, doc.height))

    def _wand_source(self, doc):
        """Пікселі для палички, «Розширити» й «Подібних відтінків»."""
        layer = doc.layers[doc.active]
        if self.tool_settings.wand.sample_all or layer.is_group or not layer.has_pixels:
            return doc.composite()
        return layer.pixels

    def grow_selection(self, contiguous: bool = True) -> None:
        """«Розширити» (суміжні) і «Подібні відтінки» з допуском чарівної палички."""
        doc = self._document()
        if doc is None or doc.selection is None:
            return
        with busy_cursor():
            mask = grow_mask(self._wand_source(doc), doc.selection.full_mask(doc.width, doc.height),
                             self.tool_settings.wand.tolerance, contiguous)
        name = (QT_TRANSLATE_NOOP("Commands", "Grow") if contiguous
                else QT_TRANSLATE_NOOP("Commands", "Similar"))
        self._select(name, Selection._finish(0, 0, mask, doc.width, doc.height))

    def similar_selection(self) -> None:
        self.grow_selection(contiguous=False)

    def color_range(self) -> None:
        """«Колірний діапазон…»."""
        canvas = self.current_canvas()
        if canvas is None:
            return
        self.tool_controller.transforming.commit()
        doc = canvas.document
        dialog = ColorRangeDialog(canvas, self.color_range_state, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        with busy_cursor():
            mask = dialog.mask()
        self._select(QT_TRANSLATE_NOOP("Commands", "Color Range"),
                     Selection._finish(0, 0, mask, doc.width, doc.height))

    def quick_mask_menu(self) -> None:
        """«Редагувати у швидкій масці» — те саме, що клавіша Q."""
        self.toggle_quick_mask()

    def _can_change_pixels(self, doc) -> bool:
        layer = doc.layers[doc.active]
        locked = gr.is_locked(doc.layers, doc.active)
        if locked or not gr.is_shown(doc.layers, doc.active):
            reason = "locked" if locked else "hidden"
            self.show_error(self.layer_blocked_text(reason))
            return False
        if layer.is_text and current_mask(doc) is None:
            return self.ask_rasterize_type()
        if not layer.has_pixels and current_mask(doc) is None:
            self.show_error(self.layer_blocked_text("not_editable"))
            return False
        return True

    def ask_rasterize_type(self) -> bool:
        """Як у CS5: перед малюванням, фільтром чи корекцією текстовий шар треба
        раструвати. True — шар раструвано (можна продовжувати)."""
        canvas = self.current_canvas()
        if canvas is None:
            return False
        doc = canvas.document
        answer = QMessageBox.question(
            self, QCoreApplication.applicationName() or "Photonux",
            self.tr("This type layer must be rasterized before proceeding. "
                    "Its text will no longer be editable. Rasterize the type?"),
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Ok)
        if answer != QMessageBox.StandardButton.Ok:
            return False
        canvas.history.push(text_layer.RasterizeTextCommand(doc.active))
        return True

    def rasterize_type(self) -> None:
        """«Шар → Растрування → Текст»."""
        doc = self._document()
        if doc is not None and doc.layers[doc.active].is_text:
            self._run(text_layer.RasterizeTextCommand(doc.active))

    def edit_type_layer(self, index: int) -> None:
        """Подвійний клік по мініатюрі «T»: правка тексту з виділеним усім текстом (як у CS5)."""
        canvas = self.current_canvas()
        if canvas is None or not canvas.document.layers[index].is_text:
            return
        vertical = canvas.document.layers[index].text.orientation == tx.VERTICAL
        self.toolbox.select("type_vertical" if vertical else "type_horizontal")
        self.tool_controller.typing.begin_edit(canvas, index, select_all=True)

    def toggle_type_orientation(self) -> None:
        """Кнопка орієнтації на панелі параметрів (як у CS5): змінює текст, що
        набирається, або вибраний текстовий шар; без тексту — перемикає інструмент."""
        typing = self.tool_controller.typing
        state = self.type_state()
        other = tx.HORIZONTAL if state.orientation == tx.VERTICAL else tx.VERTICAL
        if typing.active():
            typing.set_orientation(other)
            return
        if self.toolbox.current.id in MASK_TOOLS:
            # Текст-маска шарів не змінює: лише інший інструмент маски
            self.toolbox.select("type_mask_vertical" if other == tx.VERTICAL
                                else "type_mask_horizontal")
            return
        doc = self._document()
        if doc is not None and doc.layers[doc.active].is_text:
            self.type_orientation(other)
            return
        self.toolbox.select("type_vertical" if other == tx.VERTICAL else "type_horizontal")

    def type_orientation(self, orientation: str) -> None:
        """«Шар → Текст → Горизонтальний / Вертикальний»: один крок «Історії»."""
        doc = self._document()
        if doc is None or not doc.layers[doc.active].is_text:
            return
        layer = doc.layers[doc.active]
        if layer.text.orientation == orientation:
            return
        after = layer.text.copy()
        after.orientation = orientation
        self._run(text_layer.ModifyTextCommand(doc.active, layer.text, after,
                                               name=text_layer.ORIENTATION_NAME))

    def type_state(self) -> TypeState:
        """Стан «Тексту» для панелі параметрів і палітр «Символ»/«Абзац»."""
        typing = self.tool_controller.typing
        if typing.active():
            return TypeState(typing.selection_styles(), typing.selection_paragraphs(),
                             typing.draft.antialias, True, typing.draft.kind,
                             typing.current_style(), typing.draft.orientation)
        doc = self._document()
        tool = self.toolbox.current.id
        if doc is not None and doc.layers[doc.active].is_text and tool not in MASK_TOOLS:
            content = doc.layers[doc.active].text
            chars = list(dict.fromkeys(content.char_styles())) or [content.style_at(0)]
            paragraphs = list(dict.fromkeys(content.paragraphs))
            return TypeState(chars, paragraphs, content.antialias, False, content.kind,
                             content.style_at(1 if content.text else 0), content.orientation)
        s = self.tool_settings
        vertical = tool in VERTICAL_TOOLS
        return TypeState([s.type_style], [s.type_paragraph], s.type_antialias, False, None,
                         s.type_style, tx.VERTICAL if vertical else tx.HORIZONTAL)

    def _pick_type_color(self) -> None:
        style = self.type_state().style
        color = self.ask_color(style.color, self.tr("Select text color:"))
        if color is not None:
            self._type_panel_changed("char", {"color": tuple(int(c) for c in color)})

    def type_state_changed(self) -> None:
        """Набір тексту почався, закінчився, змінився курсор чи вибраний шар: оновити
        панель параметрів і відкриті палітри «Символ» і «Абзац»."""
        tool_id = self.toolbox.current.id
        panel = self.options_bar.panels.get(tool_id)
        if panel is not None and tool_id in TYPE_TOOLS:
            panel.refresh()
        for name in ("character", "paragraph"):
            dock = getattr(self, f"{name}_dock", None)
            if dock is not None and dock.isVisible():
                getattr(self, f"{name}_panel").refresh()

    def _type_panel_changed(self, kind: str, changes: dict) -> None:
        """Поле палітри «Символ» чи «Абзац»: як і на панелі параметрів, стає стилем
        нового тексту й діє на виділений текст або вибраний текстовий шар."""
        s = self.tool_settings
        if kind == "char":
            s.type_style = replace(s.type_style, **changes).checked()
        elif kind == "paragraph":
            s.type_paragraph = replace(s.type_paragraph, **changes).checked()
        else:
            s.type_antialias = changes["antialias"]
        self.type_option_changed(kind, changes)
        self.type_state_changed()

    def type_option_changed(self, kind: str, changes: dict) -> None:
        """Поле панелі параметрів «Тексту» змінилося (kind: "char", "paragraph",
        "antialias"). Під час набору — виділеному тексту; інакше, якщо вибрано
        текстовий шар, — усьому шару (один крок «Історії»), як у CS5."""
        typing = self.tool_controller.typing
        if typing.active():
            if kind == "char":
                typing.apply_char(**changes)
            elif kind == "paragraph":
                typing.apply_paragraph(**changes)
            else:
                typing.apply_antialias(changes["antialias"])
            return
        doc = self._document()
        if doc is None or not doc.layers[doc.active].is_text:
            return
        if self.toolbox.current.id in MASK_TOOLS:
            return                      # текст-маска шарів не змінює
        layer = doc.layers[doc.active]
        after = layer.text.copy()
        end = len(after.text)
        if kind == "char":
            after.set_char_style(0, end, **changes)
        elif kind == "paragraph":
            after.set_paragraph_style(0, end, **changes)
        else:
            after.antialias = changes["antialias"]
        if after != layer.text:
            self._run(text_layer.ModifyTextCommand(doc.active, layer.text, after))

    def layer_blocked_text(self, reason: str) -> str:
        if reason == "locked":
            return self.tr("Could not complete your request because the layer is locked.")
        if reason == "not_editable":
            return self.tr("Could not complete your request because the content of the layer "
                           "is not directly editable.")
        return self.tr("Could not complete your request because the target layer is hidden.")

    # --- меню «Зображення → Корекція» ---------------------------------------------

    def _open_adjust(self, dialog_class, kind: str, last: bool):
        """Відкрити діалог корекції для вибраного шару (або маски)."""
        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return None
        doc = canvas.document
        if current_mask(doc) is None and not self._can_change_pixels(doc):
            return None
        previous = self.adjust_settings.get(kind) if last else None
        dialog = dialog_class(self, canvas, previous.copy() if previous is not None else None)
        self.adjust_dialog = dialog
        dialog.finished.connect(lambda _r: setattr(self, "adjust_dialog", None))
        dialog.start()
        return dialog

    def curves(self, last: bool = False):
        """Ctrl+M — «Криві» (Alt+Ctrl+M — з останніми значеннями)."""
        from photonux.ui.curves_dialog import CurvesDialog
        return self._open_adjust(CurvesDialog, "curves", last)

    def levels(self, last: bool = False):
        """Ctrl+L — «Рівні» (Alt+Ctrl+L — з останніми значеннями)."""
        from photonux.ui.levels_dialog import LevelsDialog
        return self._open_adjust(LevelsDialog, "levels", last)

    def brightness_contrast(self, last: bool = False):
        """«Зображення → Корекція → Яскравість/контраст»."""
        from photonux.ui.brightness_dialog import BrightnessContrastDialog
        return self._open_adjust(BrightnessContrastDialog, "brightness_contrast", last)

    def hue_saturation(self, last: bool = False):
        """Ctrl+U — «Відтінок/насиченість» (Alt+Ctrl+U — з останніми значеннями)."""
        from photonux.ui.hue_sat_dialog import HueSaturationDialog
        return self._open_adjust(HueSaturationDialog, "hue_saturation", last)

    def gradient_map(self, last: bool = False):
        """«Зображення → Корекція → Карта градієнта…»."""
        from photonux.ui.gradient_map_dialog import GradientMapDialog
        return self._open_adjust(GradientMapDialog, "gradient_map", last)

    def _run_adjust_command(self, make) -> None:
        """Корекція без діалогу («Інверсія», «Знебарвити», «Авто…»)."""
        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return
        doc = canvas.document
        if current_mask(doc) is None and not self._can_change_pixels(doc):
            return
        command = make(doc)
        if command is not None:
            canvas.history.push(command)

    def invert(self) -> None:
        """Ctrl+I — «Інверсія» (на масці теж, як у CS5)."""
        self._run_adjust_command(
            lambda doc: aj.adjust_command(doc, aj.invert_luts(), aj.INVERT_NAME))

    def desaturate(self) -> None:
        """Shift+Ctrl+U — «Знебарвити» (маска й так сіра — нічого не робить)."""
        self._run_adjust_command(
            lambda doc: None if current_mask(doc) is not None else
            aj.pixel_command(doc, aj.desaturate, aj.DESATURATE_NAME))

    def auto_tone(self) -> None:
        self._run_adjust_command(lambda doc: aj.auto_command(doc, aj.AUTO_TONE))

    def auto_contrast(self) -> None:
        self._run_adjust_command(lambda doc: aj.auto_command(doc, aj.AUTO_CONTRAST))

    def auto_color(self) -> None:
        self._run_adjust_command(lambda doc: aj.auto_command(doc, aj.AUTO_COLOR))

    # --- меню «Фільтр» і «Редагування → Ослабити…» -------------------------------

    def _filter_canvas(self):
        """Полотно, до якого можна застосувати фільтр (None — не можна, з поясненням)."""
        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return None
        doc = canvas.document
        if current_mask(doc) is None and not self._can_change_pixels(doc):
            return None
        return canvas

    def apply_filter(self, key: str, params: dict | None = None, dialog: bool = True):
        """Пункт меню фільтра: вікно параметрів («...») або одразу результат."""
        canvas = self._filter_canvas()
        if canvas is None:
            return None
        spec = fl.FILTERS[key]
        if spec.dialog and dialog:
            from photonux.ui.filter_dialog import FilterDialog
            if params is None:
                params = self.filter_settings.get(key)
            window_ = FilterDialog(self, canvas, key, params)
            self._open_modal(window_)
            return window_
        params = dict(params or spec.defaults)
        if key == fl.ADD_NOISE:
            # Ctrl+F з «Додати шум» дає новий шум, як у CS5
            params["seed"] = int(np.random.default_rng().integers(0, 2**31))
        try:
            command = self.compute_filter(canvas.document, key, params)
        except Cancelled:
            return None
        if command is not None:
            canvas.history.push(command)
        self.remember_filter(key, params)
        return None

    def compute_filter(self, doc, key: str, params: dict):
        """Порахувати фільтр у фоновому потоці (ще не виконаний крок «Історії»).

        Вікно тим часом не зависає, а довгий фільтр можна скасувати:
        тоді виняток Cancelled, і документ лишається як був. Так само, коли
        фільтру забракне пам'яті: тоді спершу зрозуміле повідомлення."""
        try:
            limits.check_memory(fl.memory_needed(doc, key, params), "фільтра")
        except limits.TooLargeError as error:
            self.show_error(str(error))
            raise Cancelled from error
        self._busy = True
        try:
            return run_in_background(self, self.tr("Applying filter…"), fl.filter_command,
                                     doc, key, params, cancellable=True)
        finally:
            self._busy = False

    def _open_modal(self, dialog) -> None:
        self.adjust_dialog = dialog
        dialog.finished.connect(lambda _r: setattr(self, "adjust_dialog", None))
        dialog.start()

    def remember_filter(self, key: str, params: dict) -> None:
        """Запам'ятати фільтр для Ctrl+F і параметри для наступного відкриття вікна."""
        self.last_filter = (key, dict(params))
        if fl.FILTERS[key].dialog:
            self.filter_settings[key] = dict(params)
        self.update_actions()

    def last_filter_again(self, dialog: bool = False):
        """Ctrl+F — повторити останній фільтр; Alt+Ctrl+F — з вікном параметрів."""
        if self.last_filter is None or not self.menu_actions["last_filter_again"].isEnabled():
            return None
        key, params = self.last_filter
        return self.apply_filter(key, dict(params), dialog=dialog)

    def fade(self):
        """Shift+Ctrl+F — «Ослабити…» щойно застосованої дії."""
        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return None
        from photonux.core.fade import can_fade
        if not can_fade(canvas.history):
            return None
        from photonux.ui.filter_dialog import FadeDialog
        dialog = FadeDialog(self, canvas)
        self._open_modal(dialog)
        return dialog

    def _update_last_filter_text(self) -> None:
        """Як у CS5: перший пункт меню «Фільтр» — назва останнього фільтра."""
        action = self.menu_actions["last_filter_again"]
        if self.last_filter is None:
            action.setText(tr(LAST_FILTER_TEXT))
        else:
            name = fl.NAMES[self.last_filter[0]]
            action.setText(QCoreApplication.translate("Commands", name))

    # --- «Розмір зображення» і «Розмір полотна» --------------------------------------

    def exec_dialog(self, dialog) -> bool:
        """Показати модальний діалог; True — «Так» (у тестах підміняється)."""
        return dialog.exec() == QDialog.DialogCode.Accepted

    def image_size(self) -> None:
        """Alt+Ctrl+I — «Розмір зображення»."""
        from photonux.ui.image_size_dialog import ImageSizeDialog
        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return
        dialog = ImageSizeDialog(canvas.document, self)
        if self.exec_dialog(dialog):
            command = dialog.command()
            if command is not None:
                canvas.history.push(command)
                canvas.refresh()

    def canvas_size(self) -> None:
        """Alt+Ctrl+C — «Розмір полотна»."""
        from photonux.ui.image_size_dialog import CanvasSizeDialog
        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return
        dialog = CanvasSizeDialog(canvas.document, self.colors,
                                  lambda c: self.ask_color(c, self.tr("Select canvas extension "
                                                                      "color:")), self)
        if self.exec_dialog(dialog):
            command = dialog.command()
            if command is not None:
                canvas.history.push(command)
                canvas.refresh()

    def clear_selection(self) -> None:
        """Delete: очистити виділене (на «Фоні» — залити фоновим кольором, як у CS5)."""
        canvas = self.current_canvas()
        if canvas is None:
            return
        controller = self.tool_controller
        if controller.selecting.busy():
            controller.key(canvas, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier)  # багатокутне ласо
            return
        doc = canvas.document
        if not self._can_change_pixels(doc):
            return
        layer = doc.layers[doc.active]
        color = self.colors.background if (layer.is_background or layer.lock_transparency
                                           or current_mask(doc) is not None) else None
        self._fill_target(canvas, color, QT_TRANSLATE_NOOP("Commands", "Clear"))

    def _fill_target(self, canvas, color, name: str) -> None:
        """Залити виділення на шарі або (якщо вибрано маску) на масці."""
        doc = canvas.document
        if current_mask(doc) is not None:
            command = patch_for(doc, fill_selection(
                proxy_for(doc), 0, doc.selection, gray_color(color or (0, 0, 0)), name))
        else:
            command = fill_selection(doc, doc.active, doc.selection, color, name)
        canvas.history.push(command)

    def _target_pixels(self, doc) -> np.ndarray:
        """Пікселі, з якими працює буфер обміну: шар або (вибрано маску) сама маска."""
        target = current_mask(doc)
        return gray_to_rgba(target.mask) if target is not None else doc.layers[doc.active].pixels

    def fill_with_color(self, foreground: bool) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if self.tool_controller.selecting.busy():
            self.tool_controller.key(canvas, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
            return
        doc = canvas.document
        if not self._can_change_pixels(doc):
            return
        color = self.colors.foreground if foreground else self.colors.background
        self._fill_target(canvas, color, QT_TRANSLATE_NOOP("Commands", "Fill"))

    def fill_dialog(self):
        """Shift+F5 / Shift+Backspace — «Редагування → Виконати заливку…», як у CS5."""
        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return None
        doc = canvas.document
        if current_mask(doc) is None and not self._can_change_pixels(doc):
            return None
        from photonux.ui.fill_dialog import FillDialog
        on_mask = current_mask(doc) is not None
        layer = doc.layers[doc.active]
        dialog = FillDialog(self, self.fill_options, doc.selection is not None,
                            preserve_allowed=not on_mask and not layer.is_background)
        if not self.exec_dialog(dialog):
            return dialog
        options = dialog.options()
        self.fill_options = options
        colors = {fill_core.FOREGROUND: self.colors.foreground,
                  fill_core.BACKGROUND: self.colors.background,
                  fill_core.COLOR: options.color}
        # Повторна заливка того самого виділення дає новий варіант, як у CS5
        seed = int(np.random.default_rng().integers(0, 2**31))
        with busy_cursor():
            command = fill_core.fill_command(doc, options.use, colors.get(options.use),
                                       options.opacity / 100, options.mode, options.preserve,
                                       seed, pattern=options.pattern)
        if command is not None:
            canvas.history.push(command)
        return dialog

    def patch_use_pattern(self) -> None:
        """«Латка → Використати візерунок»: залатати виділення візерунком."""
        from photonux.core import heal as hl
        from photonux.core.pattern import default_pattern
        from photonux.ui.pattern_widgets import shared_library

        canvas = self.current_canvas()
        if canvas is None:
            return
        doc = canvas.document
        sel = doc.selection
        if sel is None or current_mask(doc) is not None:
            return
        if not self.tool_controller._can_heal(canvas):
            return
        s = self.tool_settings
        pattern = s.patch_pattern
        if pattern is None:
            patterns = shared_library().patterns
            pattern = patterns[0] if patterns else default_pattern()
        with busy_cursor():
            command = hl.pattern_patch_command(
                doc, doc.active, sel.mask.astype(np.float32) / 255.0, pattern,
                s.patch_transparent, self.tr("Patch Tool"), (sel.x, sel.y))
        if command is not None:
            canvas.history.push(command)

    def define_pattern(self) -> None:
        """«Редагування → Визначити візерунок…»: видиме зображення (усі шари, як у CS5)
        у прямокутному виділенні або все — новий візерунок у наборі."""
        from photonux.core.availability import define_pattern_allowed
        from photonux.core.pattern import Pattern
        from photonux.ui.pattern_widgets import shared_library

        doc = self._document()
        if doc is None or not define_pattern_allowed(doc):
            return
        rgba = merged_pixels(doc)
        if doc.selection is not None:
            x, y, w, h = doc.selection.bounds()
            rgba = rgba[y:y + h, x:x + w]
        library = shared_library()
        name = self.ask_pattern_name(Pattern("", rgba), library.next_name())
        if name is None:
            return
        library.add(Pattern(name or library.next_name(), np.array(rgba, np.uint8)))

    def ask_pattern_name(self, pattern, default: str) -> str | None:
        """Вікно «Назва візерунка» з мініатюрою (у тестах підміняється)."""
        from photonux.ui.pattern_widgets import PatternNameDialog
        dialog = PatternNameDialog(pattern, default, self)
        if not self.exec_dialog(dialog):
            return None
        return dialog.name.text().strip()

    # --- меню «Шар» -------------------------------------------------------

    def _document(self) -> Document | None:
        canvas = self.current_canvas()
        return canvas.document if canvas is not None else None

    def _run_if(self, allowed: bool, command: Command) -> None:
        """Виконати дію, якщо вона можлива для поточного документа."""
        if allowed:
            self._run(command)

    def new_layer(self) -> None:
        if self._document() is not None:
            self._run(lc.NewLayerCommand())

    def layer_via_copy(self) -> None:
        """Ctrl+J: без виділення — копія шару, з виділенням — лише виділене."""
        doc = self._document()
        if doc is None:
            return
        if doc.selection is None:
            if doc.layers[doc.active].is_group or len(doc.selected_indices()) > 1:
                # Як у CS5: Ctrl+J з групою чи кількома шарами — їхні копії
                self._run(gc.DuplicateItemsCommand(doc.selected_indices()))
                return
            self._run(lc.LayerViaCopyCommand())
            return
        layer = doc.layers[doc.active]
        if not layer.has_pixels and not layer.is_text:   # з тексту — його пікселі
            self.show_error(self.layer_blocked_text("not_editable"))
            return
        part, x, y = selected_pixels(layer.pixels, doc.selection)
        self._run(NewLayerFromPixelsCommand(VIA_COPY_NAME, part, x, y))

    def layer_via_cut(self) -> None:
        """Shift+Ctrl+J: виділене переходить на новий шар (лише з виділенням)."""
        doc = self._document()
        if doc is None or doc.selection is None or not self._can_change_pixels(doc):
            return
        if not doc.layers[doc.active].has_pixels:
            self.show_error(self.layer_blocked_text("not_editable"))
            return
        part, x, y = selected_pixels(doc.layers[doc.active].pixels, doc.selection)
        self._run(NewLayerFromPixelsCommand(VIA_CUT_NAME, part, x, y, cut=True,
                                            background_color=self.colors.background))

    # --- буфер обміну -----------------------------------------------------

    def _put_clipboard(self, rgba, x: int, y: int) -> None:
        """Картинка в системний буфер (щоб вставити в іншу програму) і місце, звідки вона."""
        h, w = rgba.shape[:2]
        data = np.ascontiguousarray(rgba)
        image = QImage(data.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
        mime = QMimeData()
        mime.setImageData(image)
        mime.setData(CLIPBOARD_ORIGIN, f"{x},{y}".encode())
        QApplication.clipboard().setMimeData(mime)

    def copy(self) -> None:
        doc = self._document()
        if doc is None or doc.selection is None:
            return
        layer = doc.layers[doc.active]
        if not layer.visible:
            self.show_error(self.layer_blocked_text("hidden"))
            return
        self._put_clipboard(*selected_pixels(self._target_pixels(doc), doc.selection))

    def copy_merged(self) -> None:
        doc = self._document()
        if doc is None or doc.selection is None:
            return
        self._put_clipboard(*selected_pixels(merged_pixels(doc), doc.selection))

    def cut(self) -> None:
        canvas = self.current_canvas()
        doc = self._document()
        if doc is None or doc.selection is None or not self._can_change_pixels(doc):
            return
        layer = doc.layers[doc.active]
        self._put_clipboard(*selected_pixels(self._target_pixels(doc), doc.selection))
        color = self.colors.background if (layer.is_background or layer.lock_transparency
                                           or current_mask(doc) is not None) else None
        self._fill_target(canvas, color, CUT_NAME)

    def clipboard_image(self):
        """Картинка з буфера: (rgba, x, y звідки скопійовано або None) чи None."""
        mime = QApplication.clipboard().mimeData()
        if mime is None or not mime.hasImage():
            return None
        image = QImage(mime.imageData()).convertToFormat(QImage.Format.Format_RGBA8888)
        if image.isNull():
            return None
        w, h = image.width(), image.height()
        rgba = np.frombuffer(image.constBits(), np.uint8,
                             count=image.bytesPerLine() * h).reshape(h, image.bytesPerLine())
        rgba = rgba[:, :w * 4].reshape(h, w, 4).copy()
        origin = None
        if mime.hasFormat(CLIPBOARD_ORIGIN):
            try:
                ox, oy = bytes(mime.data(CLIPBOARD_ORIGIN)).decode().split(",")
                origin = (int(ox), int(oy))
            except ValueError:
                origin = None
        return rgba, origin

    def paste(self, in_place: bool = False) -> None:
        doc = self._document()
        if doc is None:
            return
        data = self.clipboard_image()
        if data is None:
            return
        rgba, origin = data
        h, w = rgba.shape[:2]
        x, y = origin if (in_place and origin is not None) else paste_position(doc, w, h)
        canvas = self.current_canvas()
        if editing_mask(doc) and canvas.mask_view == "mask":
            # Як у CS5: коли маску показано (Alt+клік), вставлення йде в саму маску
            self._run(paste_into_mask(doc, rgba, x, y, PASTE_NAME))
            return
        self._run(NewLayerFromPixelsCommand(PASTE_NAME, rgba, x, y))

    def paste_in_place(self) -> None:
        self.paste(in_place=True)

    # --- маски шарів ------------------------------------------------------

    def _add_mask(self, mode: str) -> None:
        doc = self._document()
        if doc is None or not mk.can_add_mask(doc):
            return
        if mode in (mk.REVEAL_SELECTION, mk.HIDE_SELECTION) and doc.selection is None:
            return
        self._run(mk.AddMaskCommand(mode))
        self._mask_target_changed()

    def mask_reveal_all(self) -> None:
        self._add_mask(mk.REVEAL_ALL)

    def mask_hide_all(self) -> None:
        self._add_mask(mk.HIDE_ALL)

    def mask_reveal_selection(self) -> None:
        self._add_mask(mk.REVEAL_SELECTION)

    def mask_hide_selection(self) -> None:
        self._add_mask(mk.HIDE_SELECTION)

    def _masked_layer(self):
        doc = self._document()
        if doc is None or doc.layers[doc.active].mask is None:
            return None, None
        return doc, doc.layers[doc.active]

    def mask_delete(self) -> None:
        doc, layer = self._masked_layer()
        if layer is not None:
            self._end_mask_view()
            self._run(mk.DeleteMaskCommand())

    def mask_apply(self) -> None:
        doc, layer = self._masked_layer()
        if layer is not None and mk.ApplyMaskCommand.allowed(doc):
            self._end_mask_view()
            self._run(mk.ApplyMaskCommand())

    def mask_toggle_enabled(self) -> None:
        doc, layer = self._masked_layer()
        if layer is not None:
            self._run(mk.MaskPropsCommand(doc.active, mask_enabled=not layer.mask_enabled))

    def mask_toggle_linked(self) -> None:
        doc, layer = self._masked_layer()
        if layer is not None:
            self._run(mk.MaskPropsCommand(doc.active, mask_linked=not layer.mask_linked))

    def target_mask(self, on_mask: bool) -> None:
        """Ctrl+\\ — малювати по масці, Ctrl+2 — по зображенню шару."""
        doc = self._document()
        if doc is None:
            return
        layer = doc.layers[doc.active]
        if on_mask and layer.mask is None:
            return
        self.layers_panel.set_target(doc.active, on_mask)

    def toggle_mask_overlay(self) -> None:
        """Клавіша \\: червона плівка маски поверх зображення."""
        canvas = self.current_canvas()
        if canvas is None or canvas.document.layers[canvas.document.active].mask is None:
            return
        canvas.set_mask_view(None if canvas.mask_view == "overlay" else "overlay")

    def _end_mask_view(self) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_mask_view(None)

    def _channel_title(self, doc) -> str:
        """Що зараз редагуємо — для заголовка вкладки, як у CS5:
        «RGB», «Швидка маска» або «Шар 1, Маска шару»."""
        if doc.quick_mask is not None:
            return QCoreApplication.translate("Channels", QUICK_MASK_CHANNEL)
        if editing_mask(doc):
            return self.tr("%1, Layer Mask").replace("%1", doc.layers[doc.active].name)
        return "RGB"

    # --- «Швидка маска» --------------------------------------------------------

    def toggle_quick_mask(self) -> None:
        """Клавіша Q і кнопка під кольорами: увімкнути/вимкнути «Швидку маску»."""
        canvas = self.current_canvas()
        if canvas is None:
            return
        self.tool_controller.transforming.commit()
        doc = canvas.document
        if doc.quick_mask is None:
            s = self.tool_settings
            canvas.history.push(EnterQuickMaskCommand(
                s.quick_mask_masked_areas, s.quick_mask_color, s.quick_mask_opacity))
        else:
            canvas.history.push(ExitQuickMaskCommand())
        self._mask_target_changed()

    def quick_mask_options(self) -> None:
        """Подвійний клік по кнопці: «Параметри швидкої маски»."""
        dialog = QuickMaskDialog(self.tool_settings, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        dialog.apply()
        canvas = self.current_canvas()
        quick = canvas.document.quick_mask if canvas is not None else None
        if quick is not None:
            s = self.tool_settings
            if quick.masked_areas != s.quick_mask_masked_areas:
                # Як у CS5: зміна «Колір показує» інвертує маску, виділення те саме
                quick.mask = 255 - quick.mask
                quick.touch_mask()
            quick.masked_areas = s.quick_mask_masked_areas
            quick.color = s.quick_mask_color
            quick.opacity = s.quick_mask_opacity
            canvas.viewport().update()

    def _mask_target_changed(self) -> None:
        """Вибрано шар чи маску: кольори для маски — лише сірі (як у CS5)."""
        doc = self._document()
        on_mask = doc is not None and current_mask(doc) is not None
        self.colors.set_mask_mode(on_mask)
        self.toolbox_widget.set_quick_mask(doc is not None and doc.quick_mask is not None)
        canvas = self.current_canvas()
        if canvas is not None:
            self._update_tab_title(canvas)
        canvas = self.current_canvas()
        if canvas is not None and canvas.mask_view is not None and (
                doc.layers[doc.active].mask is None):
            canvas.set_mask_view(None)
        panel = getattr(self, "masks_panel", None)
        if panel is not None:
            panel.refresh()
        panel = getattr(self, "adjustments_panel", None)
        if panel is not None:
            panel.sync()

    # --- коригувальні шари (етап 8) ----------------------------------------

    def ask_new_layer(self, name: str):
        """Діалог «Новий шар»: (ім'я, режим, непрозорість, {"color", "clip"}) або None
        (у тестах підміняється)."""
        from photonux.ui.new_layer_dialog import NewLayerDialog
        dialog = NewLayerDialog(name, self)
        if not self.exec_dialog(dialog):
            return None
        return dialog.values() + (dialog.extras(),)

    def new_adjustment_layer(self, kind: str, ask: bool = True, settings=None) -> None:
        """«Шар → Новий коригувальний шар → …» (ask — спершу діалог «Новий шар», як у CS5;
        кнопки палітр «Коригування» і «Шари» створюють шар одразу)."""
        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return
        doc = canvas.document
        name, mode, opacity, extra = None, "normal", 1.0, {}
        if ask:
            default = al.default_name(doc, kind)
            answer = self.ask_new_layer(default)
            if answer is None:
                return
            name, mode, opacity, *rest = answer
            if rest:
                extra = rest[0]
            name = name or default
        if kind == al.GRADIENT_MAP and settings is None:
            # Як у CS5: новий шар «Карта градієнта» — від основного до фонового кольору
            from photonux.core.gradient import foreground_to_background
            from photonux.core.gradient_map import GradientMap
            from photonux.ui.gradient_map_dialog import resolved
            settings = GradientMap(resolved(foreground_to_background(), self.current_colors))
        canvas.history.push(al.NewAdjustmentLayerCommand(kind, name, opacity, mode, settings))
        layer = doc.layers[doc.active]
        if not ask and self.adjustments_panel.clip_new:
            extra = {"clip": True}   # кнопка «Обтравити до шару» в палітрі «Коригування»
        if extra.get("color", "none") != "none":
            layer.color = extra["color"]
        if extra.get("clip") and not layer.clipped and gc.can_clip(doc, doc.active):
            # «Використати попередній шар для створення обтравлювальної маски»
            canvas.history.push(gc.ClippingMaskCommand([doc.active], True))
        self._show_dock(self.adjustments_dock)
        self.adjustments_panel.edit_active()

    # --- шари-заливки (етап 12а) -------------------------------------------------------

    def new_fill_layer(self, kind: str, ask: bool = True) -> None:
        """«Шар → Новий шар-заливка → Колір… / Градієнт…», як у CS5: спершу «Новий шар»
        (ask), потім вибір кольору чи вікно «Заливка градієнтом»; «Скасувати» —
        шару немає."""
        from photonux.core import fill_layer as fl
        from photonux.core.gradient import foreground_to_background
        from photonux.ui.gradient_map_dialog import resolved

        canvas = self.current_canvas()
        if canvas is None or self.adjust_dialog is not None:
            return
        doc = canvas.document
        name, mode, opacity, extra = None, "normal", 1.0, {}
        if ask:
            default = fl.default_name(doc, kind)
            answer = self.ask_new_layer(default)
            if answer is None:
                return
            name, mode, opacity, *rest = answer
            extra = rest[0] if rest else {}
            name = name or default
        if kind == fl.SOLID:
            color = self.ask_color(self.colors.foreground, self.tr("Pick a solid color:"))
            if color is None:
                return
            content = fl.FillContent(fl.SOLID, tuple(color))
        else:
            if kind == fl.PATTERN:
                from photonux.ui.pattern_widgets import shared_library
                patterns = shared_library().patterns
                content = fl.FillContent(fl.PATTERN, pattern=patterns[0].copy()
                                         if patterns else None)
            else:
                content = fl.FillContent(fl.GRADIENT, gradient=resolved(
                    self.tool_settings.gradient.gradient.copy()
                    if self.tool_settings.gradient.gradient is not None
                    else foreground_to_background(), self.current_colors))
            # Показ наживо: тимчасовий шар, поки відкрите вікно
            preview = fl.NewFillLayerCommand(content, name, opacity, mode)
            preview.do(doc)
            layer = preview.layer

            def apply(new_content):
                layer.fill = new_content
                fl.refresh(layer, doc.width, doc.height)
                canvas.viewport().update()

            self._history_changed(canvas)
            content = self.ask_fill_content(content, apply, canvas)
            preview.undo(doc)
            self._history_changed(canvas)
            canvas.refresh()
            if content is None:
                return
        canvas.history.push(fl.NewFillLayerCommand(content, name, opacity, mode))
        layer = doc.layers[doc.active]
        if extra.get("color", "none") != "none":
            layer.color = extra["color"]
        if extra.get("clip") and not layer.clipped and gc.can_clip(doc, doc.active):
            canvas.history.push(gc.ClippingMaskCommand([doc.active], True))

    def ask_fill_content(self, content, apply=None, canvas=None):
        """Вікно шару-заливки градієнтом чи візерунком."""
        from photonux.core import fill_layer as fl
        if content.kind == fl.PATTERN:
            return self.ask_pattern_fill(content, apply, canvas)
        return self.ask_gradient_fill(content, apply, canvas)

    def ask_pattern_fill(self, content, apply=None, canvas=None):
        """Вікно «Заливка візерунком»: нові параметри або None (у тестах підміняється)."""
        from photonux.ui.fill_layer_dialog import PatternFillDialog
        dialog = PatternFillDialog(self, content, apply, canvas)
        if not self.exec_dialog(dialog):
            return None
        return dialog.content.copy()

    def ask_gradient_fill(self, content, apply=None, canvas=None):
        """Вікно «Заливка градієнтом»: нові параметри або None (у тестах підміняється)."""
        from photonux.ui.fill_layer_dialog import GradientFillDialog
        dialog = GradientFillDialog(self, content, apply, canvas)
        if not self.exec_dialog(dialog):
            return None
        return dialog.content.copy()

    def edit_fill_layer(self, index: int | None = None) -> None:
        """Подвійний клік по мініатюрі шару-заливки: змінити колір чи градієнт."""
        from photonux.core import fill_layer as fl

        canvas = self.current_canvas()
        if canvas is None:
            return
        doc = canvas.document
        index = doc.active if index is None else index
        layer = doc.layers[index]
        if not layer.is_fill:
            return
        before = layer.fill.copy()
        if before.kind == fl.SOLID:
            color = self.ask_color(before.color, self.tr("Pick a solid color:"))
            after = None
            if color is not None:
                after = before.copy()
                after.color = tuple(color)
        else:
            def apply(new_content):
                layer.fill = new_content
                fl.refresh(layer, doc.width, doc.height)
                canvas.viewport().update()

            after = self.ask_fill_content(before, apply, canvas)
            layer.fill = before
            fl.refresh(layer, doc.width, doc.height)
            canvas.viewport().update()
        if after is not None and after != before:
            canvas.history.push(fl.ModifyFillCommand(index, before, after))

    def layer_content_options(self) -> None:
        """«Шар → Параметри вмісту шару…»: параметри коригувального шару в палітрі
        (у шару-заливки — його вікно)."""
        doc = self._document()
        if doc is not None and doc.layers[doc.active].is_fill:
            self.edit_fill_layer()
            return
        if doc is not None and doc.layers[doc.active].is_adjustment:
            self._show_dock(self.adjustments_dock)
            self.adjustments_panel.edit_active()

    def duplicate_layer(self) -> None:
        """«Дублювати шар / групу / шари»."""
        doc = self._document()
        if doc is None:
            return
        indices = doc.selected_indices()
        if len(indices) == 1 and not doc.layers[doc.active].is_group:
            self._run(lc.DuplicateLayerCommand())
        else:
            self._run(gc.DuplicateItemsCommand(indices))

    def ask_delete_group(self, name: str) -> str | None:
        """Питання CS5 при видаленні групи: "all" — групу і вміст, "group" — лише
        групу, None — скасувати (у тестах підміняється)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Photonux")
        box.setText(self.tr('Delete the group "%1" and its contents, or delete only the '
                            'group?').replace("%1", name))
        everything = box.addButton(self.tr("Group and Contents"), QMessageBox.ButtonRole.AcceptRole)
        only = box.addButton(self.tr("Group Only"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is everything:
            return "all"
        if box.clickedButton() is only:
            return "group"
        return None

    def delete_layer(self) -> None:
        """Видалити вибрані шари; про групу — питання, як у CS5."""
        doc = self._document()
        if doc is None:
            return
        indices = doc.selected_indices()
        if not gc.DeleteItemsCommand.allowed(doc, indices):
            return
        group_only = False
        if len(indices) == 1 and doc.layers[indices[0]].is_group:
            answer = self.ask_delete_group(doc.layers[indices[0]].name)
            if answer is None:
                return
            group_only = answer == "group"
        if len(indices) == 1 and not group_only and not doc.layers[indices[0]].is_group:
            self._run(lc.DeleteLayerCommand())
        else:
            self._run(gc.DeleteItemsCommand(indices, group_only))

    def layer_from_background(self) -> None:
        doc = self._document()
        if doc is not None:
            self._run_if(lc.BackgroundToLayerCommand.allowed(doc), lc.BackgroundToLayerCommand())

    def _arrange(self, how: str) -> None:
        """«Шар → Упорядкувати»: вибраний шар чи група серед шарів своєї групи."""
        doc = self._document()
        if doc is None:
            return
        plan = gc.arrange_plan(doc, how)
        if plan is not None and gc.MoveItemsCommand.allowed(doc, [doc.active], *plan):
            self._run(gc.MoveItemsCommand([doc.active], *plan))

    def bring_to_front(self) -> None:
        self._arrange("front")

    def bring_forward(self) -> None:
        self._arrange("forward")

    def send_backward(self) -> None:
        self._arrange("backward")

    def send_to_back(self) -> None:
        self._arrange("back")

    def _merge_command(self, doc):
        """Що зробить Ctrl+E, як у CS5: «Об'єднати шари» (кілька вибраних),
        «Об'єднати групу», «Об'єднати обтравлювальну маску» або «Об'єднати з нижнім»."""
        indices = doc.selected_indices()
        if len(indices) > 1:
            return gc.MergeLayersCommand(indices), gc.MergeLayersCommand.allowed(doc, indices)
        if doc.layers[doc.active].is_group:
            return gc.MergeGroupCommand(), gc.MergeGroupCommand.allowed(doc)
        if gr.clipped_above(doc.layers, doc.active):
            return gc.MergeClippingMaskCommand(), gc.MergeClippingMaskCommand.allowed(doc)
        return lc.MergeDownCommand(), lc.MergeDownCommand.allowed(doc)

    def merge_down(self) -> None:
        doc = self._document()
        if doc is not None:
            command, allowed = self._merge_command(doc)
            self._run_if(allowed, command)

    def merge_visible(self) -> None:
        doc = self._document()
        if doc is not None:
            self._run_if(lc.MergeVisibleCommand.allowed(doc), lc.MergeVisibleCommand())

    def flatten_image(self) -> None:
        doc = self._document()
        if doc is not None and len(doc.layers) > 1:
            self._run(lc.FlattenCommand())

    def select_layer_step(self, step: int) -> None:
        """Alt+] — вибрати шар вище, Alt+[ — нижче (не крок історії).

        Як у CS5, шари в згорнутих групах пропускаються."""
        doc = self._document()
        if doc is None:
            return
        rows = [i for i in range(len(doc.layers)) if gr.is_row_visible(doc.layers, i)]
        if doc.active not in rows:
            return
        pos = max(0, min(rows.index(doc.active) + step, len(rows) - 1))
        self.layers_panel.select_layer(rows[pos])

    # --- групи шарів (етап 10) ----------------------------------------------------

    def ask_new_group(self, name: str, title: str | None = None):
        """Вікно «Нова група»: (ім'я, режим, непрозорість, {"color": …}) або None."""
        from photonux.ui.new_layer_dialog import NewLayerDialog
        dialog = NewLayerDialog(name, self, group=True, title=title)
        if not self.exec_dialog(dialog):
            return None
        return dialog.values() + (dialog.extras(),)

    def new_group(self) -> None:
        """Кнопка-папка палітри «Шари»: нова група одразу, без вікна."""
        if self._document() is not None:
            self._run(gc.NewGroupCommand())

    def new_group_dialog(self) -> None:
        """«Шар → Новий → Група…»."""
        doc = self._document()
        if doc is None:
            return
        default = gr.group_name(gr.next_group_number(doc.layers))
        answer = self.ask_new_group(default)
        if answer is None:
            return
        name, mode, opacity, extra = answer
        self._run(gc.NewGroupCommand(name or default, mode, opacity, extra.get("color", "none")))

    def group_from_layers(self) -> None:
        """«Шар → Новий → Група з шарів…»: вікно «Нова група з шарів», потім Ctrl+G."""
        doc = self._document()
        if doc is None:
            return
        indices = doc.selected_indices()
        if not gc.GroupLayersCommand.allowed(doc, indices):
            return
        default = gr.group_name(gr.next_group_number(doc.layers))
        answer = self.ask_new_group(default, self.tr("New Group from Layers"))
        if answer is None:
            return
        name, mode, opacity, extra = answer
        self._run(gc.GroupLayersCommand(indices, name or default, mode, opacity,
                                        extra.get("color", "none")))

    def group_layers(self) -> None:
        """Ctrl+G — вибрані шари в нову групу."""
        doc = self._document()
        if doc is not None:
            indices = doc.selected_indices()
            self._run_if(gc.GroupLayersCommand.allowed(doc, indices),
                         gc.GroupLayersCommand(indices))

    def ungroup_layers(self) -> None:
        """Shift+Ctrl+G — розгрупувати вибрану групу."""
        doc = self._document()
        if doc is not None:
            indices = doc.selected_indices()
            self._run_if(gc.UngroupLayersCommand.allowed(doc, indices),
                         gc.UngroupLayersCommand(indices))

    def clipping_mask(self) -> None:
        """Alt+Ctrl+G — створити обтравлювальну маску або звільнити її (як у CS5)."""
        doc = self._document()
        if doc is None:
            return
        indices = doc.selected_indices()
        clip = not doc.layers[doc.active].clipped
        self._run_if(gc.ClippingMaskCommand.allowed(doc, indices, clip),
                     gc.ClippingMaskCommand(indices, clip))

    def hide_layers(self) -> None:
        """«Сховати шари» / «Показати шари» для вибраних."""
        doc = self._document()
        if doc is None:
            return
        indices = doc.selected_indices()
        show = not doc.layers[doc.active].visible
        name = gc.SHOW_LAYERS_NAME if show else gc.HIDE_LAYERS_NAME
        self._run(gc.SetManyPropsCommand(name, indices, visible=show))

    def ask_layer_properties(self, name: str, color: str, group: bool):
        """Вікно «Властивості шару» / «Властивості групи»: (ім'я, колір) або None."""
        from photonux.ui.layer_properties_dialog import LayerPropertiesDialog
        dialog = LayerPropertiesDialog(name, color, group, self)
        if not self.exec_dialog(dialog):
            return None
        return dialog.values()

    def layer_properties(self) -> None:
        """«Шар → Властивості шару…»: назва й колір рядка в палітрі."""
        doc = self._document()
        if doc is None:
            return
        layer = doc.layers[doc.active]
        answer = self.ask_layer_properties(layer.name, layer.color, layer.is_group)
        if answer is None:
            return
        name, color = answer
        props = {}
        if name and name != layer.name and not layer.is_background:
            props["name"] = name
        if color != layer.color:
            props["color"] = color
        if props and lc.SetLayerPropsCommand.allowed(doc, doc.active, **props):
            self._run(lc.SetLayerPropsCommand(doc.active, **props))

    # --- стилі шару (етап 11) ---------------------------------------------------

    def layer_style(self, page: str = "blending") -> None:
        """«Шар → Стиль шару → …»: вікно «Стиль шару» на сторінці page."""
        doc = self._document()
        if doc is not None:
            self.layer_style_at(doc.active, page)

    def ask_layer_style(self, layer, page: str, apply_preview, light):
        """Показати вікно «Стиль шару»; (стиль, властивості, світло) або None."""
        from photonux.ui.layer_style_dialog import LayerStyleDialog
        dialog = LayerStyleDialog(layer, page, apply_preview, self.ask_color,
                                  self.style_library, light, self,
                                  gradients=self.gradient_library, colors=self.current_colors,
                                  canvas=self.current_canvas())
        self.layer_style_dialog = dialog
        try:
            if not self.exec_dialog(dialog):
                return None
            return dialog.result_style(), dialog.result_props(), tuple(dialog.light)
        finally:
            self.layer_style_dialog = None

    def layer_style_at(self, index: int, page: str = "blending") -> None:
        """Подвійне клацання по шару, кнопка fx чи пункт меню: вікно «Стиль шару»."""
        canvas = self.current_canvas()
        if canvas is None:
            return
        doc = canvas.document
        layer = doc.layers[index]
        if not sc.can_have_style(layer) or (layer.lock_all and not layer.is_group):
            return
        if doc.active != index:
            self.layers_panel.select_layer(index)
        before = (layer.style, layer.opacity, layer.blend_mode, layer.fill_opacity,
                  doc.global_angle, doc.global_altitude)

        def restore() -> None:
            (layer.style, layer.opacity, layer.blend_mode, layer.fill_opacity,
             doc.global_angle, doc.global_altitude) = before

        def apply_preview(style, props, light) -> None:
            restore()
            if style is not None:
                layer.style = style
                for key, value in props.items():
                    setattr(layer, key, value)
                doc.global_angle, doc.global_altitude = light
            canvas.refresh()

        answer = self.ask_layer_style(layer, page, apply_preview,
                                      (doc.global_angle, doc.global_altitude))
        restore()
        canvas.refresh()
        if answer is None:
            return
        style, props, light = answer
        if light != (doc.global_angle, doc.global_altitude):
            self._run(sc.GlobalLightCommand(*light))
        changes = {"style": style}
        for key, value in props.items():
            if getattr(layer, key) != value:
                changes[key] = value
        if layer.style == style or (layer.style is None and style.is_empty()):
            del changes["style"]
        if changes:
            self._run(sc.SetStyleCommand({index: changes}))

    def copy_layer_style(self) -> None:
        doc = self._document()
        if doc is not None:
            self.style_clipboard = sc.copied_style(doc.layers[doc.active])
            self.update_actions()

    def paste_layer_style(self) -> None:
        doc = self._document()
        if doc is not None and self.style_clipboard is not None:
            command = sc.paste_style(doc, doc.selected_indices(), self.style_clipboard)
            if command.changes:
                self._run(command)

    def clear_layer_style(self) -> None:
        doc = self._document()
        if doc is not None:
            command = sc.clear_style(doc, doc.selected_indices())
            if command.changes:
                self._run(command)

    def global_light(self) -> None:
        """«Глобальне освітлення…»: кут і висота для всіх ефектів документа."""
        from photonux.ui.layer_style_dialog import GlobalLightDialog
        canvas = self.current_canvas()
        if canvas is None:
            return
        doc = canvas.document
        before = (doc.global_angle, doc.global_altitude)
        dialog = GlobalLightDialog(*before, self)

        def preview(angle, altitude) -> None:
            doc.global_angle, doc.global_altitude = angle, altitude
            canvas.refresh()
        dialog.changed.connect(preview)
        accepted = self.exec_dialog(dialog)
        doc.global_angle, doc.global_altitude = before
        canvas.refresh()
        if accepted and dialog.values() != before:
            self._run(sc.GlobalLightCommand(*dialog.values()))

    def create_layers(self) -> None:
        doc = self._document()
        if doc is not None and sc.CreateLayersCommand.allowed(doc):
            self._run(sc.CreateLayersCommand())

    def toggle_all_effects(self) -> None:
        doc = self._document()
        if doc is not None and sc.any_effects(doc):
            command = sc.show_all_effects(doc, sc.all_effects_hidden(doc))
            if command.changes:
                self._run(command)

    def scale_effects(self) -> None:
        from photonux.ui.layer_style_dialog import ScaleEffectsDialog
        doc = self._document()
        if doc is None:
            return
        dialog = ScaleEffectsDialog(self)
        if self.exec_dialog(dialog) and dialog.scale.value() != 100:
            command = sc.scale_effects(doc, doc.selected_indices(), dialog.scale.value() / 100)
            if command.changes:
                self._run(command)

    def apply_style_preset(self, index: int, add: bool) -> None:
        """Клацання в палітрі «Стилі» (Shift — додати до наявного)."""
        doc = self._document()
        if doc is None or not 0 <= index < len(self.style_library.styles):
            return
        preset = self.style_library.styles[index]
        command = sc.apply_preset(doc, doc.selected_indices(), preset.style, add,
                                  preset.blending)
        if command.changes:
            self._run(command)

    def new_style_from_layer(self) -> None:
        """«Новий стиль…» з палітри «Стилі»: стиль вибраного шару."""
        from photonux.ui.layer_style_dialog import NewStyleDialog
        from photonux.core.layer_style import LayerStyle
        doc = self._document()
        if doc is None:
            return
        layer = doc.layers[doc.active]
        dialog = NewStyleDialog(self.style_library.next_name(), self)
        if self.exec_dialog(dialog):
            style = layer.style if layer.style is not None and dialog.effects.isChecked() \
                else LayerStyle()
            blending = {"opacity": layer.opacity, "blend_mode": layer.blend_mode,
                        "fill_opacity": layer.fill_opacity} if dialog.blending.isChecked() \
                else None
            self.style_library.add(dialog.name.text().strip() or self.style_library.next_name(),
                                   style, blending)

    def ask_styles_path(self, save: bool) -> Path | None:
        """Вікно вибору файла .asl (у тестах підміняється)."""
        start = QSettings().value("files/last_dir", str(Path.home()))
        filters = self.tr("Styles (*.asl)")
        if save:
            path, _ = QFileDialog.getSaveFileName(self, self.tr("Save Styles"),
                                                  str(Path(start) / "Styles.asl"), filters)
        else:
            path, _ = QFileDialog.getOpenFileName(self, self.tr("Load Styles"), str(start),
                                                  filters)
        if not path:
            return None
        path = Path(path)
        return path if not save or path.suffix.lower() == ".asl" else path.with_suffix(".asl")

    def styles_file(self, action: str) -> None:
        """Меню палітри «Стилі»: «Завантажити / Зберегти / Замінити стилі…» (.asl)."""
        from photonux.io import asl
        path = self.ask_styles_path(action == "save")
        if path is None:
            return
        try:
            if action == "save":
                asl.save(path, self.style_library.styles)
                return
            presets = asl.load(path)
        except (OSError, asl.AslError) as error:
            QMessageBox.warning(self, "Photonux", fill(self.tr("Could not open or save the "
                                                               "styles file %1:\n%2"),
                                                       path.name, error))
            return
        if action == "replace":
            self.style_library.replace(presets)
        else:
            self.style_library.extend(presets)
        # Як у CS5: візерунки зі стилів додаються й до набору візерунків
        try:
            from photonux.ui.pattern_widgets import shared_library
            library = shared_library()
            known = {p.id for p in library.patterns}
            new = [p for p in asl.patterns_of(path) if p.id not in known]
            if new:
                library.extend(new)
        except (OSError, ValueError, asl.AslError):
            pass

    def _style_moved(self, source: int, target: int, copy: bool) -> None:
        """Перетягування fx з шару на шар (Alt — копія) чи на кошик (target = -1)."""
        doc = self._document()
        if doc is None or doc.layers[source].style is None:
            return
        if target < 0:
            self._run(sc.SetStyleCommand({source: {"style": None}}, sc.CLEAR_STYLE))
            return
        if target == source or not sc.can_have_style(doc.layers[target]):
            return
        changes = {target: {"style": doc.layers[source].style.copy()}}
        if not copy:
            changes[source] = {"style": None}
        self._run(sc.SetStyleCommand(changes, sc.COPY_STYLE if copy else sc.MOVE_STYLE))

    def ask_lock_group(self):
        """Вікно «Заблокувати всі шари в групі»: (прозорість, усе) або None."""
        from photonux.ui.layer_properties_dialog import LockGroupDialog
        dialog = LockGroupDialog(self)
        if not self.exec_dialog(dialog):
            return None
        return dialog.values()

    def lock_group_layers(self) -> None:
        doc = self._document()
        if doc is None or not doc.layers[doc.active].is_group:
            return
        answer = self.ask_lock_group()
        if answer is None:
            return
        command = gc.lock_group_command(doc, doc.active, *answer)
        if command is not None:
            self._run(command)

    def select_all_layers(self) -> None:
        """Alt+Ctrl+A — вибрати всі шари, крім «Фону» (як у CS5)."""
        doc = self._document()
        if doc is None:
            return
        indices = [i for i, l in enumerate(doc.layers) if not l.is_background]
        if not indices:
            return
        doc.select_layers(indices, doc.active if doc.active in indices else None)
        self.layers_panel.refresh()
        self._mask_target_changed()

    def opacity_from_digit(self, digit: int) -> None:
        """Цифри, як у CS5: 1 = 10% … 0 = 100%. Для малювальних інструментів —
        непрозорість інструмента, для решти — непрозорість вибраного шару."""
        tool = self.toolbox.current.id
        if tool in PAINT_TOOLS:
            if self.tool_settings.set_opacity(tool, 1.0 if digit == 0 else digit / 10):
                self.options_bar.refresh()
            return
        doc = self._document()
        if doc is None:
            return
        value = 1.0 if digit == 0 else digit / 10
        if (doc.layers[doc.active].opacity != value
                and lc.SetLayerPropsCommand.allowed(doc, doc.active, opacity=value)):
            self._run(lc.SetLayerPropsCommand(doc.active, opacity=value))

    def _clipboard_has_image(self) -> bool:
        mime = QApplication.clipboard().mimeData()
        return mime is not None and mime.hasImage()

    def update_actions(self) -> None:
        """Увімкнути чи вимкнути пункти меню за поточним станом, як у CS5
        (правила — у photonux.core.availability). Сірі пункти не реагують і на
        гарячі клавіші."""
        if not hasattr(self, "menu_actions") or "toggle_undo" not in self.menu_actions:
            return  # меню ще будується
        canvas = self.current_canvas()
        doc = canvas.document if canvas is not None else None
        history = canvas.history if canvas is not None else None
        controller = self.tool_controller
        busy = (controller.transforming.active() or controller.cropping.active()
                or controller.typing.active())
        states = action_states(EditorState(doc, history, self._clipboard_has_image(), busy,
                                           last_filter=self.last_filter is not None,
                                           style_clipboard=self.style_clipboard is not None))
        for name, action in self.menu_actions.items():
            action.setEnabled(states.get(name, True))
        self._update_undo_text(history)
        self.type_state_changed()       # вибрано інший шар — інші значення на панелі й палітрах
        self._update_mask_texts(doc)
        self._update_layer_texts(doc)
        self.menu_actions["toggle_all_effects"].setText(
            tr(SHOW_EFFECTS_TEXT) if doc is not None and sc.all_effects_hidden(doc)
            else tr(HIDE_EFFECTS_TEXT))
        self.styles_panel.set_enabled_for_document(doc is not None)
        # «Латка → Використати візерунок» — лише з виділенням, як у CS5
        patch = self.options_bar.panels.get("patch")
        if patch is not None:
            patch.use_pattern.setEnabled(doc is not None and doc.selection is not None)
        self._update_last_filter_text()
        quick = self.menu_actions["quick_mask_menu"]
        quick.setCheckable(True)
        quick.setChecked(doc is not None and doc.quick_mask is not None)
        # «Шар → Текст → Горизонтальний / Вертикальний»: позначка біля орієнтації шару
        layer = doc.layers[doc.active] if doc is not None else None
        for orientation in tx.ORIENTATIONS:
            action = self.menu_actions[f"type_orientation:{orientation}"]
            action.setCheckable(True)
            action.setChecked(layer is not None and layer.is_text
                              and layer.text.orientation == orientation)
        self._update_view_checks()
        for menu in self._menus:
            self._update_submenus(menu)

    def _update_undo_text(self, history) -> None:
        kind, _name = undo_label(history)
        step = ""
        if kind != "none":
            # Назву бере сам крок: «Ослабити: …» складається з двох назв
            index = history.position if kind == "redo" else history.position - 1
            step = history.steps[index].title()
        text = {"undo": tr(UNDO_TEXT), "redo": tr(REDO_TEXT)}.get(kind, tr(CANT_UNDO_TEXT))
        self.menu_actions["toggle_undo"].setText(text.replace("%1", step))

    def _update_mask_texts(self, doc) -> None:
        """Як у CS5: пункти маски показують, що станеться («Вимкнути» / «Увімкнути»)."""
        layer = doc.layers[doc.active] if doc is not None else None
        has_mask = layer is not None and layer.mask is not None
        self.menu_actions["mask_toggle_enabled"].setText(
            tr(MASK_ENABLE) if has_mask and not layer.mask_enabled else tr(MASK_DISABLE))
        self.menu_actions["mask_toggle_linked"].setText(
            tr(MASK_LINK) if has_mask and not layer.mask_linked else tr(MASK_UNLINK))

    def _update_layer_texts(self, doc) -> None:
        """Як у CS5: пункти «Шар» показують, з чим працюватимуть (група, кілька шарів)."""
        texts = {"duplicate_layer": DUPLICATE_LAYER_TEXT, "delete_layer": DELETE_LAYER_TEXT,
                 "clipping_mask": CLIP_CREATE_TEXT, "hide_layers": HIDE_LAYERS_TEXT,
                 "merge_down": MERGE_DOWN_TEXT}
        if doc is not None:
            layer = doc.layers[doc.active]
            several = len(doc.selected_indices()) > 1
            if several:
                texts["duplicate_layer"] = DUPLICATE_LAYERS_TEXT
                texts["delete_layer"] = DELETE_LAYERS_TEXT
                texts["merge_down"] = MERGE_LAYERS_TEXT
            elif layer.is_group:
                texts["duplicate_layer"] = DUPLICATE_GROUP_TEXT
                texts["delete_layer"] = DELETE_GROUP_TEXT
                texts["merge_down"] = MERGE_GROUP_TEXT
            elif gr.clipped_above(doc.layers, doc.active):
                texts["merge_down"] = MERGE_CLIPPING_TEXT
            if layer.clipped and not layer.is_group:
                texts["clipping_mask"] = CLIP_RELEASE_TEXT
            if not layer.visible:
                texts["hide_layers"] = SHOW_LAYERS_TEXT
        for name, text in texts.items():
            self.menu_actions[name].setText(tr(text))

    def _update_submenus(self, menu: QMenu) -> bool:
        """Підменю, у якому всі пункти сірі, теж сіре (як «Експорт» у CS5).
        Повертає, чи є в меню хоч один активний пункт."""
        any_enabled = False
        for action in menu.actions():
            if action.isSeparator():
                continue
            sub = action.menu()
            if sub is not None and sub is not self.recent_menu:
                action.setEnabled(self._update_submenus(sub))
            any_enabled = any_enabled or action.isEnabled()
        return any_enabled

    def _update_tab_title(self, canvas: CanvasView) -> None:
        index = self.tabs.indexOf(canvas)
        if index >= 0:
            # Як у класичних редакторах: «Назва @ 100% (RGB/8) *»
            mark = " *" if canvas.history.dirty else ""
            self.tabs.setTabText(
                index, f"{canvas.document.name} @ {format_zoom(canvas.zoom)} "
                       f"({self._channel_title(canvas.document)}/8){mark}")
        self._update_status()

    def _update_status(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            self.zoom_label.setText("")
            self.size_label.setText("")
            return
        w, h = canvas.document.size()
        self.zoom_label.setText(format_zoom(canvas.zoom))
        self.size_label.setText(fill(self.tr("%1 × %2 px"), w, h))

    # --- меню «Перегляд» --------------------------------------------------

    def _with_canvas(self, method: str) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            getattr(canvas, method)()

    def zoom_in(self) -> None:
        self._with_canvas("zoom_in")

    def zoom_out(self) -> None:
        self._with_canvas("zoom_out")

    def fit_on_screen(self) -> None:
        self._with_canvas("fit_on_screen")

    def actual_pixels(self) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_zoom(1.0)

    # --- довідка ----------------------------------------------------------

    def about_text(self) -> str:
        return (self.tr("Photonux %1 — raster image editor for Linux.").replace("%1", __version__)
                + "\n" + self.tr("Icons: Tabler Icons (MIT License)."))

    def show_about(self) -> None:
        QMessageBox.about(self, self.tr("About Photonux"), self.about_text())

    def preferences(self, section: str = "general") -> None:
        """Редагування → Налаштування (Ctrl+K — «Основні»), див. ui/preferences_dialog.py."""
        from photonux.ui.preferences_dialog import show_preferences
        show_preferences(self, section)

    # --- розкладка панелей -----------------------------------------------

    def _restore_layout(self) -> None:
        settings = QSettings()
        geometry = settings.value("window/geometry")
        state = settings.value("window/state")
        if geometry is not None:
            self.restoreGeometry(geometry)
        if state is None or not self.restoreState(state, LAYOUT_VERSION):
            QTimer.singleShot(0, self._default_dock_sizes)
        self.toolbox_widget.set_columns(int(settings.value("toolbox/columns", 1)))

    def _default_dock_sizes(self) -> None:
        """Висоти груп праворуч за замовчуванням: «Коригування»/«Маски» і «Шари» — найвищі,
        «Історія» з пензлями поступається їм (як у CS5)."""
        self.resizeDocks([self.color_dock, self.history_dock, self.adjustments_dock,
                          self.layers_dock],
                         [150, 110, 330, 300], Qt.Orientation.Vertical)
        self._hide_stale_tab_bars()

    def _hide_stale_tab_bars(self) -> None:
        """Сховати зайву смугу вкладок, яку Qt інколи лишає від групи «Історія»
        (у ній частина вкладок справжньої групи, і вона перекриває «Маски»)."""
        bars = [b for b in self.findChildren(QTabBar)
                if b.parent() is self and b.isVisible()]
        tabs = {b: [b.tabText(i) for i in range(b.count())] for b in bars}
        for bar in bars:
            mine = tabs[bar]
            if any(other is not bar and len(tabs[other]) > len(mine)
                   and tabs[other][:len(mine)] == mine for other in bars):
                bar.hide()

    def save_layout(self) -> None:
        settings = QSettings()
        settings.setValue("window/geometry", self.saveGeometry())
        settings.setValue("window/state", self.saveState(LAYOUT_VERSION))
        settings.setValue("toolbox/columns", self.toolbox_widget.columns)
        settings.sync()

    def reset_workspace(self) -> None:
        """Вікно → Робоче середовище → Скинути."""
        self.restoreState(self._default_state, LAYOUT_VERSION)
        for dock in (self.tools_dock, *self.right_docks()):
            dock.setFloating(False)
            dock.show()
        for dock in self.type_docks():
            dock.setFloating(False)
            dock.hide()
        self.options_bar.show()
        self.toolbox_widget.set_columns(1)
        self._default_dock_sizes()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._busy:   # файл саме пишеться — закривати не можна
            event.ignore()
            return
        # Спершу питаємо про незбережені документи; «Скасувати» зупиняє вихід
        for i in reversed(range(self.tabs.count())):
            if not self._close_tab(i):
                event.ignore()
                return
        self.save_layout()
        self.autosaver.shutdown()
        super().closeEvent(event)


def load_saved_swatches() -> SwatchList:
    """Зразки з налаштувань (або стандартний набір, якщо їх ще немає чи файл зіпсовано)."""
    text = QSettings().value("swatches/list", "")
    if text:
        try:
            return SwatchList(parse_swatches(str(text)))
        except (ValueError, KeyError, TypeError):
            pass
    return SwatchList()


def save_swatches_setting(swatches: SwatchList) -> None:
    QSettings().setValue("swatches/list", swatches.to_json())


def load_saved_styles() -> StyleLibrary:
    """Набір палітри «Стилі» з налаштувань (або власний набір за замовчуванням)."""
    text = QSettings().value("styles/library", "")
    if text:
        try:
            return StyleLibrary.from_json(str(text))
        except (ValueError, KeyError, TypeError):
            pass
    return StyleLibrary()


def save_styles_setting(library: StyleLibrary) -> None:
    QSettings().setValue("styles/library", library.to_json())


def load_saved_gradients() -> GradientLibrary:
    """Набір градієнтів з налаштувань (або власний набір за замовчуванням)."""
    text = QSettings().value("gradients/library", "")
    if text:
        try:
            return GradientLibrary.from_json(str(text))
        except (ValueError, KeyError, TypeError, IndexError):
            pass
    return GradientLibrary()


def save_gradients_setting(library: GradientLibrary) -> None:
    QSettings().setValue("gradients/library", library.to_json())


def load_saved_presets() -> PresetList:
    """Набори пензлів з налаштувань (або стандартні)."""
    text = QSettings().value("brushes/presets", "")
    if text:
        try:
            return PresetList(parse_presets(str(text)))
        except (ValueError, KeyError, TypeError):
            pass
    return PresetList()


def save_presets_setting(presets: PresetList) -> None:
    QSettings().setValue("brushes/presets", presets.to_json())


def format_zoom(value: float) -> str:
    """0.5 → «50%», 2/3 → «66,67%» (два знаки після коми, якщо потрібно)."""
    percent = round(value * 100, 2)
    if percent == int(percent):
        return f"{int(percent)}%"
    return f"{percent:.2f}".rstrip("0").replace(".", ",") + "%"
