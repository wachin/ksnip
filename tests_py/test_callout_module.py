from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, QRect, QSize
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath
from PyQt6.QtWidgets import QApplication

from ksnip_py.callout import (
    CALLOUT_MAX_TEXT_WIDTH,
    CalloutBubble,
    CalloutStyle,
    callout_style,
    paint_callout,
    text_margins,
)


class CalloutModuleTest(unittest.TestCase):
    """The reusable module must work on its own (no ksnip canvas involved)."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.font = QFont("Sans Serif", 14)
        self.bubble = CalloutBubble(
            QRect(40, 40, 220, 110), QPoint(90, 210), CalloutStyle.RECTANGULAR
        )

    def test_style_values_are_the_stored_strings(self):
        self.assertEqual([style.value for style in CalloutStyle], ["rectangular", "round", "cloud"])
        self.assertIs(callout_style("cloud"), CalloutStyle.CLOUD)
        self.assertIs(callout_style("nonsense"), CalloutStyle.RECTANGULAR)

    def test_each_style_builds_its_own_path(self):
        shapes = {}
        for style in CalloutStyle:
            self.bubble.style = style
            path = self.bubble.bubble_path()
            self.assertIsInstance(path, QPainterPath)
            self.assertFalse(path.isEmpty())
            shapes[style] = path.elementCount()

        self.assertEqual(len(set(shapes.values())), 3, shapes)

    def test_the_tail_base_is_inside_the_bubble(self):
        self.bubble.tail = QPoint(90, 220)

        polygon = self.bubble.tail_polygon()

        rect = self.bubble.bubble_rect()
        self.assertTrue(rect.contains(polygon[0]))
        self.assertTrue(rect.contains(polygon[1]))
        self.assertEqual(polygon[2], QPoint(90, 220))

    def test_fit_text_grows_the_bubble_and_keeps_the_anchor(self):
        original = QRect(self.bubble.rect)

        grown = self.bubble.fit_text(self.font, "Hola, esto es un texto bastante largo " * 3)

        self.assertEqual(grown.topLeft(), original.topLeft())
        self.assertGreater(grown.height(), original.height())

    def test_fit_text_never_shrinks_below_the_drawn_size(self):
        original = QRect(self.bubble.rect)

        self.bubble.fit_text(self.font, "Hola", minimum=original)

        self.assertEqual(self.bubble.rect, original)

    def test_the_width_stops_at_the_maximum(self):
        size = self.bubble.required_size(self.font, "palabra " * 80)

        self.assertLessEqual(size.width(), CALLOUT_MAX_TEXT_WIDTH)
        self.assertGreater(size.height(), self.bubble.rect.height())

    def test_paint_draws_the_bubble_fill_and_outline(self):
        image = QImage(320, 300, QImage.Format.Format_ARGB32)
        image.fill(QColor("#9db3c7"))
        painter = QPainter(image)
        try:
            self.bubble.paint(
                painter,
                fill=QColor("#ffffff"),
                border=QColor("#000000"),
                pen_width=2,
                font=self.font,
                text="Hola",
                text_color=QColor("#000000"),
            )
        finally:
            painter.end()

        self.assertEqual(image.pixelColor(150, 95).name(), "#ffffff")
        self.assertEqual(image.pixelColor(40, 40).name(), "#000000")

    def test_paint_without_fill_or_border_leaves_the_background(self):
        image = QImage(320, 300, QImage.Format.Format_ARGB32)
        image.fill(QColor("#9db3c7"))
        painter = QPainter(image)
        try:
            self.bubble.paint(
                painter,
                fill=None,
                border=None,
                pen_width=2,
                font=self.font,
                text="",
            )
        finally:
            painter.end()

        self.assertEqual(image.pixelColor(150, 95).name(), "#9db3c7")

    def test_hit_test_covers_the_bubble_and_the_tail(self):
        self.bubble.tail = QPoint(90, 220)
        polygon = self.bubble.tail_polygon()
        centroid = QPoint(
            (polygon[0].x() + polygon[1].x() + polygon[2].x()) // 3,
            (polygon[0].y() + polygon[1].y() + polygon[2].y()) // 3,
        )

        self.assertTrue(self.bubble.hit_test(QPoint(150, 95)))
        self.assertTrue(self.bubble.hit_test(centroid))
        self.assertFalse(self.bubble.hit_test(QPoint(320, 20)))

        self.bubble.style = CalloutStyle.CLOUD
        circle, _radius = self.bubble.tail_circles()[0]
        self.assertTrue(self.bubble.hit_test(circle))

    def test_the_cloud_tail_is_a_row_of_thought_bubbles(self):
        self.bubble.style = CalloutStyle.CLOUD
        self.bubble.tail = QPoint(60, 250)

        circles = self.bubble.tail_circles()

        self.assertEqual(len(circles), 3)
        radii = [radius for _center, radius in circles]
        self.assertEqual(radii, sorted(radii, reverse=True))
        self.assertEqual(self.bubble.tail_point(), QPoint(60, 250))
        # The last bubble sits near the tip, the first one near the cloud.
        self.assertLess(circles[0][1], 40)

    def test_each_shape_has_its_own_text_area(self):
        self.bubble.style = CalloutStyle.RECTANGULAR
        rect_margins = self.bubble.text_margins(2)
        self.bubble.style = CalloutStyle.ROUND
        round_margins = self.bubble.text_margins(2)
        self.bubble.style = CalloutStyle.CLOUD
        cloud_margins = self.bubble.text_margins(2)

        self.assertLess(rect_margins[0], round_margins[0])
        self.assertLess(round_margins[0], cloud_margins[0])
        self.assertLess(rect_margins[1], cloud_margins[1])

    def test_a_small_cloud_keeps_its_proportions(self):
        self.bubble.style = CalloutStyle.CLOUD
        self.bubble.rect = QRect(0, 0, 80, 60)
        drawn = QRect(self.bubble.rect)

        grown = self.bubble.fit_text(
            self.font,
            "Hola como estan",
            max_width=round(drawn.width() * 1.6),
            minimum=drawn,
        )

        self.assertLessEqual(grown.width(), round(drawn.width() * 1.6))
        self.assertGreaterEqual(grown.height(), round(grown.width() * 0.4))

    def test_the_cloud_grows_when_the_text_needs_more_height(self):
        self.bubble.style = CalloutStyle.CLOUD
        original = QRect(self.bubble.rect)

        grown = self.bubble.fit_text(self.font, "palabra " * 60, minimum=original)

        self.assertGreater(grown.height(), original.height())

    def test_the_one_call_helper_paints(self):
        image = QImage(320, 300, QImage.Format.Format_ARGB32)
        image.fill(QColor("#9db3c7"))
        painter = QPainter(image)
        try:
            paint_callout(
                painter,
                QRect(40, 40, 220, 110),
                QPoint(90, 210),
                "round",
                fill=QColor("#ffffff"),
                border=QColor("#000000"),
                font=self.font,
            )
        finally:
            painter.end()

        self.assertEqual(image.pixelColor(150, 95).name(), "#ffffff")

    def test_text_margins_follow_the_stroke(self):
        self.assertEqual(text_margins(2), (10, 8))
        self.assertGreater(text_margins(8)[0], text_margins(2)[0])

    def test_the_bubble_can_be_moved_without_losing_its_size(self):
        size = QSize(self.bubble.rect.size())

        self.bubble.move_to(QPoint(10, 20))

        self.assertEqual(self.bubble.rect.topLeft(), QPoint(10, 20))
        self.assertEqual(self.bubble.rect.size(), size)


if __name__ == "__main__":
    unittest.main()
