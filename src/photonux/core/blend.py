"""Режими накладання шарів.

Формули — зі специфікації W3C Compositing and Blending Level 1; вони
відповідають поведінці режимів у CS5. Усі функції працюють з масивами
float32 у діапазоні 0..1 (висота × ширина × 3): b — нижнє зображення
(основа), s — шар, що накладається (джерело).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from photonux.core.i18n import QT_TRANSLATE_NOOP

# Повний список режимів у порядку CS5 (порожній ключ — роздільник у списку).
# Назви перекладаються в контексті "BlendModes".
BLEND_MODES: list[tuple[str, str]] = [
    ("normal", QT_TRANSLATE_NOOP("BlendModes", "Normal")),
    ("dissolve", QT_TRANSLATE_NOOP("BlendModes", "Dissolve")),
    ("", ""),
    ("darken", QT_TRANSLATE_NOOP("BlendModes", "Darken")),
    ("multiply", QT_TRANSLATE_NOOP("BlendModes", "Multiply")),
    ("color_burn", QT_TRANSLATE_NOOP("BlendModes", "Color Burn")),
    ("linear_burn", QT_TRANSLATE_NOOP("BlendModes", "Linear Burn")),
    ("darker_color", QT_TRANSLATE_NOOP("BlendModes", "Darker Color")),
    ("", ""),
    ("lighten", QT_TRANSLATE_NOOP("BlendModes", "Lighten")),
    ("screen", QT_TRANSLATE_NOOP("BlendModes", "Screen")),
    ("color_dodge", QT_TRANSLATE_NOOP("BlendModes", "Color Dodge")),
    ("linear_dodge", QT_TRANSLATE_NOOP("BlendModes", "Linear Dodge (Add)")),
    ("lighter_color", QT_TRANSLATE_NOOP("BlendModes", "Lighter Color")),
    ("", ""),
    ("overlay", QT_TRANSLATE_NOOP("BlendModes", "Overlay")),
    ("soft_light", QT_TRANSLATE_NOOP("BlendModes", "Soft Light")),
    ("hard_light", QT_TRANSLATE_NOOP("BlendModes", "Hard Light")),
    ("vivid_light", QT_TRANSLATE_NOOP("BlendModes", "Vivid Light")),
    ("linear_light", QT_TRANSLATE_NOOP("BlendModes", "Linear Light")),
    ("pin_light", QT_TRANSLATE_NOOP("BlendModes", "Pin Light")),
    ("hard_mix", QT_TRANSLATE_NOOP("BlendModes", "Hard Mix")),
    ("", ""),
    ("difference", QT_TRANSLATE_NOOP("BlendModes", "Difference")),
    ("exclusion", QT_TRANSLATE_NOOP("BlendModes", "Exclusion")),
    ("subtract", QT_TRANSLATE_NOOP("BlendModes", "Subtract")),
    ("divide", QT_TRANSLATE_NOOP("BlendModes", "Divide")),
    ("", ""),
    ("hue", QT_TRANSLATE_NOOP("BlendModes", "Hue")),
    ("saturation", QT_TRANSLATE_NOOP("BlendModes", "Saturation")),
    ("color", QT_TRANSLATE_NOOP("BlendModes", "Color")),
    ("luminosity", QT_TRANSLATE_NOOP("BlendModes", "Luminosity")),
]

# Режим лише для груп шарів (перший у списку, коли вибрано групу), як у CS5
GROUP_MODES: list[tuple[str, str]] = [
    ("pass_through", QT_TRANSLATE_NOOP("BlendModes", "Pass Through")),
]

# Режими лише для інструментів малювання (у списку після «Розчинення»)
PAINT_ONLY_MODES: list[tuple[str, str]] = [
    ("behind", QT_TRANSLATE_NOOP("BlendModes", "Behind")),
    ("clear", QT_TRANSLATE_NOOP("BlendModes", "Clear")),
]


def _soft_light(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    d = np.where(b <= 0.25, ((16 * b - 12) * b + 4) * b, np.sqrt(b))
    return np.where(s <= 0.5, b - (1 - 2 * s) * b * (1 - b), b + (2 * s - 1) * (d - b))


def _hard_light(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    return np.where(s <= 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s))


def _color_dodge(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.minimum(1.0, b / (1 - s))
    return np.where(b == 0, 0.0, np.where(s >= 1, 1.0, r))


def _color_burn(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        r = 1 - np.minimum(1.0, (1 - b) / s)
    return np.where(b >= 1, 1.0, np.where(s <= 0, 0.0, r))


def _lum(c: np.ndarray) -> np.ndarray:
    return 0.3 * c[..., 0:1] + 0.59 * c[..., 1:2] + 0.11 * c[..., 2:3]


def _set_lum(c: np.ndarray, lum: np.ndarray) -> np.ndarray:
    """Змінити яскравість кольору, не змінюючи відтінку (з обрізанням до 0..1)."""
    c = c + (lum - _lum(c))
    l = _lum(c)
    n = c.min(axis=-1, keepdims=True)
    x = c.max(axis=-1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        low = np.where(n < 0, l + (c - l) * l / (l - n), c)
        c = np.where(x > 1, l + (low - l) * (1 - l) / (x - l), low)
    return np.nan_to_num(c, nan=0.0)


def _sat(c: np.ndarray) -> np.ndarray:
    return c.max(axis=-1, keepdims=True) - c.min(axis=-1, keepdims=True)


def _set_sat(c: np.ndarray, sat: np.ndarray) -> np.ndarray:
    """Задати насиченість (max − min) кольору, зберігши порядок каналів (W3C SetSat)."""
    low = c.min(axis=-1, keepdims=True)
    spread = c.max(axis=-1, keepdims=True) - low
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(spread > 0, (c - low) * sat / spread, 0.0)
    return out


def _vivid_light(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    """«Яскраве світло»: затемнення основи до 0.5 і освітлення понад 0.5."""
    return np.where(s <= 0.5, _color_burn(b, 2 * s), _color_dodge(b, 2 * s - 1))


def _divide(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.minimum(1.0, b / s)
    return np.where(s <= 0, np.where(b > 0, 1.0, 0.0), r)


def _darker_color(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    """«Темніший колір»: увесь колір того, у кого менша яскравість."""
    return np.where(_lum(s) < _lum(b), s, b)


def _lighter_color(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    return np.where(_lum(s) > _lum(b), s, b)


_FUNCTIONS = {
    "normal": lambda b, s: s,
    # «Розчинення» змінює прозорість, а не колір (див. composite_over)
    "dissolve": lambda b, s: s,
    "linear_burn": lambda b, s: np.clip(b + s - 1, 0, 1),
    "darker_color": _darker_color,
    "linear_dodge": lambda b, s: np.minimum(1.0, b + s),
    "lighter_color": _lighter_color,
    "vivid_light": _vivid_light,
    "linear_light": lambda b, s: np.clip(b + 2 * s - 1, 0, 1),
    "pin_light": lambda b, s: np.where(s <= 0.5, np.minimum(b, 2 * s),
                                       np.maximum(b, 2 * s - 1)),
    "hard_mix": lambda b, s: np.where(b + s >= 1, 1.0, 0.0),
    "exclusion": lambda b, s: b + s - 2 * b * s,
    "subtract": lambda b, s: np.maximum(0.0, b - s),
    "divide": _divide,
    "hue": lambda b, s: _set_lum(_set_sat(s, _sat(b)), _lum(b)),
    "saturation": lambda b, s: _set_lum(_set_sat(b, _sat(s)), _lum(b)),
    "color": lambda b, s: _set_lum(s, _lum(b)),
    "darken": np.minimum,
    "multiply": lambda b, s: b * s,
    "color_burn": _color_burn,
    "lighten": np.maximum,
    "screen": lambda b, s: b + s - b * s,
    "color_dodge": _color_dodge,
    "overlay": lambda b, s: _hard_light(s, b),  # «перекриття» = жорстке світло з переставленими шарами
    "soft_light": _soft_light,
    "hard_light": _hard_light,
    "difference": lambda b, s: np.abs(b - s),
    "luminosity": lambda b, s: _set_lum(b, _lum(s)),
}

# Режими, які вже працюють, у порядку CS5 (з етапу 11 — усі 27)
IMPLEMENTED: list[str] = [key for key, _ in BLEND_MODES if key in _FUNCTIONS]


def blend_rgb(mode: str, b: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Результат змішування кольорів B(b, s) без урахування прозорості.

    Режим, якого ще немає (може прийти з PSD), показуємо як «Звичайний»."""
    function = _FUNCTIONS.get(mode)
    if function is None:
        return s.astype(np.float32, copy=False)
    return function(b, s).astype(np.float32, copy=False)


def position_noise(y0: int, x0: int, h: int, w: int, seed: int = 0) -> np.ndarray:
    """Шум 0…1 (float32, h × w), що залежить лише від місця пікселя на полотні.

    Той самий піксель завжди отримує те саме значення, хоч би якими шматками
    зводили зображення, — тож «Розчинення» і шум ефектів не «мерехтять»."""
    # Ефекти виходять за межі полотна — координати бувають від'ємні: беремо їх
    # за модулем 2³², щоб не було переповнення
    ys = np.arange(y0, y0 + h, dtype=np.int64).astype(np.uint32)
    xs = np.arange(x0, x0 + w, dtype=np.int64).astype(np.uint32)
    ys = (ys * np.uint32(0x9E3779B1))[:, None]
    xs = (xs * np.uint32(0x85EBCA77))[None, :]
    v = ys ^ xs ^ np.uint32((seed * 0x27D4EB2F) & 0xFFFFFFFF)
    v ^= v >> np.uint32(15)
    v *= np.uint32(0x2C1B3C6D)
    v ^= v >> np.uint32(12)
    v *= np.uint32(0x297A2D39)
    v ^= v >> np.uint32(15)
    return (v >> np.uint32(8)).astype(np.float32) * np.float32(1 / (1 << 24))


def dissolve_alpha(src_a, noise: np.ndarray | None, shape) -> np.ndarray:
    """«Розчинення», як у CS5: кожен піксель або повністю видно, або немає.
    Імовірність, що піксель видно, дорівнює його прозорості.

    noise — шум 0..1 тієї самої форми (висота × ширина × 1), прив'язаний до
    місця на полотні (core.compositor), щоб візерунок не «мерехтів»; None —
    шум з фіксованим зерном."""
    if noise is None:
        noise = np.random.default_rng(0).random((*shape[:-1], 1), dtype=np.float32)
    return (noise < src_a).astype(np.float32)


def composite_over(dst_rgb: np.ndarray, dst_a: np.ndarray,
                   src_rgb: np.ndarray, src_a: np.ndarray, mode: str,
                   noise: np.ndarray | None = None) -> None:
    """Накласти шар на основу на місці (змінює dst_rgb і dst_a).

    Кольори не помножені на прозорість; src_a уже враховує непрозорість шару.
    co = cs·as·(1−ab) + cb·ab·(1−as) + as·ab·B(cb, cs);  ao = as + ab·(1−as)
    noise — шум для «Розчинення» (див. dissolve_alpha).
    """
    if mode == "dissolve":
        src_a = dissolve_alpha(src_a, noise, dst_rgb.shape)
        mode = "normal"
    if mode == "normal":
        mixed = src_rgb
    else:
        # (1−ab)·cs + ab·B(cb, cs): над прозорою основою режим діє як «Звичайний»
        mixed = blend_rgb(mode, dst_rgb, src_rgb) - src_rgb
        mixed *= dst_a
        mixed += src_rgb
    keep = dst_a * (1 - src_a)          # частка основи, що просвічує
    out_a = src_a + keep
    rgb = mixed * src_a
    rgb += dst_rgb * keep
    np.divide(rgb, out_a, out=dst_rgb, where=out_a > 0)
    dst_rgb[np.broadcast_to(out_a <= 0, dst_rgb.shape)] = 0.0
    np.copyto(dst_a, out_a)


def _adjust_over(rgb: np.ndarray, adjustment, opacity: float, mode: str,
                 mask: np.ndarray | None) -> None:
    """Коригувальний шар (етап 8): змінює кольори зведеного під ним, прозорість та сама.
    Сила дії — непрозорість × маска, режим накладання — між старим і новим кольором."""
    if mask is not None and not mask.any():
        return
    new = adjustment.adjust_rgb(rgb)
    if mode != "normal":
        new = blend_rgb(mode, rgb, new)
    new -= rgb
    if mask is None:
        new *= np.float32(opacity)
    else:
        new *= mask[..., None].astype(np.float32) * np.float32(opacity / 255)
    rgb += new


@dataclass
class GroupSource:
    """Група шарів у зведенні: children — її джерела (знизу вгору).

    mode "pass_through" («Пропускати») — шари групи накладаються на все під нею,
    ніби групи немає, а непрозорість і маска групи діють на результат. Інший
    режим — вміст групи спершу зводиться окремо й накладається одним шаром.
    """
    children: list
    opacity: float
    mode: str
    mask: np.ndarray | None = None
    noise: np.ndarray | None = None


@dataclass
class ClipSource:
    """Обтравлювальна маска: base — джерело основи, clipped — джерела над нею.

    Як у CS5: обтравлені шари видно лише там, де непрозора основа, а
    непрозорість і режим основи діють на всю обтравлену групу."""
    base: tuple
    clipped: list


def _alpha_of(opacity: float, mask: np.ndarray | None, a8: np.ndarray | None = None):
    """Прозорість джерела (висота × ширина × 1, 0..1): a8 × маска × непрозорість."""
    if a8 is None:
        if mask is None:
            return np.float32(opacity)
        out = mask[..., None].astype(np.float32)
        out *= np.float32(opacity / 255)
        return out
    out = a8.astype(np.float32)
    if mask is None:
        out *= np.float32(opacity / 255)
    else:
        out *= mask[..., None]
        out *= np.float32(opacity / (255 * 255))
    return out


def _leaf_over(rgb: np.ndarray, alpha: np.ndarray, source) -> None:
    """Накласти одне джерело (шар або корекцію) на основу rgb/alpha на місці."""
    pixels, opacity, mode = source[:3]
    mask = source[3] if len(source) > 3 else None
    if not isinstance(pixels, np.ndarray):
        _adjust_over(rgb, pixels, opacity, mode, mask)
        return
    a8 = pixels[..., 3:4]
    if not a8.any() or (mask is not None and not mask.any()):
        return  # порожній (або повністю прихований маскою) шматок нічого не змінює
    src_rgb = pixels[..., :3].astype(np.float32)
    src_rgb *= 1 / 255
    noise = source[4] if len(source) > 4 else None
    composite_over(rgb, alpha, src_rgb, _alpha_of(opacity, mask, a8), mode, noise)


def _atop_arrays(rgb: np.ndarray, alpha: np.ndarray, src_rgb: np.ndarray, src_a,
                 mode: str, noise=None) -> None:
    """Накласти кольори «зверху»: прозорість основи не змінюється (обтравлення)."""
    if mode == "dissolve":
        src_a = dissolve_alpha(src_a, noise, rgb.shape)
        mode = "normal"
    if mode == "normal":
        mixed = src_rgb.copy()
    else:
        mixed = blend_rgb(mode, rgb, src_rgb) - src_rgb
        mixed *= alpha
        mixed += src_rgb
    mixed -= rgb
    mixed *= src_a
    rgb += mixed


def _leaf_atop(rgb: np.ndarray, alpha: np.ndarray, source) -> None:
    """Обтравлене джерело: змінює кольори, але не прозорість основи (накладання «зверху»)."""
    if isinstance(source, StyledSource):
        # Обтравлений шар зі стилем: шар з ефектами окремо, потім «зверху»
        sub_rgb = np.zeros_like(rgb)
        sub_a = np.zeros_like(alpha)
        _styled_over(sub_rgb, sub_a, source.isolated())
        if sub_a.any():
            _atop_arrays(rgb, alpha, sub_rgb, sub_a, source.mode, source.noise)
        return
    pixels, opacity, mode = source[:3]
    mask = source[3] if len(source) > 3 else None
    if not isinstance(pixels, np.ndarray):
        _adjust_over(rgb, pixels, opacity, mode, mask)
        return
    a8 = pixels[..., 3:4]
    if not a8.any() or (mask is not None and not mask.any()):
        return
    src_rgb = pixels[..., :3].astype(np.float32)
    src_rgb *= 1 / 255
    noise = source[4] if len(source) > 4 else None
    _atop_arrays(rgb, alpha, src_rgb, _alpha_of(opacity, mask, a8), mode, noise)


def _group_over(rgb: np.ndarray, alpha: np.ndarray, group: GroupSource) -> None:
    if group.mode == "pass_through":
        if group.opacity >= 1.0 and group.mask is None:
            _blend_into(rgb, alpha, group.children, (rgb.copy(), alpha.copy()))
            return
        old_rgb, old_a = rgb.copy(), alpha.copy()
        _blend_into(rgb, alpha, group.children, (old_rgb, old_a))
        # Непрозорість і маска групи: суміш «без групи» і «з групою»
        # (у кольорах, помножених на прозорість)
        k = _alpha_of(group.opacity, group.mask)
        new_p = rgb * alpha
        old_p = old_rgb * old_a
        out_a = old_a + (alpha - old_a) * k
        out_p = old_p + (new_p - old_p) * k
        np.divide(out_p, out_a, out=rgb, where=out_a > 0)
        rgb[np.broadcast_to(out_a <= 0, rgb.shape)] = 0.0
        np.copyto(alpha, out_a)
        return
    sub_rgb = np.zeros_like(rgb)
    sub_a = np.zeros_like(alpha)
    _blend_into(sub_rgb, sub_a, group.children, (np.zeros_like(rgb), np.zeros_like(alpha)))
    if not sub_a.any():
        return
    sub_a *= _alpha_of(group.opacity, group.mask)
    composite_over(rgb, alpha, sub_rgb, sub_a, group.mode, group.noise)


def _clip_over(rgb: np.ndarray, alpha: np.ndarray, clip: ClipSource) -> None:
    pixels, opacity, mode = clip.base[:3]
    mask = clip.base[3] if len(clip.base) > 3 else None
    sub_rgb = np.zeros_like(rgb)
    sub_a = np.zeros_like(alpha)
    _leaf_over(sub_rgb, sub_a, (pixels, 1.0, "normal", mask))
    if not sub_a.any():
        return
    for source in clip.clipped:
        _leaf_atop(sub_rgb, sub_a, source)
    sub_a *= np.float32(opacity)
    composite_over(rgb, alpha, sub_rgb, sub_a, mode, clip.base[4] if len(clip.base) > 4 else None)


# --- стилі шару (етап 11) -------------------------------------------------------------

@dataclass
class StyledSource:
    """Шар (чи група) зі стилем у зведенні.

    content  — вміст: джерело-шар (пікселі, 1, "normal", маска) або GroupSource
               (вміст групи, зведений окремо);
    pieces   — намальовані ефекти: (місце, прозорість uint8, колір, режим, непрозорість),
               місце — "under" (під шаром), "inner" (над вмістом), "over" (над усім);
    final_mask — маска, що ховає весь результат («Маска шару приховує ефекти»);
    knockout — "none" / "shallow" / "deep"; knock_deep — шматок шару «Фон» (uint8)
               або None (прозоро): що видно крізь «Глибокий» нокаут;
    channels — «Канали» R, G, B; blend_if — повзунки «Накладати, якщо» (лише змінені);
    clipped  — обтравлені до цього шару джерела.
    """
    content: object
    opacity: float
    fill: float
    mode: str
    pieces: list = field(default_factory=list)
    final_mask: np.ndarray | None = None
    knockout: str = "none"
    knock_deep: np.ndarray | None = None
    channels: tuple = (True, True, True)
    blend_if: dict | None = None
    blend_interior: bool = False
    clipped: list = field(default_factory=list)
    noise: np.ndarray | None = None

    def isolated(self) -> "StyledSource":
        """Те саме джерело, накладене «Звичайним» (режим застосує той, хто викликає)."""
        out = StyledSource(**{f: getattr(self, f) for f in self.__dataclass_fields__})
        out.mode = "normal"
        out.knockout = "none"
        return out


def _content_of(content, shape) -> tuple[np.ndarray, np.ndarray]:
    """Кольори (float32 0…1) і прозорість вмісту шару зі стилем."""
    if isinstance(content, GroupSource):
        c_rgb = np.zeros(shape, np.float32)
        c_a = np.zeros(shape[:2] + (1,), np.float32)
        _blend_into(c_rgb, c_a, content.children)
        if content.mask is not None:
            c_a *= content.mask[..., None].astype(np.float32) * np.float32(1 / 255)
        return c_rgb, c_a
    pixels = content[0]
    mask = content[3] if len(content) > 3 else None
    c_rgb = pixels[..., :3].astype(np.float32)
    c_rgb *= 1 / 255
    return c_rgb, _alpha_of(1.0, mask, pixels[..., 3:4])


def _piece_over(rgb, alpha, piece, weight=None, atop: bool = False,
                dense: bool = False) -> None:
    _place, a8, color, mode, opacity = piece
    if a8.ndim == 3:
        # Шматок з градієнтом: свій колір у кожному пікселі (RGBA uint8)
        color = a8[..., :3]
        a8 = a8[..., 3]
    if dense:
        a = a8[..., None].astype(np.float32) * np.float32(opacity / 255)
        if weight is not None:
            a *= weight
        src = np.empty(rgb.shape, np.float32)
        src[...] = np.asarray(color, np.float32) / 255
        if atop:
            _atop_arrays(rgb, alpha, src, a, mode)
        else:
            composite_over(rgb, alpha, src, a, mode)
        return
    where = a8 > 0
    count = int(np.count_nonzero(where))
    if count == 0:
        return
    if count < where.size // 3 and mode != "dissolve":
        # Ефект займає малу частину шматка (обведення, тінь біля краю): рахуємо лише
        # ці пікселі — на фото 24 Мп це в рази швидше
        sub_rgb = rgb[where]
        sub_a = alpha[where]
        sub_w = None if weight is None or not isinstance(weight, np.ndarray) \
            else weight[where]
        sub_color = color[where] if isinstance(color, np.ndarray) else color
        _piece_over(sub_rgb, sub_a, (_place, a8[where], sub_color, mode, opacity),
                    sub_w if weight is not None else None, atop, dense=True)
        rgb[where] = sub_rgb
        alpha[where] = sub_a
        return
    a = a8[..., None].astype(np.float32)
    a *= np.float32(opacity / 255)
    if weight is not None:
        a *= weight
    src = np.broadcast_to(np.asarray(color, np.float32) / 255, rgb.shape)
    if atop:
        _atop_arrays(rgb, alpha, np.ascontiguousarray(src), a, mode)
    else:
        composite_over(rgb, alpha, np.ascontiguousarray(src), a, mode)


def _gray(c: np.ndarray) -> np.ndarray:
    return 0.3 * c[..., 0:1] + 0.59 * c[..., 1:2] + 0.11 * c[..., 2:3]


def _blend_if_ramp(v: np.ndarray, values) -> np.ndarray:
    """Вага 0…1 повзунка «Накладати, якщо»: (чорний лів., чорний прав., білий лів., білий прав.)."""
    b0, b1, w0, w1 = (x / 255 for x in values)
    up = np.where(v < b0, 0.0, np.where(v >= b1, 1.0, (v - b0) / max(1e-6, b1 - b0)))
    down = np.where(v > w1, 0.0, np.where(v <= w0, 1.0, (w1 - v) / max(1e-6, w1 - w0)))
    return (up * down).astype(np.float32)


def blend_if_weight(blend_if: dict, this_rgb: np.ndarray, under_rgb: np.ndarray):
    """Сила шару за повзунками «Накладати, якщо» (усі канали разом, як у CS5)."""
    weight = None
    for channel, sliders in blend_if.items():
        index = {"red": 0, "green": 1, "blue": 2}.get(channel)
        for name, rgb in (("this", this_rgb), ("under", under_rgb)):
            values = sliders[name]
            if tuple(values) == (0, 0, 255, 255):
                continue
            v = _gray(rgb) if index is None else rgb[..., index:index + 1]
            w = _blend_if_ramp(v, values)
            weight = w if weight is None else weight * w
    return weight


def _mix_back(rgb, alpha, old_rgb, old_a, k) -> None:
    """Змішати результат із тим, що було до шару (непрозорість групи, маска)."""
    new_p = rgb * alpha
    old_p = old_rgb * old_a
    out_a = old_a + (alpha - old_a) * k
    out_p = old_p + (new_p - old_p) * k
    np.divide(out_p, out_a, out=rgb, where=out_a > 0)
    rgb[np.broadcast_to(out_a <= 0, rgb.shape)] = 0.0
    np.copyto(alpha, out_a)


def _styled_over(rgb: np.ndarray, alpha: np.ndarray, src: StyledSource,
                 knock_shallow=None) -> None:
    """Накласти шар зі стилем: ефекти під шаром, вміст із «Заливкою», ефекти над ним."""
    old_rgb, old_a = rgb.copy(), alpha.copy()
    c_rgb, c_a = _content_of(src.content, rgb.shape)
    if not isinstance(c_a, np.ndarray):
        c_a = np.broadcast_to(np.float32(c_a), alpha.shape).copy()
    for piece in src.pieces:
        if piece[0] == "under":
            _piece_over(rgb, alpha, piece)
    weight = None
    if src.blend_if:
        weight = blend_if_weight(src.blend_if, c_rgb, rgb)
    if src.knockout != "none":
        if src.knockout == "shallow" and knock_shallow is not None:
            k_rgb, k_a = knock_shallow
        elif src.knock_deep is not None:
            k_rgb = src.knock_deep[..., :3].astype(np.float32) / 255
            k_a = src.knock_deep[..., 3:4].astype(np.float32) / 255
        else:
            k_rgb = np.zeros_like(rgb)
            k_a = np.zeros_like(alpha)
        # Там, де шар, видно не те, що під ним, а «дно» (фон або початок групи)
        _mix_back(rgb, alpha, k_rgb, k_a, 1 - c_a)
    inner = [p for p in src.pieces if p[0] == "inner"]
    fill = np.float32(src.fill)
    if src.blend_interior or src.clipped:
        sub_rgb = c_rgb.copy()
        sub_a = c_a.copy()
        if not src.blend_interior:
            sub_a *= fill
        for source in src.clipped:
            _leaf_atop(sub_rgb, sub_a, source)
        for piece in inner:
            _piece_over(sub_rgb, sub_a, piece)
        if src.blend_interior:
            sub_a *= fill
        if weight is not None:
            sub_a *= weight
        composite_over(rgb, alpha, sub_rgb, sub_a, src.mode, src.noise)
    else:
        content_a = c_a * fill
        if weight is not None:
            content_a *= weight
        composite_over(rgb, alpha, c_rgb, content_a, src.mode, src.noise)
        for piece in inner:
            _piece_over(rgb, alpha, piece, weight)
    for piece in src.pieces:
        if piece[0] == "over":
            _piece_over(rgb, alpha, piece)
    k = None
    if src.final_mask is not None:
        k = src.final_mask[..., None].astype(np.float32) * np.float32(src.opacity / 255)
    elif src.opacity < 1.0:
        k = np.float32(src.opacity)
    if k is not None:
        _mix_back(rgb, alpha, old_rgb, old_a, k)
    if not all(src.channels):
        for c, keep in enumerate(src.channels):
            if not keep:
                rgb[..., c] = old_rgb[..., c]


def _blend_into(rgb: np.ndarray, alpha: np.ndarray, sources, knock_shallow=None) -> None:
    for source in sources:
        if isinstance(source, StyledSource):
            _styled_over(rgb, alpha, source, knock_shallow)
        elif isinstance(source, GroupSource):
            _group_over(rgb, alpha, source)
        elif isinstance(source, ClipSource):
            _clip_over(rgb, alpha, source)
        else:
            _leaf_over(rgb, alpha, source)


def blend_stack(sources, base: np.ndarray | None, shape: tuple[int, int]) -> np.ndarray:
    """Звести шматок: sources — список (пікселі uint8 RGBA, непрозорість, режим[, маска]),
    base — уже зведена основа (uint8 RGBA) або None (прозоро). Результат — uint8 RGBA.

    Замість пікселів може бути корекція (core.adjust_layer.Adjustment) — коригувальний шар.
    Маска — шматок маски шару (uint8, висота × ширина) або None: прозорість шару
    множиться на маску / 255. Джерелом може бути й група (GroupSource) чи
    обтравлювальна маска (ClipSource)."""
    h, w = shape
    if base is None and len(sources) == 1 and isinstance(sources[0], tuple) \
            and isinstance(sources[0][0], np.ndarray) and sources[0][2] != "dissolve":
        pixels, opacity = sources[0][:2]
        mask = sources[0][3] if len(sources[0]) > 3 else None
        if opacity >= 1.0 and mask is None:
            # Один шар над прозорим тлом: зведення — самі пікселі (режим тут не діє)
            out = pixels.copy()
            out[out[..., 3] == 0] = 0
            return out
    if base is None:
        rgb = np.zeros((h, w, 3), np.float32)
        alpha = np.zeros((h, w, 1), np.float32)
    else:
        rgb = base[..., :3].astype(np.float32)
        rgb *= 1 / 255
        alpha = base[..., 3:4].astype(np.float32)
        alpha *= 1 / 255
    _blend_into(rgb, alpha, sources)
    out = np.empty((h, w, 4), np.uint8)
    rgb *= 255
    alpha *= 255
    np.rint(rgb, out=rgb)
    np.rint(alpha, out=alpha)
    out[..., :3] = np.clip(rgb, 0, 255)
    out[..., 3:4] = np.clip(alpha, 0, 255)
    return out
