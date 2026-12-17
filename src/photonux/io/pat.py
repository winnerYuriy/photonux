"""Візерунки у файлах Photoshop (етап 12б): набори .pat, блок «Patt» у PSD і
блок візерунків у .asl.

Один візерунок (структура psd-tools Pattern): версія 1, колірний режим, висота й
ширина, назва (Unicode з нульовим символом у кінці), ідентифікатор (UUID у рядку
Pascal) і «список масивів віртуальної пам'яті» версії 3: прямокутник, кількість
каналів (Photoshop пише 24) і ще два масиви — маска користувача та маска аркуша.
Кольорові канали йдуть першими, прозорість Photoshop пише в останній масив
(маску аркуша); незаписані масиви позначено нулем.

Файл .pat: підпис «8BPT», версія 1 (16 біт), кількість візерунків (32 біти) і
візерунки один за одним. У PSD («Patt») і .asl кожен візерунок має ще довжину
й доповнення до 4 байтів (psd-tools Patterns).
"""

from __future__ import annotations

import io
import struct
from pathlib import Path

import numpy as np
from psd_tools.constants import ColorMode, Compression
from psd_tools.psd.patterns import (Pattern as PsdPattern, Patterns, VirtualMemoryArray,
                                    VirtualMemoryArrayList)

from photonux.core.pattern import MAX_SIDE, Pattern

SIGNATURE = b"8BPT"
EXTENSION = ".pat"
CHANNELS = 24   # скільки каналів пише Photoshop у списку


class PatError(Exception):
    """Файл не схожий на набір візерунків."""


# --- один візерунок ------------------------------------------------------------------------

def from_psd(record: PsdPattern) -> Pattern | None:
    """Візерунок Photonux зі структури psd-tools; None — режим, якого не читаємо."""
    mode = ColorMode(record.image_mode)
    colors = {ColorMode.RGB: 3, ColorMode.GRAYSCALE: 1, ColorMode.INDEXED: 1,
              ColorMode.CMYK: 4, ColorMode.MULTICHANNEL: 1, ColorMode.DUOTONE: 1,
              ColorMode.BITMAP: 1}.get(mode)
    if colors is None:
        return None
    top, left, bottom, right = record.data.rectangle
    height, width = bottom - top, right - left
    if not (0 < width <= MAX_SIDE * 8 and 0 < height <= MAX_SIDE * 8):
        return None
    planes = []
    for channel in record.data.channels:
        if not channel.is_written or channel.rectangle is None or channel.depth is None:
            continue
        planes.append(_plane(channel, width, height))
    if len(planes) < colors:
        return None
    color = planes[:colors]
    rgba = np.empty((height, width, 4), np.uint8)
    if mode == ColorMode.RGB:
        for i in range(3):
            rgba[..., i] = color[i]
    elif mode == ColorMode.INDEXED:
        table = np.array(record.color_table or [(i, i, i) for i in range(256)], np.uint8)
        rgba[..., :3] = table[color[0]]
    elif mode == ColorMode.CMYK:
        # Канали CMYK у PSD записано інвертованими (255 — без фарби); проста формула
        c, m, y, k = (255 - p.astype(np.float32) for p in color)
        white = (255 - k) / 255
        for i, v in enumerate((c, m, y)):
            rgba[..., i] = np.clip(np.rint((255 - v) * white), 0, 255)
    else:
        rgba[..., :3] = color[0][..., None]
    rgba[..., 3] = planes[colors] if len(planes) > colors else 255
    name = str(record.name).rstrip("\x00")
    if name.startswith("$$$/") and "=" in name:
        name = name.split("=", 1)[1]   # «$$$/Шлях/Ключ=Назва» — локалізована назва Adobe
    return Pattern(name, rgba, str(record.pattern_id).rstrip("\x00") or None)


def _plane(channel: VirtualMemoryArray, width: int, height: int) -> np.ndarray:
    ctop, cleft, cbottom, cright = channel.rectangle
    cw, ch = cright - cleft, cbottom - ctop
    raw = channel.get_data(max_output_bytes=cw * ch * 4 + 16) or b""
    depth = int(channel.pixel_depth or channel.depth or 8)
    if depth == 16:
        values = (np.frombuffer(raw[:cw * ch * 2], ">u2") >> 8).astype(np.uint8)
    elif depth == 32:
        values = np.clip(np.frombuffer(raw[:cw * ch * 4], ">f4") * 255, 0, 255).astype(np.uint8)
    elif depth == 1:
        bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(ch, -1), axis=1)[:, :cw]
        values = np.where(bits.reshape(-1) > 0, 0, 255).astype(np.uint8)
    else:
        values = np.frombuffer(raw[:cw * ch], np.uint8)
    plane = np.zeros((height, width), np.uint8)
    if values.size == cw * ch:
        block = values.reshape(ch, cw)
        y0, x0 = max(0, ctop), max(0, cleft)
        y1, x1 = min(height, cbottom), min(width, cright)
        if y1 > y0 and x1 > x0:
            plane[y0:y1, x0:x1] = block[y0 - ctop:y1 - ctop, x0 - cleft:x1 - cleft]
    return plane


def to_psd(pattern: Pattern) -> PsdPattern:
    """Структура psd-tools для запису, як пише Photoshop: RGB, 24 канали, RLE;
    прозорість — в останньому масиві, лише якщо візерунок не непрозорий."""
    h, w = pattern.height, pattern.width
    channels = []
    for i in range(CHANNELS + 2):
        if i < 3:
            channels.append(_array(pattern.pixels[..., i], w, h))
        elif i == CHANNELS + 1 and not pattern.opaque:
            channels.append(_array(pattern.pixels[..., 3], w, h))
        else:
            channels.append(VirtualMemoryArray(is_written=0))
    data = VirtualMemoryArrayList(version=3, rectangle=(0, 0, h, w), channels=channels)
    return PsdPattern(version=1, image_mode=ColorMode.RGB, point=(h, w),
                      name=pattern.name + "\x00", pattern_id=pattern.id, color_table=[],
                      data=data)


def _array(plane: np.ndarray, width: int, height: int) -> VirtualMemoryArray:
    array = VirtualMemoryArray()
    array.set_data((width, height), np.ascontiguousarray(plane).tobytes(), 8,
                   Compression.RLE)
    return array


# --- блок «Patt» у PSD і блок візерунків у .asl ---------------------------------------------

def read_block(data) -> list[Pattern]:
    """Візерунки з блоку (уже розібраного psd-tools Patterns або байтів)."""
    if isinstance(data, (bytes, bytearray)):
        data = Patterns.read(io.BytesIO(bytes(data)))
    out = []
    for record in data or []:
        try:
            pattern = from_psd(record)
        except (ValueError, OSError, struct.error):
            pattern = None
        if pattern is not None:
            out.append(pattern)
    return out


def block_bytes(patterns: list[Pattern]) -> bytes:
    """Дані блоку «Patt» (без заголовка 8BIM): візерунки з довжинами, по 4 байти."""
    out = io.BytesIO()
    Patterns([to_psd(p) for p in patterns]).write(out)
    return out.getvalue()


# --- файл .pat ------------------------------------------------------------------------------

def load(path: Path) -> list[Pattern]:
    data = Path(path).read_bytes()
    try:
        return parse(data)
    except PatError:
        raise
    except Exception as error:   # пошкоджений файл: psd-tools кидає різні винятки
        raise PatError(str(error) or type(error).__name__) from error


def parse(data: bytes) -> list[Pattern]:
    fp = io.BytesIO(data)
    head = fp.read(10)
    if len(head) < 10:
        raise PatError("not a patterns file")
    signature, version, count = struct.unpack(">4sHI", head)
    if signature != SIGNATURE:
        raise PatError("not a patterns file")
    if version != 1:
        raise PatError(f"unsupported version {version}")
    out = []
    for _ in range(count):
        record = PsdPattern.read(fp)
        pattern = from_psd(record)
        if pattern is not None:
            out.append(pattern)
    return out


def dumps(patterns: list[Pattern]) -> bytes:
    out = io.BytesIO()
    out.write(struct.pack(">4sHI", SIGNATURE, 1, len(patterns)))
    for pattern in patterns:
        to_psd(pattern).write(out)
    return out.getvalue()


def save(path: Path, patterns: list[Pattern]) -> None:
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(dumps(patterns))
    tmp.replace(path)
