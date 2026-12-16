"""Коригувальні шари в PSD (етап 8б).

У PSD коригувальний шар — запис шару без пікселів (прямокутник 0×0, канали
без даних) з маскою і додатковим блоком параметрів. Формати блоків — з
відкритої специфікації PSD (вони ж — формати файлів наборів CS5):

- «Яскравість/контраст»: `brit` (старий алгоритм) і дескриптор `CgEd`;
- «Рівні»: `levl` (як `.alv`);
- «Криві»: `curv` (як `.acv`, але лише змінені канали);
- «Відтінок/насиченість»: `hue2`;
- «Інверсія»: `nvrt` (без даних);
- «Карта градієнта» (етап 12а): `grdm`.

Читання бере вже розібрані psd-tools блоки, запис — власний код (як і весь
запис PSD у Photonux).
"""

from __future__ import annotations

import struct

import numpy as np
from psd_tools.constants import Tag

from photonux.core import adjust as aj
from photonux.core import gradient as gr
from photonux.core import adjust_layer as al
from photonux.core import hue_sat as hs
from photonux.core.gradient_map import GradientMap

# Канали в PSD: 0 — зведена крива (RGB), 1, 2, 3 — R, G, B
_CHANNEL_KEYS = aj.CHANNELS            # ("rgb", "r", "g", "b")
LEVELS_RECORDS = 29                    # обов'язкові записи «Рівнів»
LEVELS_TOTAL = 62                      # усього записів, як пише Photoshop (блок "Lvls")
MEANS = 127                            # поле «means» яскравості/контрасту (завжди 127)


# === читання ===========================================================================

def read(tagged_blocks) -> al.Adjustment | None:
    """Корекція з блоків шару PSD; None — вид, якого Photonux ще не має."""
    def data(tag):
        return tagged_blocks.get_data(tag)

    if data(Tag.CURVES) is not None:
        return al.Adjustment(al.CURVES, _read_curves(data(Tag.CURVES)))
    if data(Tag.LEVELS) is not None:
        return al.Adjustment(al.LEVELS, _read_levels(data(Tag.LEVELS)))
    hue = data(Tag.HUE_SATURATION_V4)
    if hue is None:
        hue = data(Tag.HUE_SATURATION)
    if hue is not None:
        return al.Adjustment(al.HUE_SATURATION, _read_hue_saturation(hue))
    if data(Tag.CONTENT_GENERATOR_EXTRA_DATA) is not None or \
            data(Tag.BRIGHTNESS_AND_CONTRAST) is not None:
        return al.Adjustment(al.BRIGHTNESS_CONTRAST, _read_brightness(
            data(Tag.BRIGHTNESS_AND_CONTRAST), data(Tag.CONTENT_GENERATOR_EXTRA_DATA)))
    if Tag.INVERT in tagged_blocks:
        return al.Adjustment(al.INVERT, None)
    if data(Tag.GRADIENT_MAP) is not None:
        return al.Adjustment(al.GRADIENT_MAP, _read_gradient_map(data(Tag.GRADIENT_MAP)))
    return None


# Модель кольору шумового градієнта в «grdm». 3 (RGB) видно у файлах Photoshop;
# 4 і 6 — припущення за порядком у дескрипторі, звіримо з CS5 (psd-test/gradient-check/)
_GRDM_MODELS = {3: gr.MODEL_RGB, 4: gr.MODEL_HSB, 6: gr.MODEL_LAB}
_GRDM_MODELS_TO = {v: k for k, v in _GRDM_MODELS.items()}


def _read_gradient_map(block) -> GradientMap:
    """Блок «grdm»: точки (положення 0…4096, середня точка 0…100, колір 16 біт,
    непрозорість 0…255), «Гладкість» 0…4096; шумовий — зерно, «Шорсткість» 0…4096,
    межі каналів 0…32768."""
    name = str(block.name or "").rstrip("\x00")
    if int(block.mode) == 1:
        noise = gr.NoiseSettings(
            roughness=min(1.0, int(block.roughness) / 4096),
            model=_GRDM_MODELS.get(int(block.color_model), gr.MODEL_RGB),
            minimum=tuple(int(round(v / 327.68)) for v in (list(block.minimum_color) + [0] * 4)[:4]),
            maximum=tuple(int(round(v / 327.68)) for v in (list(block.maximum_color) + [32768] * 4)[:4]),
            restrict=bool(block.use_vector_color), transparency=bool(block.show_transparency),
            seed=int(block.random_seed))
        gradient = gr.Gradient(name, gr.NOISE, noise=noise)
    else:
        colors, opacities = [], []
        for stop in block.color_stops:
            rgb = tuple(int(round(c / 257)) for c in list(stop.color)[:3])
            colors.append(gr.ColorStop(stop.location / 4096, rgb))
        for stop in block.transparency_stops:
            opacities.append(gr.OpacityStop(stop.location / 4096, min(1.0, stop.opacity / 255)))
        for stops, raw in ((colors, block.color_stops), (opacities, block.transparency_stops)):
            for i, stop in enumerate(stops):
                stop.midpoint = min(0.95, max(0.05, raw[i].midpoint / 100))
        gradient = gr.Gradient(name, gr.SOLID, min(1.0, int(block.interpolation) / 4096),
                               colors or [gr.ColorStop(0.0, (0, 0, 0)),
                                          gr.ColorStop(1.0, (255, 255, 255))],
                               opacities or [gr.OpacityStop(0.0, 1.0), gr.OpacityStop(1.0, 1.0)])
    return GradientMap(gradient, bool(block.is_dithered), bool(block.is_reversed))


def _read_curves(block) -> aj.Curves:
    curves = aj.Curves()
    if block.extra is not None and len(block.extra):
        items = [(item.channel_id, item.points) for item in block.extra]
    elif block.version == 1:
        ids = [i for i in range(32) if block.count_map >> i & 1]
        # Дані з файлу: записів може бути менше чи більше, ніж бітів у мапі
        items = list(zip(ids, block.data, strict=False))
    else:
        items = list(enumerate(block.data))
    for channel_id, points in items:
        if channel_id >= len(_CHANNEL_KEYS):
            continue  # інші канали (напр. CMYK) пропускаємо
        key = _CHANNEL_KEYS[channel_id]
        if block.is_map:
            curves.pencil[key] = np.array(points, np.float64)
            continue
        pts = sorted({int(x): int(y) for y, x in points}.items())   # у файлі — (вихід, вхід)
        if len(pts) < 2:
            continue
        if len(pts) > aj.MAX_POINTS:
            curves.pencil[key] = np.interp(np.arange(256), [p[0] for p in pts],
                                           [p[1] for p in pts])
        else:
            curves.points[key] = pts
    return curves


def _read_levels(block) -> aj.Levels:
    levels = aj.Levels()
    # Photoshop пише 29 записів і більше, а нам потрібні лише перші чотири
    for key, record in zip(_CHANNEL_KEYS, list(block), strict=False):
        levels.channels[key] = aj.LevelsChannel(
            int(record.input_floor), int(record.input_ceiling), record.gamma / 100.0,
            int(record.output_floor), int(record.output_ceiling))
    return levels


def _read_hue_saturation(block) -> hs.HueSaturation:
    settings = hs.HueSaturation()
    settings.colorize = bool(block.enable)
    hue, sat, light = (int(v) for v in block.colorization)
    settings.colorize_hue, settings.colorize_saturation, settings.colorize_lightness = \
        hue % 360, sat, light
    settings.master = hs.HueAdjust(*(int(v) for v in block.master))
    for i, (bounds, values) in enumerate(list(block.items)[:6]):
        settings.ranges[i] = hs.HueAdjust(*(int(v) for v in values),
                                          range=hs.HueRange(*(int(v) % 360 for v in bounds)))
    return settings


def _read_brightness(legacy, descriptor) -> aj.BrightnessContrast:
    if descriptor is not None:
        def value(key: bytes, default):
            item = descriptor.get(key, default)
            return getattr(item, "value", item)   # psd-tools загортає числа в об'єкти
        return aj.BrightnessContrast(int(value(b"Brgh", 0)), int(value(b"Cntr", 0)),
                                     bool(value(b"useLegacy", False)))
    return aj.BrightnessContrast(int(legacy.brightness), int(legacy.contrast), True)


# === запис =============================================================================

def blocks(adjustment: al.Adjustment) -> list[tuple[bytes, bytes]]:
    """Додаткові блоки шару: [(ключ, дані)] — у тому порядку, що й у Photoshop."""
    s = adjustment.settings
    kind = adjustment.kind
    if kind == al.CURVES:
        return [(b"curv", _curves(s))]
    if kind == al.LEVELS:
        return [(b"levl", _levels(s))]
    if kind == al.HUE_SATURATION:
        return [(b"hue2", _hue_saturation(s))]
    if kind == al.BRIGHTNESS_CONTRAST:
        if s.legacy:
            return [(b"brit", struct.pack(">hhHBx", s.brightness, s.contrast, MEANS, 0))]
        # Новий алгоритм: «brit» нульовий, параметри — у дескрипторі «CgEd»
        return [(b"brit", struct.pack(">hhHBx", 0, 0, 0, 0)), (b"CgEd", _brightness(s))]
    if kind == al.INVERT:
        return [(b"nvrt", b"")]
    if kind == al.GRADIENT_MAP:
        return [(b"grdm", _gradient_map(s))]
    raise ValueError(f"unknown adjustment: {kind}")


def _curves(curves: aj.Curves) -> bytes:
    """Блок «curv»: лише змінені канали (зведена крива — завжди, якщо змін немає)."""
    default = [(0, 0), (255, 255)]
    channels = [i for i, key in enumerate(_CHANNEL_KEYS)
                if curves.pencil.get(key) is not None or curves.points[key] != default]
    if not channels:
        channels = [0]
    as_map = any(curves.pencil.get(_CHANNEL_KEYS[i]) is not None for i in channels)
    bitmap = sum(1 << i for i in channels)
    data = struct.pack(">BHI", int(as_map), 1, bitmap)
    extra = b"Crv " + struct.pack(">HI", 4, len(channels))
    for i in channels:
        key = _CHANNEL_KEYS[i]
        if as_map:
            lut = bytes(curves.lut(key))
            data += lut
            extra += struct.pack(">H", i) + lut
        else:
            pts = curves.points[key]
            body = b"".join(struct.pack(">HH", int(y), int(x)) for x, y in pts)
            data += struct.pack(">H", len(pts)) + body
            extra += struct.pack(">HH", i, len(pts)) + body
    data += extra
    return data + b"\0" * (-len(data) % 4)


def _level_record(ch: aj.LevelsChannel) -> bytes:
    return struct.pack(">5h", ch.in_black, ch.in_white, ch.out_black, ch.out_white,
                       int(round(ch.gamma * 100)))


def _levels(levels: aj.Levels) -> bytes:
    records = [_level_record(levels.channels[key]) for key in _CHANNEL_KEYS]
    records += [_level_record(aj.LevelsChannel())] * (LEVELS_TOTAL - len(records))
    data = struct.pack(">H", 2) + b"".join(records[:LEVELS_RECORDS])
    data += b"Lvls" + struct.pack(">HH", 3, LEVELS_TOTAL) + b"".join(records[LEVELS_RECORDS:])
    return data + b"\0" * (-len(data) % 4)      # Photoshop доповнює до 4 байтів (632)


def _signed_hue(hue: int) -> int:
    """Колірний тон «Тонування» у файлі — від −180 до 180, як пише Photoshop."""
    hue = int(hue) % 360
    return hue - 360 if hue > 180 else hue


def _hue_saturation(s: hs.HueSaturation) -> bytes:
    data = struct.pack(">HBx", 2, int(s.colorize))
    data += struct.pack(">3h", _signed_hue(s.colorize_hue), s.colorize_saturation,
                        s.colorize_lightness)
    data += struct.pack(">3h", s.master.hue, s.master.saturation, s.master.lightness)
    middles = b""
    for i, item in enumerate(s.ranges[:6]):
        r = item.range or hs.default_range(i)
        bounds = [int(round(v)) % 360 for v in (r.a, r.b, r.c, r.d)]
        data += struct.pack(">4h", *bounds)
        data += struct.pack(">3h", item.hue, item.saturation, item.lightness)
        # Photoshop дописує для кожного діапазону (середина повної дії, 100, 50)
        middle = int(round(r.b + ((r.c - r.b) % 360) / 2)) % 360
        middles += struct.pack(">3h", middle, 100, 50)
    return data + middles


def _unicode(text: str) -> bytes:
    data = (text + "\x00").encode("utf-16-be")
    return struct.pack(">I", len(data) // 2) + data


def _gradient_map(m: GradientMap) -> bytes:
    """Блок «grdm» версії 1 (так пише CS5). Точки основного / фонового кольору
    записуються вже кольорами (вони підставлені, коли шар створювали)."""
    g = m.gradient
    data = struct.pack(">H2B", 1, int(m.reverse), int(m.dither))
    data += _unicode(g.name or "Photonux")
    colors = sorted(g.colors, key=lambda s: s.location) if g.kind == gr.SOLID else []
    opacities = sorted(g.opacities, key=lambda s: s.location) if g.kind == gr.SOLID else []
    data += struct.pack(">H", len(colors))
    for stop in colors:
        r, gg, b = (int(c) * 257 for c in stop.color)
        data += struct.pack(">2IH4H2x", int(round(stop.location * 4096)),
                            int(round(stop.midpoint * 100)), 0, r, gg, b, 0)
    data += struct.pack(">H", len(opacities))
    for stop in opacities:
        data += struct.pack(">2IH", int(round(stop.location * 4096)),
                            int(round(stop.midpoint * 100)), int(round(stop.opacity * 255)))
    n = g.noise
    noise = g.kind == gr.NOISE
    data += struct.pack(">4HI2HIH", 2, int(round(g.smoothness * 4096)), 32, int(noise),
                        int(n.seed) & 0xFFFFFFFF, int(n.transparency), int(n.restrict),
                        int(round(n.roughness * 4096)), _GRDM_MODELS_TO.get(n.model, 3))
    data += struct.pack(">4H", *(min(32768, int(round(v * 327.68))) for v in n.minimum))
    data += struct.pack(">4H", *(min(32768, int(round(v * 327.68))) for v in n.maximum))
    data += b"\0\0"
    return data + b"\0" * (-len(data) % 4)


def _key(name: bytes) -> bytes:
    """Ключ дескриптора: 4 символи — довжина 0, інакше довжина і сам ключ."""
    return struct.pack(">I", 0) + name if len(name) == 4 else struct.pack(">I", len(name)) + name


def _brightness(s: aj.BrightnessContrast) -> bytes:
    """Дескриптор «CgEd» (версія 16), як його пише Photoshop для нового алгоритму."""
    items = [(b"Vrsn", b"long", struct.pack(">i", 1)),
             (b"Brgh", b"long", struct.pack(">i", s.brightness)),
             (b"Cntr", b"long", struct.pack(">i", s.contrast)),
             (b"means", b"long", struct.pack(">i", MEANS)),
             (b"Lab ", b"bool", b"\0"),
             (b"useLegacy", b"bool", bytes([int(s.legacy)])),
             (b"Auto", b"bool", b"\0")]
    data = struct.pack(">I", 16)
    data += struct.pack(">I", 1) + b"\0\0"                 # назва класу: один нульовий символ
    data += _key(b"null") + struct.pack(">I", len(items))
    for name, kind, value in items:
        data += _key(name) + kind + value
    return data + b"\0" * (-len(data) % 4)
