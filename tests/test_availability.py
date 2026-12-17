"""Правила доступності пунктів меню без вікон (як у CS5)."""

from photonux.core import layer_commands as lc
from photonux.core.availability import ALWAYS, EditorState, action_states, undo_label
from photonux.core.document import Background, Document
from photonux.core.history import History
from photonux.core.selection import Selection


def make(layers: int = 1):
    doc = Document.new("A", 40, 30, Background.WHITE)
    hist = History(doc, "Новий")
    for _ in range(layers - 1):
        hist.push(lc.NewLayerCommand())
    return doc, hist


def states(doc=None, hist=None, clipboard=False, busy=False, path=None):
    if doc is not None and path is not None:
        doc.path = path
    return action_states(EditorState(doc, hist, clipboard_has_image=clipboard, busy=busy))


def enabled(result):
    return {name for name, on in result.items() if on}


def test_no_document_only_new_open_exit_about():
    # Як на скріншоті CS5: без документа активні «Створити», «Відкрити», «Вихід», «Довідка»
    # і «Редагування → Налаштування»
    assert enabled(states()) == set(ALWAYS)
    assert {"new_document", "open_document", "close", "show_about",
            "preferences:general", "preferences:file_handling", "preferences:performance",
            "preferences:units", "preferences:guides", "preferences:print"} == set(ALWAYS)


def test_no_document_everything_else_off():
    result = states(clipboard=True)
    for name in ("close_document", "save_document", "save_document_as", "toggle_undo",
                 "cut", "copy", "paste", "paste_in_place", "levels", "image_size",
                 "new_layer", "select_all", "zoom_in", "new_adjustment_layer:curves"):
        assert result[name] is False, name


def test_document_without_selection():
    doc, hist = make()
    result = states(doc, hist)
    for name in ("close_document", "save_document_as", "select_all", "levels", "curves",
                 "image_size", "rotate_180", "new_layer", "layer_via_copy", "zoom_in"):
        assert result[name] is True, name
    # Без виділення в CS5 сірі «Вирізати», «Копіювати», «Очистити», «Скасувати виділення»…
    for name in ("cut", "copy", "copy_merged", "clear_selection", "deselect",
                 "select_inverse", "layer_via_cut", "reselect"):
        assert result[name] is False, name


def test_document_with_selection():
    doc, hist = make(2)
    doc.selection = Selection.rect(1, 1, 5, 5, 40, 30)
    result = states(doc, hist)
    for name in ("cut", "copy", "copy_merged", "clear_selection", "deselect",
                 "select_inverse", "layer_via_cut"):
        assert result[name] is True, name


def test_reselect_after_deselect():
    doc, hist = make()
    doc.last_selection = Selection.rect(1, 1, 5, 5, 40, 30)
    assert states(doc, hist)["reselect"] is True


def test_paste_needs_image_in_clipboard():
    doc, hist = make()
    assert states(doc, hist)["paste"] is False
    assert states(doc, hist, clipboard=True)["paste"] is True
    assert states(doc, hist, clipboard=True)["paste_in_place"] is True


def test_undo_and_steps_follow_history():
    doc, hist = make()
    result = states(doc, hist)
    assert not result["toggle_undo"] and not result["step_backward"]
    assert not result["step_forward"]
    hist.push(lc.NewLayerCommand())
    result = states(doc, hist)
    assert result["toggle_undo"] and result["step_backward"] and not result["step_forward"]
    hist.toggle_undo()
    result = states(doc, hist)
    # Ctrl+Z тепер «Повторити», крок вперед можливий, назад — ні
    assert result["toggle_undo"] and result["step_forward"] and not result["step_backward"]


def test_undo_label():
    doc, hist = make()
    assert undo_label(hist) == ("none", "")
    hist.push(lc.NewLayerCommand())
    kind, name = undo_label(hist)
    assert kind == "undo" and name == hist.steps[0].name
    hist.toggle_undo()
    assert undo_label(hist)[0] == "redo"
    assert undo_label(None) == ("none", "")


def test_save_greyed_for_unchanged_file(tmp_path):
    # Як у CS5: незмінений файл зберігати нічого, новий документ — можна
    doc, hist = make()
    assert states(doc, hist)["save_document"] is True
    assert states(doc, hist, path=tmp_path / "a.pnx")["save_document"] is False
    hist.push(lc.NewLayerCommand())
    assert states(doc, hist)["save_document"] is True


def test_free_transform_not_on_background_without_selection():
    doc, hist = make()
    assert states(doc, hist)["free_transform"] is False
    doc.selection = Selection.rect(1, 1, 5, 5, 40, 30)
    assert states(doc, hist)["free_transform"] is True
    doc.selection = None
    hist.push(lc.NewLayerCommand())
    assert states(doc, hist)["free_transform"] is True


def test_layer_rules():
    doc, hist = make()
    result = states(doc, hist)
    # Лише «Фон»: не можна видалити, об'єднати, зводити, переставляти
    for name in ("delete_layer", "merge_down", "flatten_image", "bring_forward",
                 "mask_reveal_all", "mask_delete", "layer_content_options"):
        assert result[name] is False, name
    assert result["layer_from_background"] is True
    hist.push(lc.NewLayerCommand())
    result = states(doc, hist)
    for name in ("delete_layer", "merge_down", "flatten_image", "mask_reveal_all"):
        assert result[name] is True, name
    assert result["mask_reveal_selection"] is False
    # Як у CS5: верхній шар вище не підняти, а нижче «Фону» не опустити
    for name in ("bring_forward", "bring_to_front", "send_backward", "send_to_back"):
        assert result[name] is False, name
    hist.push(lc.NewLayerCommand())
    result = states(doc, hist)
    assert result["send_backward"] and result["send_to_back"]
    assert not result["bring_forward"]


def test_busy_transform_leaves_only_undo_view_and_exit():
    doc, hist = make(2)
    doc.selection = Selection.rect(1, 1, 5, 5, 40, 30)
    result = states(doc, hist, clipboard=True, busy=True)
    # «Налаштування» теж сірі, поки трансформування не застосоване
    preferences = {key for key in ALWAYS if key.startswith("preferences:")}
    assert enabled(result) == set(ALWAYS) - {"new_document", "open_document"} - preferences | {
        "toggle_undo", "zoom_in", "zoom_out", "fit_on_screen", "actual_pixels",
        "toggle_rulers", "toggle_grid", "toggle_guides"}


def test_filters_last_filter_and_fade():
    from photonux.core import filters as fl
    assert not states()["apply_filter:gaussian_blur"] and not states()["fade"]
    doc, hist = make()
    result = states(doc, hist)
    assert all(result[f"apply_filter:{key}"] for key in fl.FILTERS)
    assert not result["last_filter_again"] and not result["fade"]
    assert action_states(EditorState(doc, hist, last_filter=True))["last_filter_again"]
    hist.push(fl.filter_command(doc, fl.BLUR))
    assert states(doc, hist)["fade"]
    hist.undo()
    assert not states(doc, hist)["fade"]
    assert not states(doc, hist, busy=True)["apply_filter:blur"]


def test_fill_dialog_needs_document():
    assert not states()["fill_dialog"]
    doc, hist = make()
    assert states(doc, hist)["fill_dialog"]
    assert not states(doc, hist, busy=True)["fill_dialog"]


def _with_style(doc, index=1):
    from photonux.core.layer_style import LayerStyle
    style = LayerStyle()
    effect = style.effects["drop_shadow"]
    effect.enabled = effect.present = True
    style.touch()
    doc.layers[index].style = style


def test_layer_style_rules():
    # Без документа — усе сіре
    result = states()
    assert not result["layer_style:blending"] and not result["global_light"]
    doc, hist = make(2)
    result = action_states(EditorState(doc, hist))
    # Звичайний шар без стилю: вікно є, копіювати / очищати / масштабувати нічого
    assert result["layer_style:drop_shadow"] and result["layer_style:stroke"]
    assert result["layer_style:gradient_overlay"]          # етап 12а
    assert result["layer_style:pattern_overlay"]           # етап 12б
    assert not result["copy_layer_style"] and not result["clear_layer_style"]
    assert not result["scale_effects"] and not result["create_layers"]
    assert not result["toggle_all_effects"] and not result["paste_layer_style"]
    assert result["global_light"]
    _with_style(doc)
    result = action_states(EditorState(doc, hist, style_clipboard=True))
    for name in ("copy_layer_style", "paste_layer_style", "clear_layer_style",
                 "scale_effects", "create_layers", "toggle_all_effects"):
        assert result[name], name
    # «Фон»: стилю не буває, як у CS5
    doc.select_layers([0])
    result = action_states(EditorState(doc, hist, style_clipboard=True))
    assert not result["layer_style:blending"] and not result["paste_layer_style"]
    assert result["toggle_all_effects"]   # ефекти в документі є
