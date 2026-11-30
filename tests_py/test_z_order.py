from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from ksnip_py.canvas import AnnotationCanvas, OverlayItem, Tool


def _item(name: int) -> OverlayItem:
    return OverlayItem(
        Tool.RECT,
        QPoint(20 + name * 60, 20),
        QPoint(60 + name * 60, 60),
        QColor("#ff0000"),
        2,
    )


class ZOrderTest(unittest.TestCase):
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
        self.items = [_item(index) for index in range(4)]
        self.canvas._items = list(self.items)
        self.canvas._refresh()

    def _order(self) -> list[OverlayItem]:
        return list(self.canvas._items)

    def _select(self, *indices: int) -> None:
        self.canvas._selected_item_indices = list(indices)
        self.canvas._primary_selected_item_index = indices[-1] if indices else None

    def test_bring_forward_moves_one_step(self):
        self._select(0)

        self.assertTrue(self.canvas.bring_selected_item_forward())

        self.assertEqual(
            self._order(), [self.items[1], self.items[0], self.items[2], self.items[3]]
        )
        self.assertEqual(self.canvas._selected_item_indices, [1])

    def test_bring_forward_at_the_top_does_nothing(self):
        self._select(3)

        self.assertFalse(self.canvas.bring_selected_item_forward())
        self.assertEqual(self._order(), self.items)

    def test_send_backward_moves_one_step(self):
        self._select(2)

        self.assertTrue(self.canvas.send_selected_item_backward())

        self.assertEqual(
            self._order(), [self.items[0], self.items[2], self.items[1], self.items[3]]
        )
        self.assertEqual(self.canvas._selected_item_indices, [1])

    def test_send_backward_at_the_bottom_does_nothing(self):
        self._select(0)

        self.assertFalse(self.canvas.send_selected_item_backward())

    def test_a_block_moves_forward_keeping_its_order(self):
        self._select(1, 2)

        self.assertTrue(self.canvas.bring_selected_item_forward())

        self.assertEqual(
            self._order(), [self.items[0], self.items[3], self.items[1], self.items[2]]
        )
        self.assertEqual(self.canvas._selected_item_indices, [2, 3])

    def test_a_block_moves_backward_keeping_its_order(self):
        self._select(1, 2)

        self.assertTrue(self.canvas.send_selected_item_backward())

        self.assertEqual(
            self._order(), [self.items[1], self.items[2], self.items[0], self.items[3]]
        )
        self.assertEqual(self.canvas._selected_item_indices, [0, 1])

    def test_front_and_back_still_work(self):
        self._select(0)
        self.assertTrue(self.canvas.bring_selected_item_to_front())
        self.assertEqual(self._order()[-1], self.items[0])

        self.assertTrue(self.canvas.send_selected_item_to_back())
        self.assertEqual(self._order()[0], self.items[0])

    def test_place_in_front_of_a_reference(self):
        self._select(0)

        self.assertTrue(self.canvas.place_selected_items_in_front_of(1))

        self.assertEqual(
            self._order(), [self.items[1], self.items[0], self.items[2], self.items[3]]
        )
        self.assertEqual(self.canvas._selected_item_indices, [1])

    def test_place_behind_a_reference(self):
        self._select(3)

        self.assertTrue(self.canvas.place_selected_items_behind(1))

        self.assertEqual(
            self._order(), [self.items[0], self.items[3], self.items[1], self.items[2]]
        )
        self.assertEqual(self.canvas._selected_item_indices, [1])

    def test_a_selection_cannot_be_placed_relative_to_itself(self):
        self._select(1, 2)

        self.assertFalse(self.canvas.place_selected_items_in_front_of(2))
        self.assertEqual(self._order(), self.items)

    def test_reverse_needs_two_items(self):
        self._select(1)

        self.assertFalse(self.canvas.can_reverse_selected_items())
        self.assertFalse(self.canvas.reverse_selected_items())

    def test_reverse_inverts_the_selected_items(self):
        self._select(0, 2)

        self.assertTrue(self.canvas.reverse_selected_items())

        self.assertEqual(
            self._order(), [self.items[2], self.items[1], self.items[0], self.items[3]]
        )

    def test_undo_restores_the_previous_order(self):
        self._select(0)
        self.canvas.bring_selected_item_forward()

        self.canvas.undo()

        self.assertEqual(self._order(), self.items)

    def test_moving_marks_the_canvas_dirty(self):
        self.canvas.state.dirty = False
        self._select(0)

        self.canvas.bring_selected_item_forward()

        self.assertTrue(self.canvas.state.dirty)

    def test_reference_mode_waits_for_a_click(self):
        self._select(0)

        self.assertTrue(self.canvas.begin_order_reference("front"))
        self.assertEqual(self.canvas._order_reference_mode, "front")

        finished = []
        self.canvas.order_reference_finished.connect(lambda: finished.append(True))

        from PyQt6.QtTest import QTest

        # The second item sits at x 80..120; click inside it.
        QTest.mousePress(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(100, 40),
        )
        self.app.processEvents()

        self.assertIsNone(self.canvas._order_reference_mode)
        self.assertTrue(finished)
        # The clicked item is the reference: the selection goes right above it.
        order = self._order()
        self.assertEqual(order.index(self.items[0]), order.index(self.items[1]) + 1)

    def test_escape_cancels_the_reference_mode(self):
        self._select(0)
        self.canvas.begin_order_reference("behind")

        from PyQt6.QtGui import QKeyEvent

        self.canvas.keyPressEvent(
            QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
            )
        )

        self.assertIsNone(self.canvas._order_reference_mode)



class SelectionModifiersTest(unittest.TestCase):
    """Shift and Ctrl both extend the selection, so Reverse becomes available."""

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
        self.items = [_item(0), _item(1)]
        self.canvas._items = list(self.items)
        self.canvas.set_tool(Tool.SELECT)
        self.canvas._refresh()

    def _click(self, item: OverlayItem, modifier: Qt.KeyboardModifier) -> None:
        from PyQt6.QtTest import QTest

        point = QRect(item.start, item.end).center()
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, modifier, point)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, modifier, point)
        self.app.processEvents()

    def test_shift_click_adds_to_the_selection(self):
        self._click(self.items[0], Qt.KeyboardModifier.NoModifier)
        self._click(self.items[1], Qt.KeyboardModifier.ShiftModifier)

        self.assertEqual(self.canvas.selected_item_count(), 2)
        self.assertTrue(self.canvas.can_reverse_selected_items())

    def test_control_click_still_adds_to_the_selection(self):
        self._click(self.items[0], Qt.KeyboardModifier.NoModifier)
        self._click(self.items[1], Qt.KeyboardModifier.ControlModifier)

        self.assertEqual(self.canvas.selected_item_count(), 2)

    def test_shift_click_on_a_selected_item_removes_it(self):
        self._click(self.items[0], Qt.KeyboardModifier.NoModifier)
        self._click(self.items[1], Qt.KeyboardModifier.ShiftModifier)
        self._click(self.items[1], Qt.KeyboardModifier.ShiftModifier)

        self.assertEqual(self.canvas.selected_item_count(), 1)

    def test_shift_selection_enables_reverse_in_the_window(self):
        from ksnip_py.main_window import MainWindow

        window = MainWindow()
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()

        canvas = window.current_canvas()
        if canvas is None:
            self.skipTest("the window has no canvas")
        image = QImage(320, 240, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        canvas.set_image(image)
        canvas._items = [_item(0), _item(1)]
        canvas.set_tool(Tool.SELECT)
        canvas._refresh()
        point = QRect(canvas._items[0].start, canvas._items[0].end).center()

        from PyQt6.QtTest import QTest

        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
        second = QRect(canvas._items[1].start, canvas._items[1].end).center()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, second)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, second)
        self.app.processEvents()

        self.assertEqual(canvas.selected_item_count(), 2)
        self.assertTrue(window.reverse_order_action.isEnabled())


class ArrangeActionsTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])

    def test_the_actions_have_the_expected_shortcuts(self):
        from ksnip_py.main_window import MainWindow

        window = MainWindow()
        self.addCleanup(window.close)

        self.assertEqual(
            window.bring_to_front_action.shortcut().toString(), "Ctrl+Shift+Up"
        )
        self.assertEqual(window.bring_forward_action.shortcut().toString(), "Ctrl+Up")
        self.assertEqual(window.send_backward_action.shortcut().toString(), "Ctrl+Down")
        self.assertEqual(
            window.send_to_back_action.shortcut().toString(), "Ctrl+Shift+Down"
        )

    def test_the_toolbar_button_offers_every_command(self):
        from ksnip_py.main_window import MainWindow

        window = MainWindow()
        self.addCleanup(window.close)

        button = window.arrange_button
        self.assertFalse(button.icon().isNull(), "the Arrange button has no icon")
        self.assertIs(button.menu(), window.arrange_button.menu())
        labels = [
            action.text() for action in button.menu().actions() if not action.isSeparator()
        ]
        self.assertEqual(
            labels,
            [
                "Bring To Front",
                "Bring Forward",
                "Send Backward",
                "Send To Back",
                "In Front of Object...",
                "Behind Object...",
                "Reverse Order",
            ],
        )
        # The button lives in the main toolbar, which is always visible.
        self.assertIn(window.arrange_button, window.main_toolbar.findChildren(type(window.arrange_button)))

    def test_the_drop_down_uses_big_icons_and_tall_rows(self):
        from ksnip_py.main_window import MainWindow

        window = MainWindow()
        self.addCleanup(window.close)
        menu = window.arrange_button.menu()

        sheet = menu.styleSheet()
        self.assertIn("icon-size: 32px", sheet)
        # The icon box is fixed, so the pixmap cannot be stretched to the row.
        self.assertIn("QMenu::icon", sheet)
        self.assertIn("height: 32px", sheet)

        from PyQt6.QtGui import QAction
        from PyQt6.QtWidgets import QMenu

        probe = QMenu()
        plain = probe.addAction("Row")
        self.assertGreater(
            menu.sizeHint().height(), probe.sizeHint().height() + 40,
            "the rows are not taller than a normal menu",
        )
        self.assertIsNotNone(plain)

    def test_the_menu_style_accepts_a_custom_size(self):
        from PyQt6.QtWidgets import QMenu

        from ksnip_py.menu_style import apply_large_icon_menu_style

        menu = QMenu()
        apply_large_icon_menu_style(menu, icon_size=40, padding=10)

        self.assertIn("icon-size: 40px", menu.styleSheet())
        self.assertIn("height: 40px", menu.styleSheet())
        self.assertIn("padding: 10px", menu.styleSheet())

    def test_every_arrange_action_has_an_icon(self):
        from ksnip_py.main_window import MainWindow

        window = MainWindow()
        self.addCleanup(window.close)

        for name in (
            "bring_to_front_action",
            "bring_forward_action",
            "send_backward_action",
            "send_to_back_action",
            "in_front_of_action",
            "behind_object_action",
            "reverse_order_action",
        ):
            action = getattr(window, name)
            self.assertFalse(action.icon().isNull(), f"{name} has no icon")


if __name__ == "__main__":
    unittest.main()
