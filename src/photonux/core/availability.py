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
from photonux.core import layer_commands as lc
from photonux.core import mask as mk
from photonux.core.fade import can_fade

# Завжди активні: «Створити», «Відкрити», «Вихід», «Про Photonux»
ALWAYS = ("new_document", "open_document", "close", "show_about")

# Під час вільного трансформування чи рамки (ще не застосованих) лишаються лише
# «Скасувати» (скасовує трансформування), масштаб, «Вихід» і «Довідка».
WHILE_BUSY = ("toggle_undo", "zoom_in", "zoom_out", "fit_on_screen", "actual_pixels",
              "close", "show_about")

# Пункти, яким потрібен лише відкритий документ
DOCUMENT = (
    "close_document", "save_document_as", "print_document", "print_one_copy", "fill_dialog",
    "select_all",
    "levels", "curves", "brightness_contrast", "hue_saturation", "invert", "desaturate",
    "auto_tone", "auto_contrast", "auto_color",
    "image_size", "canvas_size",
    "rotate_180", "rotate_cw", "rotate_ccw", "flip_horizontal", "flip_vertical",
    "new_layer", "layer_via_copy", "duplicate_layer",
    "new_adjustment_layer:brightness_contrast", "new_adjustment_layer:levels",
    "new_adjustment_layer:curves", "new_adjustment_layer:hue_saturation",
    "new_adjustment_layer:invert",
    "zoom_in", "zoom_out", "fit_on_screen", "actual_pixels",
    *(f"apply_filter:{key}" for key in fl.FILTERS),
)

# Пункти, яким потрібне виділення
SELECTION = ("cut", "copy", "copy_merged", "clear_selection", "deselect", "select_inverse",
             "layer_via_cut")

ARRANGE = ("bring_to_front", "bring_forward", "send_backward", "send_to_back")


@dataclass
class EditorState:
    """Стан редактора, від якого залежать пункти меню.

    doc — вибраний документ (None — жодного не відкрито); history — його «Історія»;
    clipboard_has_image — у буфері обміну є зображення; busy — триває вільне
    трансформування або рамка; last_filter — у цьому сеансі вже застосовано фільтр
    (для Ctrl+F).
    """
    doc: object = None
    history: object = None
    clipboard_has_image: bool = False
    busy: bool = False
    last_filter: bool = False


def action_states(state: EditorState) -> dict[str, bool]:
    """Назва дії → чи активний пункт меню."""
    result = {name: False for name in (*ALWAYS, *WHILE_BUSY, *DOCUMENT, *SELECTION, *ARRANGE)}
    for name in ALWAYS:
        result[name] = True
    doc, hist = state.doc, state.history
    if doc is None:
        result.update(_layer_states(None))
        result.update({name: False for name in _OTHER})
        return result

    result.update({name: True for name in DOCUMENT})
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
        "last_filter_again": state.last_filter,
        # «Ослабити…» — лише одразу після фільтра, корекції чи мазка (як у CS5)
        "fade": can_fade(hist),
        # «Фон» закріплений: без виділення трансформувати нічого (у CS5 пункт сірий)
        "free_transform": not (layer.is_background and not has_sel),
    })
    result.update(_layer_states(doc))

    if state.busy:
        result = {name: name in WHILE_BUSY for name in result}
    return result


def _layer_states(doc) -> dict[str, bool]:
    """Меню «Шар»: видалення, об'єднання, маски, порядок."""
    if doc is None:
        return {name: False for name in _LAYER}
    layer = doc.layers[doc.active]
    can_add = mk.can_add_mask(doc)
    has_sel = doc.selection is not None
    has_mask = layer.mask is not None
    states = {
        "delete_layer": lc.DeleteLayerCommand.allowed(doc),
        "layer_from_background": lc.BackgroundToLayerCommand.allowed(doc),
        "merge_down": lc.MergeDownCommand.allowed(doc),
        "merge_visible": lc.MergeVisibleCommand.allowed(doc),
        "flatten_image": len(doc.layers) > 1,
        "layer_content_options": layer.is_adjustment,
        "mask_reveal_all": can_add, "mask_hide_all": can_add,
        "mask_reveal_selection": can_add and has_sel,
        "mask_hide_selection": can_add and has_sel,
        "mask_delete": has_mask,
        "mask_apply": has_mask and mk.ApplyMaskCommand.allowed(doc),
        "mask_toggle_enabled": has_mask, "mask_toggle_linked": has_mask,
    }
    for name in ARRANGE:
        states[name] = not layer.is_background
    return states


_LAYER = ("delete_layer", "layer_from_background", "merge_down", "merge_visible",
          "flatten_image", "layer_content_options", "mask_reveal_all", "mask_hide_all",
          "mask_reveal_selection", "mask_hide_selection", "mask_delete", "mask_apply",
          "mask_toggle_enabled", "mask_toggle_linked", *ARRANGE)

# Інші пункти, що залежать від стану документа
_OTHER = ("save_document", "toggle_undo", "step_backward", "step_forward", "paste",
          "paste_in_place", "reselect", "free_transform", "last_filter_again", "fade")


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
