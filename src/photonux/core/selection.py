"""Виділення.

Виділення — це маска 0..255 (255 — виділено повністю, проміжні значення —
згладжений чи розтушований край), що зберігається лише в межах свого
прямокутника (x, y). Об'єкт ніколи не змінюється на місці: кожна дія
створює новий, тож історія може просто тримати посилання на нього.
None означає «нічого не виділено» (інструменти діють на весь шар).
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from photonux.core.commands import Command


class Selection:
    def __init__(self, x: int, y: int, mask: np.ndarray,
                 doc_size: tuple[int, int] | None = None) -> None:
        self.x, self.y = int(x), int(y)
        self.mask = mask  # uint8, висота × ширина
        self.mask.setflags(write=False)
        # Розмір документа (ширина, висота), для якого зроблено виділення
        self.doc_size = doc_size or (self.x + mask.shape[1], self.y + mask.shape[0])

    # --- створення -------------------------------------------------------

    @staticmethod
    def _finish(x: int, y: int, mask: np.ndarray, width: int, height: int,
                feather: float = 0.0) -> "Selection | None":
        """Розтушувати, обрізати по документу й до вмісту. None — порожньо."""
        if feather > 0:
            pad = int(np.ceil(feather * 3))
            big = np.pad(mask, pad)
            blurred = Image.fromarray(big, "L").filter(ImageFilter.GaussianBlur(feather))
            mask = np.asarray(blurred)
            x, y = x - pad, y - pad
        # обрізати по документу
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(width, x + mask.shape[1]), min(height, y + mask.shape[0])
        if x1 <= x0 or y1 <= y0:
            return None
        mask = mask[y0 - y:y1 - y, x0 - x:x1 - x]
        rows = np.flatnonzero(mask.any(axis=1))
        if rows.size == 0:
            return None
        cols = np.flatnonzero(mask.any(axis=0))
        mask = mask[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
        return Selection(x0 + cols[0], y0 + rows[0], np.ascontiguousarray(mask, np.uint8),
                         (width, height))

    @classmethod
    def rect(cls, x: float, y: float, w: float, h: float, width: int, height: int,
             feather: float = 0.0) -> "Selection | None":
        x0, y0 = int(round(x)), int(round(y))
        x1, y1 = int(round(x + w)), int(round(y + h))
        if x1 <= x0 or y1 <= y0:
            return None
        mask = np.full((y1 - y0, x1 - x0), 255, np.uint8)
        return cls._finish(x0, y0, mask, width, height, feather)

    @classmethod
    def ellipse(cls, x: float, y: float, w: float, h: float, width: int, height: int,
                anti_alias: bool = True, feather: float = 0.0) -> "Selection | None":
        if w < 1 or h < 1:
            return None
        x0, y0 = int(np.floor(x)), int(np.floor(y))
        x1, y1 = int(np.ceil(x + w)), int(np.ceil(y + h))
        cx, cy, rx, ry = x + w / 2, y + h / 2, w / 2, h / 2
        ys = np.arange(y0, y1, dtype=np.float32)[:, None] + 0.5 - cy
        xs = np.arange(x0, x1, dtype=np.float32)[None, :] + 0.5 - cx
        # Наближена відстань до межі еліпса в пікселях (для згладженого краю)
        norm = np.sqrt((xs / rx) ** 2 + (ys / ry) ** 2)
        dist = (norm - 1.0) * min(rx, ry)
        if anti_alias:
            alpha = np.clip(0.5 - dist, 0.0, 1.0)
        else:
            alpha = (norm <= 1.0).astype(np.float32)
        mask = np.rint(alpha * 255).astype(np.uint8)
        return cls._finish(x0, y0, mask, width, height, feather)

    @classmethod
    def polygon(cls, points, width: int, height: int, anti_alias: bool = True,
                feather: float = 0.0) -> "Selection | None":
        """Ласо: многокутник за точками (x, y)."""
        if len(points) < 3:
            return None
        pts = np.asarray(points, np.float64)
        x0, y0 = int(np.floor(pts[:, 0].min())), int(np.floor(pts[:, 1].min()))
        x1, y1 = int(np.ceil(pts[:, 0].max())) + 1, int(np.ceil(pts[:, 1].max())) + 1
        image = Image.new("L", (x1 - x0, y1 - y0), 0)
        ImageDraw.Draw(image).polygon([(px - x0, py - y0) for px, py in pts], fill=255)
        mask = np.asarray(image)
        if anti_alias:
            mask = np.asarray(Image.fromarray(mask, "L").filter(ImageFilter.BoxBlur(0.5)))
            mask = np.where(np.asarray(image) == 255, 255, mask).astype(np.uint8)
        return cls._finish(x0, y0, np.array(mask), width, height, feather)

    @classmethod
    def all(cls, width: int, height: int) -> "Selection":
        return Selection(0, 0, np.full((height, width), 255, np.uint8), (width, height))

    # --- властивості -------------------------------------------------------

    def bounds(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.mask.shape[1], self.mask.shape[0]

    def full_mask(self, width: int | None = None, height: int | None = None) -> np.ndarray:
        """Маска на весь документ (для перевірок і невеликих зображень)."""
        width = width or self.doc_size[0]
        height = height or self.doc_size[1]
        out = np.zeros((height, width), np.uint8)
        h, w = self.mask.shape
        out[self.y:self.y + h, self.x:self.x + w] = self.mask
        return out

    def crop(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        """Сила виділення 0..1 (float32) у прямокутнику документа."""
        out = np.zeros((y1 - y0, x1 - x0), np.float32)
        h, w = self.mask.shape
        ix0, iy0 = max(x0, self.x), max(y0, self.y)
        ix1, iy1 = min(x1, self.x + w), min(y1, self.y + h)
        if ix1 > ix0 and iy1 > iy0:
            part = self.mask[iy0 - self.y:iy1 - self.y, ix0 - self.x:ix1 - self.x]
            out[iy0 - y0:iy1 - y0, ix0 - x0:ix1 - x0] = part * np.float32(1 / 255)
        return out

    def contains(self, x: float, y: float) -> bool:
        ix, iy = int(np.floor(x)) - self.x, int(np.floor(y)) - self.y
        h, w = self.mask.shape
        return 0 <= ix < w and 0 <= iy < h and self.mask[iy, ix] >= 128

    # --- зміни (нові об'єкти) -------------------------------------------

    def offset(self, dx: int, dy: int, width: int, height: int) -> "Selection | None":
        return Selection._finish(self.x + int(dx), self.y + int(dy), self.mask, width, height)

    def inverse(self, width: int, height: int) -> "Selection | None":
        full = 255 - self.full_mask(width, height)
        return Selection._finish(0, 0, full, width, height)


def combine(old: Selection | None, new: Selection | None, op: str) -> Selection | None:
    """Поєднати виділення: "new", "add" (Shift), "subtract" (Alt), "intersect" (Shift+Alt)."""
    if op == "new":
        return new
    if op == "add":
        if old is None or new is None:
            return new or old
    elif op == "subtract":
        if old is None or new is None:
            return old
    elif op == "intersect":
        if old is None or new is None:
            return None
    ax, ay, aw, ah = old.bounds()
    bx, by, bw, bh = new.bounds()
    x0, y0 = min(ax, bx), min(ay, by)
    x1, y1 = max(ax + aw, bx + bw), max(ay + ah, by + bh)
    a = old.crop(x0, y0, x1, y1)
    b = new.crop(x0, y0, x1, y1)
    if op == "add":
        result = np.maximum(a, b)
    elif op == "subtract":
        result = a * (1 - b)
    else:
        result = np.minimum(a, b)
    mask = np.rint(result * 255).astype(np.uint8)
    width, height = new.doc_size
    return Selection._finish(x0, y0, mask, width, height)


def outline_segments(selection: Selection) -> list[tuple[int, int, int, int]]:
    """Межа виділення (поріг 50%) як відрізки (x0, y0, x1, y1) — для «біжучого пунктиру»."""
    inside = np.pad(selection.mask >= 128, 1)
    segments = []
    # горизонтальні межі: між рядками y-1 і y
    edges = inside[1:, 1:-1] != inside[:-1, 1:-1]   # (h+1) × w
    segments += _runs(edges, horizontal=True)
    # вертикальні межі: між стовпчиками x-1 і x
    edges_v = (inside[1:-1, 1:] != inside[1:-1, :-1]).T  # (w+1) × h
    segments += _runs(edges_v, horizontal=False)
    sx, sy = selection.x, selection.y
    return [(x0 + sx, y0 + sy, x1 + sx, y1 + sy) for x0, y0, x1, y1 in segments]


def _runs(edges: np.ndarray, horizontal: bool) -> list[tuple[int, int, int, int]]:
    """Суцільні ділянки True у кожному рядку масиву → відрізки."""
    padded = np.pad(edges, ((0, 0), (1, 1)))
    change = np.diff(padded.astype(np.int8), axis=1)
    starts = np.argwhere(change == 1)
    ends = np.argwhere(change == -1)
    result = []
    for (line, a), (_line, b) in zip(starts, ends, strict=True):
        if horizontal:
            result.append((int(a), int(line), int(b), int(line)))
        else:
            result.append((int(line), int(a), int(line), int(b)))
    return result


class SelectCommand(Command):
    """Крок історії «зміна виділення» (Прямокутне виділення, Зняти виділення…)."""

    def __init__(self, name: str, selection: Selection | None) -> None:
        self.name = name
        self.after = selection

    def do(self, doc) -> None:
        self.before = doc.selection
        if self.after is None and self.before is not None:
            doc.last_selection = self.before  # для «Виділити знову» (Shift+Ctrl+D)
        doc.selection = self.after

    def undo(self, doc) -> None:
        doc.selection = self.before


def marquee_rect(start, end, constrain: bool = False, center: bool = False,
                 style: str = "normal", style_w: float = 1.0, style_h: float = 1.0):
    """Прямокутник (x, y, ш, в) прямокутного чи овального виділення під час перетягування.

    constrain (Shift) — квадрат/коло; center (Alt) — від центру;
    style — «Звичайний», «Фіксовані пропорції» або «Фіксований розмір» (як у CS5).
    """
    sx, sy = start
    ex, ey = end
    if style == "fixed_size":
        w, h = style_w, style_h
        if center:
            return sx - w / 2, sy - h / 2, w, h
        return sx, sy, w, h
    dx, dy = ex - sx, ey - sy
    if style == "fixed_ratio" and style_w > 0 and style_h > 0:
        ratio = style_w / style_h
        if abs(dx) / ratio >= abs(dy):
            dy = np.copysign(abs(dx) / ratio, dy or 1)
        else:
            dx = np.copysign(abs(dy) * ratio, dx or 1)
    elif constrain:
        side = max(abs(dx), abs(dy))
        dx, dy = np.copysign(side, dx or 1), np.copysign(side, dy or 1)
    if center:
        return sx - abs(dx), sy - abs(dy), 2 * abs(dx), 2 * abs(dy)
    x0, x1 = sorted((sx, sx + dx))
    y0, y1 = sorted((sy, sy + dy))
    return x0, y0, x1 - x0, y1 - y0


def snap_45(start, end):
    """Shift у багатокутному ласо: напрямок кратний 45°."""
    sx, sy = start
    dx, dy = end[0] - sx, end[1] - sy
    length = float(np.hypot(dx, dy))
    angle = round(np.arctan2(dy, dx) / (np.pi / 4)) * (np.pi / 4)
    return sx + length * np.cos(angle), sy + length * np.sin(angle)
