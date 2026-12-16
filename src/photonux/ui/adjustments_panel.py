"""Палітра «Коригування» (етап 8), як у CS5.

Два вигляди:
- список: кнопки видів корекції (клік — новий коригувальний шар над вибраним)
  і набори параметрів (клік — шар одразу з цим набором);
- параметри вибраного коригувального шару: той самий діалог, що й у
  «Зображення → Корекція», лише вбудований у палітру. Зміни видно одразу,
  а в «Історію» вони йдуть одним кроком, коли користувач зупиниться.

Унизу — кнопки: до списку, обтравлювальна маска (ще не працює), видимість
шару, попередній стан (поки натиснута), скинути, видалити шар.
"""

from __future__ import annotations

import os

from PySide6.QtCore import QCoreApplication, QSize, Qt
from PySide6.QtWidgets import (
    QApplication, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QStackedWidget, QToolButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core import adjust as aj
from photonux.core import adjust_layer as al
from photonux.core import hue_sat as hs
from photonux.core import group_commands as gc
from photonux.core import layer_commands as lc
from photonux.ui.adjust_dialog import presets_dir
from photonux.ui.icons import icon

CONTEXT = "AdjustmentLayers"

# Усі корекції CS5 у тому ж порядку, що й у CS5; None — роздільник.
# Ті, яких у Photonux ще немає, видно, але вони вимкнені.
ALL_KINDS = [
    (al.BRIGHTNESS_CONTRAST, al.KINDS[al.BRIGHTNESS_CONTRAST]),
    (al.LEVELS, al.KINDS[al.LEVELS]),
    (al.CURVES, al.KINDS[al.CURVES]),
    ("exposure", QT_TRANSLATE_NOOP("AdjustmentLayers", "Exposure")),
    None,
    ("vibrance", QT_TRANSLATE_NOOP("AdjustmentLayers", "Vibrance")),
    (al.HUE_SATURATION, al.KINDS[al.HUE_SATURATION]),
    ("color_balance", QT_TRANSLATE_NOOP("AdjustmentLayers", "Color Balance")),
    ("black_white", QT_TRANSLATE_NOOP("AdjustmentLayers", "Black & White")),
    ("photo_filter", QT_TRANSLATE_NOOP("AdjustmentLayers", "Photo Filter")),
    ("channel_mixer", QT_TRANSLATE_NOOP("AdjustmentLayers", "Channel Mixer")),
    None,
    (al.INVERT, al.KINDS[al.INVERT]),
    ("posterize", QT_TRANSLATE_NOOP("AdjustmentLayers", "Posterize")),
    ("threshold", QT_TRANSLATE_NOOP("AdjustmentLayers", "Threshold")),
    (al.GRADIENT_MAP, al.KINDS[al.GRADIENT_MAP]),
    ("selective_color", QT_TRANSLATE_NOOP("AdjustmentLayers", "Selective Color")),
]

# Набори у списку палітри, як у CS5 (порожні групи — для корекцій, яких ще немає)
PRESET_GROUPS = [
    (al.LEVELS, QT_TRANSLATE_NOOP("AdjustmentLayers", "Levels Presets")),
    (al.CURVES, QT_TRANSLATE_NOOP("AdjustmentLayers", "Curves Presets")),
    ("exposure", QT_TRANSLATE_NOOP("AdjustmentLayers", "Exposure Presets")),
    (al.HUE_SATURATION, QT_TRANSLATE_NOOP("AdjustmentLayers", "Hue/Saturation Presets")),
    ("black_white", QT_TRANSLATE_NOOP("AdjustmentLayers", "Black & White Presets")),
    ("channel_mixer", QT_TRANSLATE_NOOP("AdjustmentLayers", "Channel Mixer Presets")),
    ("selective_color", QT_TRANSLATE_NOOP("AdjustmentLayers", "Selective Color Presets")),
]

# Вбудовані набори та читання власних (.acv / .alv / .phs) для кожної корекції
PRESETS = {
    al.LEVELS: (aj.LEVELS_PRESETS, ".alv", aj.load_alv),
    al.CURVES: (aj.CURVES_PRESETS, ".acv", aj.load_acv),
    al.HUE_SATURATION: (hs.PRESETS, ".phs", hs.load_preset),
}


def kind_title(name: str) -> str:
    return QCoreApplication.translate(CONTEXT, name)


def dialog_class(kind: str):
    """Клас діалогу корекції для вбудовування в палітру (None — без параметрів)."""
    if kind == al.CURVES:
        from photonux.ui.curves_dialog import CurvesDialog
        return CurvesDialog
    if kind == al.LEVELS:
        from photonux.ui.levels_dialog import LevelsDialog
        return LevelsDialog
    if kind == al.BRIGHTNESS_CONTRAST:
        from photonux.ui.brightness_dialog import BrightnessContrastDialog
        return BrightnessContrastDialog
    if kind == al.HUE_SATURATION:
        from photonux.ui.hue_sat_dialog import HueSaturationDialog
        return HueSaturationDialog
    if kind == al.GRADIENT_MAP:
        from photonux.ui.gradient_map_dialog import GradientMapDialog
        return GradientMapDialog
    return None


class AdjustmentsPanel(QWidget):
    """Палітра «Коригування» для поточного документа."""

    def __init__(self, window, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.window_ = window
        self.canvas = None
        self.dialog = None          # вбудований діалог корекції (AdjustDialog)
        self.edit_index: int | None = None   # шар, параметри якого показано
        self.edit_kind: str | None = None
        self._list_for = None       # шар, для якого користувач повернувся до списку
        self._busy = False          # діалог відкривається чи закривається

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._build_list_page())
        self.stack.addWidget(self._build_edit_page())

        # --- кнопки внизу
        self.back_button = self._tool_button("adj_back", self.tr("Return to adjustment list"))
        self.back_button.setObjectName("adj_back")
        self.back_button.clicked.connect(self._back_clicked)
        self.clip_button = self._tool_button(
            "adj_clip", self.tr("Click to clip to layer (affects only the layer below)"))
        self.clip_button.setObjectName("adj_clip")
        self.clip_button.setCheckable(True)
        self.clip_button.clicked.connect(self._clip_clicked)
        # Як у CS5: у списку корекцій кнопка задає, чи обтравлювати нові коригувальні шари
        self.clip_new = False
        self.eye_button = self._tool_button("eye", self.tr("Toggle layer visibility"))
        self.eye_button.setObjectName("adj_visibility")
        self.eye_button.setCheckable(True)
        self.eye_button.clicked.connect(self._toggle_visibility)
        self.previous_button = self._tool_button("adj_previous",
                                                 self.tr("Press to view previous state"))
        self.previous_button.setObjectName("adj_previous")
        self.previous_button.pressed.connect(lambda: self._show_previous(True))
        self.previous_button.released.connect(lambda: self._show_previous(False))
        self.reset_button = self._tool_button("adj_reset",
                                              self.tr("Reset to adjustment defaults"))
        self.reset_button.setObjectName("adj_reset")
        self.reset_button.clicked.connect(self._reset)
        self.delete_button = self._tool_button("trash", self.tr("Delete this adjustment layer"))
        self.delete_button.setObjectName("adj_delete")
        self.delete_button.clicked.connect(self._delete)
        bottom = QHBoxLayout()
        bottom.addWidget(self.back_button)
        bottom.addStretch(1)
        for button in (self.clip_button, self.eye_button, self.previous_button,
                       self.reset_button, self.delete_button):
            bottom.addWidget(button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        layout.addWidget(self.stack, 1)
        layout.addLayout(bottom)
        self.setMinimumSize(220, 200)
        self.sync()

    def _tool_button(self, name: str, tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(icon(name))
        button.setIconSize(QSize(16, 16))
        button.setAutoRaise(True)
        button.setToolTip(tip)
        return button

    # --- вигляд «список» -------------------------------------------------------

    def _build_list_page(self) -> QWidget:
        page = QWidget(self)
        self.hint = QLabel(self.tr("Add an adjustment"), page)
        self.hint.setObjectName("adj_hint")
        grid = QGridLayout()
        grid.setSpacing(2)
        self.kind_buttons: dict[str, QToolButton] = {}
        row, column = 0, 0
        for entry in ALL_KINDS:
            if entry is None:
                row, column = row + 1, 0
                continue
            key, name = entry
            button = QToolButton(page)
            button.setObjectName(f"adj_{key}")
            button.setIcon(icon(f"adj_{key}"))
            button.setIconSize(QSize(20, 20))
            button.setAutoRaise(True)
            button.setToolTip(kind_title(name))
            button.setEnabled(key in al.KINDS)
            button.clicked.connect(lambda _=False, k=key: self.create(k))
            button.installEventFilter(self)
            self.kind_buttons[key] = button
            grid.addWidget(button, row, column)
            column += 1
        grid.setColumnStretch(6, 1)
        self.presets_tree = QTreeWidget(page)
        self.presets_tree.setObjectName("adj_presets")
        self.presets_tree.setHeaderHidden(True)
        self.presets_tree.itemClicked.connect(self._preset_clicked)
        self._fill_presets()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.hint)
        layout.addLayout(grid)
        layout.addWidget(self.presets_tree, 1)
        return page

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        # Як у CS5: над кнопкою підказка вгорі показує назву корекції
        if obj in self.kind_buttons.values():
            if event.type() == event.Type.Enter:
                self.hint.setText(obj.toolTip())
            elif event.type() == event.Type.Leave:
                self.hint.setText(self.tr("Add an adjustment"))
        return super().eventFilter(obj, event)

    def _fill_presets(self) -> None:
        self.presets_tree.clear()
        for kind, title in PRESET_GROUPS:
            group = QTreeWidgetItem(self.presets_tree, [kind_title(title)])
            group.setIcon(0, icon(f"adj_{kind}"))
            if kind not in PRESETS:
                group.setDisabled(True)
                continue
            builtin, extension, _load = PRESETS[kind]
            for i, (name, _settings) in enumerate(builtin):
                item = QTreeWidgetItem(group, [QCoreApplication.translate("Adjust", name)])
                item.setData(0, Qt.ItemDataRole.UserRole, (kind, f"builtin:{i}"))
            folder = presets_dir(kind)
            for file in sorted(f for f in os.listdir(folder) if f.endswith(extension)):
                item = QTreeWidgetItem(group, [os.path.splitext(file)[0]])
                item.setData(0, Qt.ItemDataRole.UserRole, (kind, f"file:{file}"))

    def preset_settings(self, kind: str, data: str):
        """Параметри набору зі списку (None — файл не прочитався)."""
        builtin, _extension, load = PRESETS[kind]
        if data.startswith("builtin:"):
            return builtin[int(data[8:])][1].copy()
        try:
            return load(os.path.join(presets_dir(kind), data[5:]))
        except Exception:  # noqa: BLE001 — зіпсований файл
            return None

    def _preset_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            item.setExpanded(not item.isExpanded())
            return
        kind, key = data
        settings = self.preset_settings(kind, key)
        if settings is not None:
            self.create(kind, settings)

    def create(self, kind: str, settings=None) -> None:
        """Клік по кнопці чи набору — новий коригувальний шар (без діалогу «Новий шар»;
        з Alt — з діалогом, як у CS5)."""
        alt = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier)
        self.window_.new_adjustment_layer(kind, ask=alt, settings=settings)

    # --- вигляд «параметри» ---------------------------------------------------

    def _build_edit_page(self) -> QWidget:
        page = QWidget(self)
        self.title_icon = QLabel(page)
        self.title = QLabel(page)
        self.title.setObjectName("adj_title")
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        header = QHBoxLayout()
        header.addWidget(self.title_icon)
        header.addWidget(self.title, 1)
        self.scroll = QScrollArea(page)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(header)
        layout.addWidget(self.scroll, 1)
        return page

    # --- підключення документа -------------------------------------------------

    def set_canvas(self, canvas) -> None:
        if canvas is self.canvas:
            self.sync()
            return
        self._close_dialog()
        if self.canvas is not None:
            self.canvas.history.remove_before_change(self.flush)
        self.canvas = canvas
        if canvas is not None:
            canvas.history.add_before_change(self.flush)
        self._list_for = None
        self.sync()

    @property
    def document(self):
        return self.canvas.document if self.canvas is not None else None

    def active_layer(self):
        doc = self.document
        if doc is None or not doc.layers:
            return None
        doc.clamp_active()
        return doc.layers[doc.active]

    def flush(self) -> None:
        """Записати в «Історію» зміни, які ще чекають паузи (перед іншою дією)."""
        if self.dialog is not None:
            self.dialog.commit()

    def edit_active(self) -> None:
        """Показати параметри вибраного коригувального шару (навіть після «До списку»)."""
        self._list_for = None
        self.sync()

    def editing(self) -> bool:
        return self.stack.currentIndex() == 1

    def sync(self) -> None:
        """Показати параметри вибраного коригувального шару або список корекцій."""
        if self._busy:
            return
        layer = self.active_layer()
        if layer is None or not layer.is_adjustment:
            self._list_for = None
            self._close_dialog()
            self._show_list()
            return
        if self._list_for is layer:
            self._show_list()
            return
        self._list_for = None
        doc = self.document
        kind = layer.adjustment.kind
        if self.edit_index == doc.active and self.edit_kind == kind and (
                self.dialog is not None or kind == al.INVERT):
            if self.dialog is not None:
                same = (self.dialog.layer is layer
                        and al.Adjustment(kind, self.dialog.settings).to_dict()
                        == layer.adjustment.to_dict())
                if not same:
                    self.dialog.reload_from_layer(layer)
        else:
            self._open_dialog(layer, kind)
        self._show_edit(layer)

    def _open_dialog(self, layer, kind: str) -> None:
        self._close_dialog()
        self._busy = True
        try:
            self._make_dialog(layer, kind)
        finally:
            self._busy = False

    def _make_dialog(self, layer, kind: str) -> None:
        self.edit_index, self.edit_kind = self.document.active, kind
        cls = dialog_class(kind)
        if cls is None:
            # «Інверсія»: параметрів немає, як у CS5
            empty = QLabel(self.tr("No properties"), self)
            empty.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.scroll.setWidget(empty)
            return
        self.dialog = cls(self.window_, self.canvas, layer.adjustment.settings.copy(),
                          layer=layer, parent=self.scroll)
        self.dialog.reload_from_layer(layer)
        self.scroll.setWidget(self.dialog)
        self.dialog.start()

    def _close_dialog(self) -> None:
        if self.dialog is not None:
            dialog, self.dialog = self.dialog, None
            self._busy = True
            try:
                dialog.stop()   # незбережені зміни — у «Історію»
            finally:
                self._busy = False
            dialog.deleteLater()
        self.edit_index = self.edit_kind = None
        old = self.scroll.takeWidget() if hasattr(self, "scroll") else None
        if old is not None:
            old.deleteLater()

    def _show_list(self) -> None:
        self.stack.setCurrentIndex(0)
        layer = self.active_layer()
        is_adjustment = layer is not None and layer.is_adjustment
        self.back_button.setIcon(icon("adj_back"))
        self.back_button.setEnabled(is_adjustment)
        self.back_button.setToolTip(self.tr("Return to adjustment controls") if is_adjustment
                                    else self.tr("Return to adjustment list"))
        for key, button in self.kind_buttons.items():
            button.setEnabled(self.canvas is not None and key in al.KINDS)
        self.presets_tree.setEnabled(self.canvas is not None)
        self.eye_button.setChecked(False)
        for button in (self.eye_button, self.previous_button, self.reset_button,
                       self.delete_button):
            button.setEnabled(False)
        self.clip_button.setEnabled(self.canvas is not None)
        self.clip_button.setChecked(self.clip_new)
        self.clip_button.setToolTip(
            self.tr("Click to clip to layer (affects only the layer below)") if not self.clip_new
            else self.tr("Click to make new adjustment layers affect all layers below"))

    def _show_edit(self, layer) -> None:
        self.stack.setCurrentIndex(1)
        kind = layer.adjustment.kind
        self.title.setText(al.kind_name(kind))
        self.title_icon.setPixmap(icon(f"adj_{kind}").pixmap(20, 20))
        self.back_button.setEnabled(True)
        self.back_button.setToolTip(self.tr("Return to adjustment list"))
        self.eye_button.setEnabled(True)
        self.eye_button.setChecked(layer.visible)
        doc = self.document
        self.clip_button.setChecked(layer.clipped)
        self.clip_button.setEnabled(layer.clipped or gc.can_clip(doc, doc.active))
        self.clip_button.setToolTip(
            self.tr("Click to affect all layers below") if layer.clipped
            else self.tr("Click to clip to layer (affects only the layer below)"))
        has_settings = self.dialog is not None
        self.previous_button.setEnabled(has_settings)
        self.reset_button.setEnabled(has_settings)
        self.delete_button.setEnabled(lc.DeleteLayerCommand.allowed(self.document))

    # --- кнопки внизу -------------------------------------------------------------

    def _back_clicked(self) -> None:
        layer = self.active_layer()
        if layer is None or not layer.is_adjustment:
            return
        if self.editing():
            self.flush()
            self._list_for = layer
            self._show_list()
            self.back_button.setEnabled(True)
        else:
            self._list_for = None
            self.sync()

    def _clip_clicked(self, on: bool) -> None:
        """Кнопка «Обтравити до шару»: на сторінці параметрів — для цього коригувального
        шару (Alt+Ctrl+G), у списку — для нових коригувальних шарів."""
        doc = self.document
        layer = self.active_layer()
        if doc is not None and self.stack.currentIndex() == 1 and layer is not None \
                and layer.is_adjustment:
            if gc.ClippingMaskCommand.allowed(doc, [doc.active], on):
                self.canvas.history.push(gc.ClippingMaskCommand([doc.active], on))
            self.sync()
            return
        self.clip_new = on
        self._show_list()

    def _toggle_visibility(self) -> None:
        doc = self.document
        if doc is not None:
            layer = doc.layers[doc.active]
            self.canvas.history.push(lc.SetLayerPropsCommand(doc.active,
                                                             visible=not layer.visible))

    def _show_previous(self, on: bool) -> None:
        if self.dialog is not None:
            self.dialog.show_previous(on)

    def _reset(self) -> None:
        if self.dialog is not None:
            self.dialog.reset_to_defaults()

    def _delete(self) -> None:
        doc = self.document
        if doc is not None and lc.DeleteLayerCommand.allowed(doc):
            self.canvas.history.push(lc.DeleteLayerCommand())
