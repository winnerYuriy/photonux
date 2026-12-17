"""Штамп і відновлювальний пензель на полотні: Alt+клік — джерело, мазок,
накладання й хрестик джерела.

Накладання (палітра «Джерело клонування» → «Показати накладання») — як у CS5:
напівпрозорий показ пікселів джерела там, куди їх покладе штамп.
«Обрізано» — лише всередині кола пензля; «Автоприховування» — ховати під час
мазка; «Інвертувати» — інвертовані кольори; режим — «Звичайний»,
«Затемнення», «Освітлення», «Різниця».
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QCoreApplication, QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QTransform

from photonux.core.i18n import QT_TRANSLATE_NOOP
from photonux.core.clone import SAMPLE_CURRENT, SAMPLE_CURRENT_BELOW, CloneStroke, \
    gray_image, sample_image
from photonux.core.compositor import composite_list, doc_light
from photonux.core.heal import HealStroke
from photonux.core.mask import MaskStroke, current_mask

NO_SOURCE_MESSAGE = QT_TRANSLATE_NOOP(
    "Painting", "Could not use the clone stamp because the area to clone has not been defined "
                "(Alt-click to define a source point).")
NO_HEAL_SOURCE_MESSAGE = QT_TRANSLATE_NOOP(
    "Painting", "Could not use the healing brush because the area to clone has not been "
                "defined (Alt-click to define a source point).")
CLONE_TOOLS = ("clone_stamp", "healing_brush")   # інструменти з джерелом (Alt+клік)

OVERLAY_MODES = {
    "normal": QPainter.CompositionMode.CompositionMode_SourceOver,
    "darken": QPainter.CompositionMode.CompositionMode_Darken,
    "lighten": QPainter.CompositionMode.CompositionMode_Lighten,
    "difference": QPainter.CompositionMode.CompositionMode_Difference,
}


class CloneHandler:
    """Усе, що штамп робить на полотні (поведінку мазка див. core.clone)."""

    def __init__(self, window) -> None:
        self.window = window
        self._cache_key = None
        self._cache_image = None

    @property
    def settings(self):
        return self.window.tool_settings

    @property
    def source(self):
        return self.settings.clone_sources.active

    # --- джерело й мазок --------------------------------------------------

    def set_source(self, canvas, x: float, y: float) -> None:
        """Alt+клік: джерело — ця точка вибраного шару цього документа."""
        doc = canvas.document
        self.source.set_point(doc, doc.active, x, y)
        self.window.clone_source_changed()

    def aligned(self, tool: str) -> bool:
        s = self.settings
        return s.healing_aligned if tool == "healing_brush" else s.clone_aligned

    def sample(self, tool: str) -> str:
        s = self.settings
        return s.healing_sample if tool == "healing_brush" else s.clone_sample

    def new_stroke(self, canvas, x: float, y: float, tool: str = "clone_stamp"):
        """Мазок штампа чи відновлювального пензля або None (джерело не задано —
        повідомлення, як у CS5)."""
        s = self.settings
        src = self.source
        heal = tool == "healing_brush"
        if heal and s.healing_source == "pattern":
            return self._pattern_heal_stroke(canvas, x, y)
        if not src.is_set:
            message = NO_HEAL_SOURCE_MESSAGE if heal else NO_SOURCE_MESSAGE
            self.window.show_error(QCoreApplication.translate("Painting", message))
            return None
        doc = canvas.document
        sample = self.sample(tool)
        image = sample_image(src, sample, doc, doc.active)
        brush = s.brush_for(tool)
        aligned = self.aligned(tool)
        if current_mask(doc) is None:
            if heal:
                stroke = HealStroke(doc, doc.active, brush, src, (x, y), aligned, image,
                                    self._heal_target(doc, sample), selection=doc.selection)
            else:
                stroke = CloneStroke(doc, doc.active, brush, src, (x, y), aligned, image,
                                     selection=doc.selection)
        else:
            # По масці (і «Швидкій масці») — відтінки сірого
            stroke_class = HealStroke if heal else CloneStroke
            stroke = MaskStroke(doc, doc.active, (0, 0, 0), brush, make_stroke=lambda proxy:
                                stroke_class(proxy, 0, brush, src, (x, y), aligned,
                                             gray_image(image), selection=doc.selection))
        self.window.clone_source_changed()
        return stroke

    def _pattern_heal_stroke(self, canvas, x: float, y: float):
        """Відновлювальний пензель з джерелом «Візерунок» (джерело Alt+кліком не потрібне)."""
        from photonux.core.heal import PatternHealStroke
        from photonux.core.pattern import default_pattern
        from photonux.ui.pattern_widgets import shared_library

        s = self.settings
        doc = canvas.document
        pattern = s.healing_pattern
        if pattern is None:
            patterns = shared_library().patterns
            pattern = patterns[0] if patterns else default_pattern()
        brush = s.brush_for("healing_brush")
        aligned = s.healing_aligned
        if current_mask(doc) is not None:
            return MaskStroke(doc, doc.active, (0, 0, 0), brush, make_stroke=lambda proxy:
                              PatternHealStroke(proxy, 0, brush, pattern, (x, y), aligned,
                                                selection=doc.selection, gray=True))
        return PatternHealStroke(doc, doc.active, brush, pattern, (x, y), aligned,
                                 self._heal_target(doc, s.healing_sample),
                                 selection=doc.selection)

    @staticmethod
    def _heal_target(doc, sample: str):
        """Що лагодить відновлювальний пензель: сам шар чи зведені шари документа."""
        if sample == SAMPLE_CURRENT:
            return None
        if sample == SAMPLE_CURRENT_BELOW:
            return composite_list(doc.layers[:doc.active + 1], doc.width, doc.height,
                                  light=doc_light(doc))
        return np.array(doc.composite(), copy=True)

    # --- що малювати поверх полотна -------------------------------------------

    def _anchor(self, cursor: QPointF | None, stroke, tool: str) -> tuple[float, float] | None:
        """Точка полотна, що відповідає точці джерела."""
        clone = getattr(stroke, "stroke", stroke)
        if isinstance(clone, CloneStroke):
            return clone.anchor
        src = self.source
        if src.offset is not None and self.aligned(tool):
            return src.x + src.offset[0], src.y + src.offset[1]
        if cursor is None:
            return None
        return cursor.x(), cursor.y()   # до мазка джерело «прикладено» до курсора

    def _overlay_pixels(self, canvas, sample: str) -> np.ndarray | None:
        """Пікселі джерела для накладання (кешуються до зміни документа)."""
        src = self.source
        doc = src.document
        if doc is None:
            return None
        key = (id(doc), tuple((id(l.pixels), l.revision, l.visible, l.opacity)
                              for l in doc.layers),
               sample, src.layer, canvas.document.active)
        if key != self._cache_key:
            image = sample_image(src, sample, canvas.document, canvas.document.active)
            if image is None:
                image = canvas.document.layers[canvas.document.active].pixels
            self._cache_key, self._cache_image = key, image
        return self._cache_image

    def draw_overlay(self, canvas, painter: QPainter, stroke, tool: str = "clone_stamp") -> None:
        cursor = canvas._mouse_doc
        src = self.source
        if not src.is_set:
            return
        s = self.settings
        anchor = self._anchor(cursor, stroke, tool)
        if anchor is None:
            return
        size = s.settings_for(tool).size
        hide = s.clone_overlay_auto_hide and stroke is not None
        if s.clone_overlay and not hide and cursor is not None:
            self._draw_source(canvas, painter, anchor, cursor, size, self.sample(tool))
        clone = getattr(stroke, "stroke", stroke)
        if isinstance(clone, CloneStroke) and cursor is not None:
            # Хрестик там, звідки зараз береться зразок
            sx, sy = clone.sample_point(cursor.x(), cursor.y())
            self._draw_cross(canvas, painter, sx, sy)

    def _draw_source(self, canvas, painter: QPainter, anchor, cursor: QPointF,
                     size: float, sample: str) -> None:
        s = self.settings
        src = self.source
        pixels = self._overlay_pixels(canvas, sample)
        if pixels is None:
            return
        m = src.matrix()
        h, w = pixels.shape[:2]
        if s.clone_overlay_clipped:
            # Лише частина джерела під колом пензля
            r = size / 2 + 2
            corners = [src.source_point(cursor.x() + dx, cursor.y() + dy, anchor)
                       for dx in (-r, r) for dy in (-r, r)]
            x0 = max(0, int(math.floor(min(c[0] for c in corners))))
            y0 = max(0, int(math.floor(min(c[1] for c in corners))))
            x1 = min(w, int(math.ceil(max(c[0] for c in corners))))
            y1 = min(h, int(math.ceil(max(c[1] for c in corners))))
        else:
            x0, y0, x1, y1 = 0, 0, w, h
        if x1 <= x0 or y1 <= y0:
            return
        part = np.ascontiguousarray(pixels[y0:y1, x0:x1])
        if s.clone_overlay_invert:
            part = part.copy()
            part[..., :3] = 255 - part[..., :3]
        image = QImage(part.data, x1 - x0, y1 - y0, (x1 - x0) * 4, QImage.Format.Format_RGBA8888)
        painter.save()
        if s.clone_overlay_clipped:
            path = QPainterPath()
            path.addEllipse(cursor, size / 2, size / 2)
            painter.setClipPath(path)
        # Джерело → полотно: anchor + M · (точка − джерело)
        transform = QTransform(m[0, 0], m[1, 0], m[0, 1], m[1, 1],
                               anchor[0] - (m[0, 0] * src.x + m[0, 1] * src.y),
                               anchor[1] - (m[1, 0] * src.x + m[1, 1] * src.y))
        painter.setTransform(transform, True)
        painter.setOpacity(s.clone_overlay_opacity)
        painter.setCompositionMode(OVERLAY_MODES.get(s.clone_overlay_mode,
                                                     QPainter.CompositionMode.CompositionMode_SourceOver))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not src.is_identity())
        painter.drawImage(QRectF(x0, y0, x1 - x0, y1 - y0), image)
        painter.restore()

    def _draw_cross(self, canvas, painter: QPainter, x: float, y: float) -> None:
        arm = 8 / max(canvas.zoom, 1e-6)
        painter.save()
        for color, width in ((QColor(0, 0, 0, 180), 3.0), (QColor(255, 255, 255, 230), 1.0)):
            pen = QPen(color, width)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawLine(QPointF(x - arm, y), QPointF(x + arm, y))
            painter.drawLine(QPointF(x, y - arm), QPointF(x, y + arm))
        painter.restore()

