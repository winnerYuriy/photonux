"""«Розмір зображення» (Alt+Ctrl+I) і «Розмір полотна» (Alt+Ctrl+C), як у CS5.

«Розмір зображення» перераховує всі шари, маски, «Швидку маску» й
виділення до нового розміру вибраним методом інтерполяції. Без
перерахунку змінюється лише роздільна здатність (розмір для друку).

«Розмір полотна» додає чи обрізає краї без перерахунку пікселів:
прив'язка (одна з 9 точок) каже, де лишається старе зображення.
На «Фоні» новий край заливається кольором розширення, на інших шарах —
прозорий; маски — своїм значенням за межами (як у «Рамки»).
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from photonux.core import outside as offcanvas
from photonux.core import text_layer
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import Command
from photonux.core.crop import crop_pixels
from photonux.core.document import Document
from photonux.core.layer import blank_pixels
from photonux.core.selection import Selection

IMAGE_SIZE_NAME = QT_TRANSLATE_NOOP("Commands", "Image Size")
CANVAS_SIZE_NAME = QT_TRANSLATE_NOOP("Commands", "Canvas Size")

# Методи інтерполяції CS5 (ключ → назва)
NEAREST = "nearest"
BILINEAR = "bilinear"
BICUBIC = "bicubic"
BICUBIC_SMOOTHER = "bicubic_smoother"
BICUBIC_SHARPER = "bicubic_sharper"
METHODS = [
    (NEAREST, QT_TRANSLATE_NOOP("Resize", "Nearest Neighbor (preserve hard edges)")),
    (BILINEAR, QT_TRANSLATE_NOOP("Resize", "Bilinear")),
    (BICUBIC, QT_TRANSLATE_NOOP("Resize", "Bicubic (best for smooth gradients)")),
    (BICUBIC_SMOOTHER, QT_TRANSLATE_NOOP("Resize", "Bicubic Smoother (best for enlargement)")),
    (BICUBIC_SHARPER, QT_TRANSLATE_NOOP("Resize", "Bicubic Sharper (best for reduction)")),
]
_PIL = {NEAREST: Image.Resampling.NEAREST, BILINEAR: Image.Resampling.BILINEAR,
        BICUBIC: Image.Resampling.BICUBIC,
        # Наближено: формули Adobe не описані (див. «Відхилення» в STAGE-6.md)
        BICUBIC_SMOOTHER: Image.Resampling.LANCZOS,
        BICUBIC_SHARPER: Image.Resampling.BICUBIC}

# Прив'язка «Розміру полотна»: (0…2, 0…2) — стовпчик і рядок сітки 3×3
CENTER = (1, 1)


def resize_pixels(pixels: np.ndarray, w: int, h: int, method: str) -> np.ndarray:
    """Пікселі RGBA до w × h. Прозорість враховується (без темних облямівок)."""
    if pixels.shape[1] == w and pixels.shape[0] == h:
        return pixels.copy()
    image = Image.fromarray(pixels, "RGBA")
    opaque = bool(pixels[..., 3].min() == 255)
    if not opaque:
        image = image.convert("RGBa")
    image = image.resize((w, h), _PIL[method])
    if method == BICUBIC_SHARPER and (w < pixels.shape[1] or h < pixels.shape[0]):
        image = image.filter(ImageFilter.UnsharpMask(radius=0.6, percent=40, threshold=0))
    if not opaque:
        image = image.convert("RGBA")
    return np.asarray(image).copy()


def resize_gray(mask: np.ndarray, w: int, h: int, method: str) -> np.ndarray:
    if mask.shape[1] == w and mask.shape[0] == h:
        return mask.copy()
    image = Image.fromarray(mask, "L").resize((w, h), _PIL[method])
    return np.asarray(image).copy()


class _WholeDocumentCommand(Command):
    """Спільне: запам'ятати все, що змінюється (пікселі, маски, розмір, виділення)."""

    def _remember(self, doc: Document) -> None:
        quick = getattr(doc, "quick_mask", None)
        self.before = ([layer.pixels for layer in doc.layers],
                       [layer.mask for layer in doc.layers], doc.width, doc.height,
                       doc.resolution, doc.selection, None if quick is None else quick.mask,
                       [(layer.outside, layer.mask_outside) for layer in doc.layers],
                       text_layer.contents(doc))

    def undo(self, doc: Document) -> None:
        pixels, masks, _w, _h, resolution, selection, quick_mask, outsides, texts = self.before
        text_layer.restore_contents(doc, texts)
        for layer, old, mask, (outside, mask_outside) in zip(doc.layers, pixels, masks,
                                                              outsides, strict=True):
            layer.pixels = old
            layer.mask = mask
            layer.outside, layer.mask_outside = outside, mask_outside
            layer.touch_mask()
        quick = getattr(doc, "quick_mask", None)
        if quick is not None and quick_mask is not None:
            quick.mask = quick_mask
            quick.touch_mask()
        doc.sync_size()
        doc.resolution = resolution
        doc.selection = selection

    def memory_bytes(self) -> int:
        before = getattr(self, "before", None)
        if not before:
            return 0
        total = sum(p.nbytes for p in before[0])
        total += sum(m.nbytes for m in before[1] if m is not None)
        total += sum(o.nbytes for pair in before[7] for o in pair if o is not None)
        return total


class ImageSizeCommand(_WholeDocumentCommand):
    """«Розмір зображення»: новий розмір у пікселях і роздільна здатність (пікс./дюйм).

    scale_styles — «Масштабувати стилі»: відстані й розміри ефектів змінюються
    в стільки ж разів, що й зображення (як у CS5)."""

    def __init__(self, width: int, height: int, resolution: float,
                 method: str = BICUBIC, scale_styles: bool = True) -> None:
        self.name = IMAGE_SIZE_NAME
        self.width, self.height = int(width), int(height)
        self.resolution = float(resolution)
        self.method = method
        self.scale_styles = scale_styles

    def do(self, doc: Document) -> None:
        self._remember(doc)
        self.styles_before = [layer.style for layer in doc.layers]
        w, h = self.width, self.height
        if self.scale_styles and (w, h) != (doc.width, doc.height):
            # Середнє з двох напрямків (при збереженні пропорцій — те саме число)
            factor = ((w * h) / (doc.width * doc.height)) ** 0.5
            for layer in doc.layers:
                if layer.style is not None:
                    layer.style = layer.style.scaled(factor)
        # Текст масштабується в матриці опису: за розміром у пікселях і за
        # роздільною здатністю (кегль у пт той самий, як у CS5)
        text_layer.transform_all(doc, [[w / doc.width, 0, 0], [0, h / doc.height, 0], [0, 0, 1]])
        if self.resolution != doc.resolution:
            text_layer.rescale_all(doc, doc.resolution / self.resolution)
        if (w, h) != (doc.width, doc.height):
            old_w, old_h = doc.width, doc.height
            for layer in doc.layers:
                if not layer.has_pixels:
                    layer.pixels = blank_pixels(layer, w, h)
                elif layer.outside is None:
                    layer.pixels = resize_pixels(layer.pixels, w, h, self.method)
                else:
                    # Пікселі за полотном перераховуються разом із ним
                    arr, x, y = offcanvas.layer_full(layer)
                    rect = _scaled_rect(x, y, arr, old_w, old_h, w, h)
                    arr = resize_pixels(arr, rect[2], rect[3], self.method)
                    layer.pixels, layer.outside = offcanvas.split(arr, rect[0], rect[1], w, h)
                if layer.mask is not None:
                    if layer.mask_outside is None:
                        layer.mask = resize_gray(layer.mask, w, h, self.method)
                    else:
                        arr, x, y = offcanvas.mask_full(layer)
                        rect = _scaled_rect(x, y, arr, old_w, old_h, w, h)
                        arr = resize_gray(arr, rect[2], rect[3], self.method)
                        layer.mask, layer.mask_outside = offcanvas.split(
                            arr, rect[0], rect[1], w, h, layer.mask_default)
                layer.touch_mask()
            quick = getattr(doc, "quick_mask", None)
            if quick is not None:
                quick.mask = resize_gray(quick.mask, w, h, self.method)
                quick.touch_mask()
            if doc.selection is not None:
                full = resize_gray(doc.selection.full_mask(doc.width, doc.height), w, h,
                                   BILINEAR if self.method == NEAREST else self.method)
                doc.selection = Selection._finish(0, 0, full, w, h)
            doc.sync_size()
        doc.resolution = self.resolution
        text_layer.refresh_all(doc)

    def undo(self, doc: Document) -> None:
        super().undo(doc)
        for layer, style in zip(doc.layers, self.styles_before, strict=True):
            layer.style = style


def _scaled_rect(x: int, y: int, arr: np.ndarray, old_w: int, old_h: int,
                 w: int, h: int) -> tuple[int, int, int, int]:
    """Де опиниться масив arr (кут у (x, y)) після зміни розміру полотна
    old_w × old_h до w × h; ділянка полотна відповідає новому полотну точно."""
    sx, sy = w / old_w, h / old_h
    left, top = -x, -y                                   # поля навколо полотна
    right, bottom = arr.shape[1] - old_w - left, arr.shape[0] - old_h - top
    nl, nt = round(left * sx), round(top * sy)
    nr, nb = round(right * sx), round(bottom * sy)
    return -nl, -nt, nl + w + nr, nt + h + nb


def anchor_offset(old: int, new: int, position: int) -> int:
    """Де стоїть старе зображення по одній осі: 0 — на початку, 1 — посередині, 2 — в кінці."""
    if position == 0:
        return 0
    if position == 2:
        return new - old
    return (new - old) // 2


class CanvasSizeCommand(_WholeDocumentCommand):
    """«Розмір полотна»: новий розмір, прив'язка (стовпчик, рядок) і колір розширення."""

    def __init__(self, width: int, height: int, anchor=CENTER,
                 color: tuple[int, int, int] = (255, 255, 255)) -> None:
        self.name = CANVAS_SIZE_NAME
        self.width, self.height = int(width), int(height)
        self.anchor = tuple(anchor)
        self.color = tuple(int(c) for c in color)

    def rect(self, doc: Document) -> tuple[int, int, int, int]:
        """Прямокутник нового полотна в координатах старого документа."""
        dx = anchor_offset(doc.width, self.width, self.anchor[0])
        dy = anchor_offset(doc.height, self.height, self.anchor[1])
        return -dx, -dy, self.width, self.height

    def do(self, doc: Document) -> None:
        self._remember(doc)
        x, y, w, h = self.rect(doc)
        for layer in doc.layers:
            fill = (*self.color, 255) if layer.is_background else (0, 0, 0, 0)
            if not layer.has_pixels:
                layer.pixels = blank_pixels(layer, w, h)
            elif not offcanvas.keeps_outside(layer):
                layer.pixels = crop_pixels(layer.pixels, x, y, w, h, fill)
            else:
                # Як у CS5: більше полотно показує те, що було за краєм,
                # а менше — ховає обрізане за край (воно не губиться)
                arr, ax, ay = offcanvas.layer_full(layer)
                layer.pixels, layer.outside = offcanvas.split(arr, ax - x, ay - y, w, h)
            if layer.mask is not None:
                arr, ax, ay = offcanvas.mask_full(layer)
                layer.mask, layer.mask_outside = offcanvas.split(arr, ax - x, ay - y, w, h,
                                                                 layer.mask_default)
            layer.touch_mask()
        quick = getattr(doc, "quick_mask", None)
        if quick is not None:
            quick.mask = crop_pixels(quick.mask, x, y, w, h, quick.mask_default)
            quick.touch_mask()
        if doc.selection is not None:
            doc.selection = doc.selection.offset(-x, -y, w, h)
        doc.sync_size()
        text_layer.transform_all(doc, [[1, 0, -x], [0, 1, -y], [0, 0, 1]])
        text_layer.refresh_all(doc)


def can_resize_canvas(doc: Document, width: int, height: int) -> bool:
    """Чи зміниться щось (новий розмір більший за нуль і відрізняється)."""
    return width > 0 and height > 0 and (width, height) != (doc.width, doc.height)
