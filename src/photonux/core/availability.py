"""Які пункти меню зараз активні — як у CS5.

Без відкритого документа активні лише «Створити», «Відкрити», «Останні файли»,
«Вихід», меню «Вікно» й «Довідка». З документом пункти залежать від стану:
виділення, «Історії», буфера обміну, вибраного шару, трансформування.

Модуль не знає про вікна, тож правила перевіряються тестами без інтерфейсу.
Назви дій — це назви методів головного вікна з таблиці MENUS.
Кожен новий пункт меню має отримати тут своє правило.

Сірими робимо лише пункти, які CS5 теж показує сірими. Якщо CS5 пункт
показує, але дія неможлива (шар заблокований чи схований), пункт лишається
активним, а метод вікна показує повідомлення, як у CS5.
"""

from __future__ import annotations

from dataclasses import dataclass

from photonux.core import filters as fl
from photonux.core import group_commands as gc
from photonux.core import groups as gr
from photonux.core import layer_commands as lc
from photonux.core import mask as mk
from photonux.core import style_commands as sc
from photonux.core.fade import can_fade
from photonux.core.layer_style import EFFECT_KEYS

# Завжди активні: «Створити», «Відкрити», «Вихід», «Про Photonux», «Налаштування»
ALWAYS = ("new_document", "open_document", "close", "show_about",
          "preferences:general", "preferences:file_handling", "preferences:performance",
          "preferences:units", "preferences:guides", "preferences:print")

# Під час вільного трансформування чи рамки (ще не застосованих) лишаються лише
# «Скасувати» (скасовує трансформування), масштаб, показ лінійок, сітки й напрямних,
# «Вихід» і «Довідка».
WHILE_BUSY = ("toggle_undo", "zoom_in", "zoom_out", "fit_on_screen", "actual_pixels",
              "toggle_rulers", "toggle_grid", "toggle_guides", "close", "show_about")

# Корекції й фільтри: потрібен один вибраний шар із пікселями (або маска);
# з групою чи кількома вибраними шарами вони сірі, як у CS5
PIXEL_TARGET = (
    "levels", "curves", "brightness_contrast", "hue_saturation", "invert", "desaturate",
    "gradient_map", "auto_tone", "auto_contrast", "auto_color", "fill_dialog",
    *(f"apply_filter:{key}" for key in fl.FILTERS),
)

# Пункти, яким потрібен лише відкритий документ
DOCUMENT = (
    "close_document", "save_document_as", "print_document", "print_one_copy",
    "select_all", "select_all_layers", "color_range", "quick_mask_menu",
    "image_size", "canvas_size",
    "rotate_180", "rotate_cw", "rotate_ccw", "flip_horizontal", "flip_vertical",
    "new_layer", "layer_via_copy", "duplicate_layer", "new_group_dialog", "layer_properties",
    "new_adjustment_layer:brightness_contrast", "new_adjustment_layer:levels",
    "new_adjustment_layer:curves", "new_adjustment_layer:hue_saturation",
    "new_adjustment_layer:invert", "new_adjustment_layer:gradient_map",
    "new_fill_layer:solid", "new_fill_layer:gradient", "new_fill_layer:pattern",
    "zoom_in", "zoom_out", "fit_on_screen", "actual_pixels",
    # «Перегляд»: лінійки, сітка, напрямні, прив'язка
    "toggle_rulers", "toggle_grid", "toggle_guides", "toggle_snap", "toggle_lock_guides",
    "snap_to:guides", "snap_to:grid", "snap_to:bounds", "snap_to:all", "snap_to:none",
    "new_guide",
)

# Пункти, яким потрібне виділення
SELECTION = ("cut", "copy", "copy_merged", "clear_selection", "deselect", "select_inverse",
             "layer_via_cut", "grow_selection", "similar_selection",
             *(f"modify_selection:{kind}" for kind in
               ("border", "smooth", "expand", "contract", "feather")))

ARRANGE = ("bring_to_front", "bring_forward", "send_backward", "send_to_back")


@dataclass
class EditorState:
    """Стан редактора, від якого залежать пункти меню.

    doc — вибраний документ (None — жодного не відкрито); history — його «Історія»;
    clipboard_has_image — у буфері обміну є зображення; busy — триває вільне
    трансформування або рамка; last_filter — у цьому сеансі вже застосовано фільтр
    (для Ctrl+F); style_clipboard — скопійовано стиль шару («Вставити стиль шару»).
    """
    doc: object = None
    history: object = None
    clipboard_has_image: bool = False
    busy: bool = False
    last_filter: bool = False
    style_clipboard: bool = False


def action_states(state: EditorState) -> dict[str, bool]:
    """Назва дії → чи активний пункт меню."""
    result = {name: False for name in (*ALWAYS, *WHILE_BUSY, *DOCUMENT, *SELECTION, *ARRANGE,
                                       *PIXEL_TARGET)}
    for name in ALWAYS:
        result[name] = True
    doc, hist = state.doc, state.history
    if doc is None:
        result.update(_layer_states(None))
        result.update(_style_states(None, False))
        result.update({name: False for name in _OTHER})
        return result

    result.update({name: True for name in DOCUMENT})
    single = len(doc.selected_indices()) == 1
    active_layer = doc.layers[doc.active]
    pixel_target = single and (not active_layer.is_group
                               or (active_layer.mask is not None and active_layer.edit_mask))
    result.update({name: pixel_target for name in PIXEL_TARGET})
    has_sel = doc.selection is not None
    result.update({name: has_sel for name in SELECTION})
    layer = doc.layers[doc.active]
    dirty = hist.dirty if hist is not None else True
    result.update({
        "save_document": doc.path is None or dirty,
        "toggle_undo": undo_label(hist)[0] != "none",
        "step_backward": hist is not None and hist.can_undo(),
        "step_forward": hist is not None and hist.can_redo(),
        "paste": state.clipboard_has_image,
        "paste_in_place": state.clipboard_has_image,
        "reselect": doc.last_selection is not None,
        "clear_guides": bool(doc.guides),
        "last_filter_again": state.last_filter,
        # «Ослабити…» — лише одразу після фільтра, корекції чи мазка (як у CS5)
        "fade": can_fade(hist),
        # «Фон» закріплений: без виділення трансформувати нічого (у CS5 пункт сірий)
        "free_transform": not (layer.is_background and not has_sel),
        # «Визначити візерунок…»: усе зображення або прямокутне виділення без
        # розтушовки (як у CS5)
        "define_pattern": define_pattern_allowed(doc),
    })
    result.update(_layer_states(doc))
    result.update(_style_states(doc, state.style_clipboard))

    if state.busy:
        result = {name: name in WHILE_BUSY for name in result}
    return result


def _layer_states(doc) -> dict[str, bool]:
    """Меню «Шар»: видалення, об'єднання, маски, порядок."""
    if doc is None:
        return {name: False for name in _LAYER}
    layer = doc.layers[doc.active]
    selected = doc.selected_indices()
    several = len(selected) > 1
    can_add = mk.can_add_mask(doc) and not several
    has_sel = doc.selection is not None
    has_mask = layer.mask is not None and not several
    states = {
        "delete_layer": gc.DeleteItemsCommand.allowed(doc, selected),
        "layer_from_background": lc.BackgroundToLayerCommand.allowed(doc),
        "merge_down": _merge_allowed(doc, selected),
        "group_from_layers": gc.GroupLayersCommand.allowed(doc, selected),
        "group_layers": gc.GroupLayersCommand.allowed(doc, selected),
        "ungroup_layers": gc.UngroupLayersCommand.allowed(doc, selected),
        "clipping_mask": (gc.ClippingMaskCommand.allowed(doc, selected, False)
                          if layer.clipped and not layer.is_group
                          else gc.ClippingMaskCommand.allowed(doc, selected, True)),
        "hide_layers": True,
        "lock_group_layers": layer.is_group and not several,
        "merge_visible": lc.MergeVisibleCommand.allowed(doc),
        "flatten_image": len(doc.layers) > 1,
        "layer_content_options": layer.is_adjustment or layer.is_fill,
        # «Шар → Растрування → Текст»: один вибраний текстовий шар (етап 14)
        "rasterize_type": layer.is_text and not several and not layer.lock_all,
        # «Шар → Текст → Горизонтальний / Вертикальний» (етап 14б): позначка — біля поточного
        "type_orientation:horizontal": layer.is_text and not several and not layer.lock_all,
        "type_orientation:vertical": layer.is_text and not several and not layer.lock_all,
        "mask_reveal_all": can_add, "mask_hide_all": can_add,
        "mask_reveal_selection": can_add and has_sel,
        "mask_hide_selection": can_add and has_sel,
        "mask_delete": has_mask,
        "mask_apply": has_mask and mk.ApplyMaskCommand.allowed(doc),
        "mask_toggle_enabled": has_mask, "mask_toggle_linked": has_mask,
    }
    plans = {"bring_to_front": "front", "bring_forward": "forward",
             "send_backward": "backward", "send_to_back": "back"}
    for name in ARRANGE:
        states[name] = not several and gc.arrange_plan(doc, plans[name]) is not None
    return states


# Підменю «Шар → Стиль шару» (етап 11)
STYLE_PAGES = ("blending", *EFFECT_KEYS)
_STYLE = (*(f"layer_style:{page}" for page in STYLE_PAGES), "copy_layer_style",
          "paste_layer_style", "clear_layer_style", "global_light", "create_layers",
          "toggle_all_effects", "scale_effects")


def _style_states(doc, clipboard: bool) -> dict[str, bool]:
    """«Шар → Стиль шару», як у CS5: вікно — для одного шару, що може мати стиль
    (не «Фон» і не коригувальний шар)."""
    if doc is None:
        return {name: False for name in _STYLE}
    selected = doc.selected_indices()
    layer = doc.layers[doc.active]
    single = len(selected) == 1 and sc.can_have_style(layer)
    styled = [i for i in selected if doc.layers[i].style is not None]
    states = {f"layer_style:{page}": single for page in STYLE_PAGES}
    states.update({
        "copy_layer_style": len(selected) == 1 and layer.style is not None,
        "paste_layer_style": clipboard and any(sc.can_have_style(doc.layers[i])
                                               for i in selected),
        "clear_layer_style": bool(styled) or any(doc.layers[i].fill_opacity < 1.0
                                                 for i in selected),
        "global_light": True,
        "create_layers": len(selected) == 1 and sc.CreateLayersCommand.allowed(doc),
        "toggle_all_effects": sc.any_effects(doc),
        "scale_effects": any(doc.layers[i].style.has_effects for i in styled),
    })
    return states


def _merge_allowed(doc, selected) -> bool:
    """Ctrl+E: «Об'єднати шари», «…групу», «…обтравлювальну маску» чи «…з нижнім»."""
    if len(selected) > 1:
        return gc.MergeLayersCommand.allowed(doc, selected)
    if doc.layers[doc.active].is_group:
        return gc.MergeGroupCommand.allowed(doc)
    if gr.clipped_above(doc.layers, doc.active):
        return gc.MergeClippingMaskCommand.allowed(doc)
    return lc.MergeDownCommand.allowed(doc)


_LAYER = ("delete_layer", "layer_from_background", "merge_down", "merge_visible",
          "flatten_image", "layer_content_options", "rasterize_type", "type_orientation:horizontal",
          "type_orientation:vertical", "mask_reveal_all", "mask_hide_all",
          "mask_reveal_selection", "mask_hide_selection", "mask_delete", "mask_apply",
          "mask_toggle_enabled", "mask_toggle_linked", "group_from_layers", "group_layers",
          "ungroup_layers", "clipping_mask", "hide_layers", "lock_group_layers", *ARRANGE)

# Інші пункти, що залежать від стану документа
_OTHER = ("save_document", "toggle_undo", "step_backward", "step_forward", "paste",
          "paste_in_place", "reselect", "free_transform", "last_filter_again", "fade",
          "clear_guides", "define_pattern")


def define_pattern_allowed(doc) -> bool:
    """Виділення відсутнє або це суцільний прямокутник (без розтушовки й згладжування)."""
    from photonux.core.pattern import MAX_SIDE

    sel = doc.selection
    if sel is None:
        return doc.width <= MAX_SIDE and doc.height <= MAX_SIDE
    x, y, w, h = sel.bounds()
    if w < 1 or h < 1 or w > MAX_SIDE or h > MAX_SIDE:
        return False
    return bool((sel.crop(x, y, x + w, y + h) >= 1.0).all())


def undo_label(history) -> tuple[str, str]:
    """Що зробить Ctrl+Z: ("undo", назва кроку), ("redo", назва) або ("none", "").

    Як у CS5: після скасування Ctrl+Z повертає крок, і пункт зветься «Повторити …»."""
    if history is None:
        return "none", ""
    if history.toggled and history.can_redo():
        return "redo", history.steps[history.position].name
    if history.can_undo():
        return "undo", history.steps[history.position - 1].name
    return "none", ""
