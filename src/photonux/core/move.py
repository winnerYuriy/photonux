"""Інструмент «Переміщення» (V) — без інтерфейсу.

Як у CS5:
- без виділення пересувається весь вибраний шар;
- з виділенням пересувається лише виділена частина разом із виділенням,
  а на її місці лишається прозорість (на «Фоні» чи шарі з закріпленою
  прозорістю — фоновий колір);
- «Фон» без виділення пересунути не можна (шар закріплено).

- те, що виходить за край полотна, не губиться: воно зберігається за
  межами полотна й повертається, коли шар пересунути назад (core.outside).
  У «Фону» пікселів за полотном немає.
"""

from __future__ import annotations

import numpy as np

from photonux.core import outside as offcanvas
from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.blend import composite_over
from photonux.core.commands import Command, PatchCommand
from photonux.core.document import Document

MOVE_NAME = QT_TRANSLATE_NOOP("Commands", "Move")

Rect = tuple[int, int, int, int]


def over_uint8(dst: np.ndarray, src: np.ndarray) -> None:
    """Накласти src на dst (обидва RGBA uint8, «Звичайний» режим) на місці.

    Повністю непрозорі пікселі src просто копіюються, прозорі пропускаються,
    і лише напівпрозорі (краї, розтушовка) рахуються у float — так швидко на фото.
    """
    alpha = src[..., 3]
    full = alpha == 255
    if full.all():
        dst[...] = src
        return
    np.copyto(dst, src, where=full[..., None])
    partial = (alpha > 0) & ~full
    if not partial.any():
        return
    d = dst[partial].astype(np.float32)[:, None, :] / 255.0
    p = src[partial].astype(np.float32)[:, None, :] / 255.0
    rgb = np.ascontiguousarray(d[..., :3])
    a = np.ascontiguousarray(d[..., 3:4])
    composite_over(rgb, a, np.ascontiguousarray(p[..., :3]), np.ascontiguousarray(p[..., 3:4]),
                   "normal")
    out = np.empty_like(d)
    out[..., :3] = rgb
    out[..., 3:4] = a
    dst[partial] = np.clip(np.rint(out[:, 0, :] * 255.0), 0, 255).astype(np.uint8)


class MoveCommand(Command):
    """Пересування: зміна пікселів шару і (з виділенням) нове місце виділення."""

    def __init__(self, patch: PatchCommand, selection_before, selection_after,
                 extra=()) -> None:
        self.name = patch.name
        self.patch = patch
        self.selection_before = selection_before
        self.selection_after = selection_after
        # Додаткові зміни того самого кроку (пікселі за межами полотна)
        self.extra = [command for command in extra if command is not None]

    def do(self, doc: Document) -> None:
        self.patch.do(doc)
        for command in self.extra:
            command.do(doc)
        doc.selection = self.selection_after

    def undo(self, doc: Document) -> None:
        for command in reversed(self.extra):
            command.undo(doc)
        self.patch.undo(doc)
        doc.selection = self.selection_before

    def memory_bytes(self) -> int:
        return self.patch.memory_bytes() + sum(c.memory_bytes() for c in self.extra)


def blocked_reason(doc: Document, index: int, selection) -> str | None:
    """Чому не можна пересунути: "locked", "hidden", "empty" або None."""
    from photonux.core import groups as gr

    layer = doc.layers[index]
    if gr.is_locked(doc.layers, index) or (layer.is_background and selection is None):
        return "locked"
    if not gr.is_shown(doc.layers, index):
        return "hidden"
    return None


def _shift_slices(size: int, offset: int):
    """Зрізи джерела й призначення для зсуву на offset у межах розміру."""
    src0, src1 = max(0, -offset), min(size, size - offset)
    if src1 <= src0:
        return None
    return slice(src0, src1), slice(src0 + offset, src1 + offset)


class Mover:
    """Одне пересування від натискання до відпускання (або один зсув стрілкою)."""

    def __init__(self, doc: Document, index: int, selection,
                 background_color: tuple[int, int, int] = (255, 255, 255)) -> None:
        self.doc = doc
        self.index = index
        self.layer = doc.layers[index]
        self.selection = selection
        self.original = self.layer.pixels.copy()
        self.dx = self.dy = 0
        self.last_rect: Rect | None = None
        h, w = self.original.shape[:2]
        self.size = (w, h)
        # Пікселі за межами полотна (у «Фону» й «замісника» маски їх немає)
        self.keeps_outside = offcanvas.keeps_outside(self.layer)
        self.outside_before = self.layer.outside
        if selection is None:
            # Увесь шар разом із тим, що за полотном: при зсуві він повертається
            if self.keeps_outside:
                self.full, self.fx, self.fy = offcanvas.full(self.original, self.layer.outside)
            else:
                self.full, self.fx, self.fy = self.original, 0, 0
            return
        # Виділена частина «піднімається»: на її місці лишається дірка
        x0, y0, bw, bh = selection.bounds()
        self.bounds = (x0, y0, bw, bh)
        mask = selection.crop(x0, y0, x0 + bw, y0 + bh)
        part = self.original[y0:y0 + bh, x0:x0 + bw]
        floating = part.copy()
        floating[..., 3] = np.rint(part[..., 3] * mask).astype(np.uint8)
        self.floating = floating
        hole = part.astype(np.float32) / 255.0
        if self.layer.is_background or self.layer.lock_transparency:
            bg = np.array(background_color, np.float32) / 255.0
            hole[..., :3] += (bg - hole[..., :3]) * mask[..., None]
        else:
            hole[..., 3] *= 1.0 - mask
        self.base = self.original.copy()
        self.base[y0:y0 + bh, x0:x0 + bw] = np.clip(np.rint(hole * 255.0), 0, 255)
        self.layer.pixels[...] = self.base
        self.layer.touch((x0, y0, bw, bh))

    def move_to(self, dx: int, dy: int) -> Rect:
        """Поставити зсув (dx, dy) від початкового місця. Повертає змінений прямокутник."""
        self.dx, self.dy = int(dx), int(dy)
        w, h = self.size
        if self.selection is None:
            pixels = self.layer.pixels
            pixels[...] = 0
            offcanvas.paste(pixels, self.full, self.fx + self.dx, self.fy + self.dy)
            self.layer.touch()
            return 0, 0, w, h
        changed = []
        if self.last_rect is not None:
            # Повернути місце, де плаваюча частина була минулого разу
            x, y, rw, rh = self.last_rect
            self.layer.pixels[y:y + rh, x:x + rw] = self.base[y:y + rh, x:x + rw]
            changed.append(self.last_rect)
        x0, y0, bw, bh = self.bounds
        nx0, ny0 = max(0, x0 + self.dx), max(0, y0 + self.dy)
        nx1, ny1 = min(w, x0 + self.dx + bw), min(h, y0 + self.dy + bh)
        if nx1 > nx0 and ny1 > ny0:
            src = self.floating[ny0 - y0 - self.dy:ny1 - y0 - self.dy,
                                nx0 - x0 - self.dx:nx1 - x0 - self.dx]
            out = self.layer.pixels[ny0:ny1, nx0:nx1]
            out[...] = self.base[ny0:ny1, nx0:nx1]
            over_uint8(out, src)
            self.last_rect = (nx0, ny0, nx1 - nx0, ny1 - ny0)
            changed.append(self.last_rect)
        else:
            self.last_rect = None
        changed.append(self.bounds)
        rect = _union_all(changed)
        self.layer.touch(rect)
        return rect

    def moved_selection(self):
        if self.selection is None:
            return None
        w, h = self.size
        return self.selection.offset(self.dx, self.dy, w, h)

    def finish(self, name: str = MOVE_NAME) -> MoveCommand | None:
        """Крок історії (None — нічого не зрушило)."""
        if self.dx == 0 and self.dy == 0:
            self.layer.pixels[...] = self.original
            self.layer.touch()
            return None
        w, h = self.size
        if self.selection is None:
            rect = (0, 0, w, h)
        else:
            rect = _union_all([r for r in (self.bounds, self.last_rect) if r is not None])
        x, y, rw, rh = rect
        patch = PatchCommand(name, self.index, x, y,
                             self.original[y:y + rh, x:x + rw].copy(),
                             self.layer.pixels[y:y + rh, x:x + rw].copy())
        return MoveCommand(patch, self.selection, self.moved_selection(),
                           [self._finish_outside()])

    def _finish_outside(self) -> offcanvas.OutsideCommand | None:
        """Те, що після зсуву опинилося за полотном, — у layer.outside."""
        if not self.keeps_outside:
            return None
        w, h = self.size
        if self.selection is None:
            _, after = offcanvas.split(self.full, self.fx + self.dx, self.fy + self.dy, w, h)
        else:
            x0, y0, bw, bh = self.bounds
            rect = (x0 + self.dx, y0 + self.dy, bw, bh)
            if rect[0] >= 0 and rect[1] >= 0 and rect[0] + bw <= w and rect[1] + bh <= h:
                return None   # плаваюча частина не вийшла за край
            arr, ax, ay = offcanvas.full(self.layer.pixels, self.layer.outside, 0, rect)
            # Накладаємо плаваючу частину на весь шар, а полотно лишаємо як є
            # (там вона вже лежить)
            region = arr[rect[1] - ay:rect[1] - ay + bh, rect[0] - ax:rect[0] - ax + bw]
            over_uint8(region, self.floating)
            offcanvas.paste(arr, self.layer.pixels, -ax, -ay)
            _, after = offcanvas.split(arr, ax, ay, w, h)
        if after is None and self.outside_before is None:
            return None
        self.layer.outside = after
        return offcanvas.OutsideCommand(self.index, self.outside_before, after)

    def cancel(self) -> None:
        self.layer.pixels[...] = self.original
        self.layer.touch()


def auto_select_layer(doc: Document, x: int, y: int, target: str = "layer") -> int | None:
    """«Автовибір»: верхній видимий шар, що має непрозорий піксель у (x, y).

    target "group" — як у CS5, вибрати верхню групу, у якій лежить цей шар
    (шар поза групами вибирається сам)."""
    from photonux.core import groups as gr

    if not (0 <= x < doc.width and 0 <= y < doc.height):
        return None
    for i in range(len(doc.layers) - 1, -1, -1):
        layer = doc.layers[i]
        if ((layer.has_pixels or layer.is_text) and gr.is_shown(doc.layers, i)
                and layer.pixels[y, x, 3] > 0):
            if target == "group":
                chain = gr.ancestors(doc.layers, i)
                return chain[-1] if chain else i
            return i
    return None


def _union_all(rects: list[Rect]) -> Rect:
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[0] + r[2] for r in rects)
    y1 = max(r[1] + r[3] for r in rects)
    return x0, y0, x1 - x0, y1 - y0
