"""«Вільне трансформування» (Ctrl+T) — без інтерфейсу.

Як у CS5 трансформується весь вибраний шар або (з виділенням) виділена
частина разом із виділенням: масштаб, поворот, пересування. Рамка
описується центром, масштабами по осях (від'ємний — віддзеркалення)
і кутом повороту. Підсумок рахується бікубічно (Pillow).
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.commands import PatchCommand
from photonux.core.move import MoveCommand, Mover, over_uint8
from photonux.core.selection import Selection

TRANSFORM_NAME = QT_TRANSLATE_NOOP("Commands", "Free Transform")


class TransformBox:
    """Рамка трансформування: source — початковий прямокутник (x, y, ш, в)."""

    def __init__(self, source: tuple[float, float, float, float]) -> None:
        self.source = source
        x, y, w, h = source
        self.cx, self.cy = x + w / 2, y + h / 2
        self.kx = self.ky = 1.0
        self.angle = 0.0          # градуси, за годинниковою стрілкою (вісь y — вниз)

    def copy(self) -> "TransformBox":
        box = TransformBox(self.source)
        box.cx, box.cy, box.kx, box.ky, box.angle = (self.cx, self.cy, self.kx, self.ky,
                                                      self.angle)
        return box

    def is_identity(self) -> bool:
        x, y, w, h = self.source
        return (abs(self.kx - 1) < 1e-9 and abs(self.ky - 1) < 1e-9 and abs(self.angle) < 1e-9
                and abs(self.cx - (x + w / 2)) < 1e-9 and abs(self.cy - (y + h / 2)) < 1e-9)

    def matrix(self) -> np.ndarray:
        """3×3: точка джерела → точка документа."""
        x, y, w, h = self.source
        a = math.radians(self.angle)
        c, s = math.cos(a), math.sin(a)
        to_center = np.array([[1, 0, -(x + w / 2)], [0, 1, -(y + h / 2)], [0, 0, 1]], float)
        scale = np.diag([self.kx, self.ky, 1.0])
        rotate = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], float)
        move = np.array([[1, 0, self.cx], [0, 1, self.cy], [0, 0, 1]], float)
        return move @ rotate @ scale @ to_center

    def to_local(self, px: float, py: float) -> tuple[float, float]:
        """Точка документа → координати рамки (без повороту, відносно центру)."""
        a = math.radians(self.angle)
        dx, dy = px - self.cx, py - self.cy
        return dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a)

    def to_world(self, lx: float, ly: float) -> tuple[float, float]:
        a = math.radians(self.angle)
        return (self.cx + lx * math.cos(a) - ly * math.sin(a),
                self.cy + lx * math.sin(a) + ly * math.cos(a))

    def half(self) -> tuple[float, float]:
        _x, _y, w, h = self.source
        return self.kx * w / 2, self.ky * h / 2

    def handles(self) -> dict[str, tuple[float, float]]:
        hx, hy = self.half()
        local = {"nw": (-hx, -hy), "n": (0, -hy), "ne": (hx, -hy), "e": (hx, 0),
                 "se": (hx, hy), "s": (0, hy), "sw": (-hx, hy), "w": (-hx, 0)}
        return {k: self.to_world(*v) for k, v in local.items()}

    def drag_handle(self, start: "TransformBox", handle: str, px: float, py: float,
                    keep_ratio: bool = False, from_center: bool = False) -> None:
        """Тягнемо ручку handle у точку (px, py); start — рамка на початку перетягування."""
        lx, ly = start.to_local(px, py)
        hx, hy = start.half()
        left, right, top, bottom = -hx, hx, -hy, hy
        if "w" in handle:
            left = lx
            if from_center:
                right = -lx
        if "e" in handle:
            right = lx
            if from_center:
                left = -lx
        if "n" in handle:
            top = ly
            if from_center:
                bottom = -ly
        if "s" in handle:
            bottom = ly
            if from_center:
                top = -ly
        _x, _y, w, h = start.source
        kx, ky = (right - left) / w, (bottom - top) / h
        if keep_ratio and len(handle) == 2 and start.kx and start.ky:
            # Кут із Shift — однаковий масштаб по обох осях
            f = max(abs(kx / start.kx), abs(ky / start.ky))
            kx = math.copysign(abs(start.kx) * f, kx)
            ky = math.copysign(abs(start.ky) * f, ky)
            if not from_center:
                if "w" in handle:
                    left = right - kx * w
                else:
                    right = left + kx * w
                if "n" in handle:
                    top = bottom - ky * h
                else:
                    bottom = top + ky * h
        self.kx, self.ky = kx, ky
        self.angle = start.angle
        self.cx, self.cy = start.to_world((left + right) / 2, (top + bottom) / 2)

    def rotate_to(self, start: "TransformBox", press, px: float, py: float,
                  snap: bool = False) -> None:
        a0 = math.atan2(press[1] - start.cy, press[0] - start.cx)
        a1 = math.atan2(py - start.cy, px - start.cx)
        angle = start.angle + math.degrees(a1 - a0)
        if snap:
            angle = round(angle / 15.0) * 15.0      # Shift — кроком 15°, як у CS5
        self.angle = (angle + 180.0) % 360.0 - 180.0


def warp(rgba: np.ndarray, origin: tuple[int, int], matrix: np.ndarray,
         width: int, height: int) -> np.ndarray:
    """Перенести картинку rgba (лівий верхній кут — origin у документі) матрицею
    у полотно width × height. Повертає RGBA uint8 (без попереднього множення)."""
    ox, oy = origin
    to_image = np.array([[1, 0, -ox], [0, 1, -oy], [0, 0, 1]], float)
    inverse = to_image @ np.linalg.inv(matrix)       # документ → піксель картинки
    a, b, c = inverse[0]
    d, e, f = inverse[1]
    image = Image.fromarray(np.ascontiguousarray(rgba), "RGBA").convert("RGBa")
    out = image.transform((width, height), Image.Transform.AFFINE, (a, b, c, d, e, f),
                          resample=Image.Resampling.BICUBIC)
    return np.asarray(out.convert("RGBA")).copy()


class Transformer:
    """Одне вільне трансформування: «піднімає» вміст і застосовує рамку."""

    def __init__(self, doc, index: int, selection,
                 background_color: tuple[int, int, int] = (255, 255, 255)) -> None:
        self.doc = doc
        self.index = index
        self.selection = selection
        self.mover = Mover(doc, index, selection, background_color)  # дірка й плаваюча частина
        layer = doc.layers[index]
        if selection is None:
            alpha = layer.pixels[..., 3]
            ys, xs = np.nonzero(alpha)
            if len(xs) == 0:
                x0 = y0 = 0
                w, h = doc.width, doc.height
            else:
                x0, y0 = int(xs.min()), int(ys.min())
                w, h = int(xs.max()) - x0 + 1, int(ys.max()) - y0 + 1
            self.floating = layer.pixels[y0:y0 + h, x0:x0 + w].copy()
            self.base = np.zeros_like(layer.pixels)
            layer.pixels[...] = 0
            layer.touch()
        else:
            x0, y0, w, h = self.mover.bounds
            self.floating = self.mover.floating
            self.base = self.mover.base
        self.origin = (x0, y0)
        self.box = TransformBox((x0, y0, w, h))

    def cancel(self) -> None:
        self.mover.cancel()

    def _target_bounds(self, width: int, height: int) -> tuple[int, int, int, int]:
        corners = np.array(list(self.box.handles().values()))
        x0 = max(0, int(np.floor(corners[:, 0].min())) - 2)
        y0 = max(0, int(np.floor(corners[:, 1].min())) - 2)
        x1 = min(width, int(np.ceil(corners[:, 0].max())) + 2)
        y1 = min(height, int(np.ceil(corners[:, 1].max())) + 2)
        return x0, y0, x1, y1

    def finish(self, name: str = TRANSFORM_NAME) -> MoveCommand | None:
        doc = self.doc
        layer = doc.layers[self.index]
        if self.box.is_identity():
            self.cancel()
            return None
        # Рахуємо лише в межах нової рамки (кути після перетворення)
        x0, y0, x1, y1 = self._target_bounds(doc.width, doc.height)
        if x1 > x0 and y1 > y0:
            shift = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], float)
            moved = warp(self.floating, self.origin, shift @ self.box.matrix(), x1 - x0, y1 - y0)
            over_uint8(layer.pixels[y0:y1, x0:x1], moved)
        layer.touch()
        new_selection = None
        if self.selection is not None:
            sx, sy, sw, sh = self.selection.bounds()
            mask = self.selection.crop(sx, sy, sx + sw, sy + sh)
            m = np.zeros((sh, sw, 4), np.uint8)
            m[..., :3] = 255
            m[..., 3] = np.clip(np.rint(mask * 255.0), 0, 255).astype(np.uint8)
            if x1 > x0 and y1 > y0:
                warped = warp(m, (sx, sy), shift @ self.box.matrix(), x1 - x0, y1 - y0)[..., 3]
                new_selection = Selection._finish(x0, y0, warped, doc.width, doc.height)
        patch = PatchCommand(name, self.index, 0, 0, self.mover.original, layer.pixels.copy())
        return MoveCommand(patch, self.selection, new_selection)


def can_transform(doc, index: int, selection) -> str | None:
    """Чому не можна трансформувати: "locked", "hidden" або None."""
    from photonux.core import groups as gr

    layer = doc.layers[index]
    if gr.is_locked(doc.layers, index) or (layer.is_background and selection is None):
        return "locked"
    if not gr.is_shown(doc.layers, index):
        return "hidden"
    return None
