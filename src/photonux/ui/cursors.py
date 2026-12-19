"""Курсори інструментів, намальовані тут же векторно (власні, не з інших програм).

Кожен курсор — чорний контур з білою облямівкою, щоб його було видно і на
світлому, і на темному фото, як у CS5. Форми й гарячі точки відповідають CS5:
піпетка бере колір кінчиком, лупа — центром скла, ласо — кінцем мотузки тощо.

Курсори малюються у 32×32 логічних пікселях і множаться на щільність екрана
(HiDPI), тож лишаються чіткими за будь-якого масштабування.
"""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QPixmap, QTransform

from photonux.ui.cursor_rules import Cursor

SIZE = 32
BLACK = QColor(0, 0, 0)
WHITE = QColor(255, 255, 255)

# Курсори, для яких досить стандартних форм Qt
QT_SHAPES = {"arrow": Qt.CursorShape.ArrowCursor, "brush_tip": Qt.CursorShape.BlankCursor,
             "ibeam": Qt.CursorShape.IBeamCursor}


def _line(path: QPainterPath, *points: tuple[float, float]) -> None:
    path.moveTo(*points[0])
    for p in points[1:]:
        path.lineTo(*p)


def _stroke(p: QPainter, path: QPainterPath, fill: QColor | None = None, halo: float = 3.0) -> None:
    """Біла облямівка, заливка (якщо є) і чорний контур поверх."""
    pen = QPen(WHITE, halo, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    if fill is not None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawPath(path)
    pen = QPen(BLACK, 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.MiterJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def _cross(cx: float, cy: float, arm: float, gap: float = 0.0) -> QPainterPath:
    path = QPainterPath()
    _line(path, (cx - arm, cy), (cx - gap, cy))
    _line(path, (cx + gap, cy), (cx + arm, cy))
    _line(path, (cx, cy - arm), (cx, cy - gap))
    _line(path, (cx, cy + gap), (cx, cy + arm))
    return path


def _badge(p: QPainter, kind: str, x: float, y: float) -> None:
    """Значок режиму виділення: «+» додати, «−» відняти, «×» перетин (5×5)."""
    path = QPainterPath()
    if kind == "add":
        _line(path, (x, y + 2.5), (x + 5, y + 2.5))
        _line(path, (x + 2.5, y), (x + 2.5, y + 5))
    elif kind == "subtract":
        _line(path, (x, y + 2.5), (x + 5, y + 2.5))
    elif kind == "intersect":
        _line(path, (x, y), (x + 5, y + 5))
        _line(path, (x + 5, y), (x, y + 5))
    _stroke(p, path)


def _arrow_path(x: float, y: float, scale: float = 1.0) -> QPainterPath:
    """Стрілка-вказівник з вістрям у (x, y)."""
    pts = [(0, 0), (0, 15), (3.5, 11.5), (6, 17), (8, 16), (5.5, 10.5), (10.5, 10.5)]
    path = QPainterPath()
    path.moveTo(x + pts[0][0] * scale, y + pts[0][1] * scale)
    for px, py in pts[1:]:
        path.lineTo(x + px * scale, y + py * scale)
    path.closeSubpath()
    return path


def _double_arrow(cx: float, cy: float, length: float, angle: float) -> QPainterPath:
    """Подвійна стрілка через (cx, cy) під кутом angle (градуси)."""
    half, head = length / 2, 4.0
    base = QPainterPath()
    base.moveTo(-half, 0)
    base.lineTo(-half + head, -head)
    base.lineTo(-half + head, -1.5)
    base.lineTo(half - head, -1.5)
    base.lineTo(half - head, -head)
    base.lineTo(half, 0)
    base.lineTo(half - head, head)
    base.lineTo(half - head, 1.5)
    base.lineTo(-half + head, 1.5)
    base.lineTo(-half + head, head)
    base.closeSubpath()
    t = QTransform()
    t.translate(cx, cy)
    t.rotate(-angle)        # кут проти годинникової стрілки, як у математиці
    return t.map(base)


# --- форми: кожна функція малює курсор і повертає гарячу точку ------------------


def _draw_crosshair(p: QPainter, badge: str | None) -> tuple[int, int]:
    _stroke(p, _cross(15.5, 15.5, 7))
    if badge:
        _badge(p, badge, 20, 20)
    return 15, 15


def _draw_precise(p: QPainter, badge: str | None) -> tuple[int, int]:
    # Точний курсор: хрестик з порожнім центром, у центрі — сама точка
    _stroke(p, _cross(15.5, 15.5, 8, 2.5))
    p.fillRect(QRectF(14, 14, 3, 3), WHITE)
    p.fillRect(QRectF(15, 15, 1, 1), BLACK)
    if badge:
        _badge(p, badge, 21, 21)
    return 15, 15


def _draw_eyedropper(p: QPainter, badge: str | None) -> tuple[int, int]:
    # Піпетка навскіс: кінчик унизу ліворуч, груша вгорі праворуч
    body = QPainterPath()
    body.moveTo(1.5, 30.5)
    body.lineTo(3.5, 25.5)
    body.lineTo(15.5, 13.5)
    body.lineTo(18.5, 16.5)
    body.lineTo(6.5, 28.5)
    body.closeSubpath()
    _stroke(p, body, WHITE)
    collar = QPainterPath()
    collar.moveTo(13.5, 12.5)
    collar.lineTo(19.5, 18.5)
    collar.lineTo(21.5, 16.5)
    collar.lineTo(15.5, 10.5)
    collar.closeSubpath()
    _stroke(p, collar, BLACK)
    bulb = QPainterPath()
    bulb.addEllipse(QPointF(23, 9), 5, 5)
    _stroke(p, bulb, BLACK)
    return 1, 30


def _draw_lasso(p: QPainter, badge: str | None) -> tuple[int, int]:
    loop = QPainterPath()
    loop.addEllipse(QPointF(18.5, 9.5), 10, 6.5)
    _stroke(p, loop)
    tail = QPainterPath()
    tail.moveTo(11.5, 14.5)
    tail.cubicTo(8.5, 19.5, 12.5, 22.5, 8.5, 25.5)
    tail.lineTo(1.5, 30.5)
    _stroke(p, tail)
    if badge:
        _badge(p, badge, 22, 22)
    return 1, 30


def _draw_polygonal_lasso(p: QPainter, badge: str | None) -> tuple[int, int]:
    loop = QPainterPath()
    _line(loop, (10.5, 13.5), (9.5, 6.5), (16.5, 2.5), (27.5, 4.5), (28.5, 11.5), (19.5, 15.5))
    loop.closeSubpath()
    _stroke(p, loop)
    tail = QPainterPath()
    _line(tail, (10.5, 13.5), (9.5, 21.5), (1.5, 30.5))
    _stroke(p, tail)
    if badge:
        _badge(p, badge, 22, 22)
    return 1, 30


def _draw_magic_wand(p: QPainter, badge: str | None) -> tuple[int, int]:
    # Іскра в гарячій точці, паличка вниз праворуч
    rays = QPainterPath()
    for a in range(0, 360, 45):
        r0, r1 = (2.5, 6.5) if a % 90 == 0 else (2.5, 4.5)
        rad = math.radians(a)
        _line(rays, (6.5 + r0 * math.cos(rad), 6.5 + r0 * math.sin(rad)),
              (6.5 + r1 * math.cos(rad), 6.5 + r1 * math.sin(rad)))
    _stroke(p, rays)
    stick = QPainterPath()
    stick.moveTo(10.5, 12.5)
    stick.lineTo(12.5, 10.5)
    stick.lineTo(27.5, 25.5)
    stick.lineTo(25.5, 27.5)
    stick.closeSubpath()
    _stroke(p, stick, WHITE)
    tip = QPainterPath()
    tip.moveTo(10.5, 12.5)
    tip.lineTo(12.5, 10.5)
    tip.lineTo(15.5, 13.5)
    tip.lineTo(13.5, 15.5)
    tip.closeSubpath()
    _stroke(p, tip, BLACK)
    if badge:
        _badge(p, badge, 2, 22)
    return 6, 6


def _draw_crop(p: QPainter, badge: str | None) -> tuple[int, int]:
    path = QPainterPath()
    _line(path, (9.5, 3.5), (9.5, 22.5), (28.5, 22.5))
    _line(path, (3.5, 9.5), (22.5, 9.5), (22.5, 28.5))
    _stroke(p, path)
    return 9, 9


def _draw_paint_bucket(p: QPainter, badge: str | None) -> tuple[int, int]:
    # Нахилене відро, фарба стікає з лівого краю — гаряча точка на краплі
    bucket = QPainterPath()
    bucket.moveTo(9.5, 13.5)
    bucket.lineTo(19.5, 3.5)
    bucket.lineTo(29.5, 13.5)
    bucket.lineTo(19.5, 23.5)
    bucket.closeSubpath()
    _stroke(p, bucket, WHITE)
    handle = QPainterPath()
    handle.moveTo(14.5, 8.5)
    handle.cubicTo(17.5, 0.5, 26.5, 3.5, 24.5, 8.5)
    _stroke(p, handle)
    paint = QPainterPath()
    paint.moveTo(9.5, 13.5)
    paint.cubicTo(5.5, 13.5, 3.5, 17.5, 3.5, 22.5)
    paint.lineTo(3.5, 26.5)
    paint.cubicTo(3.5, 29.5, 6.5, 29.5, 6.5, 26.5)
    paint.lineTo(6.5, 20.5)
    paint.cubicTo(6.5, 17.5, 9.5, 16.5, 12.5, 16.5)
    paint.closeSubpath()
    _stroke(p, paint, BLACK)
    return 5, 29


def _draw_target(p: QPainter, badge: str | None) -> tuple[int, int]:
    # Alt зі штампом: приціл для точки джерела
    ring = QPainterPath()
    ring.addEllipse(QPointF(15.5, 15.5), 7, 7)
    _stroke(p, ring)
    _stroke(p, _cross(15.5, 15.5, 11, 3))
    return 15, 15


def _draw_patch(p: QPainter, badge: str | None) -> tuple[int, int]:
    patch = QPainterPath()
    patch.addRoundedRect(QRectF(11.5, 2.5, 17, 14), 2, 2)
    _stroke(p, patch, WHITE)
    stitches = QPainterPath()
    stitches.addRoundedRect(QRectF(14.5, 5.5, 11, 8), 1, 1)
    pen = QPen(BLACK, 1.0, Qt.PenStyle.CustomDashLine)
    pen.setDashPattern([2, 2])
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(stitches)
    tail = QPainterPath()
    _line(tail, (12.5, 15.5), (8.5, 22.5), (1.5, 30.5))
    _stroke(p, tail)
    return 1, 30


def _draw_red_eye(p: QPainter, badge: str | None) -> tuple[int, int]:
    _stroke(p, _cross(9.5, 9.5, 7))
    eye = QPainterPath()
    eye.moveTo(15.5, 24.5)
    eye.quadTo(22.5, 16.5, 29.5, 24.5)
    eye.quadTo(22.5, 32.5, 15.5, 24.5)
    eye.closeSubpath()
    _stroke(p, eye, WHITE)
    pupil = QPainterPath()
    pupil.addEllipse(QPointF(22.5, 24.5), 2.5, 2.5)
    _stroke(p, pupil, QColor(200, 30, 30), halo=1.0)
    return 9, 9


def _draw_move(p: QPainter, badge: str | None) -> tuple[int, int]:
    _stroke(p, _arrow_path(1.5, 1.5), BLACK)
    # Маленький хрест зі стрілками праворуч унизу
    cross = QPainterPath()
    cx, cy, r = 22.5, 22.5, 6
    _line(cross, (cx - r, cy), (cx + r, cy))
    _line(cross, (cx, cy - r), (cx, cy + r))
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        tx, ty = cx + dx * r, cy + dy * r
        _line(cross, (tx - dx * 2 - dy * 2, ty - dy * 2 - dx * 2), (tx, ty),
              (tx - dx * 2 + dy * 2, ty - dy * 2 + dx * 2))
    _stroke(p, cross)
    return 1, 1


def _draw_pointer(p: QPainter, badge: str | None) -> tuple[int, int]:
    _stroke(p, _arrow_path(1.5, 1.5), BLACK)
    return 1, 1


def _draw_move_selection(p: QPainter, badge: str | None) -> tuple[int, int]:
    # Біла стрілка і пунктирна рамка: пересуваємо лише межу виділення
    _stroke(p, _arrow_path(1.5, 1.5), WHITE)
    frame = QPainterPath()
    frame.addRect(QRectF(13.5, 17.5, 12, 9))
    p.setPen(QPen(WHITE, 3.0))
    p.drawPath(frame)
    pen = QPen(BLACK, 1.0, Qt.PenStyle.CustomDashLine)
    pen.setDashPattern([2, 2])
    p.setPen(pen)
    p.drawPath(frame)
    return 1, 1


def _hand(closed: bool) -> QPainterPath:
    path = QPainterPath()
    top = 11.5 if closed else 4.5
    fingers = [(8.5, top + 3), (12.5, top), (16.5, top + 0.5), (20.5, top + 3)]
    for x, y in fingers:
        finger = QPainterPath()
        finger.addRoundedRect(QRectF(x - 2, y, 4, 15 - (y - 4.5) * 0.3), 2, 2)
        path = path.united(finger)
    palm = QPainterPath()
    palm.addRoundedRect(QRectF(6.5, 13.5, 16, 13), 5, 5)
    path = path.united(palm)
    thumb = QPainterPath()
    if closed:
        thumb.addRoundedRect(QRectF(3.5, 15.5, 7, 4), 2, 2)
    else:
        t = QTransform()
        t.translate(5.5, 20.5)
        t.rotate(-40)
        thumb.addRoundedRect(QRectF(-2, -8, 4, 10), 2, 2)
        thumb = t.map(thumb)
    return path.united(thumb).simplified()


def _draw_hand_open(p: QPainter, badge: str | None) -> tuple[int, int]:
    _stroke(p, _hand(False), WHITE)
    return 14, 15


def _draw_hand_closed(p: QPainter, badge: str | None) -> tuple[int, int]:
    _stroke(p, _hand(True), WHITE)
    return 14, 17


def _zoom(p: QPainter, sign: str | None) -> tuple[int, int]:
    handle = QPainterPath()
    handle.moveTo(17.5, 17.5)
    handle.lineTo(21.5, 21.5)
    handle.lineTo(28.5, 28.5)
    p.setPen(QPen(WHITE, 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(handle)
    p.setPen(QPen(BLACK, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    path = QPainterPath()
    _line(path, (20.5, 20.5), (27.5, 27.5))
    p.drawPath(path)
    lens = QPainterPath()
    lens.addEllipse(QPointF(11.5, 11.5), 8, 8)
    _stroke(p, lens, WHITE)
    sign_path = QPainterPath()
    if sign in ("+", "-"):
        _line(sign_path, (8.5, 11.5), (14.5, 11.5))
    if sign == "+":
        _line(sign_path, (11.5, 8.5), (11.5, 14.5))
    if sign:
        p.setPen(QPen(BLACK, 1.0))
        p.drawPath(sign_path)
    return 11, 11


def _draw_zoom_in(p: QPainter, badge: str | None) -> tuple[int, int]:
    return _zoom(p, "+")


def _draw_zoom_out(p: QPainter, badge: str | None) -> tuple[int, int]:
    return _zoom(p, "-")


def _draw_zoom_limit(p: QPainter, badge: str | None) -> tuple[int, int]:
    return _zoom(p, None)   # далі масштабувати нікуди — лупа порожня


def _draw_rotate(p: QPainter, badge: str | None) -> tuple[int, int]:
    # Дуга з вістрями на обох кінцях
    arc = QPainterPath()
    cx, cy, r = 15.5, 25.5, 11.0
    rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)
    arc.arcMoveTo(rect, 35)
    arc.arcTo(rect, 35, 110)
    _stroke(p, arc)
    heads = QPainterPath()
    for deg, turn in ((35, 1), (145, -1)):
        rad = math.radians(deg)
        x, y = cx + r * math.cos(rad), cy - r * math.sin(rad)
        # дотична в кінці дуги, спрямована назовні
        tx, ty = math.sin(rad) * turn, math.cos(rad) * turn
        nx, ny = -ty, tx
        _line(heads, (x - tx * 4.5 - nx * 3, y - ty * 4.5 - ny * 3), (x, y),
              (x - tx * 4.5 + nx * 3, y - ty * 4.5 + ny * 3))
    _stroke(p, heads)
    return 15, 15


def _draw_ibeam_vertical(p: QPainter, badge: str | None) -> tuple[int, int]:
    # Курсор «Вертикального тексту», як у CS5: I-подібний, лежить горизонтально
    path = QPainterPath()
    _line(path, (9.5, 15.5), (21.5, 15.5))
    _line(path, (9.5, 12.5), (9.5, 18.5))
    _line(path, (21.5, 12.5), (21.5, 18.5))
    _stroke(p, path)
    return 15, 15


def _draw_resize(p: QPainter, angle: int) -> tuple[int, int]:
    _stroke(p, _double_arrow(15.5, 15.5, 22, angle), BLACK, halo=3.0)
    return 15, 15


SHAPES = {
    "crosshair": _draw_crosshair, "precise": _draw_precise, "eyedropper": _draw_eyedropper,
    "lasso": _draw_lasso, "polygonal_lasso": _draw_polygonal_lasso, "magic_wand": _draw_magic_wand,
    "crop": _draw_crop, "paint_bucket": _draw_paint_bucket, "target": _draw_target,
    "patch": _draw_patch, "red_eye": _draw_red_eye, "move": _draw_move, "pointer": _draw_pointer,
    "move_selection": _draw_move_selection, "hand_open": _draw_hand_open,
    "hand_closed": _draw_hand_closed, "zoom_in": _draw_zoom_in, "zoom_out": _draw_zoom_out,
    "zoom_limit": _draw_zoom_limit, "rotate": _draw_rotate,
    "ibeam_vertical": _draw_ibeam_vertical,
}


def render(spec: Cursor, dpr: float = 1.0) -> tuple[QPixmap, tuple[int, int]]:
    """Намалювати курсор: картинка (з урахуванням щільності екрана) і гаряча точка
    в логічних пікселях."""
    dpr = max(1.0, dpr)
    pixmap = QPixmap(round(SIZE * dpr), round(SIZE * dpr))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if spec.shape == "resize":
        hot = _draw_resize(p, spec.angle)
    else:
        hot = SHAPES[spec.shape](p, spec.badge)
    p.end()
    return pixmap, hot


@lru_cache(maxsize=256)
def _cached(key: str, spec: Cursor, dpr: float) -> QCursor:
    if spec.shape in QT_SHAPES:
        return QCursor(QT_SHAPES[spec.shape])
    pixmap, (hx, hy) = render(spec, dpr)
    return QCursor(pixmap, hx, hy)


def cursor(spec: Cursor | str, dpr: float = 1.0) -> QCursor:
    """QCursor для форми (Cursor або назва форми без значка)."""
    if isinstance(spec, str):
        spec = Cursor(spec)
    return _cached(spec.key, spec, round(dpr * 4) / 4)
