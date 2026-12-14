"""«Редагування → Ослабити…» (Shift+Ctrl+F), як у CS5.

Одразу після фільтра, корекції чи мазка можна зменшити непрозорість
результату й змінити режим його накладання на те, що було до дії.
«Ослаблення» — окремий крок «Історії» («Ослабити: Розмиття за Гаусом»).
Після скасування чи будь-якої іншої дії пункт знову сірий.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QCoreApplication

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.adjust import PixelCommand
from photonux.core.blend import blend_rgb
from photonux.core.commands import Command, PatchCommand

FADE_NAME = QT_TRANSLATE_NOOP("Commands", "Fade %1")


@dataclass
class FadeSource:
    """Остання дія, яку можна ослабити: пікселі прямокутника до і після неї."""
    command_class: type
    layer: int
    x: int
    y: int
    before: np.ndarray
    after: np.ndarray
    step: Command


def _last_step(history):
    """Останній крок, якщо його можна ослабити (інакше None)."""
    if history is None or not history.can_undo() or history.can_redo():
        return None
    step = history.steps[history.position - 1]
    if isinstance(step, FadeCommand):
        return None   # ослабити ослаблення не можна (як у CS5)
    if isinstance(step, PatchCommand) and step.before.shape == step.after.shape:
        return step
    if isinstance(step, PixelCommand):
        return step
    return None


def can_fade(history) -> bool:
    """Чи активний пункт «Ослабити…» (швидко: без копіювання пікселів)."""
    return _last_step(history) is not None


def fade_source(history) -> FadeSource | None:
    """Що ослаблятиме «Ослабити…» (None — пункт сірий)."""
    step = _last_step(history)
    if step is None:
        return None
    if isinstance(step, PatchCommand):
        return FadeSource(type(step), step.layer, step.x, step.y,
                          step.before, step.after, step)
    # Корекція зберігає лише «до»; «після» — те, що зараз у шарі
    x, y, w, h = step.rect
    after = history.doc.layers[step.layer].pixels[y:y + h, x:x + w].copy()
    return FadeSource(PatchCommand, step.layer, x, y, step.before, after, step)


def faded(before: np.ndarray, after: np.ndarray, opacity: float, mode: str = "normal",
          seed: int = 0) -> np.ndarray:
    """Результат дії, накладений на попередні пікселі з непрозорістю opacity (0..1)
    у режимі mode. before/after — RGBA (h × w × 4) або сірі (h × w), uint8."""
    opacity = float(np.clip(opacity, 0, 1))
    if mode == "dissolve":
        rng = np.random.default_rng(seed)
        take = rng.random(before.shape[:2]) < opacity
        if before.ndim == 3:
            take = take[..., None]
        return np.where(take, after, before)
    b = before.astype(np.float32)
    s = after.astype(np.float32)
    if mode != "normal":
        if before.ndim == 2:
            mixed = blend_rgb(mode, (b / 255)[..., None].repeat(3, 2),
                              (s / 255)[..., None].repeat(3, 2))
            s = mixed[..., 0] * 255
        else:
            s = s.copy()
            s[..., :3] = blend_rgb(mode, b[..., :3] / 255, s[..., :3] / 255) * 255
    out = b + (s - b) * np.float32(opacity)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


class FadeCommand(Command):
    """Крок «Ослабити: …»: пікселі після дії → ослаблений результат."""

    name = FADE_NAME

    def __init__(self, source: FadeSource, opacity: float, mode: str) -> None:
        self.source_name = source.step.title()
        self.opacity = opacity
        self.mode = mode
        result = faded(source.before, source.after, opacity, mode)
        self.inner = source.command_class(FADE_NAME, source.layer, source.x, source.y,
                                          source.after, result)

    def title(self) -> str:
        return QCoreApplication.translate("Commands", FADE_NAME).replace("%1", self.source_name)

    def do(self, doc) -> None:
        self.inner.do(doc)

    def undo(self, doc) -> None:
        self.inner.undo(doc)

    def memory_bytes(self) -> int:
        return self.inner.memory_bytes()


def fade_command(history, opacity: float, mode: str) -> FadeCommand | None:
    source = fade_source(history)
    if source is None or (opacity >= 1 and mode == "normal"):
        return None
    return FadeCommand(source, opacity, mode)
