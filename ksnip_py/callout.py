"""Reusable callout (speech bubble) geometry, fitting and painting for PyQt6.

This module is deliberately self-contained: it imports only PyQt6 and knows
nothing about ksnip (no canvas, no undo, no project files, no icons). Copy it
into another PyQt6 project and you get the same three shapes, the same tail and
the same "grow to fit the text" logic.

Typical use::

    from callout import CalloutBubble, CalloutStyle

    bubble = CalloutBubble(
        rect=QRect(40, 40, 220, 110),
        tail=QPoint(90, 210),
        style=CalloutStyle.CLOUD,
    )
    # Grow the bubble while the user types (never below the drawn size):
    bubble.fit_text(font, "Hola, ¿qué tal?", minimum=QRect(40, 40, 220, 110))
    # Paint it (fill=None or border=None follows Qt's NoBrush / NoPen):
    bubble.paint(
        painter,
        fill=QColor("#ffffff"),
        border=QColor("#000000"),
        pen_width=2,
        font=font,
        text="Hola, ¿qué tal?",
        text_color=QColor("#000000"),
    )
    # Hit testing for a click inside the bubble or on its tail:
    if bubble.hit_test(point):
        ...

Coordinates are image/widget pixels (no zoom handling): the caller scales the
painter or the rectangle beforehand.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import cos, hypot, pi, sin

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPolygon,
)

CALLOUT_TEXT_PADDING = 10
CALLOUT_TEXT_MIN_PADDING = 8
CALLOUT_MAX_TEXT_WIDTH = 520
CALLOUT_CLOUD_BUMPS = 6
CALLOUT_CLOUD_RADIUS_RATIO = 0.3
CALLOUT_TAIL_INSET_RATIO = 0.12
CALLOUT_TAIL_HALF_RATIO = 0.16


class CalloutStyle(str, Enum):
    """The shapes a callout can take."""

    RECTANGULAR = "rectangular"
    ROUND = "round"
    CLOUD = "cloud"


def callout_style(value: str | CalloutStyle | None) -> CalloutStyle:
    """Coerce a stored string into a :class:`CalloutStyle`, defaulting safely."""

    if isinstance(value, CalloutStyle):
        return value
    try:
        return CalloutStyle(str(value))
    except (TypeError, ValueError):
        return CalloutStyle.RECTANGULAR


def text_margins(pen_width: int = 2) -> tuple[int, int]:
    """Inner padding of the bubble, wide enough for a visible stroke."""

    pad = max(CALLOUT_TEXT_MIN_PADDING, int(pen_width) * 2 + 6)
    return pad, max(6, pad - 2)


@dataclass
class CalloutBubble:
    """A bubble rectangle, a tail tip and the shape between them."""

    rect: QRect
    tail: QPoint
    style: CalloutStyle = CalloutStyle.RECTANGULAR

    # ── basic geometry ────────────────────────────────────────────────
    def bubble_rect(self) -> QRect:
        return QRect(self.rect).normalized()

    def tail_point(self) -> QPoint:
        return QPoint(self.tail)

    def inner_rect(self, pen_width: int = 2) -> QRect:
        pad_x, pad_y = text_margins(pen_width)
        return self.bubble_rect().adjusted(pad_x, pad_y, -pad_x, -pad_y)

    def move_to(self, top_left: QPoint) -> None:
        size = self.bubble_rect().size()
        self.rect = QRect(QPoint(top_left), size)

    # ── outline ───────────────────────────────────────────────────────
    def edge_point(self, target: QPoint) -> QPoint:
        """Point of the bubble outline in the direction of ``target``."""

        bubble = self.bubble_rect()
        center = bubble.center()
        dx = target.x() - center.x()
        dy = target.y() - center.y()
        if dx == 0 and dy == 0:
            return QPoint(center)
        half_width = max(1.0, bubble.width() / 2.0)
        half_height = max(1.0, bubble.height() / 2.0)
        scale = min(half_width / max(abs(dx), 0.001), half_height / max(abs(dy), 0.001))
        return QPoint(round(center.x() + dx * scale), round(center.y() + dy * scale))

    def bubble_path(self) -> QPainterPath:
        bubble = self.bubble_rect()
        path = QPainterPath()
        if self.style is CalloutStyle.CLOUD:
            radius = min(bubble.width(), bubble.height()) * CALLOUT_CLOUD_RADIUS_RATIO
            if radius < 2:
                path.addRect(QRectF(bubble))
                return path
            center_x = bubble.center().x()
            center_y = bubble.center().y()
            ring_x = max(0.0, bubble.width() / 2.0 - radius)
            ring_y = max(0.0, bubble.height() / 2.0 - radius)
            core = QPainterPath()
            core.addEllipse(
                QRectF(bubble).adjusted(
                    radius * 0.2, radius * 0.2, -radius * 0.2, -radius * 0.2
                )
            )
            path = path.united(core)
            for index in range(CALLOUT_CLOUD_BUMPS):
                angle = 2 * pi * index / CALLOUT_CLOUD_BUMPS
                center = QPointF(
                    center_x + ring_x * cos(angle),
                    center_y + ring_y * sin(angle),
                )
                circle = QPainterPath()
                circle.addEllipse(center, radius, radius)
                path = path.united(circle)
            return path
        if self.style is CalloutStyle.ROUND:
            radius = min(18.0, bubble.width() / 3.5, bubble.height() / 3.5)
            path.addRoundedRect(QRectF(bubble), radius, radius)
            return path
        path.addRect(QRectF(bubble))
        return path

    def tail_polygon(self) -> QPolygon:
        bubble = self.bubble_rect()
        tail = self.tail_point()
        center = bubble.center()
        base = self.edge_point(tail)
        dx = tail.x() - center.x()
        dy = tail.y() - center.y()
        length = max(1.0, hypot(dx, dy))
        half = max(6.0, min(bubble.width(), bubble.height()) * CALLOUT_TAIL_HALF_RATIO)
        offset_x = -dy / length * half
        offset_y = dx / length * half
        # Pull the base inside the shape: bumpy (cloud) and curved (round)
        # outlines dip inward, which used to leave the tail floating apart.
        inset = max(4.0, min(bubble.width(), bubble.height()) * CALLOUT_TAIL_INSET_RATIO)
        base_x = base.x() - dx / length * inset
        base_y = base.y() - dy / length * inset
        return QPolygon(
            [
                QPoint(round(base_x + offset_x), round(base_y + offset_y)),
                QPoint(round(base_x - offset_x), round(base_y - offset_y)),
                tail,
            ]
        )

    # ── text fitting ──────────────────────────────────────────────────
    def required_size(
        self,
        font: QFont,
        text: str,
        *,
        max_width: int = CALLOUT_MAX_TEXT_WIDTH,
        minimum: QRect | None = None,
        pen_width: int = 2,
    ) -> QSize:
        """Size needed to hold ``text``; never smaller than ``minimum``."""

        metrics = QFontMetrics(font)
        content = text or " "
        base = QRect(minimum) if minimum is not None else self.bubble_rect()
        pad_x, pad_y = text_margins(pen_width)
        longest = max(
            (metrics.horizontalAdvance(line) for line in content.splitlines()),
            default=0,
        )
        width = max(base.width(), longest + 2 * pad_x)
        width = min(width, max(int(max_width), base.width()))
        inner_width = max(20, width - 2 * pad_x)
        wrapped = metrics.boundingRect(
            QRect(0, 0, inner_width, 100000),
            int(Qt.TextFlag.TextWordWrap),
            content,
        )
        height = max(base.height(), wrapped.height() + 2 * pad_y)
        return QSize(width, height)

    def fit_text(
        self,
        font: QFont,
        text: str,
        *,
        max_width: int = CALLOUT_MAX_TEXT_WIDTH,
        minimum: QRect | None = None,
        pen_width: int = 2,
    ) -> QRect:
        """Grow the bubble (anchored at its top-left) to hold ``text``."""

        base = QRect(self.rect).normalized()
        floor = QRect(minimum) if minimum is not None else base
        size = self.required_size(
            font,
            text,
            max_width=max_width,
            minimum=floor,
            pen_width=pen_width,
        )
        self.rect = QRect(floor.topLeft(), size)
        return QRect(self.rect)

    # ── hit testing ───────────────────────────────────────────────────
    def hit_test(self, point: QPoint) -> bool:
        if self.bubble_rect().contains(point):
            return True
        return self.tail_polygon().containsPoint(point, Qt.FillRule.WindingFill)

    # ── painting ──────────────────────────────────────────────────────
    def paint(
        self,
        painter: QPainter,
        *,
        fill: QColor | None,
        border: QColor | None,
        pen_width: int = 2,
        font: QFont,
        text: str = "",
        text_color: QColor | None = None,
        opacity: float = 1.0,
    ) -> None:
        """Paint the bubble, its tail and the centred text."""

        painter.save()
        try:
            if opacity < 1.0:
                painter.setOpacity(painter.opacity() * opacity)
            painter.setBrush(QColor(fill) if fill is not None else Qt.BrushStyle.NoBrush)
            if border is None:
                painter.setPen(Qt.PenStyle.NoPen)
            else:
                painter.setPen(
                    QPen(
                        QColor(border),
                        max(1, int(pen_width)),
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
            painter.drawPolygon(self.tail_polygon())
            painter.drawPath(self.bubble_path())
            if text:
                painter.setFont(font)
                painter.setPen(QPen(text_color or border or QColor("#000000"), 1))
                painter.drawText(
                    self.inner_rect(pen_width),
                    Qt.AlignmentFlag.AlignHCenter
                    | Qt.AlignmentFlag.AlignVCenter
                    | Qt.TextFlag.TextWordWrap,
                    text,
                )
        finally:
            painter.restore()


def paint_callout(
    painter: QPainter,
    rect: QRect,
    tail: QPoint,
    style: CalloutStyle | str,
    *,
    fill: QColor | None,
    border: QColor | None,
    pen_width: int = 2,
    font: QFont,
    text: str = "",
    text_color: QColor | None = None,
    opacity: float = 1.0,
) -> None:
    """One-call helper for the common case (no bubble object to keep)."""

    CalloutBubble(QRect(rect), QPoint(tail), callout_style(style)).paint(
        painter,
        fill=fill,
        border=border,
        pen_width=pen_width,
        font=font,
        text=text,
        text_color=text_color,
        opacity=opacity,
    )
