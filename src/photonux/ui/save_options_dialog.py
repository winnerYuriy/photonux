"""Вікна параметрів збереження, як у CS5: «Параметри TIFF», «Параметри BMP»,
«Індексовані кольори» + «Параметри GIF», «Параметри Targa», «Параметри WebP».

Показуються після «Зберегти як» (і «Зберегти» у файл цього формату). Останні
значення запам'ятовуються. Параметри, яких Pillow не вміє записати (порядок
байтів TIFF, піраміда, 16-бітний BMP і Targa тощо), не показуються або сірі.
"""

from __future__ import annotations

from dataclasses import fields

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout, QLabel,
    QRadioButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from photonux.io.images import SaveOptions
from photonux.ui.jpeg_dialog import quality_label

SETTINGS_PREFIX = "save_options/"


def stored_options() -> SaveOptions:
    """Останні використані параметри (або типові, як у CS5)."""
    settings = QSettings()
    options = SaveOptions()
    for field in fields(SaveOptions):
        default = getattr(options, field.name)
        value = settings.value(SETTINGS_PREFIX + field.name, default)
        if isinstance(default, bool):
            value = value in (True, "true", "1", 1)
        elif isinstance(default, int):
            try:
                value = int(value)
            except (TypeError, ValueError):
                value = default
        setattr(options, field.name, type(default)(value))
    return options


def store_options(options: SaveOptions) -> None:
    settings = QSettings()
    for field in fields(SaveOptions):
        settings.setValue(SETTINGS_PREFIX + field.name, getattr(options, field.name))


class _OptionsDialog(QDialog):
    """Основа: заголовок, вміст і кнопки «OK» / «Скасувати» праворуч, як у CS5."""

    def __init__(self, title: str, options: SaveOptions, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.options = options
        row = QHBoxLayout(self)
        self.body = QVBoxLayout()
        row.addLayout(self.body, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Vertical, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons, 0, Qt.AlignmentFlag.AlignTop)

    def _group(self, title: str, choices: list[tuple[str, object]], current: object,
               disabled: tuple = ()) -> QButtonGroup:
        """Група перемикачів; дані кожного — у властивості "value"."""
        box = QGroupBox(title, self)
        layout = QVBoxLayout(box)
        group = QButtonGroup(box)
        for text, value in choices:
            button = QRadioButton(text, box)
            button.setProperty("value", value)
            button.setChecked(value == current)
            button.setEnabled(value not in disabled)
            group.addButton(button)
            layout.addWidget(button)
        self.body.addWidget(box)
        return group

    @staticmethod
    def _value(group: QButtonGroup) -> object:
        button = group.checkedButton()
        return button.property("value") if button is not None else None


class TiffDialog(_OptionsDialog):
    def __init__(self, options: SaveOptions, parent: QWidget | None = None) -> None:
        super().__init__(self.tr("TIFF Options"), options, parent)
        self.compression = self._group(self.tr("Image Compression"), [
            (self.tr("NONE"), "none"), (self.tr("LZW"), "lzw"),
            (self.tr("ZIP"), "zip"), (self.tr("JPEG"), "jpeg")], options.tiff_compression)
        quality_row = QHBoxLayout()
        quality_row.addSpacing(24)
        quality_row.addWidget(QLabel(self.tr("Quality:"), self))
        self.quality = QSpinBox(self)
        self.quality.setRange(0, 12)
        self.quality.setValue(options.tiff_quality)
        self.quality_label = QLabel(quality_label(options.tiff_quality), self)
        self.quality.valueChanged.connect(lambda v: self.quality_label.setText(quality_label(v)))
        quality_row.addWidget(self.quality)
        quality_row.addWidget(self.quality_label)
        quality_row.addStretch(1)
        self.body.addLayout(quality_row)
        self.compression.buttonToggled.connect(self._update)
        self.transparency = QCheckBox(self.tr("Save Transparency"), self)
        self.transparency.setChecked(options.tiff_transparency)
        self.body.addWidget(self.transparency)
        self._update()

    def _update(self, *args) -> None:
        self.quality.setEnabled(self._value(self.compression) == "jpeg")

    def accept(self) -> None:
        self.options.tiff_compression = str(self._value(self.compression))
        self.options.tiff_quality = self.quality.value()
        self.options.tiff_transparency = self.transparency.isChecked()
        super().accept()


class BmpDialog(_OptionsDialog):
    def __init__(self, options: SaveOptions, parent: QWidget | None = None) -> None:
        super().__init__(self.tr("BMP Options"), options, parent)
        self._group(self.tr("File Format"), [(self.tr("Windows"), "windows"),
                                             (self.tr("OS/2"), "os2")],
                    "windows", disabled=("os2",))
        self.depth = self._group(self.tr("Depth"), [(self.tr("24 Bit"), 24),
                                                    (self.tr("32 Bit"), 32)], options.bmp_depth)

    def accept(self) -> None:
        self.options.bmp_depth = int(self._value(self.depth))
        super().accept()


class IndexedColorDialog(_OptionsDialog):
    """Спрощена «Зображення → Режим → Індексовані кольори», яку CS5 показує перед GIF."""

    def __init__(self, options: SaveOptions, parent: QWidget | None = None) -> None:
        super().__init__(self.tr("Indexed Color"), options, parent)
        palette = QHBoxLayout()
        palette.addWidget(QLabel(self.tr("Palette:"), self))
        palette.addWidget(QLabel(self.tr("Local (Adaptive)"), self))
        palette.addStretch(1)
        self.body.addLayout(palette)
        colors = QHBoxLayout()
        colors.addWidget(QLabel(self.tr("Colors:"), self))
        self.colors = QSpinBox(self)
        self.colors.setRange(2, 256)
        self.colors.setValue(options.gif_colors)
        colors.addWidget(self.colors)
        colors.addStretch(1)
        self.body.addLayout(colors)
        self.transparency = QCheckBox(self.tr("Transparency"), self)
        self.transparency.setChecked(options.gif_transparency)
        self.body.addWidget(self.transparency)
        self.dither = self._group(self.tr("Dither"), [(self.tr("None"), False),
                                                       (self.tr("Diffusion"), True)],
                                  options.gif_dither)

    def accept(self) -> None:
        self.options.gif_colors = self.colors.value()
        self.options.gif_transparency = self.transparency.isChecked()
        self.options.gif_dither = bool(self._value(self.dither))
        super().accept()


class GifDialog(_OptionsDialog):
    def __init__(self, options: SaveOptions, parent: QWidget | None = None) -> None:
        super().__init__(self.tr("GIF Options"), options, parent)
        self.order = self._group(self.tr("Row Order"), [(self.tr("Normal"), False),
                                                        (self.tr("Interlaced"), True)],
                                 options.gif_interlaced)

    def accept(self) -> None:
        self.options.gif_interlaced = bool(self._value(self.order))
        super().accept()


class TargaDialog(_OptionsDialog):
    def __init__(self, options: SaveOptions, parent: QWidget | None = None) -> None:
        super().__init__(self.tr("Targa Options"), options, parent)
        self.depth = self._group(self.tr("Resolution"), [
            (self.tr("16 bits/pixel"), 16), (self.tr("24 bits/pixel"), 24),
            (self.tr("32 bits/pixel"), 32)], options.tga_depth, disabled=(16,))
        self.rle = QCheckBox(self.tr("Compress (RLE)"), self)
        self.rle.setChecked(options.tga_rle)
        self.body.addWidget(self.rle)

    def accept(self) -> None:
        self.options.tga_depth = int(self._value(self.depth))
        self.options.tga_rle = self.rle.isChecked()
        super().accept()


class WebpDialog(_OptionsDialog):
    """[понад CS5] — WebP у CS5 немає."""

    def __init__(self, options: SaveOptions, parent: QWidget | None = None) -> None:
        super().__init__(self.tr("WebP Options"), options, parent)
        row = QHBoxLayout()
        row.addWidget(QLabel(self.tr("Quality:"), self))
        self.quality = QSpinBox(self)
        self.quality.setRange(0, 100)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(0, 100)
        self.slider.valueChanged.connect(self.quality.setValue)
        self.quality.valueChanged.connect(self.slider.setValue)
        self.quality.setValue(options.webp_quality)
        row.addWidget(self.quality)
        self.body.addLayout(row)
        self.body.addWidget(self.slider)
        self.lossless = QCheckBox(self.tr("Lossless"), self)
        self.lossless.toggled.connect(lambda on: (self.quality.setEnabled(not on),
                                                  self.slider.setEnabled(not on)))
        self.lossless.setChecked(options.webp_lossless)
        self.quality.setEnabled(not options.webp_lossless)
        self.slider.setEnabled(not options.webp_lossless)
        self.body.addWidget(self.lossless)

    def accept(self) -> None:
        self.options.webp_quality = self.quality.value()
        self.options.webp_lossless = self.lossless.isChecked()
        super().accept()


DIALOGS: dict[str, tuple[type[_OptionsDialog], ...]] = {
    "tiff": (TiffDialog,),
    "bmp": (BmpDialog,),
    "gif": (IndexedColorDialog, GifDialog),   # як у CS5: спершу кольори, потім параметри
    "tga": (TargaDialog,),
    "webp": (WebpDialog,),
}


def ask_save_options(key: str, parent: QWidget | None = None) -> SaveOptions | None:
    """Показати вікна параметрів формату. None — «Скасувати»."""
    options = stored_options()
    for dialog_class in DIALOGS.get(key, ()):
        if dialog_class(options, parent).exec() != QDialog.DialogCode.Accepted:
            return None
    store_options(options)
    return options
