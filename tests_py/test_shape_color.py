from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QToolButton

from ksnip_py.canvas import AnnotationCanvas, OverlayItem, Tool


class ShapeColourTest(unittest.TestCase):
    """Changing the colour with a drawing tool must reach the selected shape."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.canvas = AnnotationCanvas()
        image = QImage(320, 240, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        self.canvas.set_image(image)
        self.canvas.resize(320, 240)
        self.canvas.show()
        self.app.processEvents()
        self.addCleanup(self.canvas.close)
        self.addCleanup(self.canvas.deleteLater)
        self.rect = OverlayItem(
            Tool.RECT, QPoint(20, 20), QPoint(120, 90), QColor("#ff0000"), 3
        )
        self.ellipse = OverlayItem(
            Tool.ELLIPSE, QPoint(140, 20), QPoint(240, 90), QColor("#00aa55"), 3
        )
        self.canvas._items = [self.rect, self.ellipse]
        self.canvas._refresh()

    def test_selection_matches_the_active_tool(self):
        self.canvas.set_tool(Tool.RECT)
        self.canvas._select_single_item(0)
        self.assertTrue(self.canvas.selection_matches_tool())

        self.canvas.set_tool(Tool.ARROW)
        self.assertFalse(self.canvas.selection_matches_tool())

    def test_the_selected_shape_changes_colour(self):
        self.canvas.set_tool(Tool.RECT)
        self.canvas._select_single_item(0)

        self.assertTrue(self.canvas.apply_color_to_selected_item(QColor("#1c7ed6")))

        self.assertEqual(self.rect.color.name(), "#1c7ed6")
        # The fill brush uses the item colour, so the shape itself is repainted.
        self.assertEqual(self.canvas.pixmap().toImage().pixelColor(60, 50).name(), "#1c7ed6")

    def test_an_ellipse_changes_colour_too(self):
        self.canvas.set_tool(Tool.ELLIPSE)
        self.canvas._select_single_item(1)

        self.canvas.apply_color_to_selected_item(QColor("#7048e8"))

        self.assertEqual(self.ellipse.color.name(), "#7048e8")

    def test_nothing_changes_without_a_selection(self):
        self.canvas.set_tool(Tool.RECT)
        self.canvas._clear_selection()

        self.assertFalse(self.canvas.apply_color_to_selected_item(QColor("#1c7ed6")))
        self.assertEqual(self.rect.color.name(), "#ff0000")


class PaletteTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])

    def test_the_palette_keeps_the_designed_colours(self):
        from ksnip_py.color_picker import ColorPaletteMenu

        menu = ColorPaletteMenu()
        self.addCleanup(menu.deleteLater)

        # Eight solid colours plus the four translucent ones from the design.
        self.assertEqual(len(menu._colors), 12)
        self.assertTrue(all(color.alpha() == 255 for color in menu._colors[:8]))
        self.assertTrue(all(color.alpha() == 100 for color in menu._colors[8:]))

    def test_the_custom_button_has_a_drawn_icon(self):
        from ksnip_py.color_picker import ColorPaletteMenu

        menu = ColorPaletteMenu()
        self.addCleanup(menu.deleteLater)
        custom = [
            button
            for button in menu._host.findChildren(QToolButton)
            if button.text() == "" and not button.isCheckable()
        ]

        self.assertTrue(custom, "the custom colour button was not found")
        self.assertFalse(custom[-1].icon().isNull())


if __name__ == "__main__":
    unittest.main()
