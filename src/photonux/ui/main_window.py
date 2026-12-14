"""Головне вікно Photonux: меню, інструменти, панелі, полотно."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

import numpy as np
from PySide6.QtCore import (QCoreApplication, QMimeData, QSettings, QT_TRANSLATE_NOOP, Qt,
                            QTimer)
from PySide6.QtGui import QAction, QImage, QKeySequence
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QApplication, QDialog, QDockWidget, QFileDialog, QLabel, QMainWindow, QMenu, QMessageBox,
    QScrollArea, QTabBar, QTabWidget, QWidget,
)

from photonux import __version__
from photonux.core import adjust as aj
from photonux.core.availability import EditorState, action_states, undo_label
from photonux.core import adjust_layer as al
from photonux.core.adjust import AutoOptions
from photonux.core.colors import ColorPair
from photonux.core import layer_commands as lc
from photonux.core import group_commands as gc
from photonux.core import groups as gr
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
from photonux.core import print_layout as pl
from photonux.core.mask import (current_mask, editing_mask, gray_color, gray_to_rgba,
                                paste_into_mask, patch_for, proxy_for)
from photonux.core import select_modify as sm
from photonux.core.select_color import ColorRange, grow_mask
from photonux.core.selection import SelectCommand, Selection
from photonux.core.document import Document
from photonux.core.history import History
from photonux.core.brush_presets import PresetList, parse_presets
from photonux.core import style_commands as sc
from photonux.core.style_library import StyleLibrary
from photonux.core.swatches import SwatchList, parse_swatches
from photonux.core.tool_settings import ToolSettings
from photonux.core.tools import Tool, ToolBox
from photonux.io import images, open_file, pnx, psd, recovery, save_file

from photonux.ui.autosave import Autosaver
from photonux.ui.background import run_in_background
from photonux.ui.brush_panel import BrushPanel, BrushPresetsPanel
from photonux.ui.canvas_view import CanvasView
from photonux.ui.color_panel import ColorPanel
from photonux.ui.color_picker import ColorPickerDialog
from photonux.ui.history_panel import HistoryPanel
from photonux.ui.icons import app_icon
from photonux.ui.jpeg_dialog import JpegDialog
from photonux.ui.print_dialog import (PrintDialog, clipping_warning, make_printer, render,
                                      placement as print_placement,
                                      settings_for as print_settings_for)
from photonux.ui.adjustments_panel import AdjustmentsPanel
from photonux.ui.layers_panel import LayersPanel
from photonux.ui.clone_source_panel import CloneSourcePanel
from photonux.ui.masks_panel import MasksPanel
from photonux.ui.color_range_dialog import ColorRangeDialog
from photonux.ui.quick_mask_dialog import QuickMaskDialog
from photonux.ui.select_modify_dialog import ModifyDialog
from photonux.ui.new_dialog import NewDocumentDialog, NewDocumentParams
from photonux.ui.options_bar import OptionsBar
from photonux.ui.painting import ToolController
from photonux.ui.styles_panel import StylesPanel
from photonux.ui.swatches_panel import SwatchesPanel
from photonux.ui.toolbox import ToolboxWidget, tool_name

# Інструменти, для яких цифри 1–0 задають непрозорість самого інструмента, а не шару
PAINT_TOOLS = {"brush", "pencil", "clone_stamp", "eraser", "paint_bucket"}

# Збільшуйте, коли розкладка панелей змінюється несумісно:
# тоді збережена у користувача розкладка просто ігнорується.
LAYOUT_VERSION = 6  # 2 — «Зразки», «Пензель», «Набори пензлів»; 3 — «Маски»;
# 4 — «Джерело клонування»; 5 — «Коригування»; 6 — «Стилі»

MAX_RECENT_FILES = 10

# Пункти «Шар → Маска шару», що змінюють текст (як у CS5)
MASK_ENABLE = QT_TRANSLATE_NOOP("MainWindow", "Ena&ble")
MASK_DISABLE = QT_TRANSLATE_NOOP("MainWindow", "Disa&ble")
MASK_LINK = QT_TRANSLATE_NOOP("MainWindow", "&Link")
MASK_UNLINK = QT_TRANSLATE_NOOP("MainWindow", "Unlin&k")

# Пункти меню «Шар», що змінюють текст за вибраним (як у CS5)
HIDE_EFFECTS_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Hide All Effects")
SHOW_EFFECTS_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Show All Effects")
DUPLICATE_LAYER_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Duplicate Layer")
DUPLICATE_GROUP_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Duplicate Group")
DUPLICATE_LAYERS_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Duplicate Layers")
DELETE_LAYER_TEXT = QT_TRANSLATE_NOOP("MainWindow", "De&lete Layer")
DELETE_GROUP_TEXT = QT_TRANSLATE_NOOP("MainWindow", "De&lete Group")
DELETE_LAYERS_TEXT = QT_TRANSLATE_NOOP("MainWindow", "De&lete Layers")
CLIP_CREATE_TEXT = QT_TRANSLATE_NOOP("MainWindow", "Create &Clipping Mask")
CLIP_RELEASE_TEXT = QT_TRANSLATE_NOOP("MainWindow", "Release &Clipping Mask")
HIDE_LAYERS_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Hide Layers")
SHOW_LAYERS_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Show Layers")
MERGE_DOWN_TEXT = QT_TRANSLATE_NOOP("MainWindow", "Merge Do&wn")
MERGE_LAYERS_TEXT = QT_TRANSLATE_NOOP("MainWindow", "Merge La&yers")
MERGE_GROUP_TEXT = QT_TRANSLATE_NOOP("MainWindow", "Merge Gro&up")
MERGE_CLIPPING_TEXT = QT_TRANSLATE_NOOP("MainWindow", "Merge Clipping Mas&k")

# «Редагування → Скасувати» показує, що зробить Ctrl+Z (як у CS5)
UNDO_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Undo %1")
REDO_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Redo %1")
CANT_UNDO_TEXT = QT_TRANSLATE_NOOP("MainWindow", "Can't &Undo")
# Перший пункт меню «Фільтр», поки фільтрів ще не застосовували
LAST_FILTER_TEXT = QT_TRANSLATE_NOOP("MainWindow", "&Last Filter")

TR = "MainWindow"
CLIPBOARD_ORIGIN = "application/x-photonux-origin"   # звідки скопійовано (для «Вставити на місце»)

# Клавіші з Shift і дужками на різних розкладках приходять по-різному
# (Shift+] часто означає «}»), тому для них реєструємо кілька варіантів.
SHORTCUT_VARIANTS = {
    "Shift+Ctrl+]": ["Shift+Ctrl+]", "Ctrl+}", "Shift+Ctrl+}"],
    "Shift+Ctrl+[": ["Shift+Ctrl+[", "Ctrl+{", "Shift+Ctrl+{"],
}

# Розширення, у які «Зберегти» пише без «Зберегти як»
SAVE_EXTENSIONS = (pnx.EXTENSION, psd.EXTENSION, *images.SAVE_EXTENSIONS)


def _flattens(document: Document, path: Path) -> bool:
    """Збереження у path зведе шари документа (PNG чи JPEG)."""
    return Path(path).suffix.lower() in images.SAVE_EXTENSIONS and images.loses_layers(document)


# Опис меню. Кожен пункт: (текст, гаряча клавіша, назва методу або None).
# Пункти без методу поки неактивні — вони з'являться на наступних етапах.
# "-" — роздільник; (назва, [пункти]) — підменю.

MENUS = [
    (QT_TRANSLATE_NOOP("MainWindow", "&File"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&New..."), "Ctrl+N", "new_document"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Open..."), "Ctrl+O", "open_document"),
        # Підменю «Останні файли» будується окремо (див. _build_menus)
        (QT_TRANSLATE_NOOP("MainWindow", "Open &Recent"), "recent", None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Close"), "Ctrl+W", "close_document"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Save"), "Ctrl+S", "save_document"),
        (QT_TRANSLATE_NOOP("MainWindow", "Save &As..."), "Shift+Ctrl+S", "save_document_as"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Print..."), "Ctrl+P", "print_document"),
        (QT_TRANSLATE_NOOP("MainWindow", "Print One Cop&y"), "Alt+Shift+Ctrl+P",
         "print_one_copy"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "E&xit"), "Ctrl+Q", "close"),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&Edit"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&Undo"), "Ctrl+Z", "toggle_undo"),
        (QT_TRANSLATE_NOOP("MainWindow", "Step &Forward"), "Shift+Ctrl+Z", "step_forward"),
        (QT_TRANSLATE_NOOP("MainWindow", "Step &Backward"), "Alt+Ctrl+Z", "step_backward"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Fade..."), "Shift+Ctrl+F", "fade"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Cu&t"), "Ctrl+X", "cut"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Copy"), "Ctrl+C", "copy"),
        (QT_TRANSLATE_NOOP("MainWindow", "Copy &Merged"), "Shift+Ctrl+C", "copy_merged"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Paste"), "Ctrl+V", "paste"),
        (QT_TRANSLATE_NOOP("MainWindow", "Paste &Special"), [
            (QT_TRANSLATE_NOOP("MainWindow", "Paste in &Place"), "Shift+Ctrl+V",
             "paste_in_place"),
        ]),
        (QT_TRANSLATE_NOOP("MainWindow", "Cl&ear"), "Delete", "clear_selection"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "F&ill..."), "Shift+F5", "fill_dialog"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Stroke..."), None, None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Content-Aware &Scale"), "Alt+Shift+Ctrl+C", None),
        (QT_TRANSLATE_NOOP("MainWindow", "Pu&ppet Warp"), None, None),
        (QT_TRANSLATE_NOOP("MainWindow", "Free &Transform"), "Ctrl+T", "free_transform"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Pre&ferences..."), "Ctrl+K", None),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&Image"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&Adjustments"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Brightness/Contrast..."), None,
             "brightness_contrast"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Levels..."), "Ctrl+L", "levels"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Curves..."), "Ctrl+M", "curves"),
            (QT_TRANSLATE_NOOP("MainWindow", "E&xposure..."), None, None),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Vibrance..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Hue/Saturation..."), "Ctrl+U", "hue_saturation"),
            (QT_TRANSLATE_NOOP("MainWindow", "Color B&alance..."), "Ctrl+B", None),
            (QT_TRANSLATE_NOOP("MainWindow", "Black && &White..."), "Alt+Shift+Ctrl+B", None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Photo Filter..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Channel &Mixer..."), None, None),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Invert"), "Ctrl+I", "invert"),
            (QT_TRANSLATE_NOOP("MainWindow", "P&osterize..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Threshold..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Gradient Ma&p..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Selective Co&lor..."), None, None),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "Shadows/Hi&ghlights..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "HDR To&ning..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Varia&tions..."), None, None),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Desaturate"), "Shift+Ctrl+U", "desaturate"),
            (QT_TRANSLATE_NOOP("MainWindow", "Matc&h Color..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Replace Colo&r..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Equalize"), None, None),
        ]),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Auto &Tone"), "Shift+Ctrl+L", "auto_tone"),
        (QT_TRANSLATE_NOOP("MainWindow", "Auto C&ontrast"), "Alt+Shift+Ctrl+L", "auto_contrast"),
        (QT_TRANSLATE_NOOP("MainWindow", "Auto Co&lor"), "Shift+Ctrl+B", "auto_color"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Image &Size..."), "Alt+Ctrl+I", "image_size"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Canvas Size..."), "Alt+Ctrl+C", "canvas_size"),
        (QT_TRANSLATE_NOOP("MainWindow", "Image &Rotation"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&180°"), None, "rotate_180"),
            (QT_TRANSLATE_NOOP("MainWindow", "90° &CW"), None, "rotate_cw"),
            (QT_TRANSLATE_NOOP("MainWindow", "90° CC&W"), None, "rotate_ccw"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "Flip Canvas &Horizontal"), None, "flip_horizontal"),
            (QT_TRANSLATE_NOOP("MainWindow", "Flip Canvas &Vertical"), None, "flip_vertical"),
        ]),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&Layer"), [
        (QT_TRANSLATE_NOOP("MainWindow", "Ne&w"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Layer"), "Shift+Ctrl+N", "new_layer"),
            (QT_TRANSLATE_NOOP("MainWindow", "Layer &From Background"), None,
             "layer_from_background"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Group..."), None, "new_group_dialog"),
            (QT_TRANSLATE_NOOP("MainWindow", "Group from La&yers..."), None,
             "group_from_layers"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "Layer via &Copy"), "Ctrl+J", "layer_via_copy"),
            (QT_TRANSLATE_NOOP("MainWindow", "Layer via C&ut"), "Shift+Ctrl+J", "layer_via_cut"),
        ]),
        (DUPLICATE_LAYER_TEXT, None, "duplicate_layer"),
        (DELETE_LAYER_TEXT, None, "delete_layer"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Layer P&roperties..."), None, "layer_properties"),
        (QT_TRANSLATE_NOOP("MainWindow", "Layer St&yle"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Blending Options..."), None,
             "layer_style:blending"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Drop Shadow..."), None, "layer_style:drop_shadow"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Inner Shadow..."), None,
             "layer_style:inner_shadow"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Outer Glow..."), None, "layer_style:outer_glow"),
            (QT_TRANSLATE_NOOP("MainWindow", "Inner &Glow..."), None, "layer_style:inner_glow"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Bevel and Emboss..."), None, "layer_style:bevel"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Satin..."), None, "layer_style:satin"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Color Overlay..."), None,
             "layer_style:color_overlay"),
            (QT_TRANSLATE_NOOP("MainWindow", "Gradient &Overlay..."), None,
             "layer_style:gradient_overlay"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Pattern Overlay..."), None,
             "layer_style:pattern_overlay"),
            (QT_TRANSLATE_NOOP("MainWindow", "Stro&ke..."), None, "layer_style:stroke"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Copy Layer Style"), None, "copy_layer_style"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Paste Layer Style"), None, "paste_layer_style"),
            (QT_TRANSLATE_NOOP("MainWindow", "C&lear Layer Style"), None, "clear_layer_style"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "Global &Light..."), None, "global_light"),
            (QT_TRANSLATE_NOOP("MainWindow", "Create &Layer"), None, "create_layers"),
            (HIDE_EFFECTS_TEXT, None, "toggle_all_effects"),
            (QT_TRANSLATE_NOOP("MainWindow", "Scale &Effects..."), None, "scale_effects"),
        ]),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "New Fi&ll Layer"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Solid Color..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Gradient..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Pattern..."), None, None),
        ]),
        (QT_TRANSLATE_NOOP("MainWindow", "New &Adjustment Layer"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Brightness/Contrast..."), None,
             "new_adjustment_layer:brightness_contrast"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Levels..."), None, "new_adjustment_layer:levels"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Curves..."), None, "new_adjustment_layer:curves"),
            (QT_TRANSLATE_NOOP("MainWindow", "E&xposure..."), None, None),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Vibrance..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Hue/Saturation..."), None,
             "new_adjustment_layer:hue_saturation"),
            (QT_TRANSLATE_NOOP("MainWindow", "Color B&alance..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Black && &White..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Photo Filter..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Channel &Mixer..."), None, None),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Invert..."), None, "new_adjustment_layer:invert"),
            (QT_TRANSLATE_NOOP("MainWindow", "P&osterize..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Threshold..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Gradient Ma&p..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Selective Co&lor..."), None, None),
        ]),
        (QT_TRANSLATE_NOOP("MainWindow", "Layer C&ontent Options..."), None,
         "layer_content_options"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Layer &Mask"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Reveal All"), None, "mask_reveal_all"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Hide All"), None, "mask_hide_all"),
            (QT_TRANSLATE_NOOP("MainWindow", "Reveal &Selection"), None,
             "mask_reveal_selection"),
            (QT_TRANSLATE_NOOP("MainWindow", "Hide S&election"), None, "mask_hide_selection"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Delete"), None, "mask_delete"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Apply"), None, "mask_apply"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "Disa&ble"), None, "mask_toggle_enabled"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "Unlin&k"), None, "mask_toggle_linked"),
        ]),
        (CLIP_CREATE_TEXT, "Alt+Ctrl+G", "clipping_mask"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Group Layers"), "Ctrl+G", "group_layers"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Ungroup Layers"), "Shift+Ctrl+G", "ungroup_layers"),
        (HIDE_LAYERS_TEXT, None, "hide_layers"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Arrange"), [
            (QT_TRANSLATE_NOOP("MainWindow", "Bring to &Front"), "Shift+Ctrl+]", "bring_to_front"),
            (QT_TRANSLATE_NOOP("MainWindow", "Bring For&ward"), "Ctrl+]", "bring_forward"),
            (QT_TRANSLATE_NOOP("MainWindow", "Send Back&ward"), "Ctrl+[", "send_backward"),
            (QT_TRANSLATE_NOOP("MainWindow", "Send to &Back"), "Shift+Ctrl+[", "send_to_back"),
        ]),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Lock All Layers in Gro&up..."), None,
         "lock_group_layers"),
        "-",
        (MERGE_DOWN_TEXT, "Ctrl+E", "merge_down"),
        (QT_TRANSLATE_NOOP("MainWindow", "Merge &Visible"), "Shift+Ctrl+E", "merge_visible"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Flatten Image"), None, "flatten_image"),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&Select"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&All"), "Ctrl+A", "select_all"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Deselect"), "Ctrl+D", "deselect"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Reselect"), "Shift+Ctrl+D", "reselect"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Inverse"), "Shift+Ctrl+I", "select_inverse"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "All Layers"), "Alt+Ctrl+A", "select_all_layers"),
        (QT_TRANSLATE_NOOP("MainWindow", "Deselect Layers"), None, None),
        (QT_TRANSLATE_NOOP("MainWindow", "Similar Layers"), None, None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Color Range..."), None, "color_range"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Re&fine Edge..."), "Alt+Ctrl+R", None),
        (QT_TRANSLATE_NOOP("MainWindow", "Modif&y"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Border..."), None, "modify_selection:border"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Smooth..."), None, "modify_selection:smooth"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Expand..."), None, "modify_selection:expand"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Contract..."), None, "modify_selection:contract"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Feather..."), "Shift+F6", "modify_selection:feather"),
        ]),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Grow"), None, "grow_selection"),
        (QT_TRANSLATE_NOOP("MainWindow", "Simila&r"), None, "similar_selection"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Transform Selection"), None, None),
        "-",
        # Клавіша Q уже працює окремо, тож у тексті лише показуємо її
        (QT_TRANSLATE_NOOP("MainWindow", "Edit in &Quick Mask Mode\tQ"), None,
         "quick_mask_menu"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Load Selection..."), None, None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Save Selection..."), None, None),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "Fil&ter"), [
        # Текст першого пункту — назва останнього фільтра (див. _update_last_filter_text)
        (LAST_FILTER_TEXT, "Ctrl+F", "last_filter_again"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Convert for Smart Filters"), None, None),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Filter &Gallery..."), None, None),
        (QT_TRANSLATE_NOOP("MainWindow", "Lens Correct&ion..."), "Shift+Ctrl+R", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Liquify..."), "Shift+Ctrl+X", None),
        (QT_TRANSLATE_NOOP("MainWindow", "&Vanishing Point..."), "Alt+Ctrl+V", None),
        "-",
        # Категорії, фільтрів яких у Photonux ще немає, — сірі підменю
        (QT_TRANSLATE_NOOP("MainWindow", "&Artistic"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "&Blur"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Average"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Blur"), None, "apply_filter:blur"),
            (QT_TRANSLATE_NOOP("MainWindow", "Blur &More"), None, "apply_filter:blur_more"),
            (QT_TRANSLATE_NOOP("MainWindow", "Bo&x Blur..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Gaussian Blur..."), None,
             "apply_filter:gaussian_blur"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Lens Blur..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "M&otion Blur..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Radial Blur..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Shape Blur..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Smar&t Blur..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "S&urface Blur..."), None, None),
        ]),
        (QT_TRANSLATE_NOOP("MainWindow", "Brush &Strokes"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "&Distort"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "&Noise"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Add Noise..."), None, "apply_filter:add_noise"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Despeckle"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "D&ust && Scratches..."), None, "apply_filter:dust_and_scratches"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Median..."), None, "apply_filter:median"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Reduce Noise..."), None, None),
        ]),
        (QT_TRANSLATE_NOOP("MainWindow", "&Pixelate"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "&Render"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "S&harpen"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Sharpen"), None, "apply_filter:sharpen"),
            (QT_TRANSLATE_NOOP("MainWindow", "Sharpen &Edges"), None, "apply_filter:sharpen_edges"),
            (QT_TRANSLATE_NOOP("MainWindow", "Sharpen &More"), None, "apply_filter:sharpen_more"),
            (QT_TRANSLATE_NOOP("MainWindow", "S&mart Sharpen..."), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Unsharp Mask..."), None, "apply_filter:unsharp_mask"),
        ]),
        (QT_TRANSLATE_NOOP("MainWindow", "S&ketch"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "St&ylize"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "&Texture"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "&Video"), []),
        (QT_TRANSLATE_NOOP("MainWindow", "Ot&her"), []),
    ]),
    (QT_TRANSLATE_NOOP("MainWindow", "&View"), [
        (QT_TRANSLATE_NOOP("MainWindow", "Zoom &In"), "Ctrl+=", "zoom_in"),
        (QT_TRANSLATE_NOOP("MainWindow", "Zoom &Out"), "Ctrl+-", "zoom_out"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Fit on Screen"), "Ctrl+0", "fit_on_screen"),
        (QT_TRANSLATE_NOOP("MainWindow", "&Actual Pixels"), "Ctrl+1", "actual_pixels"),
    ]),
    # Меню «Вікно» будується окремо: у ньому перемикачі панелей
    (QT_TRANSLATE_NOOP("MainWindow", "&Window"), None),
    (QT_TRANSLATE_NOOP("MainWindow", "&Help"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&About Photonux..."), None, "show_about"),
    ]),
]


def tr(text: str) -> str:
    return QCoreApplication.translate(TR, text)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._busy = False   # іде робота з файлом у фоновому потоці (див. _in_background)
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
        crop.commit_requested.connect(lambda: self._crop_action(commit=True))
        crop.cancel_requested.connect(lambda: self._crop_action(commit=False))
        self.addToolBar(Qt.TopToolBarArea, self.options_bar)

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
        dock.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable
                         | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(area, dock)
        return dock

    def _build_docks(self) -> None:
        self.toolbox_widget = ToolboxWidget(self.toolbox, self.colors)
        self.toolbox_widget.swatches.pick_requested.connect(self.pick_color)
        self.toolbox_widget.quick_mask_clicked.connect(self.toggle_quick_mask)
        self.toolbox_widget.quick_mask_options.connect(self.quick_mask_options)
        self.tools_dock = self._make_dock("tools_dock", self.tr("Tools"),
                                          self.toolbox_widget, Qt.LeftDockWidgetArea)

        self.color_panel = ColorPanel(self.colors)
        self.color_panel.pick_requested.connect(self.pick_color)
        self.color_dock = self._make_dock(
            "color_dock", self.tr("Color"), self.color_panel, Qt.RightDockWidgetArea)
        self.swatch_list = load_saved_swatches()
        self.swatch_list.add_listener(lambda: save_swatches_setting(self.swatch_list))
        self.swatches_panel = SwatchesPanel(self.swatch_list, self.colors)
        self.swatches_dock = self._make_dock(
            "swatches_dock", self.tr("Swatches"), self.swatches_panel, Qt.RightDockWidgetArea)
        # Як у CS5: «Колір» і «Зразки» — вкладки однієї групи, спереду «Колір»
        self.tabifyDockWidget(self.color_dock, self.swatches_dock)
        self.color_dock.raise_()
        self.history_panel = HistoryPanel()
        self.history_dock = self._make_dock(
            "history_dock", self.tr("History"), self.history_panel, Qt.RightDockWidgetArea)
        # «Пензель» (F5) і «Набори пензлів» — одна група вкладок поруч з «Історією»
        self.brush_panel = BrushPanel(self.current_brush, self.brush_presets)
        self.brush_panel.changed.connect(self._brush_changed)
        # Палітра «Пензель» висока: у прокрутці, щоб її група не забирала місце «Масок» і «Шарів»
        brush_scroll = QScrollArea()
        brush_scroll.setWidget(self.brush_panel)
        brush_scroll.setWidgetResizable(True)
        brush_scroll.setFrameShape(QScrollArea.NoFrame)
        self.brush_dock = self._make_dock(
            "brush_dock", self.tr("Brush"), brush_scroll, Qt.RightDockWidgetArea)
        self.brush_presets_panel = BrushPresetsPanel(self.current_brush, self.brush_presets)
        self.brush_presets_panel.changed.connect(self._brush_changed)
        self.brush_presets_dock = self._make_dock(
            "brush_presets_dock", self.tr("Brush Presets"), self.brush_presets_panel,
            Qt.RightDockWidgetArea)
        # «Джерело клонування» — вкладка тієї ж групи (як у CS5 поруч з «Пензлем»)
        self.clone_panel = CloneSourcePanel(self.tool_settings)
        self.clone_panel.changed.connect(self._update_canvas_overlay)
        self.clone_dock = self._make_dock(
            "clone_dock", self.tr("Clone Source"), self.clone_panel, Qt.RightDockWidgetArea)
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
            "masks_dock", self.tr("Masks"), self.masks_panel, Qt.RightDockWidgetArea)
        # Як у CS5: «Коригування» і «Маски» — вкладки однієї групи
        self.adjustments_panel = AdjustmentsPanel(self)
        self.adjustments_dock = self._make_dock(
            "adjustments_dock", self.tr("Adjustments"), self.adjustments_panel,
            Qt.RightDockWidgetArea)
        self.tabifyDockWidget(self.masks_dock, self.adjustments_dock)
        self.adjustments_dock.raise_()
        self.layers_panel = LayersPanel()
        self.layers_panel.target_changed.connect(self._mask_target_changed)
        self.layers_panel.adjustment_requested.connect(
            lambda kind: self.new_adjustment_layer(kind, ask=False))
        self.layers_panel.adjustment_edit_requested.connect(self.layer_content_options)
        self.layers_panel.new_group_requested.connect(
            lambda ask: self.new_group_dialog() if ask else self.new_group())
        self.layers_panel.delete_requested.connect(self.delete_layer)
        self.layers_panel.properties_requested.connect(self.layer_properties)
        self.layers_panel.style_requested.connect(self.layer_style_at)
        self.layers_panel.style_moved.connect(self._style_moved)
        self.layers_dock = self._make_dock(
            "layers_dock", self.tr("Layers"), self.layers_panel, Qt.RightDockWidgetArea)
        # «Стилі» — вкладка групи «Колір» / «Зразки», як у CS5
        self.style_library = load_saved_styles()
        self.style_library.add_listener(lambda: save_styles_setting(self.style_library))
        self.styles_panel = StylesPanel(self.style_library)
        self.styles_panel.apply_requested.connect(self.apply_style_preset)
        self.styles_panel.clear_requested.connect(self.clear_layer_style)
        self.styles_panel.new_requested.connect(self.new_style_from_layer)
        self.styles_panel.file_requested.connect(self.styles_file)
        self.styles_dock = self._make_dock(
            "styles_dock", self.tr("Styles"), self.styles_panel, Qt.RightDockWidgetArea)
        self.tabifyDockWidget(self.color_dock, self.styles_dock)
        self.color_dock.raise_()

    def right_docks(self) -> list[QDockWidget]:
        return [self.color_dock, self.swatches_dock, self.styles_dock, self.history_dock,
                self.brush_dock, self.brush_presets_dock, self.clone_dock, self.adjustments_dock,
                self.masks_dock, self.layers_dock]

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
        for widget in (self.tools_dock, self.options_bar, *self.right_docks()):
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

    def _add_canvas(self, document: Document, snapshot_name: str) -> CanvasView:
        history = History(document, snapshot_name)
        canvas = CanvasView(document, history, self.tabs)
        canvas.controller = self.tool_controller
        canvas.set_tool(self.toolbox.current.id)
        canvas.zoom_changed.connect(lambda _z, c=canvas: self._update_tab_title(c))
        history.add_listener(lambda c=canvas: self._history_changed(c))
        self.autosaver.watch(canvas)
        index = self.tabs.addTab(canvas, "")
        self.tabs.setCurrentIndex(index)
        # Як у CS5: велике фото відкривається цілим у вікні, мале — у 100%
        if self._too_big(document):
            canvas.fit_on_screen()
        else:
            canvas.set_zoom(1.0)
        self._update_tab_title(canvas)
        canvas.setFocus()
        return canvas

    def _too_big(self, document: Document) -> bool:
        view = self.tabs.size()
        return document.width > view.width() or document.height > view.height()

    def new_document(self) -> None:
        """Файл → Новий: показати діалог і створити документ."""
        dialog = NewDocumentDialog(self.colors.background, self._next_untitled_name(peek=True), self)
        if dialog.exec() == QDialog.Accepted:
            self.create_document(dialog.params())

    def _next_untitled_name(self, peek: bool = False) -> str:
        number = self._untitled_counter + 1
        if not peek:
            self._untitled_counter = number
        return self.tr("Untitled-%1").replace("%1", str(number))

    def create_document(self, params: NewDocumentParams) -> CanvasView:
        default = self._next_untitled_name()
        document = Document.new(params.name or default, params.width, params.height,
                                params.background, params.resolution)
        return self._add_canvas(document, self.tr("New"))

    def open_document(self) -> None:
        """Файл → Відкрити."""
        patterns = " ".join(f"*{ext}" for ext in [pnx.EXTENSION, psd.EXTENSION,
                                                  *images.OPEN_EXTENSIONS])
        start_dir = QSettings().value("files/last_dir", str(Path.home()))
        paths, _ = QFileDialog.getOpenFileNames(
            self, self.tr("Open"), start_dir,
            self.tr("Images (%1)").replace("%1", patterns))
        for path in paths:
            self.open_path(Path(path))

    def open_path(self, path: Path) -> None:
        """Відкрити файл (або перейти на вкладку, якщо він уже відкритий)."""
        path = Path(path).resolve()
        for i in range(self.tabs.count()):
            canvas = self.tabs.widget(i)
            if canvas.document.path and canvas.document.path.resolve() == path:
                self.tabs.setCurrentIndex(i)
                return
        try:
            document = self._in_background(self.tr("Opening “%1”…").replace("%1", path.name),
                                           open_file, path)
        except Exception as error:  # будь-яка помилка читання — повідомляємо, не падаємо
            self.show_error(self.tr("Could not open “%1”:\n%2")
                            .replace("%1", path.name).replace("%2", str(error)))
            return
        document.path = path
        self._add_canvas(document, self.tr("Open"))
        self._remember_file(path)
        if document.import_notes:
            self.show_import_notes(document)

    def offer_recovery(self) -> None:
        """Після збою: запропонувати відновити документи з автозбереження."""
        orphans = recovery.find_orphans(self.autosaver.root)
        if not orphans:
            return
        restore = self.ask_restore([item.name for item in orphans])
        failed = set()
        if restore:
            for item in orphans:
                try:
                    document = self._in_background(
                        self.tr("Opening “%1”…").replace("%1", item.name),
                        pnx.load, item.document_path)
                except Exception as error:
                    failed.add(item.session_dir)   # теку лишаємо: файл можна спробувати вручну
                    self.show_error(self.tr("Could not recover “%1”:\n%2\n\nThe file stays in %3")
                                    .replace("%1", item.name).replace("%2", str(error))
                                    .replace("%3", str(item.session_dir)))
                    continue
                document.name = item.name
                document.path = item.original_path
                canvas = self._add_canvas(document, self.tr("Open"))
                canvas.history.mark_unsaved()
        for directory in {item.session_dir for item in orphans} - failed:
            recovery.discard(directory)

    def ask_restore(self, names: list[str]) -> bool:
        """Спитати, чи відновлювати документи після збою."""
        lines = "\n".join("• " + name for name in names)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Photonux")
        box.setText(self.tr("Photonux did not close properly last time."))
        box.setInformativeText(self.tr("Recover unsaved documents?\n\n%1").replace("%1", lines))
        restore = box.addButton(self.tr("Recover"), QMessageBox.AcceptRole)
        box.addButton(self.tr("Discard"), QMessageBox.DestructiveRole)
        box.setDefaultButton(restore)
        box.exec()
        return box.clickedButton() is restore

    def show_import_notes(self, document: Document) -> None:
        """Після відкриття PSD: що з файлу Photonux поки не підтримує і що змінено."""
        lines = "\n".join("• " + QApplication.translate("PsdImport", note)
                          for note in document.import_notes)
        QMessageBox.information(
            self, "Photonux",
            self.tr("Some features of “%1” are not supported yet and were changed:\n\n%2")
            .replace("%1", document.name).replace("%2", lines))

    def save_document(self) -> bool:
        """Файл → Зберегти. Повертає False, якщо збереження скасовано."""
        canvas = self.current_canvas()
        if canvas is None:
            return False
        path = canvas.document.path
        if path is None or path.suffix.lower() not in SAVE_EXTENSIONS:
            return self.save_document_as()
        if _flattens(canvas.document, path):
            # Шари в PNG/JPEG пропадуть: спершу спитати, куди зберегти (типово .pnx)
            return self.save_document_as()
        return self._save(canvas, path)

    def save_document_as(self, path: Path | None = None) -> bool:
        """Файл → Зберегти як. Повертає False, якщо збереження скасовано."""
        canvas = self.current_canvas()
        if canvas is None:
            return False
        if path is None:
            path = self._ask_save_path(canvas.document)
            if path is None:
                return False
        return self._save(canvas, Path(path))

    # --- друк -------------------------------------------------------------

    def print_document(self) -> None:
        """Файл → Друк… (Ctrl+P): вікно «Друк» з переглядом аркуша, як у CS5."""
        canvas = self.current_canvas()
        if canvas is None:
            return
        document = canvas.document
        dialog = PrintDialog(document, print_settings_for(document), self)
        if dialog.exec() != QDialog.Accepted:
            return
        # «Готово» і «Друк» запам'ятовують налаштування, «Скасувати» — ні
        document.print_settings = dialog.settings
        if dialog.action == "print":
            self._print(document, dialog.settings)

    def print_one_copy(self) -> None:
        """Файл → Друк однієї копії (Alt+Shift+Ctrl+P): одразу, з останніми налаштуваннями."""
        canvas = self.current_canvas()
        if canvas is None:
            return
        settings = pl.PrintSettings(**vars(print_settings_for(canvas.document)))
        settings.copies = 1
        self._print(canvas.document, settings)

    def _print(self, document: Document, settings) -> bool:
        printer = make_printer(settings)
        if printer.outputFormat() == QPrinter.PdfFormat:
            path = self._ask_pdf_path(document)
            if path is None:
                return False
            printer.setOutputFileName(str(path))
        if not print_placement(printer, document, settings).fits and not clipping_warning(self):
            return False
        with busy_cursor():
            ok = render(printer, document, settings)
        if not ok:
            self.show_error(self.tr("Could not print “%1”.").replace("%1", document.name))
        return ok

    def _ask_pdf_path(self, document: Document) -> Path | None:
        """Куди зберегти PDF при «Друк у PDF»."""
        start_dir = Path(QSettings().value("files/last_dir", str(Path.home())))
        if document.path is not None:
            start_dir = document.path.parent
        path, _ = QFileDialog.getSaveFileName(
            self, self.tr("Print to PDF"), str(start_dir / (Path(document.name).stem + ".pdf")),
            self.tr("PDF (*.pdf)"))
        if not path:
            return None
        path = Path(path)
        return path if path.suffix.lower() == ".pdf" else path.with_suffix(".pdf")

    def _ask_save_path(self, document: Document) -> Path | None:
        filters = {
            self.tr("Photonux (*.pnx)"): pnx.EXTENSION,
            self.tr("PNG (*.png)"): ".png",
            self.tr("PSD (*.psd)"): psd.EXTENSION,
            self.tr("JPEG (*.jpg *.jpeg)"): ".jpg",
        }
        start_dir = Path(QSettings().value("files/last_dir", str(Path.home())))
        stem = Path(document.name).stem
        path, chosen = QFileDialog.getSaveFileName(
            self, self.tr("Save As"), str(start_dir / (stem + pnx.EXTENSION)), ";;".join(filters))
        if not path:
            return None
        path = Path(path)
        if path.suffix.lower() not in SAVE_EXTENSIONS:
            path = path.with_suffix(filters.get(chosen, pnx.EXTENSION))
        return path

    def _save(self, canvas: CanvasView, path: Path) -> bool:
        document = canvas.document
        if (document.import_notes and path.suffix.lower() == psd.EXTENSION
                and document.path is not None and Path(path).resolve() == document.path.resolve()
                and not self.confirm_lossy_save(document.name)):
            return False
        quality = images.DEFAULT_JPEG_QUALITY
        if path.suffix.lower() in (".jpg", ".jpeg"):
            asked = self.ask_jpeg_quality()
            if asked is None:
                return False
            quality = asked
        maximize = True
        if path.suffix.lower() == psd.EXTENSION:
            asked = self.ask_maximize_compatibility()
            if asked is None:
                return False
            maximize = asked
        try:
            self._in_background(self.tr("Saving “%1”…").replace("%1", path.name),
                                save_file, canvas.document, path, quality, maximize)
        except Exception as error:
            self.show_error(self.tr("Could not save “%1”:\n%2")
                            .replace("%1", path.name).replace("%2", str(error)))
            return False
        self._remember_file(path)
        if _flattens(canvas.document, path):
            # Це лише копія без шарів: документ лишається незбереженим і зі своєю назвою,
            # щоб при закритті Photonux спитав і шари не пропали
            return True
        canvas.document.path = path.resolve()
        canvas.document.name = path.name
        canvas.document.import_notes = []  # у збереженому файлі вже нічого не втрачено
        canvas.history.mark_saved()
        return True

    def close_document(self) -> None:
        if self.tabs.count():
            self._close_tab(self.tabs.currentIndex())

    def _close_tab(self, index: int) -> bool:
        """Закрити вкладку. Повертає False, якщо користувач передумав."""
        canvas = self.tabs.widget(index)
        if not self._maybe_save(canvas):
            return False
        self.tabs.removeTab(index)
        self.autosaver.forget(canvas)
        canvas.deleteLater()
        self._current_tab_changed()
        return True

    def _maybe_save(self, canvas: CanvasView) -> bool:
        """Якщо є незбережені зміни — спитати. False означає «Скасувати»."""
        if not canvas.history.dirty:
            return True
        self.tabs.setCurrentWidget(canvas)
        answer = self.ask_save_changes(canvas.document.name)
        if answer == "save":
            return self.save_document()
        return answer == "discard"

    # --- питання користувачу (окремі методи, щоб їх можна було підмінити в тестах) ---

    def ask_save_changes(self, name: str) -> str:
        """Повертає "save", "discard" або "cancel"."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Photonux")
        box.setText(self.tr("Save changes to the document “%1” before closing?").replace("%1", name))
        save = box.addButton(self.tr("Save"), QMessageBox.AcceptRole)
        discard = box.addButton(self.tr("Don't Save"), QMessageBox.DestructiveRole)
        box.addButton(self.tr("Cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            return "save"
        if clicked is discard:
            return "discard"
        return "cancel"

    def ask_color(self, color: tuple[int, int, int], title: str):
        """Діалог «Вибір кольору». None — скасовано."""
        dialog = ColorPickerDialog(color, title, self, swatches=self.swatch_list)
        return dialog.color() if dialog.exec() == QDialog.Accepted else None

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

    def ask_maximize_compatibility(self) -> bool | None:
        """«Максимальна сумісність» для PSD; None — скасовано."""
        from photonux.ui.psd_dialog import MaximizeCompatibilityDialog, remembered_choice
        choice = remembered_choice()
        if choice is not None:
            return choice
        dialog = MaximizeCompatibilityDialog(self)
        return dialog.maximize.isChecked() if dialog.exec() == QDialog.Accepted else None

    def confirm_lossy_save(self, name: str) -> bool:
        """Перезапис PSD, з якого під час відкриття дещо прибрано (групи, текст…)."""
        answer = QMessageBox.warning(
            self, "Photonux",
            self.tr("When “%1” was opened, some of its features were changed or removed. "
                    "Saving over the original file will lose them for good.\n\n"
                    "Save anyway?").replace("%1", name),
            QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Cancel)
        return answer == QMessageBox.Save

    def ask_jpeg_quality(self) -> int | None:
        dialog = JpegDialog(self)
        return dialog.quality() if dialog.exec() == QDialog.Accepted else None

    def show_error(self, text: str) -> None:
        QMessageBox.warning(self, "Photonux", text)

    # --- останні файли ----------------------------------------------------

    def recent_files(self) -> list[str]:
        value = QSettings().value("files/recent", [])
        if isinstance(value, str):  # один запис Qt повертає рядком
            value = [value]
        return list(value or [])

    def _remember_file(self, path: Path) -> None:
        path_str = str(Path(path).resolve())
        files = [f for f in self.recent_files() if f != path_str]
        files.insert(0, path_str)
        settings = QSettings()
        settings.setValue("files/recent", files[:MAX_RECENT_FILES])
        settings.setValue("files/last_dir", str(Path(path).resolve().parent))

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        files = self.recent_files()
        if not files:
            self.recent_menu.addAction(self.tr("(empty)")).setEnabled(False)
            return
        for f in files:
            action = self.recent_menu.addAction(Path(f).name)
            action.setToolTip(f)
            action.triggered.connect(lambda _=False, p=f: self.open_path(Path(p)))

    # --- перетягування файлів у вікно ------------------------------------

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.open_path(Path(url.toLocalFile()))
        event.acceptProposedAction()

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
        """Ctrl+Z під час трансформування спершу скасовує його. True — скасовано."""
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

    MODIFY = {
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
            if dialog.exec() != QDialog.Accepted:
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
        if dialog.exec() != QDialog.Accepted:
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
        if not layer.has_pixels and current_mask(doc) is None:
            self.show_error(self.layer_blocked_text("not_editable"))
            return False
        return True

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
        with busy_cursor():
            command = fl.filter_command(canvas.document, key, params)
        if command is not None:
            canvas.history.push(command)
        self.remember_filter(key, params)
        return None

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
        return dialog.exec() == QDialog.Accepted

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
            controller.key(canvas, Qt.Key_Delete, Qt.NoModifier)  # багатокутне ласо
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
            self.tool_controller.key(canvas, Qt.Key_Backspace, Qt.NoModifier)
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
                                       seed)
        if command is not None:
            canvas.history.push(command)
        return dialog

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
        if not doc.layers[doc.active].has_pixels:
            self.show_error(self.layer_blocked_text("not_editable"))
            return
        part, x, y = selected_pixels(doc.layers[doc.active].pixels, doc.selection)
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
        image = QImage(data.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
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
        image = QImage(mime.imageData()).convertToFormat(QImage.Format_RGBA8888)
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
        if dialog.exec() != QuickMaskDialog.Accepted:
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

    def layer_content_options(self) -> None:
        """«Шар → Параметри вмісту шару…»: параметри коригувального шару в палітрі."""
        doc = self._document()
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
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Photonux")
        box.setText(self.tr('Delete the group "%1" and its contents, or delete only the '
                            'group?').replace("%1", name))
        everything = box.addButton(self.tr("Group and Contents"), QMessageBox.AcceptRole)
        only = box.addButton(self.tr("Group Only"), QMessageBox.AcceptRole)
        box.addButton(self.tr("Cancel"), QMessageBox.RejectRole)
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
                                  self.style_library, light, self)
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
            QMessageBox.warning(self, "Photonux", self.tr("Could not open or save the "
                                                          "styles file %1:\n%2").replace(
                "%1", path.name).replace("%2", str(error)))
            return
        if action == "replace":
            self.style_library.replace(presets)
        else:
            self.style_library.extend(presets)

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
        busy = controller.transforming.active() or controller.cropping.active()
        states = action_states(EditorState(doc, history, self._clipboard_has_image(), busy,
                                           last_filter=self.last_filter is not None,
                                           style_clipboard=self.style_clipboard is not None))
        for name, action in self.menu_actions.items():
            action.setEnabled(states.get(name, True))
        self._update_undo_text(history)
        self._update_mask_texts(doc)
        self._update_layer_texts(doc)
        self.menu_actions["toggle_all_effects"].setText(
            tr(SHOW_EFFECTS_TEXT) if doc is not None and sc.all_effects_hidden(doc)
            else tr(HIDE_EFFECTS_TEXT))
        self.styles_panel.set_enabled_for_document(doc is not None)
        self._update_last_filter_text()
        quick = self.menu_actions["quick_mask_menu"]
        quick.setCheckable(True)
        quick.setChecked(doc is not None and doc.quick_mask is not None)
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
        self.size_label.setText(self.tr("%1 × %2 px").replace("%1", str(w)).replace("%2", str(h)))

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
                         [150, 110, 330, 300], Qt.Vertical)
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
        self.options_bar.show()
        self.toolbox_widget.set_columns(1)
        self._default_dock_sizes()

    def _in_background(self, label: str, func, *args):
        """Довга робота з файлом у фоновому потоці; вікно тим часом не зависає."""
        self._busy = True
        try:
            return run_in_background(self, label, func, *args)
        finally:
            self._busy = False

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


@contextmanager
def busy_cursor():
    """Курсор «зачекайте» на час довгої операції (відкриття/збереження великого фото)."""
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


def format_zoom(value: float) -> str:
    """0.5 → «50%», 2/3 → «66,67%» (два знаки після коми, якщо потрібно)."""
    percent = round(value * 100, 2)
    if percent == int(percent):
        return f"{int(percent)}%"
    return f"{percent:.2f}".rstrip("0").replace(".", ",") + "%"
