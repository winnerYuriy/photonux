"""Опис меню головного вікна і варіанти гарячих клавіш."""

from __future__ import annotations

from photonux.core.i18n import QT_TRANSLATE_NOOP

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

# Клавіші з Shift і дужками на різних розкладках приходять по-різному
# (Shift+] часто означає «}»), тому для них реєструємо кілька варіантів.
SHORTCUT_VARIANTS = {
    "Shift+Ctrl+]": ["Shift+Ctrl+]", "Ctrl+}", "Shift+Ctrl+}"],
    "Shift+Ctrl+[": ["Shift+Ctrl+[", "Ctrl+{", "Shift+Ctrl+{"],
    # Shift+; на англійській розкладці дає «:»
    "Shift+Ctrl+;": ["Shift+Ctrl+;", "Ctrl+:", "Shift+Ctrl+:"],
}

# Іконки пунктів меню: назва методу → назва файлу в resources/icons.
# Решта пунктів поки без іконок.
MENU_ICONS = {
    "open_document": "open_file",
}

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
        (QT_TRANSLATE_NOOP("MainWindow", "Define &Pattern..."), None, "define_pattern"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Pre&ferences"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&General..."), "Ctrl+K", "preferences:general"),
            (QT_TRANSLATE_NOOP("MainWindow", "&File Handling..."), None,
             "preferences:file_handling"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Performance..."), None,
             "preferences:performance"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Units && Rulers..."), None, "preferences:units"),
            (QT_TRANSLATE_NOOP("MainWindow", "G&uides, Grid && Slices..."), None,
             "preferences:guides"),
            # Свого розділу друку в CS5 немає: типові налаштування вікна «Друк»
            (QT_TRANSLATE_NOOP("MainWindow", "P&rint && Preview..."), None,
             "preferences:print"),
        ]),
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
            (QT_TRANSLATE_NOOP("MainWindow", "Gradient Ma&p..."), None, "gradient_map"),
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
            (QT_TRANSLATE_NOOP("MainWindow", "&Solid Color..."), None, "new_fill_layer:solid"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Gradient..."), None, "new_fill_layer:gradient"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Pattern..."), None, "new_fill_layer:pattern"),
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
            (QT_TRANSLATE_NOOP("MainWindow", "Gradient Ma&p..."), None,
             "new_adjustment_layer:gradient_map"),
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
        # Як у CS5: підменю «Текст», за ним «Растрування»
        (QT_TRANSLATE_NOOP("MainWindow", "T&ype"), [
            (QT_TRANSLATE_NOOP("MainWindow", "Create &Work Path"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Convert to &Shape"), None, None),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Horizontal"), None, "type_orientation:horizontal"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Vertical"), None, "type_orientation:vertical"),
        ]),
        (QT_TRANSLATE_NOOP("MainWindow", "Rasteri&ze"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Type"), None, "rasterize_type"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Shape"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Fill Co&ntent"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Vector Mask"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "Smart &Object"), None, None),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&Layer"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&All Layers"), None, None),
        ]),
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
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Sho&w"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Grid"), "Ctrl+'", "toggle_grid"),
            (QT_TRANSLATE_NOOP("MainWindow", "G&uides"), "Ctrl+;", "toggle_guides"),
            (QT_TRANSLATE_NOOP("MainWindow", "S&lices"), None, None),
        ]),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "&Rulers"), "Ctrl+R", "toggle_rulers"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Sn&ap"), "Shift+Ctrl+;", "toggle_snap"),
        (QT_TRANSLATE_NOOP("MainWindow", "Snap &To"), [
            (QT_TRANSLATE_NOOP("MainWindow", "&Guides"), None, "snap_to:guides"),
            (QT_TRANSLATE_NOOP("MainWindow", "G&rid"), None, "snap_to:grid"),
            (QT_TRANSLATE_NOOP("MainWindow", "&Layers"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "S&lices"), None, None),
            (QT_TRANSLATE_NOOP("MainWindow", "&Document Bounds"), None, "snap_to:bounds"),
            "-",
            (QT_TRANSLATE_NOOP("MainWindow", "&All"), None, "snap_to:all"),
            (QT_TRANSLATE_NOOP("MainWindow", "&None"), None, "snap_to:none"),
        ]),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Lock Guide&s"), "Alt+Ctrl+;", "toggle_lock_guides"),
        (QT_TRANSLATE_NOOP("MainWindow", "Clea&r Guides"), None, "clear_guides"),
        (QT_TRANSLATE_NOOP("MainWindow", "&New Guide..."), None, "new_guide"),
        "-",
        (QT_TRANSLATE_NOOP("MainWindow", "Lock Slices"), None, None),
        (QT_TRANSLATE_NOOP("MainWindow", "Clear Slices"), None, None),
    ]),
    # Меню «Вікно» будується окремо: у ньому перемикачі панелей
    (QT_TRANSLATE_NOOP("MainWindow", "&Window"), None),
    (QT_TRANSLATE_NOOP("MainWindow", "&Help"), [
        (QT_TRANSLATE_NOOP("MainWindow", "&About Photonux..."), None, "show_about"),
    ]),
]
