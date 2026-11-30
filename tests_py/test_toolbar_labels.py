from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QToolButton

from ksnip_py.main_window import MainWindow


class ToolbarLabelsTest(unittest.TestCase):
    """Save, Copy, Undo and Redo show only an icon; the text lives in the tooltip."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.window = MainWindow()
        self.addCleanup(self.window.close)
        self.toolbar = self.window.main_toolbar

    def _button(self, action_name: str) -> QToolButton:
        action = getattr(self.window, action_name)
        button = self.toolbar.widgetForAction(action)
        self.assertIsInstance(button, QToolButton, f"{action_name} has no button")
        return button

    def test_the_common_actions_are_icon_only(self):
        for name in ("save_action", "copy_action", "undo_action", "redo_action"):
            button = self._button(name)
            self.assertEqual(
                button.toolButtonStyle(),
                Qt.ToolButtonStyle.ToolButtonIconOnly,
                f"{name} still shows its text",
            )

    def test_the_other_actions_keep_their_text(self):
        for name in ("crop_action", "cut_action"):
            button = self._button(name)
            self.assertEqual(
                button.toolButtonStyle(),
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon,
                f"{name} lost its text",
            )

    def test_the_icon_only_buttons_explain_themselves_on_hover(self):
        for name, label in (
            ("save_action", "Save"),
            ("copy_action", "Copy"),
            ("undo_action", "Undo"),
            ("redo_action", "Redo"),
        ):
            action = getattr(self.window, name)
            tooltip = action.toolTip()
            self.assertTrue(tooltip.startswith(label), f"{name}: {tooltip!r}")
            self.assertIn("(", tooltip, f"{name} tooltip has no shortcut: {tooltip!r}")

    def test_the_capture_button_keeps_its_label(self):
        self.assertEqual(
            self.toolbar.widgetForAction(self.window.save_action).toolButtonStyle(),
            Qt.ToolButtonStyle.ToolButtonIconOnly,
        )
        # The split capture button is a custom widget; it must still be labelled.
        self.assertTrue(self.window.capture_menu_button.toolTip())


if __name__ == "__main__":
    unittest.main()
