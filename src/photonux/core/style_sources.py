"""Джерела зведення для шарів і груп зі стилем (етап 11).

core.compositor (повне зведення) і core.render (плитки на екрані) будують
джерела для core.blend шматками. Ефекти ж малюються одразу на весь розмір і
кешуються на шарі (core.effects); тут із них вирізаються потрібні шматки.
"""

from __future__ import annotations

import math
import weakref

import numpy as np

from photonux.core.blend import GroupSource, StyledSource, position_noise
from photonux.core.effects import layer_shape_functions, update_render
from photonux.core.groups import ancestors, subtree_start
from photonux.core.layer_style import style_active
from photonux.core.mask import effective_mask


def _mask_static(layer) -> tuple:
    """Маска для ключа кешу ефектів (без лічильника змін: зміни «на місці»
    відстежує журнал шару, і ефекти оновлюються лише там, де змінилося)."""
    if layer.mask is None or not layer.mask_enabled:
        return (None,)
    return (id(layer.mask), layer.mask_density, layer.mask_feather)


def layer_render(layer, light, width: int, height: int):
    """Ефекти звичайного шару на весь розмір (з кешу або щойно намальовані)."""
    style = layer.style
    use_mask = not style.mask_hides
    mask = effective_mask(layer) if use_mask else None
    key = ("layer", style.stamp, tuple(light), weakref.ref(layer.pixels),
           _mask_static(layer) if use_mask else None, width, height)
    shape_full, shape_of, clip_of = layer_shape_functions(layer, mask, use_mask,
                                                          style.transparency_shapes)
    extra = int(math.ceil(3 * layer.mask_feather)) if use_mask and mask is not None else 0
    return update_render(layer, key, [layer], shape_full, shape_of, clip_of, style, light,
                         width, height, extra)


def _descendants_reach(layers, lo: int, hi: int) -> int:
    reach = 0
    for layer in layers[lo:hi]:
        if style_active(layer):
            reach = max(reach, layer.style.reach())
        if layer.mask is not None:
            reach = max(reach, int(math.ceil(3 * layer.mask_feather)))
    return reach


def _static_key(layer) -> tuple:
    adjustment = None if layer.adjustment is None else layer.adjustment.stamp
    style = None if layer.style is None else layer.style.stamp
    return (id(layer.pixels), layer.visible, layer.opacity, layer.fill_opacity,
            layer.blend_mode, _mask_static(layer), adjustment, layer.is_group, layer.depth,
            layer.clipped, style)


def group_alpha(layers, index: int, light, width: int, height: int) -> np.ndarray:
    """Прозорість зведеного вмісту групи (uint8, на весь розмір) — форма її ефектів."""
    from photonux.core.compositor import region_composite
    from photonux.core.effects import changes_since

    group = layers[index]
    start = subtree_start(layers, index)
    members = layers[start:index]
    key = (tuple(_static_key(layer) for layer in members), tuple(light), width, height)
    cache = group.__dict__.get("_group_alpha")
    if cache is not None and cache["key"] == key:
        rects = []
        full = False
        for layer in members:
            changed = changes_since(layer, cache["seen"].get(id(layer), -1))
            cache["seen"][id(layer)] = layer.revision
            if changed is None:
                full = True
                break
            rects.extend(changed)
        if not full:
            reach = _descendants_reach(layers, start, index)
            for x, y, w, h in rects:
                x0, y0 = max(0, x - reach), max(0, y - reach)
                x1, y1 = min(width, x + w + reach), min(height, y + h + reach)
                if x1 > x0 and y1 > y0:
                    part = region_composite(layers, slice(y0, y1), slice(x0, x1), start,
                                            index, light)
                    cache["alpha"][y0:y1, x0:x1] = part[..., 3]
            return cache["alpha"]
    alpha = np.zeros((height, width), np.uint8)
    for y0 in range(0, height, 256):
        y1 = min(height, y0 + 256)
        part = region_composite(layers, slice(y0, y1), slice(0, width), start, index, light)
        alpha[y0:y1] = part[..., 3]
    group.__dict__["_group_alpha"] = {"key": key, "alpha": alpha,
                                      "seen": {id(layer): layer.revision for layer in members}}
    return alpha


def group_render(layers, index: int, light, width: int, height: int):
    """Ефекти групи: форма — зведений вміст групи."""
    group = layers[index]
    style = group.style
    start = subtree_start(layers, index)
    members = layers[start:index]
    alpha = group_alpha(layers, index, light, width, height)
    use_mask = not style.mask_hides
    mask = effective_mask(group) if use_mask else None

    def shape_of(x0, y0, x1, y1):
        a = alpha[y0:y1, x0:x1].astype(np.float32)
        if mask is not None:
            a *= mask[y0:y1, x0:x1]
            a *= np.float32(1 / (255 * 255))
        else:
            a *= np.float32(1 / 255)
        return a

    if style.transparency_shapes:
        clip_of = shape_of
    else:
        def clip_of(x0, y0, x1, y1):
            return np.ones((y1 - y0, x1 - x0), np.float32)

    key = ("group", style.stamp, tuple(light), id(alpha),
           _mask_static(group) if use_mask else None, width, height)
    reach = _descendants_reach(layers, start, index)
    return update_render(group, key, members + [group], lambda: alpha, shape_of, clip_of,
                         style, light, width, height, reach)


class Styler:
    """Робить джерела зі стилем для одного шматка зведення.

    pieces_at(piece) — шматок прозорості ефекту на потрібному рівні;
    background()     — шматок шару «Фон» (для «Глибокого» нокауту) або None;
    origin           — (рядок, стовпець) лівого верхнього кута шматка (для шуму)."""

    def __init__(self, layers, light, width: int, height: int, piece_chunk, background,
                 origin, shape) -> None:
        self.layers = layers
        self.light = light
        self.width = width
        self.height = height
        self.piece_chunk = piece_chunk
        self.background = background
        self.origin = origin
        self.shape = shape

    def noise(self, layer):
        if layer.blend_mode != "dissolve":
            return None
        h, w = self.shape
        return position_noise(self.origin[0], self.origin[1], h, w)[..., None]

    def _pieces(self, render):
        out = []
        for piece in render.pieces:
            info = piece.info
            out.append((info.place, self.piece_chunk(piece), info.color, info.mode,
                        info.opacity))
        return out

    def _common(self, layer, content, mask_chunk, pieces) -> StyledSource:
        style = layer.style
        blend_if = {ch: sl for ch, sl in style.blend_if.items()
                    if tuple(sl["this"]) != (0, 0, 255, 255)
                    or tuple(sl["under"]) != (0, 0, 255, 255)} or None
        mode = layer.blend_mode
        if mode == "pass_through":
            mode = "normal"
        return StyledSource(
            content=content, opacity=layer.opacity,
            fill=1.0 if layer.is_group else layer.fill_opacity, mode=mode, pieces=pieces,
            final_mask=mask_chunk if style.mask_hides else None,
            knockout=style.knockout,
            knock_deep=self.background() if style.knockout != "none" else None,
            channels=tuple(style.channels), blend_if=blend_if,
            blend_interior=style.blend_interior, noise=self.noise(layer))

    def leaf(self, layer, plain: tuple):
        """Джерело шару: plain — (пікселі, непрозорість, режим, маска) шматка."""
        if layer.is_adjustment:
            return plain
        noise = self.noise(layer)
        if not style_active(layer):
            if layer.fill_opacity < 1.0:
                plain = (plain[0], plain[1] * layer.fill_opacity, *plain[2:4])
            return plain if noise is None else (*plain[:4], noise)
        render = layer_render(layer, self.light, self.width, self.height)
        mask_chunk = plain[3]
        content_mask = None if layer.style.mask_hides else mask_chunk
        content = (plain[0], 1.0, "normal", content_mask)
        return self._common(layer, content, mask_chunk, self._pieces(render))

    def group(self, index: int, source: GroupSource):
        layer = self.layers[index]
        if not style_active(layer):
            return source
        render = group_render(self.layers, index, self.light, self.width, self.height)
        mask_chunk = source.mask
        content = GroupSource(source.children, 1.0, "normal",
                              None if layer.style.mask_hides else mask_chunk)
        return self._common(layer, content, mask_chunk, self._pieces(render))


def style_reach_for(layers, index: int) -> int:
    """На скільки зміна шару index може змінити зображення навколо (через ефекти
    самого шару і груп над ним) — щоб на екрані оновити досить широку ділянку."""
    reach = 0
    layer = layers[index]
    if style_active(layer):
        reach = layer.style.reach() + 2
    for g in ancestors(layers, index):
        if style_active(layers[g]):
            reach += layers[g].style.reach() + 2
    return reach
