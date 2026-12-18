"""Інструмент «Рамка» (C) — без інтерфейсу.

Як у CS5: рамку можна витягнути й за межі полотна — тоді полотно
збільшується (на «Фоні» новий край заливається фоновим кольором, на
інших шарах — прозорий). Якщо задано ширину й висоту, зображення
після обрізки перераховується до цього розміру (бікубічно), а
«Роздільна здатність» записується в документ. Обрізка знімає виділення.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from photonux.core import outside as offcanvas
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import Command
from photonux.core.document import Document
from photonux.core import text_layer
from photonux.core.layer import blank_pixels

CROP_NAME = QT_TRANSLATE_NOOP("Commands", "Crop")


def crop_pixels(pixels: np.ndarray, x: int, y: int, w: int, h: int,
                fill: tuple[int, int, int, int]) -> np.ndarray:
    """Вирізати (x, y, w, h); те, що поза межами, заповнити кольором fill."""
    ph, pw = pixels.shape[:2]
    out = np.empty((h, w) + pixels.shape[2:], np.uint8)
    out[...] = fill
    sx0, sy0 = max(0, x), max(0, y)
    sx1, sy1 = min(pw, x + w), min(ph, y + h)
    if sx1 > sx0 and sy1 > sy0:
        out[sy0 - y:sy1 - y, sx0 - x:sx1 - x] = pixels[sy0:sy1, sx0:sx1]
    return out


def resample(pixels: np.ndarray, w: int, h: int) -> np.ndarray:
    """Перерахувати до w × h (бікубічно, з урахуванням прозорості)."""
    if pixels.shape[1] == w and pixels.shape[0] == h:
        return pixels
    image = Image.fromarray(pixels, "RGBA").convert("RGBa")
    image = image.resize((w, h), Image.Resampling.BICUBIC).convert("RGBA")
    return np.asarray(image).copy()


def resample_mask(mask: np.ndarray, w: int, h: int) -> np.ndarray:
    """Змінити розмір маски (бікубічно)."""
    if mask.shape[1] == w and mask.shape[0] == h:
        return mask
    image = Image.fromarray(mask, "L").resize((w, h), Image.Resampling.BICUBIC)
    return np.asarray(image).copy()


class CropCommand(Command):
    """Обрізка: rect = (x, y, w, h) у пікселях документа; size — підсумковий розмір."""

    def __init__(self, rect: tuple[int, int, int, int],
                 background_color: tuple[int, int, int] = (255, 255, 255),
                 size: tuple[int, int] | None = None,
                 resolution: float | None = None) -> None:
        self.name = CROP_NAME
        self.rect = tuple(int(v) for v in rect)
        self.background = tuple(int(c) for c in background_color)
        self.size = size
        self.resolution = resolution

    def do(self, doc: Document) -> None:
        self.before = ([layer.pixels for layer in doc.layers], doc.width, doc.height,
                       doc.resolution, doc.selection, [layer.mask for layer in doc.layers],
                       [(layer.outside, layer.mask_outside) for layer in doc.layers],
                       text_layer.contents(doc))
        x, y, w, h = self.rect
        # Текст: зсув (і масштаб, якщо задано підсумковий розмір) — у матриці опису
        sx, sy = (self.size[0] / w, self.size[1] / h) if self.size else (1.0, 1.0)
        text_layer.transform_all(doc, [[sx, 0, -x * sx], [0, sy, -y * sy], [0, 0, 1]])
        if self.resolution and self.resolution != doc.resolution:
            text_layer.rescale_all(doc, doc.resolution / float(self.resolution))
        for layer in doc.layers:
            fill = (*self.background, 255) if layer.is_background else (0, 0, 0, 0)
            # Як у CS5 з «Видалити»: рамка бере й пікселі з-за краю, якщо вони
            # потрапили в неї, а решта того, що за полотном, зникає
            outside, layer.outside = layer.outside, None
            mask_outside, layer.mask_outside = layer.mask_outside, None
            if not layer.has_pixels:   # коригувальний шар чи група: лише новий розмір, без пам'яті
                layer.pixels = blank_pixels(layer, *(self.size or (w, h)))
            else:
                arr, ax, ay = offcanvas.full(layer.pixels, outside)
                pixels = crop_pixels(arr, x - ax, y - ay, w, h, fill)
                if self.size is not None:
                    pixels = resample(pixels, *self.size)
                layer.pixels = pixels
            if layer.mask is not None:
                # Маска обрізається разом із шаром; нове місце — її значення за межами
                arr, ax, ay = offcanvas.full(layer.mask, mask_outside, layer.mask_default)
                mask = crop_pixels(arr, x - ax, y - ay, w, h, layer.mask_default)
                if self.size is not None:
                    mask = resample_mask(mask, *self.size)
                layer.mask = mask
            layer.touch_mask()
        doc.sync_size()
        if self.resolution:
            doc.resolution = float(self.resolution)
        doc.selection = None
        text_layer.refresh_all(doc)

    def undo(self, doc: Document) -> None:
        pixels, w, h, resolution, selection, masks, outsides, texts = self.before
        text_layer.restore_contents(doc, texts)
        for layer, old, mask, (outside, mask_outside) in zip(doc.layers, pixels, masks,
                                                              outsides, strict=True):
            layer.pixels = old
            layer.mask = mask
            layer.outside, layer.mask_outside = outside, mask_outside
            layer.touch_mask()
        doc.sync_size()
        doc.resolution = resolution
        doc.selection = selection

    def memory_bytes(self) -> int:
        before = getattr(self, "before", None)
        if not before:
            return 0
        return sum(p.nbytes for p in before[0]) + sum(m.nbytes for m in before[5]
                                                       if m is not None)


def normalize(start, end, ratio: float | None = None):
    """Прямокутник рамки з двох точок; ratio (ширина/висота) — фіксовані пропорції."""
    (x0, y0), (x1, y1) = start, end
    w, h = abs(x1 - x0), abs(y1 - y0)
    if ratio:
        if w / max(h, 1e-6) > ratio:
            w = h * ratio
        else:
            h = w / ratio
    x = x0 if x1 >= x0 else x0 - w
    y = y0 if y1 >= y0 else y0 - h
    return x, y, w, h
