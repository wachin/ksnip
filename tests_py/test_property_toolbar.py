from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from ksnip_py.main_window import MainWindow


class PropertyToolbarStabilityTest(unittest.TestCase):
    """Switching tools must not rebuild the properties bar (it flickered)."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.window = MainWindow()
        self.canvas = self.window.current_canvas()
        image = QImage(600, 400, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        self.canvas.set_image(image)
        self.window.show()
        QApplication.processEvents()
        self.window._update_actions()
        QApplication.processEvents()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        self.canvas.state.dirty = False
        self.window.hide()
        self.window.deleteLater()

    def _switch(self, action):
        action.trigger()
        QApplication.processEvents()

    def test_switching_tools_keeps_the_same_actions(self):
        self._switch(self.window.rect_action)
        actions = list(self.window.properties_toolbar.actions())
        self.assertTrue(actions)

        for action in (
            self.window.text_action,
            self.window.callout_action,
            self.window.arrow_action,
            self.window.select_action,
            self.window.rect_action,
        ):
            self._switch(action)
            current = list(self.window.properties_toolbar.actions())
            self.assertEqual(len(current), len(actions))
            self.assertTrue(
                all(self_action is other for self_action, other in zip(actions, current)),
                "the properties toolbar was rebuilt",
            )

    def test_the_groups_follow_the_active_tool(self):
        self._switch(self.window.rect_action)
        self.assertTrue(self.window._property_groups["fill_mode"].isVisible())
        self.assertFalse(self.window._property_groups["font"].isVisible())

        self._switch(self.window.text_action)
        self.assertTrue(self.window._property_groups["font"].isVisible())
        self.assertTrue(self.window._property_groups["style"].isVisible())

        self._switch(self.window.select_action)
        self.assertFalse(self.window._property_groups["font"].isVisible())
        self.assertTrue(self.window._property_groups["handle"].isVisible())


if __name__ == "__main__":
    unittest.main()
