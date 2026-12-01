"""Mirroring the selected annotations (and the image when nothing is selected).

Run with:  QT_QPA_PLATFORM=offscreen python -m pytest tests_py/test_mirror.py
"""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from ksnip_py.canvas import AnnotationCanvas, OverlayItem, Tool
from ksnip_py.main_window import MainWindow


class MirrorCanvasTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.canvas = AnnotationCanvas()
        image = QImage(600, 400, QImage.Format.Format_ARGB32)
        image.fill(QColor("#dfe7ee"))
        self.canvas.set_image(image)
        self.canvas.resize(600, 400)
        self.canvas.show()
        self.app.processEvents()
        self.addCleanup(self.canvas.close)
        self.addCleanup(self.canvas.deleteLater)

    def _select(self, *items):
        self.canvas._items = list(items)
        self.canvas._selected_item_indices = list(range(len(items)))
        self.canvas._primary_selected_item_index = len(items) - 1
        self.canvas._refresh()

    def test_without_a_selection_nothing_happens(self):
        self._select()
        self.assertFalse(self.canvas.mirror_selected_items("horizontal"))
        self.assertFalse(self.canvas.mirror_selected_items("vertical"))
        self.assertFalse(self.canvas.mirror_selected_items("diagonal"))

    def test_an_arrow_flips_its_direction(self):
        arrow = OverlayItem(Tool.ARROW, QPoint(100, 100), QPoint(160, 140), QColor("#000000"), 3)
        self._select(arrow)

        self.assertTrue(self.canvas.mirror_selected_items("horizontal"))

        self.assertEqual(arrow.start, QPoint(160, 100))
        self.assertEqual(arrow.end, QPoint(100, 140))

    def test_a_pen_flips_all_its_points(self):
        pen = OverlayItem(Tool.PEN, QPoint(50, 50), QPoint(50, 50), QColor("#000000"), 3)
        pen.points = [QPoint(50, 50), QPoint(80, 70), QPoint(110, 50)]
        self._select(pen)

        self.assertTrue(self.canvas.mirror_selected_items("vertical"))

        # The pen bounds are (50, 50)-(110, 70), so it flips around y = 60.
        self.assertEqual(pen.points[0], QPoint(50, 70))
        self.assertEqual(pen.points[1], QPoint(80, 50))
        self.assertEqual(pen.points[2], QPoint(110, 70))

    def test_a_callout_tail_flips_with_the_shape(self):
        callout = OverlayItem(Tool.CALLOUT, QPoint(60, 60), QPoint(200, 150), QColor("#000000"), 2)
        callout.fill_color = QColor("#ffffff")
        callout.callout_style = "cloud"
        callout.tail = QPoint(130, 220)
        self._select(callout)

        self.assertTrue(self.canvas.mirror_selected_items("vertical"))

        bubble = callout.callout_bubble_rect()
        self.assertLess(callout.callout_tail_point().y(), bubble.top())
        # The shape flips in place, so it stays in the same area.
        self.assertTrue(QRect(50, 50, 200, 190).contains(bubble))

    def test_an_image_item_flips_its_pixels(self):
        sticker = OverlayItem(Tool.STICKER, QPoint(10, 10), QPoint(60, 60), QColor("#000000"), 0)
        sticker.image = QImage(4, 4, QImage.Format.Format_ARGB32)
        sticker.image.fill(QColor("#ff0000"))
        sticker.image.setPixelColor(0, 0, QColor("#00ff00"))
        self._select(sticker)

        self.assertTrue(self.canvas.mirror_selected_items("horizontal"))

        self.assertEqual(sticker.image.pixelColor(0, 0).name(), "#ff0000")
        self.assertEqual(sticker.image.pixelColor(3, 0).name(), "#00ff00")

    def test_a_group_swaps_sides(self):
        left = OverlayItem(Tool.RECT, QPoint(40, 40), QPoint(90, 90), QColor("#e03131"), 3)
        right = OverlayItem(Tool.RECT, QPoint(210, 40), QPoint(260, 90), QColor("#1c7ed6"), 3)
        self._select(left, right)

        self.assertTrue(self.canvas.mirror_selected_items("horizontal"))

        # The selection spans x = 40..260, so it flips around x = 150.
        self.assertEqual(left.start, QPoint(260, 40))
        self.assertEqual(right.start, QPoint(90, 40))


class MirrorWindowTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.window = MainWindow()
        self.canvas = self.window.current_canvas()
        image = QImage(400, 300, QImage.Format.Format_ARGB32)
        image.fill(QColor("#dfe7ee"))
        self.canvas.set_image(image)
        self.window._update_actions()
        self.app.processEvents()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        self.canvas.state.dirty = False
        self.window.deleteLater()

    def test_the_main_toolbar_offers_both_mirror_buttons(self):
        toolbar = self.window.main_toolbar
        actions = toolbar.actions()
        self.assertIn(self.window.mirror_horizontal_action, actions)
        self.assertIn(self.window.mirror_vertical_action, actions)

        button = toolbar.widgetForAction(self.window.mirror_horizontal_action)
        self.assertEqual(button.toolButtonStyle(), Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.assertIn("horizontally", button.toolTip())

    def test_the_crop_button_hides_its_text_but_keeps_the_tooltip(self):
        button = self.window.main_toolbar.widgetForAction(self.window.crop_action)

        self.assertEqual(button.toolButtonStyle(), Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.assertEqual(button.text(), "Crop")
        self.assertEqual(button.toolTip(), "Crop")

    def test_the_actions_are_enabled_with_an_image(self):
        self.assertTrue(self.window.mirror_horizontal_action.isEnabled())
        self.assertTrue(self.window.mirror_vertical_action.isEnabled())

    def test_a_selection_is_mirrored_and_the_image_otherwise(self):
        arrow = OverlayItem(Tool.ARROW, QPoint(50, 50), QPoint(150, 100), QColor("#000000"), 3)
        self.canvas._items = [arrow]
        self.canvas._selected_item_indices = [0]
        self.canvas._primary_selected_item_index = 0
        self.canvas._refresh()

        self.window.mirror_horizontal_action.trigger()
        self.app.processEvents()
        self.assertEqual(arrow.start.x(), 150)
        self.assertEqual(self.window.status_label.text(), "Mirrored selected items")

        self.canvas._clear_selection()
        self.canvas._refresh()
        before = self.canvas.image().pixelColor(0, 0).name()
        self.window.mirror_horizontal_action.trigger()
        self.app.processEvents()
        self.assertEqual(self.canvas.image().pixelColor(0, 0).name(), before)
        self.assertIn("Flipped image", self.window.status_label.text())


if __name__ == "__main__":
    unittest.main()
