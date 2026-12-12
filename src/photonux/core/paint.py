"""Спільне для інструментів, що фарбують шар: накласти колір з маскою прозорості."""

from __future__ import annotations

import numpy as np

from photonux.core.blend import composite_over


def apply_color(original: np.ndarray, out: np.ndarray, alpha: np.ndarray,
                color: np.ndarray, mode: str, keep_alpha: bool, erase: bool = False) -> None:
    """Записати в out (uint8 RGBA) результат накладання кольору на original.

    alpha — сила накладання 0..1 (висота × ширина), color — RGB 0..1
    (один колір або свій для кожного пікселя: висота × ширина × 3);
    keep_alpha — не змінювати прозорість (замок прозорих пікселів, «Фон»);
    erase — стерти (зменшити прозорість) замість фарбування;
    mode "behind" — фарбувати лише «позаду» наявних пікселів (у прозорих місцях),
    mode "clear" — стирати (як у CS5 для пензля й заливки).
    """
    if mode == "clear":
        erase, mode = True, "normal"
    if alpha.size > 65536:
        # Велика ділянка (заливка): рахуємо лише пікселі, яких фарба торкається,
        # а повністю зафарбовані «Звичайним» режимом заповнюємо одразу
        out[...] = original
        color = np.asarray(color)
        per_pixel = color.ndim == 3   # свій колір для кожного пікселя («Динаміка кольору»)
        touched = alpha > 0
        if mode == "normal" and not erase:
            full = alpha >= 1.0
            out[full, :3] = np.clip(np.rint((color[full] if per_pixel else color) * 255.0),
                                    0, 255)
            if not keep_alpha:
                out[full, 3] = 255
            touched &= ~full
        if touched.any():
            part = np.empty((int(touched.sum()), 1, 4), np.uint8)
            part_color = color[touched][:, None, :] if per_pixel else color
            _apply(original[touched][:, None, :], part, alpha[touched][:, None], part_color,
                   mode, keep_alpha, erase)
            out[touched] = part[:, 0, :]
        return
    _apply(original, out, alpha, color, mode, keep_alpha, erase)


def _apply(original, out, alpha, color, mode, keep_alpha, erase) -> None:
    orig = original.astype(np.float32) / 255.0
    a = alpha[..., None].astype(np.float32, copy=False)
    rgb = np.ascontiguousarray(orig[..., :3])
    old_alpha = np.ascontiguousarray(orig[..., 3:4])
    if erase:
        new_alpha = old_alpha * (1.0 - a)
    elif mode == "behind":
        # Шар лежить поверх фарби: фарба видна лише там, де шар прозорий
        if keep_alpha:
            new_alpha = old_alpha
        else:
            paint_rgb = np.array(np.broadcast_to(color, rgb.shape))
            paint_a = a.copy()
            composite_over(paint_rgb, paint_a, rgb, old_alpha, "normal")
            rgb, new_alpha = paint_rgb, paint_a
    else:
        src = np.broadcast_to(color, rgb.shape)
        new_alpha = np.ones_like(old_alpha) if keep_alpha else old_alpha.copy()
        composite_over(rgb, new_alpha, src, a, mode)
        if keep_alpha:
            new_alpha = old_alpha
    out[..., :3] = np.clip(np.rint(rgb * 255.0), 0, 255)
    out[..., 3:4] = np.clip(np.rint(new_alpha * 255.0), 0, 255)
