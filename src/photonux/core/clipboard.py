"""Копіювання, вирізання, вставлення і «Шар через копіювання / вирізання» —
без інтерфейсу. Як у CS5:

- «Копіювати» і «Вирізати» працюють лише з виділенням;
- «Скопіювати зведене» (Shift+Ctrl+C) бере видимі шари разом;
- «Вставити» (Ctrl+V) створює новий шар; вставлене стає по центру виділення
  або полотна; «Вставити на місце» (Shift+Ctrl+V) — туди, звідки скопійовано;
- Ctrl+J з виділенням — новий шар лише з виділеними пікселями,
  Shift+Ctrl+J — те саме, але пікселі вирізаються з шару.

Відхилення: вставлене, більше за полотно, обрізається краями полотна.
"""

from __future__ import annotations

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import Command
from photonux.core.compositor import composite_list, doc_light
from photonux.core.document import Document
from photonux.core.layer import Layer, layer_name
from photonux.core.layer_commands import next_layer_number

PASTE_NAME = QT_TRANSLATE_NOOP("Commands", "Paste")
VIA_COPY_NAME = QT_TRANSLATE_NOOP("Commands", "Layer Via Copy")
VIA_CUT_NAME = QT_TRANSLATE_NOOP("Commands", "Layer Via Cut")
CUT_NAME = QT_TRANSLATE_NOOP("Commands", "Cut")


def selected_pixels(pixels: np.ndarray, selection) -> tuple[np.ndarray, int, int]:
    """Виділені пікселі (прозорість × маска) у межах виділення та їхній лівий верхній кут."""
    x, y, w, h = selection.bounds()
    part = pixels[y:y + h, x:x + w].copy()
    mask = selection.crop(x, y, x + w, y + h)
    part[..., 3] = np.rint(part[..., 3] * mask).astype(np.uint8)
    return part, x, y


def merged_pixels(doc: Document) -> np.ndarray:
    """Видимі шари, зведені в одне RGBA (для «Скопіювати зведене»)."""
    return composite_list(doc.layers, doc.width, doc.height, light=doc_light(doc))


def remove_selected(pixels: np.ndarray, selection, keep_alpha: bool,
                    background_color: tuple[int, int, int]) -> None:
    """Прибрати виділене: прозорість або (keep_alpha) фоновий колір."""
    x, y, w, h = selection.bounds()
    mask = selection.crop(x, y, x + w, y + h)
    part = pixels[y:y + h, x:x + w]
    if keep_alpha:
        rgb = part[..., :3].astype(np.float32)
        bg = np.array(background_color, np.float32)
        part[..., :3] = np.clip(np.rint(rgb + (bg - rgb) * mask[..., None]), 0, 255)
    else:
        part[..., 3] = np.rint(part[..., 3] * (1.0 - mask)).astype(np.uint8)


def paste_position(doc: Document, w: int, h: int) -> tuple[int, int]:
    """Куди ставити вставлене: по центру виділення або полотна."""
    if doc.selection is not None:
        sx, sy, sw, sh = doc.selection.bounds()
        cx, cy = sx + sw / 2, sy + sh / 2
    else:
        cx, cy = doc.width / 2, doc.height / 2
    return int(round(cx - w / 2)), int(round(cy - h / 2))


class NewLayerFromPixelsCommand(Command):
    """Новий шар над вибраним із картинкою rgba у точці (x, y).

    cut — для «Шар через вирізання»: виділене прибирається з вибраного шару.
    """

    def __init__(self, name: str, rgba: np.ndarray, x: int, y: int, cut: bool = False,
                 background_color: tuple[int, int, int] = (255, 255, 255)) -> None:
        self.name = name
        self.rgba = rgba
        self.x, self.y = int(x), int(y)
        self.cut = cut
        self.background = background_color

    def do(self, doc: Document) -> None:
        self.old_active = doc.active
        self.old_selection = doc.selection
        self.source_before = None
        if self.cut and doc.selection is not None:
            source = doc.layers[doc.active]
            self.source_before = source.pixels.copy()
            remove_selected(source.pixels, doc.selection,
                            source.is_background or source.lock_transparency, self.background)
            source.touch()
        pixels = np.zeros((doc.height, doc.width, 4), np.uint8)
        h, w = self.rgba.shape[:2]
        x0, y0 = max(0, self.x), max(0, self.y)
        x1, y1 = min(doc.width, self.x + w), min(doc.height, self.y + h)
        if x1 > x0 and y1 > y0:
            pixels[y0:y1, x0:x1] = self.rgba[y0 - self.y:y1 - self.y, x0 - self.x:x1 - self.x]
        layer = Layer(layer_name(next_layer_number(doc)), pixels)
        from photonux.core.groups import place_new_layer

        self.old_picked = list(doc.picked)
        place_new_layer(doc, layer)
        doc.selection = None   # як у CS5, після вставлення виділення знімається

    def undo(self, doc: Document) -> None:
        del doc.layers[doc.active]
        doc.active = self.old_active
        doc.picked = self.old_picked
        if self.source_before is not None:
            source = doc.layers[doc.active]
            source.pixels = self.source_before
            source.touch()
        doc.selection = self.old_selection

    def memory_bytes(self) -> int:
        extra = self.source_before.nbytes if getattr(self, "source_before", None) is not None \
            else 0
        return self.rgba.nbytes + extra
