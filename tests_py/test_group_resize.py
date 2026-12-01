from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from ksnip_py.canvas import AnnotationCanvas, OverlayItem, Tool


class GroupResizeTest(unittest.TestCase):
    """Two or more selected items share one box with eight handles."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.canvas = AnnotationCanvas()
        image = QImage(400, 300, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        self.canvas.set_image(image)
        self.canvas.resize(400, 300)
        self.canvas.show()
        self.app.processEvents()
        self.addCleanup(self.canvas.close)
        self.addCleanup(self.canvas.deleteLater)
        self.rect = OverlayItem(
            Tool.RECT, QPoint(40, 40), QPoint(140, 120), QColor("#e03131"), 3
        )
        self.ellipse = OverlayItem(
            Tool.ELLIPSE, QPoint(200, 150), QPoint(320, 260), QColor("#1c7ed6"), 3
        )
        self.canvas._items = [self.rect, self.ellipse]
        self.canvas.set_tool(Tool.SELECT)
        self.canvas._selected_item_indices = [0, 1]
        self.canvas._primary_selected_item_index = 1
        self.canvas._refresh()

    def _bounds(self) -> QRect:
        bounds = self.canvas.selection_bounds()
        self.assertIsNotNone(bounds)
        return bounds

    def test_the_box_wraps_both_items(self):
        bounds = self._bounds()

        self.assertTrue(bounds.contains(QRect(self.rect.start, self.rect.end).normalized()))
        self.assertTrue(
            bounds.contains(QRect(self.ellipse.start, self.ellipse.end).normalized())
        )
        self.assertEqual(bounds.topLeft(), QPoint(40, 40))

    def test_the_box_has_eight_handles(self):
        handles = self.canvas._group_handle_points(self._bounds())

        self.assertEqual(
            set(handles),
            {
                "top_left",
                "top",
                "top_right",
                "left",
                "right",
                "bottom_left",
                "bottom",
                "bottom_right",
            },
        )

    def test_dragging_a_corner_scales_every_item(self):
        bounds = QRect(self._bounds())
        self.canvas._begin_group_resize("bottom_right")

        self.assertTrue(
            self.canvas._drag_group_resize(QPoint(bounds.right() * 2, bounds.bottom() * 2))
        )
        self.canvas._finish_group_resize()

        self.assertGreater(self.ellipse.end.x(), 320)
        # The stroke width is a style, so it does not grow with the box.
        self.assertEqual(self.rect.pen_width, 3)
        # The opposite corner of the box stays put, so the contents grow from it.
        grown = self.canvas.selection_bounds()
        self.assertIsNotNone(grown)
        self.assertEqual(grown.topLeft(), bounds.topLeft())

    def test_dragging_a_side_changes_only_that_dimension(self):
        bounds = QRect(self._bounds())
        self.canvas._begin_group_resize("right")

        self.canvas._drag_group_resize(QPoint(bounds.right() * 2, bounds.center().y()))
        self.canvas._finish_group_resize()

        self.assertGreater(self.ellipse.end.x(), 320)
        self.assertEqual(self.ellipse.end.y(), 260, "the height must not change")
        self.assertEqual(self.rect.end.y(), 120)

    def test_shift_keeps_the_aspect_ratio(self):
        bounds = QRect(self._bounds())
        ratio = bounds.width() / bounds.height()
        self.canvas._begin_group_resize("bottom_right")

        self.canvas._drag_group_resize(
            QPoint(bounds.right() * 2, bounds.bottom() + 4), keep_ratio=True
        )
        self.canvas._finish_group_resize()

        grown = self.canvas.selection_bounds()
        self.assertIsNotNone(grown)
        self.assertAlmostEqual(grown.width() / grown.height(), ratio, delta=0.05)

    def test_undo_restores_the_original_geometry(self):
        start = (QPoint(self.rect.start), QPoint(self.ellipse.end))
        self.canvas._begin_group_resize("bottom_right")
        self.canvas._drag_group_resize(QPoint(500, 400))
        self.canvas._finish_group_resize()

        self.canvas.undo()

        self.assertEqual(self.canvas._items[0].start, start[0])
        self.assertEqual(self.canvas._items[1].end, start[1])

    def test_the_box_never_collapses(self):
        self.canvas._begin_group_resize("bottom_right")

        self.canvas._drag_group_resize(QPoint(-50, -50))
        self.canvas._finish_group_resize()

        bounds = self.canvas.selection_bounds()
        self.assertIsNotNone(bounds)
        self.assertGreaterEqual(bounds.width(), self.canvas._MIN_GROUP_SIZE - 1)
        self.assertGreaterEqual(bounds.height(), self.canvas._MIN_GROUP_SIZE - 1)

    def test_clicking_a_group_handle_starts_the_resize(self):
        from PyQt6.QtTest import QTest

        bounds = QRect(self._bounds())
        handle = QPoint(bounds.right(), bounds.bottom())

        QTest.mousePress(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, handle
        )
        self.assertIsNotNone(self.canvas._group_resize_handle)
        target = QPoint(handle.x() + 40, handle.y() + 20)
        QTest.mouseMove(self.canvas, target)
        QTest.mouseRelease(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, target
        )

        self.assertGreater(self.ellipse.end.x(), 320)
        self.assertIsNone(self.canvas._group_resize_handle)

    def test_shift_click_adds_with_a_drawing_tool(self):
        from PyQt6.QtTest import QTest

        self.canvas.set_tool(Tool.RECT)
        self.canvas._clear_selection()
        first = QRect(self.rect.start, self.rect.end).center()
        second = QRect(self.ellipse.start, self.ellipse.end).center()

        QTest.mouseClick(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, first
        )
        QTest.mouseClick(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, second
        )

        self.assertEqual(self.canvas.selected_item_count(), 2)
        self.assertIsNotNone(self.canvas.selection_bounds())

    def test_a_drag_notifies_once_when_it_finishes(self):
        """Moving must not run the whole UI refresh on every mouse move."""

        from PyQt6.QtTest import QTest

        self.canvas._select_single_item(0)
        events: list[int] = []
        self.canvas.changed.connect(lambda: events.append(1))
        start = QRect(self.rect.start, self.rect.end).center()
        QTest.mousePress(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start
        )
        events.clear()

        for step in range(4):
            QTest.mouseMove(
                self.canvas, QPoint(start.x() + step * 5, start.y() + step * 3)
            )

        self.assertEqual(events, [], "a move refreshed the whole interface")
        QTest.mouseRelease(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(start.x() + 20, start.y() + 12),
        )
        self.assertEqual(len(events), 1)
        self.assertNotEqual(self.rect.start, QPoint(40, 40))

    def test_a_single_selection_has_no_group_box(self):
        self.canvas._select_single_item(0)

        self.assertIsNone(self.canvas.selection_bounds())

    def test_the_corner_handles_show_a_resize_cursor(self):
        bounds = self._bounds()

        self.canvas._update_cursor_for_point(bounds.bottomRight())
        self.assertEqual(self.canvas.cursor().shape(), Qt.CursorShape.SizeFDiagCursor)

        self.canvas._update_cursor_for_point(QPoint(bounds.center()))
        self.assertEqual(self.canvas.cursor().shape(), Qt.CursorShape.ArrowCursor)


if __name__ == "__main__":
    unittest.main()
