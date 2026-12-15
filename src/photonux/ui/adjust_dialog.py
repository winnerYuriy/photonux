"""Спільне для діалогів корекції («Криві», «Рівні»), як у CS5.

- Угорі — «Набір»: вбудовані набори, «Власний» і кнопка з меню
  «Зберегти набір…», «Завантажити набір…», «Видалити поточний набір».
- Праворуч — «Так», «Скасувати» (з Alt — «Скинути»), «Авто», «Параметри…»,
  «Перегляд».
- Поки діалог відкрито, решта вікна не реагує, але по фото можна клацати:
  піпетками чорної, сірої й білої точки чи (у «Кривих») щоб показати тон
  на кривій. Коліщатко миші й смуги прокрутки полотна працюють.
- Перегляд змінює лише те, що видно на екрані (core.render.Preview);
  повна корекція — після «Так», одним кроком «Історії».
"""

from __future__ import annotations

import os
from typing import ClassVar

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QStandardPaths, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QRadioButton,
    QToolButton, QVBoxLayout, QWidget,
)

from photonux.core import adjust as aj
from photonux.core.adjust_layer import Adjustment, ModifyAdjustmentCommand
from photonux.core.compositor import composite_region
from photonux.core.mask import current_mask
from photonux.core.render import Preview
from photonux.core.sample import SAMPLE_SIZES, sample_color
from photonux.ui import app_preferences, cursors
from photonux.ui.icons import icon

# Через скільки після останньої зміни в палітрі «Коригування» записати крок «Історії»
COMMIT_DELAY_MS = 600
# Скільки пікселів зведення під коригувальним шаром брати для гістограми й «Авто»
HISTOGRAM_PIXELS = 2_000_000

PRESET_DEFAULT = "default"
PRESET_CUSTOM = "custom"


def presets_dir(kind: str) -> str:
    """Тека власних наборів користувача (~/.local/share/…/presets/<kind>)."""
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    path = os.path.join(base, "presets", kind)
    os.makedirs(path, exist_ok=True)
    return path


class CanvasPicker(QObject):
    """Поки відкрито діалог корекції: клацання по фото йдуть у діалог,
    а решта головного вікна не реагує (як модальний діалог CS5)."""

    BLOCKED = frozenset({QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                         QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseMove,
                         QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ContextMenu})

    def __init__(self, dialog: "AdjustDialog", block: bool = True) -> None:
        super().__init__(dialog)
        self.dialog = dialog
        # block=False — палітра «Коригування»: клацання по фото йдуть у неї лише тоді,
        # коли вибрано піпетку чи інструмент «на зображенні», решта вікна працює
        self.block = block

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind not in self.BLOCKED or not isinstance(obj, QWidget):
            return False
        if not self.block and not self.dialog.wants_picks():
            return False
        canvas = self.dialog.canvas
        if obj is canvas.viewport() and kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
                                                 QEvent.Type.MouseButtonRelease):
            inverse, _ok = canvas.viewportTransform().inverted()
            pos = inverse.map(event.position() + QPointF(0.5, 0.5))
            if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self.dialog.image_pressed(pos.x(), pos.y(), event.modifiers())
            elif kind == QEvent.Type.MouseMove:
                self.dialog.image_moved(pos.x(), pos.y(), event.buttons(), event.modifiers())
            elif kind == QEvent.Type.MouseButtonRelease:
                self.dialog.image_released()
            return True
        if not self.block:
            return False
        window = obj.window()
        if window is self.dialog.window_ and window is not self.dialog:
            # Смуги прокрутки полотна лишаємо робочими
            from PySide6.QtWidgets import QScrollBar
            if isinstance(obj, QScrollBar) and kind != QEvent.Type.KeyPress:
                return False
            return True
        return False


class AutoOptionsDialog(QDialog):
    """«Параметри автоматичної корекції кольору», як у CS5."""

    def __init__(self, options: aj.AutoOptions, ask_color, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Auto Color Correction Options"))
        self.options = aj.AutoOptions(**vars(options))
        self.ask_color = ask_color
        algorithms = QGroupBox(self.tr("Algorithms"), self)
        self.mono = QRadioButton(self.tr("Enhance Monochromatic Contrast"), algorithms)
        self.per_channel = QRadioButton(self.tr("Enhance Per Channel Contrast"), algorithms)
        self.dark_light = QRadioButton(self.tr("Find Dark && Light Colors"), algorithms)
        self.snap = QCheckBox(self.tr("Snap Neutral Midtones"), algorithms)
        {aj.AUTO_MONOCHROMATIC: self.mono, aj.AUTO_PER_CHANNEL: self.per_channel,
         aj.AUTO_DARK_LIGHT: self.dark_light}[options.algorithm].setChecked(True)
        self.snap.setChecked(options.snap_neutral)
        box = QVBoxLayout(algorithms)
        for w in (self.mono, self.per_channel, self.dark_light, self.snap):
            box.addWidget(w)

        targets = QGroupBox(self.tr("Target Colors && Clipping"), self)
        grid = QGridLayout(targets)
        self.color_buttons = {}
        self.clip_shadows = self._clip(options.clip_shadows)
        self.clip_highlights = self._clip(options.clip_highlights)
        rows = [("shadows", self.tr("Shadows:"), self.clip_shadows),
                ("midtones", self.tr("Midtones:"), None),
                ("highlights", self.tr("Highlights:"), self.clip_highlights)]
        for i, (key, label, clip) in enumerate(rows):
            grid.addWidget(QLabel(label, targets), i, 0)
            button = QPushButton(targets)
            button.setObjectName(f"target_{key}")
            button.setFixedSize(36, 22)
            button.clicked.connect(lambda _=False, k=key: self._pick(k))
            self.color_buttons[key] = button
            grid.addWidget(button, i, 1)
            if clip is not None:
                grid.addWidget(QLabel(self.tr("Clip:"), targets), i, 2)
                grid.addWidget(clip, i, 3)
        self._show_colors()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(algorithms)
        layout.addWidget(targets)
        layout.addWidget(buttons)

    def _clip(self, value: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(self)
        spin.setRange(0.0, 9.99)
        spin.setDecimals(2)
        spin.setSingleStep(0.1)
        spin.setSuffix("%")
        spin.setValue(value)
        return spin

    def _show_colors(self) -> None:
        for key, button in self.color_buttons.items():
            button.setStyleSheet("background-color: rgb(%d, %d, %d); border: 1px solid #222;"
                                 % tuple(getattr(self.options, key)))

    def _pick(self, key: str) -> None:
        color = self.ask_color(getattr(self.options, key))
        if color is not None:
            setattr(self.options, key, tuple(int(v) for v in color[:3]))
            self._show_colors()

    def result_options(self) -> aj.AutoOptions:
        o = self.options
        o.algorithm = (aj.AUTO_MONOCHROMATIC if self.mono.isChecked() else
                       aj.AUTO_DARK_LIGHT if self.dark_light.isChecked() else aj.AUTO_PER_CHANNEL)
        o.snap_neutral = self.snap.isChecked()
        o.clip_shadows = self.clip_shadows.value()
        o.clip_highlights = self.clip_highlights.value()
        return o


class AdjustDialog(QDialog):
    """Основа діалогів корекції. Нащадки задають settings, luts() і show_settings()."""

    kind = ""          # тека наборів і розширення файлу: "curves" / "levels"
    extension = ""
    name = ""          # назва кроку «Історії»
    presets: ClassVar[list] = []   # вбудовані набори; підкласи задають свої

    def __init__(self, window, canvas, settings, title: str, layer=None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent if parent is not None else window)
        self.window_ = window
        self.canvas = canvas
        self.doc = canvas.document
        self.setWindowTitle(title)
        self.settings = settings
        self.initial = settings.copy()
        # layer — коригувальний шар (етап 8): діалог вбудовано в палітру «Коригування»,
        # зміни одразу йдуть у шар, а в «Історію» — коли користувач зупиниться
        self.layer = layer
        self.layer_mode = layer is not None
        if self.layer_mode:
            self.setWindowFlags(Qt.WindowType.Widget)
            self.committed = settings.copy()
            self._commit_timer = QTimer(self)
            self._commit_timer.setSingleShot(True)
            self._commit_timer.setInterval(COMMIT_DELAY_MS)
            self._commit_timer.timeout.connect(self.commit)
            self.target = "adjustment"
        else:
            target = current_mask(self.doc)
            self.target = "layer" if target is None else (
                "quick" if getattr(self.doc, "quick_mask", None) is not None else "mask")
        self.gray = self.target not in ("layer", "adjustment")
        self.eyedropper: str | None = None
        self.eyedropper_targets = {"black": (0, 0, 0), "gray": (128, 128, 128),
                                   "white": (255, 255, 255)}
        self._updating = False
        self._picker: CanvasPicker | None = None

        # «Набір»
        self.preset = QComboBox(self)
        self.preset.setObjectName("preset")
        self.preset_menu_button = QToolButton(self)
        self.preset_menu_button.setIcon(icon("panel_menu"))
        self.preset_menu_button.setAutoRaise(True)
        self.preset_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        menu.addAction(self.tr("Save Preset..."), self.save_preset)
        menu.addAction(self.tr("Load Preset..."), self.load_preset)
        self.delete_action = menu.addAction(self.tr("Delete Current Preset"), self.delete_preset)
        self.preset_menu_button.setMenu(menu)
        self._fill_presets()
        self.preset.activated.connect(self._preset_chosen)
        preset_row = QHBoxLayout()
        self.preset_label = QLabel(self.tr("Preset:"), self)
        preset_row.addWidget(self.preset_label)
        preset_row.addWidget(self.preset, 1)
        preset_row.addWidget(self.preset_menu_button)
        self.preset_row = preset_row

        # Кнопки праворуч
        self.ok_button = QPushButton(self.tr("OK"), self)
        self.ok_button.setDefault(True)
        self.ok_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton(self.tr("Cancel"), self)
        self.cancel_button.clicked.connect(self._cancel_or_reset)
        self.auto_button = QPushButton(self.tr("Auto"), self)
        self.auto_button.clicked.connect(self.auto)
        self.options_button = QPushButton(self.tr("Options..."), self)
        self.options_button.clicked.connect(self.auto_options)
        self.preview_check = QCheckBox(self.tr("Preview"), self)
        self.preview_check.setChecked(app_preferences.stored().preview)
        self.preview_check.toggled.connect(lambda _on: self.update_preview())
        self.buttons = QVBoxLayout()
        for w in (self.ok_button, self.cancel_button):
            self.buttons.addWidget(w)
        self.buttons.addSpacing(8)
        self.extra_buttons = QVBoxLayout()
        self.buttons.addLayout(self.extra_buttons)
        self.buttons.addWidget(self.auto_button)
        self.buttons.addWidget(self.options_button)
        self.buttons.addSpacing(8)
        self.buttons.addWidget(self.preview_check)

        # Піпетки
        self.eyedropper_buttons: dict[str, QToolButton] = {}
        self.eyedropper_row = QHBoxLayout()
        tips = {"black": self.tr("Sample in image to set black point"),
                "gray": self.tr("Sample in image to set gray point"),
                "white": self.tr("Sample in image to set white point")}
        for key in ("black", "gray", "white"):
            button = QToolButton(self)
            button.setObjectName(f"eyedropper_{key}")
            button.setIcon(icon(f"eyedropper_{key}"))
            button.setCheckable(True)
            button.setToolTip(tips[key] + "\n" + self.tr("Double-click to set target color"))
            button.clicked.connect(lambda on, k=key: self.set_eyedropper(k if on else None))
            button.installEventFilter(self)
            self.eyedropper_buttons[key] = button
            self.eyedropper_row.addWidget(button)
        if self.gray:
            # На масці кольорові піпетки й «Авто» недоречні: лише відтінки сірого
            self.eyedropper_buttons["gray"].setEnabled(False)
        if self.layer_mode:
            # У палітрі немає «Так», «Скасувати» й «Перегляду»: зміни видно одразу
            for w in (self.ok_button, self.cancel_button, self.preview_check):
                w.hide()


    def body_layout(self) -> QBoxLayout:
        """Розкладка «параметри + кнопки праворуч»; у вузькій палітрі «Коригування»
        кнопки стають рядком під параметрами."""
        if self.layer_mode:
            self.buttons.setDirection(QBoxLayout.Direction.LeftToRight)
            return QVBoxLayout()
        return QHBoxLayout()

    @property
    def histograms(self) -> dict:
        """Гістограма вибраного шару (рахується, коли вперше знадобиться)."""
        if getattr(self, "_histograms_cache", None) is None:
            self._histograms_cache = self._histograms()
        return self._histograms_cache

    # --- події, що стосуються всього діалогу --------------------------------------

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonDblClick and obj in self.eyedropper_buttons.values():
            key = next(k for k, b in self.eyedropper_buttons.items() if b is obj)
            color = self.window_.ask_color(self.eyedropper_targets[key],
                                           self.tr("Select target color:"))
            if color is not None:
                self.eyedropper_targets[key] = tuple(int(v) for v in color[:3])
            return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Alt:
            self.cancel_button.setText(self.tr("Reset"))
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Alt:
            self.cancel_button.setText(self.tr("Cancel"))
        super().keyReleaseEvent(event)

    def _cancel_or_reset(self) -> None:
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.AltModifier:
            self.reset()
        else:
            self.reject()

    def reset(self) -> None:
        """«Скинути»: параметри, з якими відкрито діалог."""
        self.set_settings(self.initial.copy())

    # --- запуск і завершення ---------------------------------------------------------

    def start(self) -> None:
        """Показати діалог (поки він відкритий, решта вікна не реагує)."""
        if self.layer_mode:
            self._picker = CanvasPicker(self, block=False)
            QApplication.instance().installEventFilter(self._picker)
            self.finished.connect(self._cleanup)
            self.show_settings()
            self.show()
            return
        self._picker = CanvasPicker(self)
        QApplication.instance().installEventFilter(self._picker)
        # Над фото — піпетка, як у CS5, поки діалог відкритий
        self.canvas.set_cursor_override(cursors.cursor("eyedropper", self.canvas.devicePixelRatioF()))
        self.finished.connect(self._cleanup)
        self.show_settings()
        self.update_preview()
        self.show()

    def stop(self) -> None:
        """Палітра закриває вбудований діалог: зберегти зміни в «Історію» й прибрати фільтр."""
        if self.layer_mode:
            self.commit()
        self._cleanup()

    def wants_picks(self) -> bool:
        """Чи потрібні зараз клацання по фото (піпетка чи інструмент «на зображенні»)."""
        on_image = getattr(self, "on_image", None)
        return self.eyedropper is not None or (on_image is not None and on_image.isChecked())

    def _cleanup(self) -> None:
        if self._picker is not None:
            QApplication.instance().removeEventFilter(self._picker)
            self._picker = None
        if self.layer_mode:
            return
        self.canvas.set_cursor_override(None)
        self.canvas.document_item.renderer.preview = None
        self.canvas.viewport().update()

    def accept(self) -> None:
        self.canvas.document_item.renderer.preview = None
        command = self.command()
        if command is not None:
            self.canvas.history.push(command)
        self.window_.adjust_settings[self.kind] = self.settings.copy()
        super().accept()

    # --- обчислення ----------------------------------------------------------------

    def luts(self) -> np.ndarray:
        return self.settings.luts()

    def command(self):
        """Крок «Історії» для «Так» (None — нічого не змінюється)."""
        return aj.adjust_command(self.doc, self.luts(), self.name)

    def hide_extras(self, presets: bool = True, auto: bool = True,
                    eyedroppers: bool = True) -> None:
        """Діалоги без «Набору», «Авто» чи піпеток (напр. «Яскравість/контраст»)."""
        widgets = []
        if presets:
            widgets += [self.preset_label, self.preset, self.preset_menu_button]
        if auto:
            widgets += [self.auto_button, self.options_button]
        if eyedroppers:
            widgets += list(self.eyedropper_buttons.values())
        for w in widgets:
            w.hide()

    def _below_layers(self) -> list:
        index = self.layer_index()
        return [] if index is None else self.doc.layers[:index]

    def _below_pixels(self) -> np.ndarray:
        """Зменшене зведення шарів під коригувальним шаром (для гістограми й «Авто»):
        кожен step-ий піксель, щоб на 24 Мп не зводити все (кілька секунд)."""
        cache = getattr(self, "_below_cache", None)
        if cache is None:
            step = max(1, int(np.ceil(np.sqrt(self.doc.width * self.doc.height
                                              / HISTOGRAM_PIXELS))))
            cache = composite_region(self._below_layers(), slice(None, None, step),
                                     slice(None, None, step))
            self._below_cache = cache
        return cache

    def _selection(self):
        """Виділення для гістограми: у палітрі — без нього (зведення зменшене)."""
        return None if self.layer_mode else self.doc.selection

    def _target_pixels(self) -> np.ndarray:
        if self.layer_mode:
            return self._below_pixels()
        target = current_mask(self.doc)
        if target is not None:
            m = target.mask
            return np.dstack([m, m, m, np.full_like(m, 255)])
        return self.doc.layers[self.doc.active].pixels

    def _histograms(self) -> dict:
        return aj.histogram(self._target_pixels(), self._selection())

    def update_preview(self) -> None:
        if self.layer_mode:
            self._apply_to_layer()
            return
        renderer = self.canvas.document_item.renderer
        if self.preview_check.isChecked():
            renderer.preview = self.make_preview()
        else:
            renderer.preview = None
        self.canvas.viewport().update()

    def make_preview(self) -> Preview:
        luts = self.luts()
        if self.gray:
            lut = luts[0]
            return Preview(lambda px: lut[px], self.target, self.doc.selection)
        return Preview(lambda px: aj.apply_luts(px, luts), "layer", self.doc.selection)

    # --- коригувальний шар (палітра «Коригування») -----------------------------------

    def _apply_to_layer(self) -> None:
        """Показати зміни одразу на фото; крок «Історії» — трохи згодом (commit)."""
        self.layer.adjustment.set_settings(self.settings.copy())
        self.canvas.viewport().update()
        self._commit_timer.start()

    def commit(self) -> None:
        """Записати зміни параметрів у «Історію» одним кроком."""
        if not self.layer_mode:
            return
        self._commit_timer.stop()
        index = self.layer_index()
        if index is None:
            return
        kind = self.layer.adjustment.kind
        if Adjustment(kind, self.committed).to_dict() == Adjustment(kind, self.settings).to_dict():
            return
        command = ModifyAdjustmentCommand(index, kind, self.committed, self.settings)
        self.committed = self.settings.copy()
        self.canvas.history.push(command)

    def layer_index(self) -> int | None:
        """Номер шару в документі (шукаємо сам об'єкт, а не рівний йому)."""
        for i, layer in enumerate(self.doc.layers):
            if layer is self.layer:
                return i
        return None

    def reload_from_layer(self, layer=None) -> None:
        """Після «Скасувати»/«Повторити»: показати параметри, які зараз у шарі.

        layer — той самий шар після відновлення з «Історії» (там копія об'єкта)."""
        self._commit_timer.stop()
        if layer is not None:
            self.layer = layer
        self.settings = self.layer.adjustment.settings.copy()
        self.committed = self.settings.copy()
        self._histograms_cache = None
        self._below_cache = None
        self._updating = True
        self.show_settings()
        self._updating = False
        default = Adjustment(self.layer.adjustment.kind, type(self.settings)()).to_dict()
        same = Adjustment(self.layer.adjustment.kind, self.settings).to_dict() == default
        self._select_preset(PRESET_DEFAULT if same else PRESET_CUSTOM)

    def show_previous(self, on: bool) -> None:
        """Кнопка «Попередній стан»: поки натиснута — шар з параметрами, з якими
        його відкрили в палітрі."""
        self.layer.adjustment.set_settings((self.initial if on else self.settings).copy())
        self.canvas.viewport().update()

    def reset_to_defaults(self) -> None:
        """Кнопка «Скинути до типових значень коригування»."""
        self.set_settings(type(self.settings)())
        self._select_preset(PRESET_DEFAULT)

    def settings_changed(self) -> None:
        """Параметри змінено в діалозі — набір стає «Власний», оновити перегляд."""
        if not self._updating:
            self._select_preset(PRESET_CUSTOM)
        self.update_preview()

    def set_settings(self, settings) -> None:
        self.settings = settings
        self.show_settings()
        self.update_preview()

    def show_settings(self) -> None:
        raise NotImplementedError

    # --- «Авто» --------------------------------------------------------------------

    def auto_levels(self) -> aj.Levels:
        options = self.window_.auto_options
        if self.gray:
            options = aj.AutoOptions(**{**vars(options), "algorithm": aj.AUTO_MONOCHROMATIC,
                                        "snap_neutral": False})
        return aj.auto_levels(self.histograms, options, self._target_pixels(),
                              self._selection())

    def auto(self) -> None:
        raise NotImplementedError

    def auto_options(self) -> None:
        dialog = AutoOptionsDialog(self.window_.auto_options,
                                   lambda c: self.window_.ask_color(c, self.tr("Select target color:")),
                                   self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.window_.auto_options = dialog.result_options()
            self.auto()

    # --- клацання по фото ---------------------------------------------------------

    def set_eyedropper(self, key: str | None) -> None:
        self.eyedropper = key
        for k, button in self.eyedropper_buttons.items():
            button.setChecked(k == key)

    def sample(self, x: float, y: float) -> tuple[int, int, int] | None:
        """Колір під курсором (розмір зразка й «Зразок» — з параметрів піпетки)."""
        settings = self.window_.tool_settings
        ix, iy = int(np.floor(x)), int(np.floor(y))
        target = None if self.layer_mode else current_mask(self.doc)
        if target is not None:
            if not (0 <= ix < self.doc.width and 0 <= iy < self.doc.height):
                return None
            half = SAMPLE_SIZES[settings.sample_size] // 2
            part = target.mask[max(0, iy - half):iy + half + 1, max(0, ix - half):ix + half + 1]
            v = int(round(part.mean()))
            return v, v, v
        if self.layer_mode:
            # Колір зведення під коригувальним шаром
            if not (0 <= ix < self.doc.width and 0 <= iy < self.doc.height):
                return None
            half = SAMPLE_SIZES[settings.sample_size] // 2
            part = composite_region(self._below_layers(),
                                    slice(max(0, iy - half), iy + half + 1),
                                    slice(max(0, ix - half), ix + half + 1))[..., :3]
            return tuple(int(round(v)) for v in part.reshape(-1, 3).mean(axis=0))
        return sample_color(self.doc, ix, iy, settings.sample_size, settings.sample_all_layers)

    def image_pressed(self, x: float, y: float, modifiers) -> None:
        color = self.sample(x, y)
        if color is None:
            return
        if self.eyedropper is not None:
            self.apply_eyedropper(self.eyedropper, color)
            self._select_preset(PRESET_CUSTOM)
            self.show_settings()
            self.update_preview()

    def image_moved(self, x: float, y: float, buttons, modifiers) -> None:
        pass

    def image_released(self) -> None:
        pass

    def apply_eyedropper(self, key: str, color) -> None:
        raise NotImplementedError

    # --- набори -----------------------------------------------------------------

    def _user_presets(self) -> list[str]:
        folder = presets_dir(self.kind)
        return sorted(f for f in os.listdir(folder) if f.endswith(self.extension))

    def _fill_presets(self) -> None:
        self.preset.clear()
        self.preset.addItem(self.tr("Default"), PRESET_DEFAULT)
        self.preset.addItem(self.tr("Custom"), PRESET_CUSTOM)
        self.preset.insertSeparator(2)
        for i, (name, _) in enumerate(self.presets):
            self.preset.addItem(QApplication.translate("Adjust", name), f"builtin:{i}")
        users = self._user_presets()
        if users:
            self.preset.insertSeparator(self.preset.count())
            for name in users:
                self.preset.addItem(os.path.splitext(name)[0], f"file:{name}")
        self.preset.setCurrentIndex(0)

    def _select_preset(self, data) -> None:
        index = self.preset.findData(data)
        if index >= 0:
            self.preset.setCurrentIndex(index)
        self.delete_action.setEnabled(str(data).startswith("file:"))

    def _preset_chosen(self, index: int) -> None:
        data = self.preset.itemData(index)
        if data == PRESET_CUSTOM:
            return
        if data == PRESET_DEFAULT:
            settings = type(self.settings)()
        elif data.startswith("builtin:"):
            settings = self.presets[int(data[8:])][1].copy()
        else:
            settings = self.read_preset(os.path.join(presets_dir(self.kind), data[5:]))
        self._updating = True
        self.set_settings(settings)
        self._updating = False
        self._select_preset(data)

    def read_preset(self, path: str):
        raise NotImplementedError

    def write_preset(self, path: str) -> None:
        raise NotImplementedError

    def _file_filter(self) -> str:
        return self.tr("Preset files (*%1)").replace("%1", self.extension)

    def save_preset(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, self.tr("Save Preset"),
                                              presets_dir(self.kind), self._file_filter())
        if not path:
            return
        if not path.endswith(self.extension):
            path += self.extension
        self.write_preset(path)
        self._fill_presets()
        if os.path.dirname(os.path.abspath(path)) == os.path.abspath(presets_dir(self.kind)):
            self._select_preset("file:" + os.path.basename(path))
        else:
            self._select_preset(PRESET_CUSTOM)

    def load_preset(self, path: str | None = None) -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, self.tr("Load Preset"),
                                                  presets_dir(self.kind), self._file_filter())
        if not path:
            return
        try:
            settings = self.read_preset(path)
        except (OSError, ValueError, Exception):  # noqa: BLE001 — зіпсований файл
            QMessageBox.warning(self, "Photonux",
                                self.tr("Could not load the preset because the file is "
                                        "not compatible."))
            return
        self.set_settings(settings)
        self._select_preset(PRESET_CUSTOM)

    def delete_preset(self) -> None:
        data = self.preset.currentData()
        if not str(data).startswith("file:"):
            return
        os.remove(os.path.join(presets_dir(self.kind), data[5:]))
        self._fill_presets()
        self._select_preset(PRESET_CUSTOM)
