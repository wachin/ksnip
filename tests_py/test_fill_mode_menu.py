from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from ksnip_py.canvas import FillMode, OverlayItem, Tool
from ksnip_py.main_window import MainWindow


class TextFillModeMenuTest(unittest.TestCase):
    """The Text tool picks its three fill modes from a drop-down."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.window = MainWindow()
        self.canvas = self.window.current_canvas()
        image = QImage(500, 400, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        self.canvas.set_image(image)
        self.text_item = OverlayItem(
            Tool.TEXT, QPoint(50, 50), QPoint(220, 110), QColor("#ff0000"), 2
        )
        self.text_item.text = "Hola"
        self.canvas._items = [self.text_item]
        self.window.text_action.trigger()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        self.canvas.state.dirty = False
        self.window.deleteLater()

    def test_the_text_tool_offers_three_checked_modes(self):
        button = self.window.fill_mode_button
        menu = button.menu()

        self.assertIsNotNone(menu)
        self.assertEqual(
            [action.text() for action in menu.actions()],
            ["Border and Fill", "Border and No Fill", "No Border and No Fill"],
        )
        self.assertTrue(all(action.isCheckable() for action in menu.actions()))
        self.assertTrue(all(not action.icon().isNull() for action in menu.actions()))
        # Large icons, like the Arrange drop-down, but tighter rows.
        self.assertIn("QMenu::icon", menu.styleSheet())
        self.assertIn("padding: 4px 26px 4px", menu.styleSheet())
        self.assertIn("height: 32px", menu.styleSheet())

    def test_the_check_follows_the_active_mode(self):
        menu = self.window.fill_mode_button.menu()
        checked = [action for action in menu.actions() if action.isChecked()]

        self.assertEqual(len(checked), 1)
        expected = {
            "Border and Fill": "fillType_borderAndFill",
            "Border and No Fill": "fillType_borderAndNoFill",
            "No Border and No Fill": "fillType_noBorderAndNoFill",
        }[checked[0].text()]
        self.assertEqual(
            self.window._icon_names_by_cache_key[
                self.window.fill_mode_button.icon().cacheKey()
            ],
            expected,
        )

    def test_choosing_a_mode_updates_the_button_icon_and_the_check(self):
        menu = self.window.fill_mode_button.menu()

        self.window._choose_fill_mode(FillMode.BORDER_AND_NO_FILL)

        self.assertEqual(
            self.window._icon_names_by_cache_key[
                self.window.fill_mode_button.icon().cacheKey()
            ],
            "fillType_borderAndNoFill",
        )
        self.assertEqual(
            [action.isChecked() for action in menu.actions()], [False, True, False]
        )

    def test_choosing_a_mode_applies_it_to_the_selected_text(self):
        self.canvas._select_single_item(0)

        self.window._choose_fill_mode(FillMode.NO_BORDER_AND_NO_FILL)

        self.assertEqual(self.text_item.fill_mode, FillMode.NO_BORDER_AND_NO_FILL)

    def test_other_tools_keep_the_cycling_button(self):
        self.window.rect_action.trigger()

        self.assertIsNone(self.window.fill_mode_button.menu())
        before = self.window._current_fill_mode_value()
        self.window._cycle_fill_mode()

        self.assertNotEqual(self.window._current_fill_mode_value(), before)


if __name__ == "__main__":
    unittest.main()
