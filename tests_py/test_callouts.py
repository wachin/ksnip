from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QImage, QKeyEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from ksnip_py.canvas import (
    HANDLE_HIT_RADIUS,
    HANDLE_SIZE,
    CALLOUT_STYLES,
    AnnotationCanvas,
    FillMode,
    OverlayItem,
    Tool,
)


class CalloutCanvasTest(unittest.TestCase):
    """The Callout tool: one shape per variant, with a draggable tail."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.canvas = AnnotationCanvas()
        image = QImage(600, 400, QImage.Format.Format_ARGB32)
        # A grey background so the white comic bubble is visible in the checks.
        image.fill(QColor("#e9e9e9"))
        self.canvas.set_image(image)
        self.canvas.resize(600, 400)
        self.canvas.show()
        self.app.processEvents()
        self.addCleanup(self.canvas.close)
        self.addCleanup(self.canvas.deleteLater)

    def _callout(self, style: str = "rectangular") -> OverlayItem:
        item = OverlayItem(
            Tool.CALLOUT, QPoint(60, 60), QPoint(260, 170), QColor("#1c7ed6"), 2
        )
        item.callout_style = style
        return item

    def test_handles_are_big_and_easy_to_grab_for_every_tool(self):
        self.assertEqual(HANDLE_SIZE, 10)
        self.assertEqual(HANDLE_HIT_RADIUS, 10)

        item = self._callout()
        corner = item.callout_bubble_rect().topLeft()
        # 8 px away from the corner is inside the handle (it used to be 6).
        self.assertEqual(
            self.canvas._find_handle_at(item, corner + QPoint(8, 8)), "top_left"
        )
        # The tail tip has a handle as comfortable as the corners.
        tail = item.callout_tail_point()
        self.assertEqual(
            self.canvas._find_handle_at(item, tail + QPoint(8, 8)), "tail"
        )
        # The rest of the tools use the same size now.
        box = OverlayItem(Tool.RECT, QPoint(10, 10), QPoint(110, 80), QColor("#000000"), 2)
        self.assertEqual(
            self.canvas._find_handle_at(box, QPoint(10, 10) + QPoint(8, 8)),
            "top_left",
        )
        # Group resize handles (multi-selection) match too.
        self.assertEqual(
            self.canvas._group_handle_at(
                QPoint(100, 100) + QPoint(8, 8), QRect(100, 100, 200, 120)
            ),
            "top_left",
        )

    def test_a_thick_stroke_does_not_enlarge_the_callout_text(self):
        """A thick outline must only thicken the border, not grow the bubble."""

        self.canvas.set_pen_width(60)
        item = self.canvas._build_drag_item(
            Tool.CALLOUT,
            QPoint(60, 60),
            QPoint(260, 170),
            QRect(60, 60, 200, 110),
        )

        self.assertEqual(item.pen_width, 60)
        self.assertEqual(item.font_point_size, self.canvas._font_point_size)
        self.assertLessEqual(self.canvas._text_font(item).pointSize(), 24)

    def test_legacy_callouts_without_a_font_size_are_capped(self):
        """Projects saved before the fix stored no size; their text must not explode."""

        legacy = OverlayItem(
            Tool.CALLOUT, QPoint(60, 60), QPoint(260, 170), QColor("#000000"), 60
        )
        self.assertLessEqual(self.canvas._text_font(legacy).pointSize(), 24)

        normal = OverlayItem(
            Tool.CALLOUT, QPoint(60, 60), QPoint(260, 170), QColor("#000000"), 3
        )
        self.assertEqual(self.canvas._text_font(normal).pointSize(), 12)

    def test_dragging_shows_the_callout_silhouette(self):
        self.canvas.set_tool(Tool.CALLOUT)
        self.canvas.set_callout_style("rectangular")
        start, end = QPoint(60, 60), QPoint(260, 150)

        QTest.mousePress(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start
        )
        QTest.mouseMove(self.canvas, end)

        shown = self.canvas.pixmap().toImage()
        bubble_rect, tip = self.canvas._callout_geometry_from_drag(start, end)
        # The bubble outline is painted.
        self.assertNotEqual(
            shown.pixelColor(bubble_rect.center().x(), bubble_rect.top()).name(), "#e9e9e9"
        )
        # So are the sides of the tail (its centroid lies inside the triangle).
        preview = OverlayItem(
            Tool.CALLOUT, bubble_rect.topLeft(), bubble_rect.bottomRight(), QColor("#000000"), 2
        )
        preview.tail = tip
        polygon = preview.callout_tail_polygon()
        side_middle = QPoint(
            (polygon[0].x() + polygon[2].x()) // 2,
            (polygon[0].y() + polygon[2].y()) // 2,
        )
        self.assertNotEqual(shown.pixelColor(side_middle).name(), "#e9e9e9")
        QTest.mouseRelease(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end
        )
        self.assertEqual(len(self.canvas._items), 1)

    def test_the_release_point_becomes_the_tail_tip(self):
        self.canvas.set_tool(Tool.CALLOUT)
        self.canvas.set_callout_style("cloud")
        start, end = QPoint(60, 60), QPoint(300, 200)

        QTest.mousePress(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start
        )
        QTest.mouseMove(self.canvas, end)
        QTest.mouseRelease(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end
        )

        item = self.canvas._items[0]
        self.assertEqual(item.callout_tail_point(), end)
        self.assertEqual(item.callout_bubble_rect().topLeft(), start)
        self.assertLess(item.callout_bubble_rect().width(), end.x() - start.x())
        self.assertIsNotNone(self.canvas._inline_text_editor, "the editor opens for the new callout")
        self.canvas._finish_inline_text_edit(accept=False)

    def test_the_tail_handle_is_draggable_with_the_callout_tool(self):
        self.canvas.set_tool(Tool.CALLOUT)
        item = self.canvas._build_drag_item(
            Tool.CALLOUT, QPoint(60, 60), QPoint(260, 150), QRect(60, 60, 200, 90)
        )
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()
        tail = item.callout_tail_point()

        QTest.mousePress(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, tail
        )
        self.assertEqual(self.canvas._active_handle, "tail")
        QTest.mouseMove(self.canvas, QPoint(tail.x() + 40, tail.y() + 30))
        QTest.mouseRelease(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(tail.x() + 40, tail.y() + 30),
        )

        self.assertEqual(item.callout_tail_point(), QPoint(tail.x() + 40, tail.y() + 30))

    def test_pressing_inside_the_bubble_still_edits_the_text(self):
        self.canvas.set_tool(Tool.CALLOUT)
        item = self.canvas._build_drag_item(
            Tool.CALLOUT, QPoint(60, 60), QPoint(260, 150), QRect(60, 60, 200, 90)
        )
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()

        QTest.mousePress(
            self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(160, 105)
        )

        self.assertIsNotNone(self.canvas._inline_text_editor)
        self.canvas._finish_inline_text_edit(accept=False)

    def test_the_editor_keeps_the_first_line_visible_while_growing(self):
        item = self._callout("rectangular")
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()

        self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
        editor = self.canvas._inline_text_editor
        for step in range(1, 5):
            editor.setPlainText("palabra " * (20 * step))
            self.assertEqual(editor.verticalScrollBar().value(), 0)

        # Typing for real keeps the caret at the end: Qt must not scroll the
        # first line out of view.
        editor.setPlainText("")
        QTest.keyClicks(editor, "Hola como estan y esto sigue creciendo con mas palabras")
        QApplication.processEvents()
        self.assertEqual(editor.verticalScrollBar().value(), 0)
        self.canvas._finish_inline_text_edit(accept=False)

    def test_reopening_the_editor_does_not_resize_the_callout(self):
        for style in ("cloud", "rectangular", "round"):
            with self.subTest(style=style):
                self.canvas.set_tool(Tool.CALLOUT)
                self.canvas.set_callout_style(style)
                item = self.canvas._build_drag_item(
                    Tool.CALLOUT, QPoint(60, 60), QPoint(170, 150), QRect(60, 60, 110, 90)
                )
                self.canvas._items = [item]
                self.canvas._select_single_item(0)
                self.canvas._refresh()
                self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
                self.canvas._inline_text_editor.setPlainText("Hola como estan")
                QApplication.processEvents()
                self.canvas._finish_inline_text_edit(accept=True)
                QApplication.processEvents()
                sizes = [QRect(item.callout_bubble_rect())]

                for _ in range(3):
                    self.assertTrue(
                        self.canvas._start_inline_text_edit(0, is_new=False, select_all=True)
                    )
                    QApplication.processEvents()
                    self.canvas._finish_inline_text_edit(accept=True)
                    QApplication.processEvents()
                    sizes.append(QRect(item.callout_bubble_rect()))

                self.assertEqual(sizes, [sizes[0]] * len(sizes), sizes)

    def test_the_drawn_width_survives_save_and_load(self):
        self.canvas.set_tool(Tool.CALLOUT)
        item = self.canvas._build_drag_item(
            Tool.CALLOUT, QPoint(60, 60), QPoint(200, 150), QRect(60, 60, 140, 90)
        )
        item.callout_base_width = 140

        restored = self.canvas._deserialize_item(self.canvas._serialize_item(item))

        self.assertEqual(restored.callout_base_width, 140)

    def test_escape_on_the_canvas_finishes_the_editor(self):
        item = self._callout("rectangular")
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()
        self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
        self.canvas._inline_text_editor.setPlainText("Hola")
        QApplication.processEvents()

        QTest.keyClick(self.canvas, Qt.Key.Key_Escape)
        QApplication.processEvents()

        self.assertIsNone(self.canvas._inline_text_editor)
        self.assertEqual(item.text, "Hola")

    def test_the_context_menu_offers_editing_the_callout(self):
        item = self._callout("rectangular")
        item.text = "Hola"
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()

        menu = self.canvas._build_item_context_menu(item)
        labels = [action.text() for action in menu.actions() if not action.isSeparator()]
        self.assertIn("Edit text", labels)
        self.assertIn("Order", labels)

        edit_action = next(action for action in menu.actions() if action.text() == "Edit text")
        edit_action.trigger()
        QApplication.processEvents()
        QApplication.processEvents()

        self.assertIsNotNone(self.canvas._inline_text_editor)
        self.assertEqual(self.canvas._inline_text_editor.toPlainText(), "Hola")
        self.canvas._finish_inline_text_edit(accept=False)

    def test_the_editor_lets_the_bubble_show_through(self):
        item = self._callout("round")
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()

        self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
        editor = self.canvas._inline_text_editor
        self.assertIsNotNone(editor)
        self.assertIn("background: transparent", editor.styleSheet())
        self.assertIn("background: transparent", editor.viewport().styleSheet())
        self.assertEqual(
            editor.document().defaultTextOption().alignment(),
            Qt.AlignmentFlag.AlignHCenter,
        )
        self.canvas._finish_inline_text_edit(accept=False)

    def test_the_bubble_grows_while_typing(self):
        self.canvas.set_tool(Tool.CALLOUT)
        item = self.canvas._build_drag_item(
            Tool.CALLOUT, QPoint(60, 60), QPoint(200, 140), QRect(60, 60, 140, 80)
        )
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()
        original = QRect(item.callout_bubble_rect())

        self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
        editor = self.canvas._inline_text_editor
        editor.setPlainText("Un texto suficientemente largo como para que el bocadillo crezca")
        grown = item.callout_bubble_rect()
        self.canvas._finish_inline_text_edit(accept=True)

        self.assertGreater(grown.width(), original.width())
        self.assertEqual(item.callout_bubble_rect().topLeft(), original.topLeft())
        self.assertEqual(self.canvas._items[0].text[:10], "Un texto s")

    def test_the_default_colours_look_like_a_comic_bubble(self):
        from ksnip_py.main_window import MainWindow

        self.canvas.set_tool(Tool.CALLOUT)
        self.canvas.set_color(QColor("#000000"))

        item = self.canvas._build_drag_item(
            Tool.CALLOUT, QPoint(40, 40), QPoint(240, 140), QRect(40, 40, 200, 100)
        )

        self.assertEqual(item.fill_color.name(), "#ffffff")
        self.assertEqual(item.fill_mode, FillMode.BORDER_AND_FILL)
        self.assertEqual(item.color.name(), "#000000")
        self.assertEqual(MainWindow._default_color_for_tool(Tool.CALLOUT).name(), "#000000")

    def test_the_tail_base_sits_inside_the_bubble(self):
        item = self._callout("rectangular")

        polygon = item.callout_tail_polygon()

        # Both base corners are pulled inside, so the tail cannot float away
        # from a bumpy outline.
        self.assertTrue(item.callout_bubble_rect().contains(polygon[0]))
        self.assertTrue(item.callout_bubble_rect().contains(polygon[1]))

    def test_the_tool_builds_a_callout_with_a_tail(self):
        self.canvas.set_tool(Tool.CALLOUT)
        self.canvas.set_callout_style("round")

        item = self.canvas._build_drag_item(
            Tool.CALLOUT, QPoint(40, 40), QPoint(240, 140), QRect(40, 40, 200, 100)
        )

        self.assertIsNotNone(item)
        self.assertEqual(item.callout_style, "round")
        self.assertIsNotNone(item.tail)
        self.assertGreater(item.callout_tail_point().y(), item.callout_bubble_rect().bottom())

    def test_every_style_draws_the_bubble_and_the_tail(self):
        for style in CALLOUT_STYLES:
            with self.subTest(style=style):
                self.canvas._items = [self._callout(style)]
                self.canvas._refresh()

                image = self.canvas.pixmap().toImage()
                # The bubble centre is painted and so is the tip of the tail.
                self.assertNotEqual(image.pixelColor(160, 110).name(), "#e9e9e9")
                callout = self.canvas._items[0]
                tail_pixel = (
                    callout.callout_bubble().tail_circles()[0][0]
                    if callout.callout_style == "cloud"
                    else callout.callout_tail_point()
                )
                self.assertNotEqual(image.pixelColor(tail_pixel).name(), "#e9e9e9")

    def test_the_tail_follows_the_bubble_when_it_grows(self):
        item = self._callout("cloud")
        item.tail = QPoint(150, 260)
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()
        before = item.callout_tail_point()

        self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
        self.canvas._inline_text_editor.setPlainText("palabra " * 60)
        QApplication.processEvents()

        bubble = item.callout_bubble_rect()
        tail = item.callout_tail_point()
        self.assertGreater(bubble.height(), 200)
        # The tip moved down with the bubble and stayed outside it.
        self.assertGreater(tail.y(), before.y())
        self.assertGreater(tail.y(), bubble.bottom())
        self.assertFalse(bubble.contains(tail))
        self.canvas._finish_inline_text_edit(accept=False)

    def test_the_tail_handle_moves_the_tip(self):
        item = self._callout("rectangular")
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        handle = self.canvas._find_handle_at(item, item.callout_tail_point())

        self.assertEqual(handle, "tail")
        self.canvas._resize_item(item, handle, QPoint(400, 360))

        self.assertEqual(item.callout_tail_point(), QPoint(400, 360))

    def test_the_corners_resize_the_bubble(self):
        item = self._callout("rectangular")
        self.canvas._items = [item]

        self.canvas._resize_item(item, "bottom_right", QPoint(360, 260))

        self.assertEqual(item.callout_bubble_rect(), QRect(60, 60, 301, 201))

    def test_clicking_the_bubble_or_the_tail_selects_it(self):
        item = self._callout("cloud")
        self.canvas._items = [item]
        self.canvas.set_tool(Tool.SELECT)

        self.assertEqual(self.canvas._find_item_at(QPoint(160, 110)), 0)
        tail = item.callout_tail_point()
        middle = QPoint(
            (tail.x() + item.callout_bubble_rect().center().x()) // 2,
            (tail.y() + item.callout_bubble_rect().center().y()) // 2,
        )
        self.assertEqual(self.canvas._find_item_at(middle), 0)

    def test_choosing_a_style_changes_the_selected_callout(self):
        item = self._callout("rectangular")
        self.canvas._items = [item]
        self.canvas._select_single_item(0)

        self.assertTrue(self.canvas.apply_callout_style_to_selected_item("cloud"))

        self.assertEqual(item.callout_style, "cloud")
        self.assertFalse(self.canvas.apply_callout_style_to_selected_item("cloud"))

    def test_the_style_and_the_tail_survive_a_save_and_load(self):
        item = self._callout("cloud")
        item.tail = QPoint(320, 330)
        item.text = "Hola"
        payload = self.canvas._serialize_item(item)

        restored = self.canvas._deserialize_item(payload)

        self.assertEqual(restored.kind, Tool.CALLOUT)
        self.assertEqual(restored.callout_style, "cloud")
        self.assertEqual(restored.tail, QPoint(320, 330))
        self.assertEqual(restored.text, "Hola")

    def test_the_callout_has_three_fill_modes(self):
        item = self._callout("rectangular")
        item.fill_mode = FillMode.BORDER_AND_NO_FILL
        self.canvas._items = [item]
        self.canvas._refresh()

        self.assertEqual(self.canvas._items[0].fill_mode, FillMode.BORDER_AND_NO_FILL)

    def test_drawing_can_be_undone(self):
        self.canvas.set_tool(Tool.CALLOUT)
        self.canvas._push_undo_state()
        self.canvas._items.append(self._callout())
        self.canvas._mark_dirty()

        self.canvas.undo()

        self.assertEqual(self.canvas._items, [])

    def test_the_selection_box_covers_the_tail(self):
        item = self._callout("rectangular")
        item.tail = QPoint(300, 320)
        self.canvas._items = [item]

        self.assertTrue(item.bounds().contains(QPoint(300, 320)))


class CalloutWindowTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        from ksnip_py.main_window import MainWindow

        self.window = MainWindow()
        self.canvas = self.window.current_canvas()
        image = QImage(600, 400, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        self.canvas.set_image(image)
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        self.canvas.state.dirty = False
        self.window.deleteLater()

    def test_the_tool_lives_in_the_left_toolbar_with_its_variants(self):
        self.assertIn("callout", self.window._tool_group_buttons)
        self.assertEqual(len(self.window.callout_styles), 3)
        self.assertEqual(
            [style for style, _icon, _label in self.window.callout_styles],
            ["rectangular", "round", "cloud"],
        )
        self.assertEqual(self.window.callout_action.shortcut().toString(), "Q")

    def test_choosing_a_variant_updates_the_button_face(self):
        self.window._choose_callout_style("cloud")

        self.assertEqual(self.canvas.tool(), Tool.CALLOUT)
        self.assertEqual(self.canvas.callout_style(), "cloud")
        self.assertEqual(
            self.window._icon_names_by_cache_key[
                self.window.callout_action.icon().cacheKey()
            ],
            "calloutCloud",
        )

    def test_finishing_the_edit_does_not_resize_the_callout(self):
        self.canvas.set_tool(Tool.CALLOUT)
        item = self.canvas._build_drag_item(
            Tool.CALLOUT, QPoint(60, 60), QPoint(200, 150), QRect(60, 60, 140, 90)
        )
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()
        self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
        self.canvas._inline_text_editor.setPlainText("Hola como estan y algo mas de texto")
        QApplication.processEvents()
        while_typing = QRect(item.callout_bubble_rect())

        self.canvas._finish_inline_text_edit(accept=True)
        QApplication.processEvents()

        self.assertEqual(item.callout_bubble_rect(), while_typing)

    def test_escape_returns_to_select_even_without_changes(self):
        for style in ("cloud", "round", "rectangular"):
            with self.subTest(style=style):
                item = OverlayItem(
                    Tool.CALLOUT, QPoint(60, 60), QPoint(240, 170), QColor("#000000"), 2
                )
                item.callout_style = style
                item.fill_color = QColor("#ffffff")
                item.text = "Hola"
                self.canvas._items = [item]
                self.canvas._select_single_item(0)
                self.canvas._refresh()
                self.canvas.set_tool(Tool.CALLOUT)
                self.assertTrue(
                    self.canvas._start_inline_text_edit(0, is_new=False, select_all=True)
                )
                QApplication.processEvents()

                self.canvas._inline_text_editor.keyPressEvent(
                    QKeyEvent(
                        QEvent.Type.KeyPress,
                        Qt.Key.Key_Escape,
                        Qt.KeyboardModifier.NoModifier,
                    )
                )
                QApplication.processEvents()

                self.assertIsNone(self.canvas._inline_text_editor)
                self.assertEqual(self.canvas.tool(), Tool.SELECT)

    def test_escape_on_the_window_finishes_the_editor(self):
        item = OverlayItem(
            Tool.CALLOUT, QPoint(60, 60), QPoint(240, 170), QColor("#000000"), 2
        )
        item.fill_color = QColor("#ffffff")
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()
        self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
        self.canvas._inline_text_editor.setPlainText("Hola")
        QApplication.processEvents()

        # The editor lost the focus (a toolbar button took it): Escape must still
        # close the edit and return to Select.
        QTest.keyClick(self.window, Qt.Key.Key_Escape)
        QApplication.processEvents()

        self.assertIsNone(self.canvas._inline_text_editor)
        self.assertEqual(self.canvas.tool(), Tool.SELECT)
        self.assertEqual(item.text, "Hola")

    def test_escape_returns_to_select_so_the_callout_can_be_moved(self):
        item = OverlayItem(
            Tool.CALLOUT, QPoint(60, 60), QPoint(240, 170), QColor("#000000"), 2
        )
        item.fill_color = QColor("#ffffff")
        self.canvas._items = [item]
        self.canvas._select_single_item(0)
        self.canvas._refresh()
        self.assertTrue(self.canvas._start_inline_text_edit(0, is_new=True))
        editor = self.canvas._inline_text_editor
        editor.setPlainText("Hola")

        editor.keyPressEvent(
            QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
            )
        )
        QApplication.processEvents()

        self.assertIsNone(self.canvas._inline_text_editor)
        self.assertEqual(self.canvas.tool(), Tool.SELECT)
        self.assertEqual(len(self.canvas._items), 1)
        self.assertEqual(self.canvas._items[0].text, "Hola")

    def test_the_properties_bar_offers_the_callout_controls(self):
        self.window.show()
        QApplication.processEvents()
        self.window._update_actions()
        self.window.callout_action.trigger()
        self.window._update_actions()
        self.window._update_property_toolbar_for_tool()
        QApplication.processEvents()

        self.assertTrue(self.window._property_groups["fill_mode"].isVisible())
        self.assertTrue(self.window._property_groups["font"].isVisible())


if __name__ == "__main__":
    unittest.main()
