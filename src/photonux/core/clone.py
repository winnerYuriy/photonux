"""Штамп (S) і джерела клонування (палітра «Джерело клонування»), як у CS5.

Alt+клік задає джерело: документ, шар і точку. Мазок штампа копіює
пікселі з джерела, зсунуті так, що початок мазка відповідає точці
джерела. Сам мазок — той самий пензель (core.brush.Stroke): розмір,
жорсткість, динаміка, непрозорість, натиск, режим; лише колір кожного
пікселя береться з джерела, а прозорість джерела зменшує силу фарби.

- «Вирівн.» увімкнено: зсув між джерелом і мазком запам'ятовується після
  першого мазка, наступні мазки продовжують його (як у CS5).
- «Вирівн.» вимкнено: кожен мазок починає брати пікселі знову з точки джерела.
- «Зразок»: «Активний шар», «Активний і нижче», «Усі шари».
- Палітра «Джерело клонування»: 5 джерел, зсув X/Y, ширина й висота у %, кут.

Пікселі джерела беруться такими, якими вони були на початку мазка.
"""

from __future__ import annotations

import math
import weakref
from dataclasses import dataclass, field

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.brush import BrushSettings, Stroke
from photonux.core.compositor import _as_is, _visible, composite_list
from photonux.core.document import Document
from photonux.core.paint import apply_color

CLONE_NAME = QT_TRANSLATE_NOOP("Commands", "Clone Stamp")

SAMPLE_CURRENT = "current"
SAMPLE_CURRENT_BELOW = "current_below"
SAMPLE_ALL = "all"
SOURCE_COUNT = 5   # як у CS5: п'ять кнопок джерел


@dataclass
class CloneSource:
    """Одне джерело клонування.

    doc_ref  — документ, з якого клонуємо (слабке посилання: закритий документ
               перестає бути джерелом);
    layer    — шар, вибраний у ньому під час Alt+кліку;
    x, y     — точка джерела;
    offset   — зсув «мазок − джерело» (dx, dy) або None, поки його не задано
               першим мазком з «Вирівн.» чи полями палітри;
    scale_w, scale_h — ширина й висота у частках (1.0 — 100 %), angle — кут, градуси.
    """

    doc_ref: object = None
    layer: int = 0
    x: float = 0.0
    y: float = 0.0
    offset: tuple[float, float] | None = None
    scale_w: float = 1.0
    scale_h: float = 1.0
    angle: float = 0.0

    @property
    def document(self) -> Document | None:
        return self.doc_ref() if self.doc_ref is not None else None

    @property
    def is_set(self) -> bool:
        return self.document is not None

    def set_point(self, doc: Document, layer: int, x: float, y: float) -> None:
        """Alt+клік: нове джерело; зсув знову задасть наступний мазок."""
        self.doc_ref = weakref.ref(doc)
        self.layer = int(layer)
        self.x, self.y = float(x), float(y)
        self.offset = None

    def is_identity(self) -> bool:
        return self.scale_w == 1.0 and self.scale_h == 1.0 and self.angle % 360 == 0

    def matrix(self) -> np.ndarray:
        """Перетворення джерела в мазок (масштаб, потім поворот; 2×2).

        Кут додатний — проти годинникової стрілки, як у CS5 (вісь Y екрана вниз)."""
        a = math.radians(self.angle)
        c, s = math.cos(a), math.sin(a)
        rot = np.array([[c, s], [-s, c]])
        return rot @ np.diag([self.scale_w, self.scale_h])

    def source_point(self, x: float, y: float, anchor: tuple[float, float]) -> tuple[float, float]:
        """Точка джерела для точки мазка (x, y); anchor — точка мазка, що відповідає
        точці джерела (джерело + зсув)."""
        d = np.array([x - anchor[0], y - anchor[1]])
        sx, sy = np.linalg.solve(self.matrix(), d)
        return self.x + sx, self.y + sy


@dataclass
class CloneSources:
    """П'ять джерел палітри «Джерело клонування» і вибране з них."""

    sources: list[CloneSource] = field(
        default_factory=lambda: [CloneSource() for _ in range(SOURCE_COUNT)])
    current: int = 0

    @property
    def active(self) -> CloneSource:
        return self.sources[self.current]


# --- пікселі джерела ----------------------------------------------------------

def sample_image(source: CloneSource, sample: str, target_doc: Document,
                 target_index: int) -> np.ndarray | None:
    """Пікселі, з яких клонуємо (uint8 RGBA, розмір документа-джерела).

    None — брати пікселі шару, по якому малюємо, якими вони були до мазка
    (Stroke.original): так мазок не бере сам себе.
    """
    doc = source.document
    if doc is None:
        return None
    if sample == SAMPLE_CURRENT:
        index = target_index if doc is target_doc else min(source.layer, len(doc.layers) - 1)
        if doc is target_doc and index == target_index:
            return None
        return doc.layers[index].pixels.copy()
    if sample == SAMPLE_CURRENT_BELOW:
        top = target_index if doc is target_doc else min(source.layer, len(doc.layers) - 1)
        return _flatten(doc.layers[:top + 1], doc.width, doc.height)
    # Усі шари: зведення документа з його кешем (копія — мазок змінює шар)
    return np.array(doc.composite(), copy=True)


def _flatten(layers, width: int, height: int) -> np.ndarray:
    """Звести шари; один видимий звичайний шар — просто копія його пікселів."""
    visible = _visible(layers)
    if len(visible) == 1 and _as_is(visible[0]):
        return visible[0].pixels.copy()
    return composite_list(layers, width, height)


def gray_image(image: np.ndarray | None) -> np.ndarray | None:
    """Пікселі джерела у відтінках сірого (для штампа по масці), прозорість та сама."""
    if image is None:
        return None
    from photonux.core.mask import rgba_to_gray

    out = image.copy()
    gray = rgba_to_gray(image)
    out[..., 0] = gray
    out[..., 1] = gray
    out[..., 2] = gray
    return out


def _shifted(image: np.ndarray, x0: int, y0: int, x1: int, y1: int,
             dx: int, dy: int) -> np.ndarray:
    """Пікселі image зі зсувом: out[y, x] = image[y − dy, x − dx]; поза межами — прозоро."""
    out = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
    h, w = image.shape[:2]
    sx0, sy0 = max(0, x0 - dx), max(0, y0 - dy)
    sx1, sy1 = min(w, x1 - dx), min(h, y1 - dy)
    if sx1 > sx0 and sy1 > sy0:
        out[sy0 + dy - y0:sy1 + dy - y0, sx0 + dx - x0:sx1 + dx - x0] = image[sy0:sy1, sx0:sx1]
    return out


def _bilinear(image: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Білінійна вибірка RGBA (з урахуванням прозорості) у точках (xs, ys) — центри пікселів."""
    h, w = image.shape[:2]
    fx, fy = xs - 0.5, ys - 0.5
    x0, y0 = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
    tx, ty = (fx - x0)[..., None], (fy - y0)[..., None]
    acc = np.zeros(xs.shape + (4,), np.float32)
    for oy, wy in ((0, 1 - ty), (1, ty)):
        for ox, wx in ((0, 1 - tx), (1, tx)):
            xi, yi = x0 + ox, y0 + oy
            inside = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
            px = np.zeros(xs.shape + (4,), np.float32)
            px[inside] = image[yi[inside], xi[inside]]
            px[..., :3] *= px[..., 3:4] / 255.0      # попередньо помножити на прозорість
            acc += px * (wx * wy)
    a = acc[..., 3:4]
    rgb = np.divide(acc[..., :3], a / 255.0, out=np.zeros_like(acc[..., :3]), where=a > 0)
    out = np.empty(acc.shape, np.uint8)
    out[..., :3] = np.clip(np.rint(rgb), 0, 255)
    out[..., 3:4] = np.clip(np.rint(a), 0, 255)
    return out


class CloneStroke(Stroke):
    """Мазок штампа: пензель, колір якого — пікселі джерела."""

    def __init__(self, doc: Document, layer_index: int, settings: BrushSettings,
                 source: CloneSource, start: tuple[float, float], aligned: bool = True,
                 image: np.ndarray | None = None, selection=None,
                 seed: int | None = None) -> None:
        settings = settings.copy()
        settings.color_dynamics = False   # у штампа немає власного кольору
        super().__init__(doc, layer_index, (0, 0, 0), settings, selection=selection,
                         seed=seed)
        self.source = source
        self.image = self.original if image is None else image
        if not aligned or source.offset is None:
            # Перший мазок після Alt+кліку (або кожен — без «Вирівн.»)
            offset = (start[0] - source.x, start[1] - source.y)
            if aligned:
                source.offset = offset
        else:
            offset = source.offset
        self.anchor = (source.x + offset[0], source.y + offset[1])
        self.identity = source.is_identity()
        self.shift = (int(round(offset[0])), int(round(offset[1])))

    def sample_point(self, x: float, y: float) -> tuple[float, float]:
        """Звідки зараз береться зразок (для хрестика на полотні)."""
        return self.source.source_point(x, y, self.anchor)

    def _source_rect(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        if self.identity:
            return _shifted(self.image, x0, y0, x1, y1, *self.shift)
        ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float64) + 0.5
        inv = np.linalg.inv(self.source.matrix())
        dx, dy = xs - self.anchor[0], ys - self.anchor[1]
        sx = self.source.x + inv[0, 0] * dx + inv[0, 1] * dy
        sy = self.source.y + inv[1, 0] * dx + inv[1, 1] * dy
        return _bilinear(self.image, sx, sy)

    def _apply(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """Перерахувати пікселі шару в прямокутнику: фарба — пікселі джерела."""
        alpha = self.coverage[y0:y1, x0:x1] * self.settings.opacity
        if self.wet is not None:
            d = np.clip(self.wet[y0:y1, x0:x1], 0.0, 1.0)
            alpha = alpha * (0.5 + 0.5 * d * d)
        src = self._source_rect(x0, y0, x1, y1)
        alpha = alpha * (src[..., 3].astype(np.float32) / 255.0)
        color = src[..., :3].astype(np.float32) / 255.0
        apply_color(self.original[y0:y1, x0:x1], self.layer.pixels[y0:y1, x0:x1],
                    alpha, color, self.settings.mode, self.keep_alpha, False)
