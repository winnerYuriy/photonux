"""Піпетка (I): узяти колір із зображення."""

from __future__ import annotations

import numpy as np

from photonux.core.compositor import composite_region, doc_light
from photonux.core.document import Document

# Розмір зразка, як у CS5: ключ → бік квадрата в пікселях
SAMPLE_SIZES = {"point": 1, "3x3": 3, "5x5": 5, "11x11": 11, "31x31": 31,
                "51x51": 51, "101x101": 101}


def sample_color(doc: Document, x: int, y: int, size: str = "point",
                 all_layers: bool = True) -> tuple[int, int, int] | None:
    """Середній колір у квадраті навколо (x, y). None — поза документом або прозоро."""
    if not (0 <= x < doc.width and 0 <= y < doc.height):
        return None
    half = SAMPLE_SIZES[size] // 2
    x0, y0 = max(0, x - half), max(0, y - half)
    x1, y1 = min(doc.width, x + half + 1), min(doc.height, y + half + 1)
    if all_layers:
        # Зведене зображення клаптика: маски, групи, коригувальні шари, ефекти
        area = composite_region(doc.layers, slice(y0, y1), slice(x0, x1), doc_light(doc))
    else:
        area = doc.layers[doc.active].pixels[y0:y1, x0:x1]
    weight = area[..., 3].astype(np.float64)
    total = weight.sum()
    if total == 0:
        return None
    rgb = (area[..., :3] * weight[..., None]).sum(axis=(0, 1)) / total
    return tuple(int(round(v)) for v in rgb)
