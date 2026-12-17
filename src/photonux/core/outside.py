"""Пікселі шару за межами полотна, як у CS5.

У CS5 шар не обмежений полотном: якщо пересунути його за край, пікселі
там зберігаються й повертаються, коли шар пересунути назад. Розширення
полотна («Розмір полотна») теж їх показує.

У Photonux шар — масив розміром із полотно (так працюють усі інструменти,
фільтри й зведення). Те, що вийшло за край, лежить окремо — в об'єкті
Outside, прикріпленому до шару (layer.outside; для маски — layer.mask_outside).
Його змінюють лише інструменти, що зсувають чи перетворюють шар цілком
(«Переміщення», «Вільне трансформування»), а також «Розмір полотна»,
«Розмір зображення», поворот і віддзеркалення полотна. Малювання,
фільтри й корекції працюють, як і досі, з видимою частиною.

Outside ніколи не змінюється на місці (лише замінюється новим), тож
його можна без копіювання ділити між шаром, копією шару й кроками «Історії».
"""

from __future__ import annotations

import numpy as np

Rect = tuple[int, int, int, int]


class Outside:
    """Пікселі за полотном.

    data — масив, що охоплює полотно й усе, що за ним (x, y — де в документі
    лежить data[0, 0]; x ≤ 0, y ≤ 0). Ділянка полотна в ньому не
    використовується. Зберігається у вигляді «значення XOR fill»: так
    «порожнє» (прозорий піксель чи значення маски за межами) — це нуль, а
    np.zeros не займає пам'яті під ділянку полотна, у яку ніхто не пише.
    """

    __slots__ = ("_data", "fill", "x", "y")

    def __init__(self, data: np.ndarray, x: int, y: int, fill: int = 0) -> None:
        self._data = data
        self._data.flags.writeable = False
        self.x, self.y = int(x), int(y)
        self.fill = int(fill)

    @property
    def width(self) -> int:
        return self._data.shape[1]

    @property
    def height(self) -> int:
        return self._data.shape[0]

    @property
    def rect(self) -> Rect:
        return self.x, self.y, self.width, self.height

    @property
    def nbytes(self) -> int:
        return self._data.nbytes

    def decoded(self) -> np.ndarray:
        """Справжні значення (копія); ділянка полотна — «порожня»."""
        out = self._data.copy()
        if self.fill:
            out ^= np.uint8(self.fill)
        return out

    def encoded(self) -> np.ndarray:
        """Збережений вигляд (лише для читання): нуль — порожньо."""
        return self._data

    def map(self, func, x: int, y: int) -> "Outside":
        """Нове Outside з перетвореним масивом (поворот, віддзеркалення)."""
        return Outside(np.ascontiguousarray(func(self._data)), x, y, self.fill)


def _empty(shape, fill: int) -> np.ndarray:
    out = np.empty(shape, np.uint8)
    out[...] = fill
    return out


def paste(dst: np.ndarray, src: np.ndarray, left: int, top: int) -> None:
    """Покласти src у dst з точки (left, top), обрізавши за краями dst."""
    h, w = src.shape[:2]
    H, W = dst.shape[:2]
    x0, y0 = max(left, 0), max(top, 0)
    x1, y1 = min(left + w, W), min(top + h, H)
    if x1 > x0 and y1 > y0:
        dst[y0:y1, x0:x1] = src[y0 - top:y1 - top, x0 - left:x1 - left]


def full(inner: np.ndarray, outside: Outside | None, fill: int = 0,
         cover: Rect | None = None) -> tuple[np.ndarray, int, int]:
    """Увесь шар: видима частина inner разом із тим, що за полотном.

    Повертає (масив, x, y), де x, y — місце масиву в документі. Без Outside
    і cover повертає сам inner (без копії — не змінюйте його). cover — ще
    один прямокутник документа, який масив має охопити (порожнім).
    """
    h, w = inner.shape[:2]
    rects = [(0, 0, w, h)]
    if outside is not None:
        rects.append(outside.rect)
    if cover is not None and cover[2] > 0 and cover[3] > 0:
        rects.append(cover)
    if len(rects) == 1:
        return inner, 0, 0
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[0] + r[2] for r in rects)
    y1 = max(r[1] + r[3] for r in rects)
    if fill == 0:
        out = np.zeros((y1 - y0, x1 - x0) + inner.shape[2:], np.uint8)
    else:
        out = _empty((y1 - y0, x1 - x0) + inner.shape[2:], fill)
    if outside is not None:
        paste(out, outside.decoded(), outside.x - x0, outside.y - y0)
    paste(out, inner, -x0, -y0)
    return out, x0, y0


def _content(arr: np.ndarray, fill: int) -> np.ndarray:
    """Де в масиві щось є (не «порожньо»)."""
    if arr.ndim == 3:
        return arr[..., 3] > 0
    return arr != fill


def split(arr: np.ndarray, x: int, y: int, width: int, height: int,
          fill: int = 0) -> tuple[np.ndarray, Outside | None]:
    """Розділити весь шар (arr з кутом у (x, y)) на полотно width × height і
    те, що за ним. Повертає (видима частина — новий масив, Outside або None)."""
    inner = _empty((height, width) + arr.shape[2:], fill if arr.ndim == 2 else 0)
    paste(inner, arr, x, y)
    h, w = arr.shape[:2]
    if x >= 0 and y >= 0 and x + w <= width and y + h <= height:
        return inner, None
    content = _content(arr, fill)
    # Ділянка полотна вже у inner — шукаємо вміст лише поза нею
    cx0, cy0 = max(-x, 0), max(-y, 0)
    cx1, cy1 = min(width - x, w), min(height - y, h)
    if cx1 > cx0 and cy1 > cy0:
        content[cy0:cy1, cx0:cx1] = False
    rows = np.flatnonzero(content.any(axis=1))
    if rows.size == 0:
        return inner, None
    cols = np.flatnonzero(content[rows[0]:rows[-1] + 1].any(axis=0))
    bx0, by0 = int(cols[0]) + x, int(rows[0]) + y
    bx1, by1 = int(cols[-1]) + 1 + x, int(rows[-1]) + 1 + y
    # Outside завжди охоплює полотно (так простіше збирати шар назад)
    ox0, oy0 = min(bx0, 0), min(by0, 0)
    ox1, oy1 = max(bx1, width), max(by1, height)
    data = np.zeros((oy1 - oy0, ox1 - ox0) + arr.shape[2:], np.uint8)
    # Копіюємо лише смуги навколо полотна: ділянка полотна лишається
    # нульовою й не займає пам'яті
    strips = [(ox0, oy0, ox1, 0), (ox0, height, ox1, oy1),
              (ox0, 0, 0, height), (width, 0, ox1, height)]
    for sx0, sy0, sx1, sy1 in strips:
        if sx1 <= sx0 or sy1 <= sy0:
            continue
        ax0, ay0 = max(sx0 - x, 0), max(sy0 - y, 0)
        ax1, ay1 = min(sx1 - x, w), min(sy1 - y, h)
        if ax1 <= ax0 or ay1 <= ay0:
            continue
        part = arr[ay0:ay1, ax0:ax1]
        if fill and arr.ndim == 2:
            part = part ^ np.uint8(fill)
        dx0, dy0 = ax0 + x - ox0, ay0 + y - oy0
        data[dy0:dy0 + (ay1 - ay0), dx0:dx0 + (ax1 - ax0)] = part
    return inner, Outside(data, ox0, oy0, fill if arr.ndim == 2 else 0)


def window(arr: np.ndarray, x: int, y: int, rect: Rect, fill: int = 0) -> np.ndarray:
    """Вирізати прямокутник документа rect із масиву arr (кут у (x, y));
    те, чого в масиві немає, — fill."""
    rx, ry, rw, rh = rect
    out = _empty((rh, rw) + arr.shape[2:], fill)
    paste(out, arr, x - rx, y - ry)
    return out


# --- шар цілком ---------------------------------------------------------------

def layer_full(layer, cover: Rect | None = None) -> tuple[np.ndarray, int, int]:
    """Пікселі шару разом із тими, що за полотном (див. full)."""
    return full(layer.pixels, layer.outside, 0, cover)


def mask_full(layer, cover: Rect | None = None) -> tuple[np.ndarray, int, int]:
    """Маска шару разом із тим, що за полотном (див. full)."""
    return full(layer.mask, layer.mask_outside, layer.mask_default, cover)


def keeps_outside(layer) -> bool:
    """Чи може шар мати пікселі за полотном (у «Фону» їх немає, як у CS5)."""
    return layer.has_pixels and not layer.is_background


def merge_over(lower, upper, width: int, height: int) -> Outside | None:
    """Пікселі за полотном після «Об'єднати з нижнім»: верхній шар лягає на нижній
    у режимі «Звичайний» з його непрозорістю (маски й стилі за полотном не
    враховуються — їх там не видно)."""
    if upper.outside is None or not upper.has_pixels:
        return lower.outside
    from photonux.core.move import over_uint8

    arr, x, y = full(np.zeros((height, width, 4), np.uint8), lower.outside, 0,
                     upper.outside.rect)
    top = window(upper.outside.decoded(), upper.outside.x, upper.outside.y,
                 (x, y, arr.shape[1], arr.shape[0]))
    opacity = upper.opacity * upper.fill_opacity
    if opacity < 1.0:
        top[..., 3] = np.rint(top[..., 3] * opacity).astype(np.uint8)
    over_uint8(arr, top)
    return split(arr, x, y, width, height)[1]


def flip(outside: Outside | None, horizontal: bool, width: int, height: int):
    """Outside після віддзеркалення полотна width × height."""
    if outside is None:
        return None
    if horizontal:
        return outside.map(lambda a: a[:, ::-1], width - (outside.x + outside.width), outside.y)
    return outside.map(lambda a: a[::-1], outside.x, height - (outside.y + outside.height))


def rotate(outside: Outside | None, k: int, width: int, height: int):
    """Outside після повороту полотна width × height (k — як у np.rot90)."""
    if outside is None:
        return None
    x, y, w, h = outside.rect
    k %= 4
    if k == 0:
        return outside
    if k == 2:
        nx, ny = width - (x + w), height - (y + h)
    elif k == 3:                    # за годинниковою: (px, py) → (H-1-py, px)
        nx, ny = height - (y + h), x
    else:                           # проти: (px, py) → (py, W-1-px)
        nx, ny = y, width - (x + w)
    return outside.map(lambda a: np.rot90(a, k), nx, ny)


class OutsideCommand:
    """Частина кроку «Історії»: заміна layer.outside (або mask_outside)."""

    def __init__(self, index: int, before: Outside | None, after: Outside | None,
                 attr: str = "outside") -> None:
        self.index = index
        self.before, self.after = before, after
        self.attr = attr

    def do(self, doc) -> None:
        setattr(doc.layers[self.index], self.attr, self.after)

    def undo(self, doc) -> None:
        setattr(doc.layers[self.index], self.attr, self.before)

    def memory_bytes(self) -> int:
        return sum(o.nbytes for o in (self.before, self.after) if o is not None)
