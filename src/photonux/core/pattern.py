"""Візерунки (етап 12б): модель, повторення по полотну й масштаб.

Візерунок — невелике RGBA-зображення, яке повторюється по полотну без швів.
Повторення йде від початку документа (0, 0) або від початку шару («Зв'язати з
шаром»), зсунутого на «фазу» (перетягування по зображенню, поки відкрите вікно).

Правила вибірки перенесено з Imagine (src/core/pattern.cpp, коміт 55e2a54;
MIT OR Apache-2.0, правила виміряно в PhotoCraft) і переписано на NumPy:
- масштаб 100 % — точне повторення пікселів (дробовий зсув округлюється, як у
  файлах Photoshop);
- інакше — білінійна вибірка з передмножених кольорів із загортанням по краях;
- менше 100 % — середнє n × n точок (n ≤ 8), а менше 12,5 % — ще й
  попередньо розмитий «квадратом» періодичний візерунок, щоб не було муару;
- початок мазка «Візерункового штампа» без «Вирівн.» — pattern_stroke_origin.

Набір візерунків за замовчуванням — власний, згенерований кодом (ідеї груп
«Геометричні» й «Текстури» з Imagine/PhotoCraft). Візерунків Adobe немає.
"""

from __future__ import annotations

import base64
import io
import math
import uuid

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP

PATTERN_NAME = QT_TRANSLATE_NOOP("Patterns", "Pattern")

# Найбільша сторона візерунка (у CS5 — до 4000 пікселів у «Визначити візерунок»)
MAX_SIDE = 4000

_MAX_TAPS = 8


class Pattern:
    """Візерунок: ім'я, ідентифікатор (як у PSD — рядок UUID) і пікселі RGBA
    (uint8, в × ш × 4, без передмноження). Пікселі не змінюються після створення,
    тож копії ділять один масив."""

    __hash__ = None   # type: ignore[assignment]

    def __init__(self, name: str, pixels: np.ndarray, pattern_id: str | None = None) -> None:
        pixels = np.ascontiguousarray(pixels, dtype=np.uint8)
        if pixels.ndim != 3 or pixels.shape[2] != 4 or pixels.shape[0] < 1 or pixels.shape[1] < 1:
            raise ValueError("pattern pixels must be (h, w, 4)")
        pixels.flags.writeable = False
        self.name = name
        self.pixels = pixels
        self.id = pattern_id or str(uuid.uuid4())
        self._png: str | None = None
        self._premultiplied: np.ndarray | None = None
        self._blurred: dict[int, np.ndarray] = {}

    @property
    def width(self) -> int:
        return int(self.pixels.shape[1])

    @property
    def height(self) -> int:
        return int(self.pixels.shape[0])

    @property
    def opaque(self) -> bool:
        return bool((self.pixels[..., 3] == 255).all())

    def copy(self) -> "Pattern":
        out = Pattern(self.name, self.pixels, self.id)
        out._png = self._png
        out._premultiplied = self._premultiplied
        out._blurred = self._blurred
        return out

    def renamed(self, name: str) -> "Pattern":
        out = self.copy()
        out.name = name
        return out

    def __eq__(self, other) -> bool:
        return (isinstance(other, Pattern) and self.id == other.id and self.name == other.name
                and (self.pixels is other.pixels or np.array_equal(self.pixels, other.pixels)))

    def __repr__(self) -> str:
        return f"Pattern({self.name!r}, {self.width}×{self.height})"

    # --- збереження в .pnx і налаштуваннях -------------------------------------------

    def png(self) -> str:
        """Пікселі як PNG у base64 (запам'ятовується: візерунок не змінюється)."""
        if self._png is None:
            from PIL import Image
            out = io.BytesIO()
            Image.fromarray(np.asarray(self.pixels), "RGBA").save(out, "PNG")
            self._png = base64.b64encode(out.getvalue()).decode("ascii")
        return self._png

    def to_dict(self) -> dict:
        return {"name": self.name, "id": self.id, "png": self.png()}

    @classmethod
    def from_dict(cls, data: dict) -> "Pattern":
        from PIL import Image
        raw = base64.b64decode(data["png"])
        with Image.open(io.BytesIO(raw)) as image:
            pixels = np.asarray(image.convert("RGBA"))
        out = cls(str(data.get("name", "")), pixels, str(data.get("id") or "") or None)
        out._png = str(data["png"])
        return out

    # --- вибірка ----------------------------------------------------------------------

    def premultiplied(self) -> np.ndarray:
        """Передмножені кольори float32 0…1 (для білінійної вибірки)."""
        if self._premultiplied is None:
            px = self.pixels.astype(np.float32) / 255
            px[..., :3] *= px[..., 3:4]
            self._premultiplied = px
        return self._premultiplied

    def blurred(self, k: int) -> np.ndarray:
        """Передмножений візерунок, розмитий квадратом k пікселів із загортанням."""
        if k not in self._blurred:
            px = self.premultiplied()
            px = _periodic_box(px, k, axis=1)
            self._blurred[k] = _periodic_box(px, k, axis=0)
        return self._blurred[k]


def _periodic_box(px: np.ndarray, k: int, axis: int) -> np.ndarray:
    """Середнє k сусідніх значень з центром у пікселі, крайні — наполовину
    (periodicBox з Imagine); візерунок загортається."""
    half = k // 2
    out = np.zeros_like(px)
    for d in range(-half, half + 1):
        weight = np.float32(0.5 if abs(d) == half else 1.0)
        out += weight * np.roll(px, -d, axis=axis)
    return out / np.float32(k)


def _prepare(scale: float) -> tuple[float, int, int]:
    """(1/масштаб, кількість точок на піксель по стороні, розмиття k або 0)."""
    inverse = 1 / max(scale, 1e-6) if math.isfinite(scale) and scale > 0 else 1.0
    if inverse <= 1 + 1e-7:
        return inverse, 1, 0
    taps = int(min(math.ceil(inverse), _MAX_TAPS))
    spacing = inverse / _MAX_TAPS
    if spacing <= 1:
        return inverse, taps, 0
    k = 2
    while k < spacing:
        k *= 2
    return inverse, taps, k


def _axis_weights(start: int, count: int, origin: float, inverse: float, taps: int, size: int):
    """Індекси й ваги вздовж однієї осі: для кожного з 2·taps внесків — (індекси, ваги)."""
    pos = np.arange(start, start + count, dtype=np.float64) + 0.5 - origin
    # Збільшення: точка вибірки — кут пікселя, а не центр (так у файлах Photoshop:
    # масштаб 200 % збігається до 0,1 рівня лише так); зменшення — як в Imagine
    shift = 0.5 * min(inverse, 1.0)
    out = []
    for i in range(taps):
        offset = (i + 0.5) / taps - 0.5 if taps > 1 else 0.0
        u = (pos + offset) * inverse - shift
        u0 = np.floor(u)
        f = (u - u0).astype(np.float32)
        i0 = np.mod(u0, size).astype(np.intp)
        i1 = np.mod(u0 + 1, size).astype(np.intp)
        out.append((i0, (1 - f) / taps))
        out.append((i1, f / taps))
    return out


def sample(pattern: Pattern, x0: int, y0: int, width: int, height: int,
           scale: float = 1.0, origin: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    """Візерунок у прямокутнику полотна (x0, y0, ширина, висота): float32 RGBA 0…1
    без передмноження. origin — точка полотна, з якої починається плитка; scale —
    масштаб (1.0 = 100 %)."""
    ox, oy = float(origin[0]), float(origin[1])
    ph, pw = pattern.height, pattern.width
    if abs(scale - 1.0) < 1e-9:
        # 100 %: Photoshop округлює дробовий зсув до цілого (половина — вгору)
        ox, oy = math.floor(ox + 0.5), math.floor(oy + 0.5)
    if width <= 0 or height <= 0:
        return np.zeros((max(height, 0), max(width, 0), 4), np.float32)
    if abs(scale - 1.0) < 1e-9 and ox == math.floor(ox) and oy == math.floor(oy):
        ix = np.mod(np.arange(x0, x0 + width) - int(ox), pw)
        iy = np.mod(np.arange(y0, y0 + height) - int(oy), ph)
        return pattern.pixels[iy[:, None], ix[None, :]].astype(np.float32) / 255
    inverse, taps, k = _prepare(scale)
    source = pattern.blurred(k) if k else pattern.premultiplied()
    # Без повороту вибірка розкладається на дві осі: спершу рядки, потім стовпці
    rows = np.zeros((height, pw, 4), np.float32)
    for index, weight in _axis_weights(y0, height, oy, inverse, taps, ph):
        rows += source[index] * weight[:, None, None]
    out = np.zeros((height, width, 4), np.float32)
    for index, weight in _axis_weights(x0, width, ox, inverse, taps, pw):
        out += rows[:, index] * weight[None, :, None]
    alpha = out[..., 3:4]
    np.divide(out[..., :3], alpha, out=out[..., :3], where=alpha > 0)
    out[..., :3] = np.where(alpha > 0, np.clip(out[..., :3], 0, 1), 0)
    np.clip(alpha, 0, 1, out=alpha)
    return out


def sample_u8(pattern: Pattern, x0: int, y0: int, width: int, height: int,
              scale: float = 1.0, origin: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    """Те саме, що sample, у uint8 RGBA."""
    if abs(scale - 1.0) < 1e-9:
        ox, oy = math.floor(float(origin[0]) + 0.5), math.floor(float(origin[1]) + 0.5)
        ix = np.mod(np.arange(x0, x0 + width) - ox, pattern.width)
        iy = np.mod(np.arange(y0, y0 + height) - oy, pattern.height)
        return np.ascontiguousarray(pattern.pixels[iy[:, None], ix[None, :]])
    return np.clip(np.rint(sample(pattern, x0, y0, width, height, scale, origin) * 255),
                   0, 255).astype(np.uint8)


def render(pattern: Pattern, width: int, height: int, scale: float = 1.0,
           origin: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    """Візерунок на все полотно (uint8 RGBA), смугами, щоб не тримати великі float-масиви."""
    out = np.empty((height, width, 4), np.uint8)
    band = max(1, 2_000_000 // max(1, width))
    for y0 in range(0, height, band):
        h = min(band, height - y0)
        out[y0:y0 + h] = sample_u8(pattern, 0, y0, width, h, scale, origin)
    return out


def mask_gray(rgba: np.ndarray) -> np.ndarray:
    """Візерунок на масці чи в швидкій масці: сірий прямого кольору, непрозорий
    (patternGray з Imagine). rgba — uint8 RGBA; повертає uint8 в × ш."""
    rgb = rgba[..., :3].astype(np.float32)
    gray = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    return np.clip(np.rint(gray), 0, 255).astype(np.uint8)


def stroke_origin(first: float, edge: int) -> float:
    """Початок плитки для мазка «Візерункового штампа» без «Вирівн.»: перший відбиток
    у точці first (patternStrokeOrigin з Imagine, виміряно в PhotoCraft)."""
    if edge <= 0:
        return 0.0
    m = math.fmod(edge // 2 + 1 - first, float(edge))
    return m + edge if m < 0 else m


def luminance(rgba: np.ndarray) -> np.ndarray:
    """Яскравість візерунка 0…1 з урахуванням прозорості (для «Текстури» тиснення)."""
    rgb = rgba[..., :3]
    return (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]) * rgba[..., 3]


# --- власний набір за замовчуванням ------------------------------------------------------

def _hash01(x: np.ndarray, y: np.ndarray, seed: int) -> np.ndarray:
    """Псевдовипадкове 0…1 для кожної пари (x, y) — hash01 з Imagine."""
    x = x.astype(np.uint32)
    y = y.astype(np.uint32)
    with np.errstate(over="ignore"):
        h = (x * np.uint32(0x8DA6B343)) ^ (y * np.uint32(0xD8163841)) ^ np.uint32(
            (seed * 0xCB1AB31F) & 0xFFFFFFFF)
        h ^= h >> np.uint32(13)
        h *= np.uint32(0x5BD1E995)
        h ^= h >> np.uint32(15)
    return (h & np.uint32(0xFFFF)).astype(np.float32) / 65535


def _grid(w: int, h: int):
    y, x = np.mgrid[0:h, 0:w]
    return x.astype(np.int64), y.astype(np.int64)


def _rgb(values) -> np.ndarray:
    """(в × ш × 3) або (в × ш) float 0…1 → непрозорий uint8 RGBA."""
    values = np.asarray(values, np.float32)
    if values.ndim == 2:
        values = np.repeat(values[..., None], 3, axis=2)
    out = np.empty(values.shape[:2] + (4,), np.uint8)
    out[..., :3] = np.clip(np.rint(np.clip(values, 0, 1) * 255), 0, 255)
    out[..., 3] = 255
    return out


def _checker():
    x, y = _grid(16, 16)
    return _rgb(np.where((x // 8 + y // 8) % 2 == 0, 0.8, 1.0))


def _diagonal():
    x, y = _grid(8, 8)
    return _rgb(np.where((x + y) % 8 < 2, 0.2, 1.0))


def _dots():
    x, y = _grid(12, 12)
    d = np.sqrt((x + 0.5 - 6) ** 2 + (y + 0.5 - 6) ** 2)
    return _rgb(np.clip(d - 3.0, 0, 1))


def _grid_pattern():
    x, y = _grid(16, 16)
    return _rgb(np.where((x == 0) | (y == 0), 0.55, 1.0))


def _stripes():
    x, y = _grid(8, 8)
    return _rgb(np.where(y % 8 < 4, 0.35, 1.0))


def _bricks():
    x, y = _grid(32, 16)
    row = y // 8
    xo = (x + np.where(row % 2 == 1, 8, 0)) % 16
    mortar = (y % 8 == 7) | (xo == 15)
    n = _hash01(x, y, 7) * 0.08
    out = np.empty((16, 32, 3), np.float32)
    out[..., 0] = np.where(mortar, 0.78 + n, 0.62 + n)
    out[..., 1] = np.where(mortar, 0.76 + n, 0.27 + n * 0.5)
    out[..., 2] = np.where(mortar, 0.72 + n, 0.2)
    return _rgb(out)


def _weave():
    x, y = _grid(16, 16)
    over = ((x // 4) + (y // 4)) % 2 == 0
    t = np.where(over, (y % 4) / 3.0, (x % 4) / 3.0)
    v = 0.55 + 0.35 * (1.0 - np.abs(2.0 * t - 1.0))
    return _rgb(np.stack([v, v * 0.92, v * 0.8], axis=2))


def _value_noise(x, y, size: int, cell: int, seed: int):
    """Згладжений шум значень, що повторюється через size пікселів."""
    n = size // cell
    cx, cy = x // cell, y // cell
    fx, fy = (x % cell) / cell, (y % cell) / cell

    def v(i, j):
        return _hash01(i % n, j % n, seed)

    def s(t):
        return t * t * (3 - 2 * t)

    sx, sy = s(fx), s(fy)
    a = v(cx, cy) + (v(cx + 1, cy) - v(cx, cy)) * sx
    b = v(cx, cy + 1) + (v(cx + 1, cy + 1) - v(cx, cy + 1)) * sx
    return a + (b - a) * sy


def _paper():
    x, y = _grid(64, 64)
    return _rgb(0.78 + 0.14 * _value_noise(x, y, 64, 8, 1) + 0.08 * _value_noise(x, y, 64, 2, 2))


def _noise():
    x, y = _grid(64, 64)
    return _rgb(0.35 + 0.5 * _hash01(x, y, 11))


def _canvas():
    x, y = _grid(32, 32)
    warp = 0.5 + 0.5 * np.sin((x + 0.5) * np.pi / 2) * ((y // 2) % 2 * 2 - 1)
    weft = 0.5 + 0.5 * np.sin((y + 0.5) * np.pi / 2) * ((x // 2) % 2 * 2 - 1)
    v = 0.72 + 0.12 * np.maximum(warp, weft) + 0.06 * _hash01(x, y, 5)
    return _rgb(np.stack([v, v * 0.96, v * 0.88], axis=2))


# (ключ, назва, генератор). Ідентифікатори сталі, щоб ефекти, збережені з візерунком
# за замовчуванням, знаходили його в наборі й після перезапуску.
_DEFAULTS = [
    ("checker", QT_TRANSLATE_NOOP("Patterns", "Checkerboard"), _checker),
    ("diagonal", QT_TRANSLATE_NOOP("Patterns", "Diagonal Lines"), _diagonal),
    ("stripes", QT_TRANSLATE_NOOP("Patterns", "Horizontal Stripes"), _stripes),
    ("dots", QT_TRANSLATE_NOOP("Patterns", "Dots"), _dots),
    ("grid", QT_TRANSLATE_NOOP("Patterns", "Grid"), _grid_pattern),
    ("bricks", QT_TRANSLATE_NOOP("Patterns", "Bricks"), _bricks),
    ("weave", QT_TRANSLATE_NOOP("Patterns", "Weave"), _weave),
    ("paper", QT_TRANSLATE_NOOP("Patterns", "Paper Grain"), _paper),
    ("noise", QT_TRANSLATE_NOOP("Patterns", "Noise"), _noise),
    ("canvas", QT_TRANSLATE_NOOP("Patterns", "Canvas"), _canvas),
]
_NAMESPACE = uuid.UUID("6f1b6c2e-3c1e-4d7a-9a51-70686f746f6e")
_cache: dict[str, np.ndarray] = {}


def default_patterns() -> list[Pattern]:
    """Власний набір візерунків за замовчуванням (назви — мовою інтерфейсу)."""
    from PySide6.QtCore import QCoreApplication
    out = []
    for key, name, make in _DEFAULTS:
        if key not in _cache:
            _cache[key] = make()
        out.append(Pattern(QCoreApplication.translate("Patterns", name), _cache[key],
                           str(uuid.uuid5(_NAMESPACE, key))))
    return out


_first: dict[str, Pattern] = {}


def default_pattern() -> Pattern:
    """Візерунок, який вибирається першим (у шарах-заливках і ефектах)."""
    from PySide6.QtCore import QCoreApplication
    key, name, make = _DEFAULTS[0]
    title = QCoreApplication.translate("Patterns", name)
    if title not in _first:
        if key not in _cache:
            _cache[key] = make()
        _first[title] = Pattern(title, _cache[key], str(uuid.uuid5(_NAMESPACE, key)))
    return _first[title].copy()


def from_pixels(name: str, pixels: np.ndarray) -> Pattern:
    """Новий візерунок із пікселів (копія)."""
    return Pattern(name, np.array(pixels, np.uint8, copy=True))
