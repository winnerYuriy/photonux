"""Малювання ефектів шару (етап 11) на NumPy.

Усі ефекти будуються з «форми» шару — його прозорості (з маскою, якщо
«Маска шару приховує ефекти» вимкнено), значення 0…1:
- розмиття форми — для тіней, світіння і глянцю «М'якіше»;
- відстань до краю форми — для «Обведення», «Розмаху», методу «Точний» і
  «Тиснення»;
- контур (core.contours) — форма спаду.

Результат для кожного ефекту — прозорість (float32 0…1) одним кольором і режим
накладання. Як ефекти накладаються на шар і на зображення під ним, вирішує
core.blend (StyledSource).

Формули Adobe не описані, тому вигляд ефектів відтворено наближено; точність
перевіряється на PSD-еталонах (етап 11б).

Частину зображення можна перерахувати окремо (render_region): ефект залежить
лише від форми на відстані effect_reach від пікселя. Так тінь оновлюється
лише навколо мазка пензля, а не на всьому фото.
"""

from __future__ import annotations

import math
import threading
import weakref
from dataclasses import dataclass, field

import numpy as np

from photonux.core import gradient as gr
from photonux.core.blend import position_noise
from photonux.core.contours import apply_contour, is_linear
from photonux.core.filters import gaussian
from photonux.core.layer_style import GLOBAL_ALTITUDE, GLOBAL_ANGLE

# Де ефект лежить відносно вмісту шару
UNDER = "under"    # під шаром: тінь, зовнішнє світіння
INNER = "inner"    # над вмістом: накладання, глянець, внутрішні світіння й тінь, тиснення
OVER = "over"      # над усім: обведення

# Смуга, яку рахуємо за раз (обмежує пам'ять на фото 24 Мп)
BAND_ROWS = 512


# --- допоміжне ----------------------------------------------------------------------

def _blur(a: np.ndarray, sigma: float) -> np.ndarray:
    if sigma < 0.3:
        return a
    return gaussian(np.ascontiguousarray(a, dtype=np.float32), float(sigma))


def shift(a: np.ndarray, dx: int, dy: int, fill: float = 0.0) -> np.ndarray:
    """Зсунути масив на (dx, dy) пікселів; звільнене місце — fill."""
    out = np.full_like(a, fill)
    h, w = a.shape
    if abs(dx) >= w or abs(dy) >= h:
        return out
    src_y = slice(max(0, -dy), h - max(0, dy))
    dst_y = slice(max(0, dy), h - max(0, -dy))
    src_x = slice(max(0, -dx), w - max(0, dx))
    dst_x = slice(max(0, dx), w - max(0, -dx))
    out[dst_y, dst_x] = a[src_y, src_x]
    return out


def distance(feature: np.ndarray, limit: int) -> np.ndarray:
    """Евклідова відстань кожного пікселя до найближчого пікселя feature (True).

    Відстані понад limit не потрібні ефектам, тож обрізаються до limit + 1.
    Перший прохід (уздовж рядків) — точний, через накопичений максимум; другий
    (уздовж стовпців) перебирає зсуви до limit — limit проходів по масиву."""
    h, w = feature.shape
    big = limit + 1
    if not feature.any():
        return np.full((h, w), float(big), np.float32)
    xs = np.arange(w, dtype=np.int32)
    left = np.where(feature, xs, -10 * big - w)
    np.maximum.accumulate(left, axis=1, out=left)
    right = np.where(feature, xs, 10 * big + 2 * w)
    right = np.minimum.accumulate(right[:, ::-1], axis=1)[:, ::-1]
    d1 = np.minimum(xs - left, right - xs).astype(np.float32)
    np.minimum(d1, big, out=d1)
    g = d1 * d1
    best = g.copy()
    for k in range(1, min(limit, h - 1) + 1):
        kk = np.float32(k * k)
        if kk >= big * big:
            break
        np.minimum(best[k:], g[:-k] + kk, out=best[k:])
        np.minimum(best[:-k], g[k:] + kk, out=best[:-k])
    np.sqrt(best, out=best)
    np.minimum(best, big, out=best)
    return best


def distance_outside(a: np.ndarray, limit: int) -> np.ndarray:
    """Відстань від краю форми назовні (усередині форми — 0)."""
    return distance(a >= 0.5, limit)


def distance_inside(a: np.ndarray, limit: int) -> np.ndarray:
    """Відстань від краю форми всередину (поза формою — 0)."""
    return distance(a < 0.5, limit)


SPREAD_GAIN = 128.0


def spread(a: np.ndarray, size: float, amount: float) -> np.ndarray:
    """«Розмах» / «Стягування» (amount у відсотках від size) і розмиття на решту size.

    Розширена частина — жорстка, решта — м'який спад, як у CS5."""
    hard = size * amount / 100
    out = a
    if hard >= 0.5:
        # Як у CS5, «Розмах» спершу робить майже непрозорим навіть ледь помітний
        # м'який край (підсилення 128 — підібране в psd-tools за файлами Photoshop)
        a = np.minimum(a * np.float32(SPREAD_GAIN), np.float32(1))
        out = a
        reach = int(math.ceil(hard))
        grown = np.clip(hard + 0.5 - distance_outside(a, reach), 0, 1)
        out = np.maximum(a, grown)
    # «Розмір» CS5 — на скільки пікселів тягнеться спад, тож розмиття ≈ size / 3
    return _blur(out, (size - hard) / 3)


def _offset(angle: float, dist: float) -> tuple[int, int]:
    """Зсув тіні: світло падає під кутом angle, тінь — у протилежний бік."""
    rad = math.radians(angle)
    return _round(-dist * math.cos(rad)), _round(dist * math.sin(rad))


def _round(v: float) -> int:
    """Округлення половинок від нуля (симетрично для кутів з обох боків)."""
    return int(math.copysign(math.floor(abs(v) + 0.5 + 1e-9), v))


def _range(t: np.ndarray, value: float) -> np.ndarray:
    """«Діапазон» світіння: яка частина спаду проходить крізь контур (50 % — уся)."""
    if value == 50:
        return t
    return np.clip(1 - (1 - t) * (50 / max(1.0, value)), 0, 1)


def _noise(alpha: np.ndarray, amount: float, origin: tuple[int, int], seed: int) -> np.ndarray:
    if amount <= 0:
        return alpha
    y0, x0 = origin
    grain = position_noise(y0, x0, alpha.shape[0], alpha.shape[1], seed)
    return alpha * (1 - np.float32(amount / 100) * grain)


def _contour(values: np.ndarray, params: dict, key: str = "contour",
             aa: str = "anti_alias") -> np.ndarray:
    points = params.get(key)
    if not points or is_linear(points):
        return values
    return apply_contour(values, points, bool(params.get(aa)))


def _angle(params: dict, light) -> float:
    return light[0] if params.get("use_global", False) else params["angle"]


def _altitude(params: dict, light) -> float:
    return light[1] if params.get("use_global", False) else params["altitude"]


# --- окремі ефекти: кожен повертає список (назва, прозорість) ---------------------------

def _drop_shadow(shape, clip, p, light, origin):
    dx, dy = _offset(_angle(p, light), p["distance"])
    a = spread(shift(shape, dx, dy), p["size"], p["spread"])
    a = _contour(a, p)
    a = _noise(a, p["noise"], origin, 1)
    if p["knockout"]:
        a = a * (1 - shape)
    return [("", a)]


def _inner_shadow(shape, clip, p, light, origin):
    dx, dy = _offset(_angle(p, light), p["distance"])
    outside = shift(1 - shape, dx, dy, fill=1.0)
    a = spread(outside, p["size"], p["choke"])
    a = _contour(a, p)
    a = _noise(a, p["noise"], origin, 2)
    return [("", a * clip)]


def _gradient_rgba(p, t):
    """Колір і непрозорість градієнта ефекту в положеннях t (0…1)."""
    rgb_t, a_t = gr.table(p["gradient"])
    return gr.lookup(rgb_t, a_t, t, bool(p.get("reverse")))


def _glow_gradient(p, v, strength, origin, jitter_seed=None):
    """Світіння градієнтом (як paintGlow з Imagine): положення 1 − v, сила —
    strength. «Коливання» зсуває положення кожного пікселя (лише зовнішнє світіння
    в режимі «Звичайний» без «Розмаху», шуму й контуру — як виміряно в PhotoCraft)."""
    t = 1 - np.clip(v, 0, 1)
    if jitter_seed is not None and p.get("jitter", 0) > 0:
        y0, x0 = origin
        n = position_noise(y0, x0, t.shape[0], t.shape[1], jitter_seed)
        t = np.clip(t + np.float32(p["jitter"] / 100) * (2 * n - 1), 0, 1)
    rgb, alpha = _gradient_rgba(p, t)
    return [("", strength * alpha, rgb)]


def _glow_gain(p) -> np.float32:
    """Сила градієнтного світіння: повна вже з v = «Діапазон»² (Imagine)."""
    r = min(1.0, max(0.01, p["range"] / 100))
    return np.float32(1 / (r * r))


def _outer_glow(shape, clip, p, light, origin):
    size = p["size"]
    if p["technique"] == "precise":
        hard = size * p["spread"] / 100
        d = distance_outside(shape, int(math.ceil(size)) + 1)
        soft = max(0.5, size - hard)
        t = np.clip(1 - np.maximum(0, d - hard) / soft, 0, 1)
        t = np.maximum(t, shape)
    else:
        t = spread(shape, size, p["spread"])
    if p.get("fill_type") == "gradient":
        v = _noise(_contour(t, p), p["noise"], origin, 3)
        scatter = (p["mode"] == "normal" and p["spread"] <= 0 and p["noise"] <= 0
                   and is_linear(p.get("contour") or [(0, 0), (255, 255)]))
        strength = np.minimum(v * _glow_gain(p), 1) * (1 - shape)
        return _glow_gradient(p, v, strength, origin, 13 if scatter else None)
    t = _contour(_range(t, p["range"]), p)
    t = _noise(t, p["noise"], origin, 3)
    return [("", t * (1 - shape))]


def _inner_glow(shape, clip, p, light, origin):
    size = p["size"]
    if p["technique"] == "precise":
        hard = size * p["choke"] / 100
        d = distance_inside(shape, int(math.ceil(size)) + 1)
        soft = max(0.5, size - hard)
        t = np.clip(1 - np.maximum(0, d - hard) / soft, 0, 1)
    else:
        t = spread(1 - shape, size, p["choke"])
    if p["source"] == "center":
        t = 1 - t
    if p.get("fill_type") == "gradient":
        # Градієнт внутрішнього світіння фарбує всю форму (Imagine: whole)
        v = _noise(_contour(t, p), p["noise"], origin, 4)
        return _glow_gradient(p, v, clip, origin)
    t = _contour(_range(t, p["range"]), p)
    t = _noise(t, p["noise"], origin, 4)
    return [("", t * clip)]


def _stroke_alpha(shape, size: float, position: str) -> np.ndarray:
    if size <= 0:
        return np.zeros_like(shape)
    limit = int(math.ceil(size)) + 2
    outside_size = {"outside": size, "inside": 0.0, "center": size / 2}[position]
    inside_size = size - outside_size
    out = np.zeros_like(shape)
    if outside_size > 0:
        d = distance_outside(shape, limit)
        out += np.clip(outside_size + 1 - d, 0, 1) * (1 - shape)
    if inside_size > 0:
        d = distance_inside(shape, limit)
        out += np.clip(inside_size + 1 - d, 0, 1) * shape
    return np.clip(out, 0, 1)


# «Розрив форми» обведення: положення градієнта за відстанню до краю контуру
# (таблиці виміряно в PhotoCraft, перенесено з Imagine: shapeBurstT)
_BURST_RUN = np.array([[0.5, 0], [1.5, 2], [2.5, 6], [3.5, 16], [4.5, 27], [5.5, 39],
                       [6.5, 53], [7.5, 66], [8.5, 79], [9.5, 93], [10.5, 106], [11.5, 121],
                       [12.5, 136], [13.5, 152], [14.5, 168], [15.5, 184], [16.5, 200],
                       [17.5, 215], [18.5, 230], [19.5, 243]], np.float32)
_BURST_CENTER = np.array([[0.5, 0], [1.5, 1], [2.5, 5], [3.5, 14], [4.5, 24], [5.5, 36],
                          [6.5, 48], [7.5, 60], [8.5, 74], [9.5, 86]], np.float32)


def shape_burst_t(e: np.ndarray, width: float, center: bool) -> np.ndarray:
    """Положення 0…1 для відстані e від зовнішнього краю контуру шириною width."""
    table = _BURST_CENTER if center else _BURST_RUN
    at = np.maximum(0, e / max(width, 1e-3) * 20)
    xs, ys = table[:, 0], table[:, 1]
    t = np.interp(at, xs, ys)
    # За останньою точкою — продовжуємо останній відрізок (як в Imagine)
    slope = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
    t = np.where(at > xs[-1], ys[-1] + slope * (at - xs[-1]), t)
    return np.clip(t / 255, 0, 1).astype(np.float32)


def _stroke(shape, clip, p, light, origin, frame=None):
    alpha = _stroke_alpha(shape, p["size"], p["position"])
    if p.get("fill_type") == "pattern":
        rgb, p_alpha = _pattern_rgba(p.get("pattern"), p.get("pattern_scale", 100),
                                     p.get("pattern_link", True),
                                     p.get("pattern_offset", (0, 0)), frame, origin, shape.shape)
        return [("", alpha * p_alpha, rgb)]
    if p.get("fill_type") != "gradient":
        return [("", alpha)]
    size = float(p["size"])
    if p["style"] == gr.SHAPE_BURST:
        outside_w = {"outside": size, "inside": 0.0, "center": size / 2}[p["position"]]
        inside_w = size - outside_w
        center = p["position"] == "center"
        limit = int(math.ceil(size)) + 2
        t = np.zeros_like(shape)
        inside = shape >= 0.5
        if inside_w > 0:
            d_in = distance_inside(shape, limit)
            t = np.where(inside, shape_burst_t(inside_w - d_in if center else d_in, size, center), t)
        if outside_w > 0:
            d_out = distance_outside(shape, limit)
            t = np.where(inside, t, shape_burst_t(outside_w - d_out, size, center))
    else:
        t = _frame_t(p, _stroke_frame(p, frame), origin, shape.shape, overlay=False)
    rgb, g_alpha = _gradient_rgba(p, t)
    return [("", alpha * g_alpha, rgb)]


def _stroke_frame(p, frame):
    """Рамка градієнта обведення: межі шару, розширені на зовнішню ширину (Imagine)."""
    if frame is None or frame[0] is None or not p.get("align", True):
        return frame
    size = float(p["size"])
    outside_w = {"outside": size, "inside": 0.0, "center": size / 2}[p["position"]]
    grow = max(int(math.ceil(outside_w)) - 1, 0)
    x, y, w, h = frame[0]
    return (x - grow, y - grow, w + 2 * grow, h + 2 * grow), frame[1]


def _frame_t(p, frame, origin, shape, overlay: bool) -> np.ndarray:
    """Положення градієнта ефекту: рамка — межі шару («Вирівняти по шару») чи полотно."""
    box, canvas = frame if frame is not None else (None, None)
    if box is None or not p.get("align", True):
        box = canvas if canvas is not None else (0, 0, shape[1], shape[0])
    y0, x0 = origin
    return gr.frame_positions(p["style"], float(p["angle"]), p["scale"] / 100, box, x0, y0,
                              shape[1], shape[0], tuple(p.get("offset", (0.0, 0.0))),
                              overlay=overlay)


def _gradient_overlay(shape, clip, p, light, origin, frame=None):
    t = _frame_t(p, frame, origin, shape.shape, overlay=True)
    rgb, alpha = _gradient_rgba(p, t)
    return [("", clip * alpha, rgb)]


def _pattern_rgba(pattern, scale, link, offset, frame, origin, shape):
    """Колір і прозорість візерунка в області ефекту. «Зв'язати з шаром» — плитка
    починається в куті меж шару (як в Imagine), інакше — у куті документа; offset —
    зсув («фаза»), заданий перетягуванням по зображенню."""
    from photonux.core import pattern as pt

    if pattern is None:
        return np.zeros(shape + (3,), np.float32), np.zeros(shape, np.float32)
    box = frame[0] if frame is not None and link else None
    ox = (box[0] if box is not None else 0) + float(offset[0])
    oy = (box[1] if box is not None else 0) + float(offset[1])
    y0, x0 = origin
    px = pt.sample(pattern, x0, y0, shape[1], shape[0], max(scale, 1) / 100, (ox, oy))
    return px[..., :3], px[..., 3]


def _pattern_overlay(shape, clip, p, light, origin, frame=None):
    rgb, alpha = _pattern_rgba(p.get("pattern"), p["scale"], p.get("link", True),
                               p.get("offset", (0, 0)), frame, origin, shape.shape)
    return [("", clip * alpha, rgb)]


def _satin(shape, clip, p, light, origin):
    dx, dy = _offset(p["angle"], p["distance"])
    first = _blur(shift(shape, dx, dy), p["size"] / 3)
    second = _blur(shift(shape, -dx, -dy), p["size"] / 3)
    t = np.abs(first - second)
    t = _contour(t, p)
    if p["invert"]:
        t = 1 - t
    return [("", t * clip)]


def _color_overlay(shape, clip, p, light, origin):
    return [("", clip)]


def _bevel_height(shape, p, stroke_alpha=None, origin=(0, 0),
                  frame=None) -> tuple[np.ndarray, np.ndarray]:
    """Висота «рельєфу» 0…1 і де тиснення видно."""
    size = max(1.0, float(p["size"]))
    limit = int(math.ceil(size)) + 2
    style = p["style"]
    if style == "stroke":
        base = stroke_alpha if stroke_alpha is not None else np.zeros_like(shape)
        d = distance_inside(base, limit)
        height = np.clip(d / size, 0, 1)
        region = base
    elif style == "outer":
        d = distance_outside(shape, limit)
        height = 1 - np.clip(d / size, 0, 1)
        region = (1 - shape) * (d <= size + 1)
    elif style == "emboss":
        half = size / 2
        d_in = distance_inside(shape, limit)
        d_out = distance_outside(shape, limit)
        height = np.clip(0.5 + (np.minimum(d_in, half) - np.minimum(d_out, half)) / size, 0, 1)
        region = np.ones_like(shape)
    elif style == "pillow":
        half = size / 2
        d_in = distance_inside(shape, limit)
        d_out = distance_outside(shape, limit)
        # Схил угору від краю і всередину, і назовні: «подушка» з западиною по краю
        height = np.where(shape >= 0.5, np.clip(d_in / half, 0, 1), np.clip(d_out / half, 0, 1))
        region = np.ones_like(shape)
    else:   # inner
        d = distance_inside(shape, limit)
        height = np.clip(d / size, 0, 1)
        region = shape
    technique = p["technique"]
    if technique == "smooth":
        height = _blur(height, size / 3)
    elif technique == "chisel_soft":
        height = _blur(height, 1.0)
    if p.get("contour_enabled"):
        t = _range(height, p.get("contour_range", 50))
        height = _contour(t, p, "contour", "contour_anti_alias")
    if p["direction"] == "down":
        height = 1 - height
    if p.get("texture_enabled") and p.get("texture_pattern") is not None:
        height = height + _texture_height(shape, p, origin, frame)
    return height.astype(np.float32), region.astype(np.float32)


def _texture_height(shape, p, origin, frame) -> np.ndarray:
    """«Текстура» тиснення: яскравість візерунка додається до висоти рельєфу
    (як в Imagine: світле — вище, «Інверсія» — навпаки). Глибина 100 % дає схил
    45° на різкому переході від чорного до білого, незалежно від глибини тиснення."""
    from photonux.core import pattern as pt

    rgb, alpha = _pattern_rgba(p["texture_pattern"], p.get("texture_scale", 100),
                               p.get("texture_link", True), p.get("texture_offset", (0, 0)),
                               frame, origin, shape.shape)
    lum = pt.luminance(np.concatenate([rgb, alpha[..., None]], axis=2))
    if p.get("texture_invert"):
        lum = 1 - lum
    size = max(1.0, float(p["size"]))
    steep = max(1e-3, size * p["depth"] / 100)
    return lum * np.float32(p.get("texture_depth", 100) / 100 / steep)


def _bevel(shape, clip, p, light, origin, stroke_alpha=None, frame=None):
    height, region = _bevel_height(shape, p, stroke_alpha, origin, frame)
    size = max(1.0, float(p["size"]))
    steep = np.float32(size * p["depth"] / 100)
    gy, gx = np.gradient(height)
    nx, ny = -gx * steep, -gy * steep
    norm = np.sqrt(nx * nx + ny * ny + 1)
    angle = math.radians(_angle(p, light))
    altitude = math.radians(_altitude(p, light))
    lx = math.cos(angle) * math.cos(altitude)
    ly = -math.sin(angle) * math.cos(altitude)
    lz = math.sin(altitude)
    shade = (nx * lx + ny * ly + lz) / norm
    flat = np.float32(lz)
    gloss = p.get("gloss_contour")
    if gloss and not is_linear(gloss):
        shade = apply_contour(np.clip(shade, 0, 1), gloss, bool(p.get("gloss_anti_alias")))
        flat = apply_contour(np.array([flat], np.float32), gloss)[0]
    highlight = np.clip((shade - flat) / max(1e-3, 1 - flat), 0, 1)
    shadow = np.clip((flat - shade) / max(1e-3, flat), 0, 1)
    soften = float(p.get("soften", 0))
    if soften > 0:
        highlight = _blur(highlight, soften / 2)
        shadow = _blur(shadow, soften / 2)
    if p["style"] == "inner":
        region = region * clip
    return [("shadow", shadow * region), ("highlight", highlight * region)]


_RENDERERS = {
    "drop_shadow": _drop_shadow,
    "inner_shadow": _inner_shadow,
    "outer_glow": _outer_glow,
    "inner_glow": _inner_glow,
    "bevel": _bevel,
    "satin": _satin,
    "color_overlay": _color_overlay,
    "gradient_overlay": _gradient_overlay,
    "pattern_overlay": _pattern_overlay,
    "stroke": _stroke,
}

# Ефекти, яким потрібна рамка (межі шару) — градієнт «Вирівняти по шару»
_FRAMED = ("pattern_overlay", "gradient_overlay", "stroke")

# Порядок малювання знизу вгору (як у CS5): під шаром, над вмістом, над усім
ORDER = [
    ("drop_shadow", UNDER), ("outer_glow", UNDER),
    ("pattern_overlay", INNER), ("gradient_overlay", INNER), ("color_overlay", INNER),
    ("satin", INNER), ("inner_glow", INNER),
    ("inner_shadow", INNER), ("bevel", INNER), ("stroke", OVER),
]


def effect_reach(key: str, p: dict) -> int:
    """На скільки пікселів від форми ефект може змінити зображення."""
    size = float(p.get("size", 0))
    blur = 1.5 * size + 2
    if key in ("drop_shadow", "inner_shadow", "satin"):
        return int(math.ceil(p.get("distance", 0) + blur))
    if key in ("outer_glow", "inner_glow"):
        return int(math.ceil(blur))
    if key == "bevel":
        return int(math.ceil(blur + 2 * p.get("soften", 0) + 2))
    if key == "stroke":
        return int(math.ceil(size + 3))
    return 0


@dataclass
class PieceInfo:
    """Один шар ефекту: прозорість одним кольором з режимом і непрозорістю."""

    key: str          # ефект
    part: str         # "" або "shadow" / "highlight" у «Тисненні»
    place: str        # UNDER / INNER / OVER
    color: tuple
    mode: str
    opacity: float    # 0…1
    colored: bool = False   # свій колір у кожному пікселі (градієнт): RGBA замість прозорості


def pieces_info(style) -> list[PieceInfo]:
    """Що малює стиль, у порядку знизу вгору (без самих пікселів)."""
    active = set(style.active_keys())
    out = []
    for key, place in ORDER:
        if key not in active:
            continue
        p = style.effects[key].params
        if key == "bevel":
            if p["style"] == "stroke" and "stroke" not in active:
                continue   # «Тиснення обведення» без обведення нічого не малює (як у CS5)
            out.append(PieceInfo(key, "shadow", place, tuple(p["shadow_color"]),
                                 p["shadow_mode"], p["shadow_opacity"] / 100))
            out.append(PieceInfo(key, "highlight", place, tuple(p["highlight_color"]),
                                 p["highlight_mode"], p["highlight_opacity"] / 100))
        else:
            color = tuple(p.get("color", (0, 0, 0)))
            out.append(PieceInfo(key, "", place, color, p["mode"], p["opacity"] / 100,
                                 _colored(key, p)))
    return out


def _colored(key: str, p: dict) -> bool:
    return key in ("gradient_overlay", "pattern_overlay") or (
        key in ("outer_glow", "inner_glow", "stroke") and p.get("fill_type") == "gradient") or (
        key == "stroke" and p.get("fill_type") == "pattern")


def needs_frame(style) -> bool:
    """Чи залежать ефекти від меж шару (градієнт «Вирівняти по шару», візерунок
    «Зв'язати з шаром»)."""
    active = style.active_keys()
    for key in active:
        p = style.effects[key].params
        if key in ("gradient_overlay", "stroke") and p.get("fill_type", "gradient") == "gradient" \
                and _colored(key, p):
            return True
        if key == "pattern_overlay" and p.get("link", True):
            return True
        if key == "stroke" and p.get("fill_type") == "pattern" and p.get("pattern_link", True):
            return True
        if key == "bevel" and p.get("texture_enabled") and p.get("texture_link", True):
            return True
    return False


def render_region(shape_of, clip_of, style, light, rect, width: int, height: int,
                  frame=None):
    """Прозорості всіх шматків стилю в прямокутнику rect = (x0, y0, x1, y1).

    shape_of(x0, y0, x1, y1) / clip_of(...) — форма й межа внутрішніх ефектів
    (float32 0…1) у будь-якому прямокутнику в межах полотна. frame — межі вмісту
    шару (x, y, ш, в) для градієнтів «Вирівняти по шару». Повертає список масивів
    float32 у порядку pieces_info(style): прозорість (в × ш) або, для шматків з
    градієнтом, RGBA (в × ш × 4)."""
    x0, y0, x1, y1 = rect
    margin = style.reach() + 2
    px0, py0 = x0 - margin, y0 - margin
    px1, py1 = x1 + margin, y1 + margin
    shape = np.zeros((py1 - py0, px1 - px0), np.float32)
    clip = np.zeros_like(shape)
    cx0, cy0 = max(0, px0), max(0, py0)
    cx1, cy1 = min(width, px1), min(height, py1)
    if cx1 > cx0 and cy1 > cy0:
        shape[cy0 - py0:cy1 - py0, cx0 - px0:cx1 - px0] = shape_of(cx0, cy0, cx1, cy1)
        clip[cy0 - py0:cy1 - py0, cx0 - px0:cx1 - px0] = clip_of(cx0, cy0, cx1, cy1)
    origin = (py0, px0)
    active = set(style.active_keys())
    results: dict[str, list] = {}
    stroke_alpha = None
    for key, _place in ORDER:
        if key not in active:
            continue
        p = style.effects[key].params
        if key == "bevel":
            if p["style"] == "stroke":
                if "stroke" not in active:
                    continue
                sp = style.effects["stroke"].params
                stroke_alpha = _stroke_alpha(shape, sp["size"], sp["position"])
            results[key] = _bevel(shape, clip, p, light, origin, stroke_alpha,
                                  (frame, (0, 0, width, height)))
        elif key in _FRAMED:
            results[key] = _RENDERERS[key](shape, clip, p, light, origin,
                                           (frame, (0, 0, width, height)))
        else:
            results[key] = _RENDERERS[key](shape, clip, p, light, origin)
    out = []
    inner = (slice(y0 - py0, y1 - py0), slice(x0 - px0, x1 - px0))
    for info in pieces_info(style):
        for part, alpha, *rgb in results[info.key]:
            if part != info.part:
                continue
            a = np.clip(alpha[inner], 0, 1).astype(np.float32)
            if info.colored:
                color = rgb[0][inner] if rgb else np.broadcast_to(
                    np.array(info.color, np.float32) / 255, a.shape + (3,))
                a = np.concatenate([np.clip(color, 0, 1), a[..., None]], axis=2).astype(np.float32)
            out.append(a)
    return out


# --- стиль шару, намальований на весь розмір (кеш) ------------------------------------

class Piece:
    """Намальований шматок ефекту на весь розмір полотна (uint8) і зменшені копії
    для показу на екрані."""

    def __init__(self, info: PieceInfo, width: int, height: int) -> None:
        self.info = info
        # Прозорість (в × ш) або RGBA (в × ш × 4) для шматків з градієнтом
        shape = (height, width, 4) if info.colored else (height, width)
        self.alpha = np.zeros(shape, np.uint8)
        self.levels: dict[int, np.ndarray] = {}
        self.pending: list = []

    def level(self, level: int) -> np.ndarray:
        """Прозорість на рівні зменшення level (0 — повний розмір)."""
        if level == 0:
            return self.alpha
        if self.pending:
            rects, self.pending = self.pending, []
            if any(r is None for r in rects):
                self.levels.clear()
            else:
                self._update_levels(rects)
        if level not in self.levels:
            source = self.alpha if level == 1 else self.level(level - 1)
            self.levels[level] = _downsample(source)
        return self.levels[level]

    def _update_levels(self, rects) -> None:
        downsample_mask = _downsample
        for x, y, w, h in rects:
            level = 1
            while level in self.levels:
                lx0, ly0 = x // 2, y // 2
                lx1, ly1 = -(-(x + w) // 2), -(-(y + h) // 2)
                source = (self.alpha if level == 1 else self.levels[level - 1])[
                    2 * ly0:2 * ly1, 2 * lx0:2 * lx1]
                target = self.levels[level][ly0:ly1, lx0:lx1]
                small = downsample_mask(source)
                target[...] = small[:target.shape[0], :target.shape[1]]
                x, y, w, h = lx0, ly0, lx1 - lx0, ly1 - ly0
                level += 1


def _downsample(a: np.ndarray) -> np.ndarray:
    from photonux.core.render import downsample, downsample_mask
    return downsample(a) if a.ndim == 3 else downsample_mask(a)


@dataclass
class StyleRender:
    """Ефекти одного шару (чи групи) на весь розмір: шматки й те, з чого їх намальовано."""

    key: tuple
    width: int
    height: int
    pieces: list = field(default_factory=list)
    seen: dict = field(default_factory=dict)     # id(шар) → остання врахована revision
    frame: tuple | None = None   # межі вмісту для градієнтів «Вирівняти по шару»
    lock: object = field(default_factory=threading.Lock)


def _bbox(shape_full: np.ndarray) -> tuple[int, int, int, int] | None:
    rows = np.flatnonzero(shape_full.any(axis=1))
    if rows.size == 0:
        return None
    cols = np.flatnonzero(shape_full.any(axis=0))
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def _paint(render: StyleRender, shape_of, clip_of, style, light, rect) -> None:
    x0, y0, x1, y1 = rect
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(render.width, x1), min(render.height, y1)
    if x1 <= x0 or y1 <= y0:
        return
    for band in range(y0, y1, BAND_ROWS):
        b1 = min(y1, band + BAND_ROWS)
        alphas = render_region(shape_of, clip_of, style, light, (x0, band, x1, b1),
                               render.width, render.height, render.frame)
        for piece, alpha in zip(render.pieces, alphas, strict=True):
            piece.alpha[band:b1, x0:x1] = np.rint(alpha * 255).astype(np.uint8)
    for piece in render.pieces:
        piece.pending.append((x0, y0, x1 - x0, y1 - y0))


def changes_since(layer, revision: int):
    """Змінені прямокутники шару після revision; None — невідомо (оновити все)."""
    if layer.revision == revision:
        return []
    log = layer.__dict__.get("_touch_log")
    if not log or log[0][0] > revision + 1:
        return None
    rects = [rect for rev, rect in log if rev > revision]
    if any(r is None for r in rects):
        return None
    return rects


def update_render(owner, key: tuple, sources: list, shape_full_of, shape_of, clip_of,
                  style, light, width: int, height: int, extra: int = 0) -> StyleRender:
    """Намалювати чи оновити ефекти owner (шару або групи).

    key        — усе, від чого залежать ефекти, крім змін пікселів «на місці»;
    sources    — шари, зміни яких «на місці» впливають на форму (сам шар або вміст групи);
    shape_full_of() — уся форма (uint8 чи float) — лише щоб знайти межі вмісту;
    extra      — на скільки ще розширити змінене місце (розтушовка маски)."""
    cache = owner.__dict__.get("_style_render")
    if cache is not None and cache.key == key:
        render = cache
        with render.lock:
            rects = []
            full = False
            for layer in sources:
                changed = changes_since(layer, render.seen.get(id(layer), -1))
                render.seen[id(layer)] = layer.revision
                if changed is None:
                    full = True
                    break
                rects.extend(changed)
            if not full and rects and needs_frame(style):
                # Межі шару змінилися — градієнт «Вирівняти по шару» зсувається весь
                full = _frame_of(shape_full_of) != render.frame
            if full:
                _full_paint(render, shape_full_of, shape_of, clip_of, style, light)
            elif rects:
                reach = style.reach() + 2 + extra
                for x, y, w, h in rects:
                    _paint(render, shape_of, clip_of, style, light,
                           (x - reach, y - reach, x + w + reach, y + h + reach))
        return render
    render = StyleRender(key, width, height)
    render.pieces = [Piece(info, width, height) for info in pieces_info(style)]
    render.seen = {id(layer): layer.revision for layer in sources}
    _full_paint(render, shape_full_of, shape_of, clip_of, style, light)
    owner.__dict__["_style_render"] = render
    return render


def _frame_of(shape_full_of):
    box = _bbox(shape_full_of())
    if box is None:
        return None
    x0, y0, x1, y1 = box
    return (x0, y0, x1 - x0, y1 - y0)


def _full_paint(render, shape_full_of, shape_of, clip_of, style, light) -> None:
    if needs_frame(style):
        render.frame = _frame_of(shape_full_of)
    for piece in render.pieces:
        piece.alpha[...] = 0
        piece.pending.append(None)
    if not render.pieces:
        return
    if not style.transparency_shapes:
        box = (0, 0, render.width, render.height)
    else:
        box = _bbox(shape_full_of())
        if box is None:
            return   # порожній шар: ефектам нема з чого малюватися
    reach = style.reach() + 2
    x0, y0, x1, y1 = box
    _paint(render, shape_of, clip_of, style, light,
           (x0 - reach, y0 - reach, x1 + reach, y1 + reach))


def layer_shape_functions(layer, mask, use_mask: bool, transparency_shapes: bool):
    """shape_of / clip_of для звичайного шару: прозорість × маска (якщо вона формує ефекти)."""
    pixels = layer.pixels

    def shape_of(x0, y0, x1, y1):
        a = pixels[y0:y1, x0:x1, 3].astype(np.float32)
        if use_mask and mask is not None:
            a *= mask[y0:y1, x0:x1]
            a *= np.float32(1 / (255 * 255))
        else:
            a *= np.float32(1 / 255)
        return a

    if transparency_shapes:
        clip_of = shape_of
    else:
        def clip_of(x0, y0, x1, y1):
            return np.ones((y1 - y0, x1 - x0), np.float32)

    def shape_full():
        return pixels[..., 3]

    return shape_full, shape_of, clip_of


def default_light(doc) -> tuple[float, float]:
    if doc is None:
        return (GLOBAL_ANGLE, GLOBAL_ALTITUDE)
    return (getattr(doc, "global_angle", GLOBAL_ANGLE),
            getattr(doc, "global_altitude", GLOBAL_ALTITUDE))


def pixels_ref(layer):
    return weakref.ref(layer.pixels)
