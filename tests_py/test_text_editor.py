from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import os
import tempfile

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QColor, QFocusEvent, QImage
from PyQt6.QtWidgets import QApplication

from ksnip_py.canvas import AnnotationCanvas, FillMode, InlineTextEditor, Tool
from ksnip_py.main_window import MainWindow, migrate_text_box_fill


class InlineTextEditorFocusTest(unittest.TestCase):
    """The editor must survive the activation focus change Windows sends."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.editor = InlineTextEditor()
        self.addCleanup(self.editor.deleteLater)
        self.accepted = []
        self.canceled = []
        self.editor.accepted.connect(lambda: self.accepted.append(True))
        self.editor.canceled.connect(lambda: self.canceled.append(True))

    def _focus_out(self, reason: Qt.FocusReason) -> None:
        self.editor.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut, reason))

    def test_activation_focus_change_keeps_an_empty_editor_open(self):
        """Windows hands the focus back to the toolbar button after the click."""

        self._focus_out(Qt.FocusReason.ActiveWindowFocusReason)
        self.assertEqual(self.accepted, [], "the empty text item would be dropped")
        self.assertEqual(self.canceled, [])

    def test_activation_focus_change_accepts_typed_text(self):
        self.editor.setPlainText("Hola")
        self._focus_out(Qt.FocusReason.ActiveWindowFocusReason)
        self.assertEqual(self.accepted, [True])

    def test_clicking_another_widget_closes_an_empty_editor(self):
        self._focus_out(Qt.FocusReason.MouseFocusReason)
        self.assertEqual(self.accepted, [True])

    def test_popup_focus_does_not_close_the_editor(self):
        self._focus_out(Qt.FocusReason.PopupFocusReason)
        self.assertEqual(self.accepted, [])

    def test_escape_finishes_and_keeps_the_text(self):
        """Illustrator semantics: Escape confirms, it does not throw work away."""

        from PyQt6.QtGui import QKeyEvent

        self.editor.setPlainText("no lo pierdas")
        self.editor.keyPressEvent(
            QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
            )
        )
        self.assertEqual(self.accepted, [True])
        self.assertEqual(self.canceled, [])

    def test_shift_escape_is_the_way_to_cancel(self):
        from PyQt6.QtGui import QKeyEvent

        self.editor.setPlainText("descartar")
        self.editor.keyPressEvent(
            QKeyEvent(
                QEvent.Type.KeyPress,
                Qt.Key.Key_Escape,
                Qt.KeyboardModifier.ShiftModifier,
            )
        )
        self.assertEqual(self.canceled, [True])
        self.assertEqual(self.accepted, [])


class TextToolClickTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.canvas = AnnotationCanvas()
        image = QImage(320, 240, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        self.canvas.set_image(image)
        self.canvas.resize(320, 240)
        self.canvas.show()
        self.app.processEvents()
        self.addCleanup(self.canvas.deleteLater)
        self.addCleanup(self.canvas.close)

    def _drag(self, start, end) -> None:
        from PyQt6.QtCore import QPoint
        from PyQt6.QtTest import QTest

        QTest.mousePress(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(*start),
        )
        QTest.mouseMove(self.canvas, QPoint(*end))
        QTest.mouseRelease(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(*end),
        )
        self.app.processEvents()

    def test_dragging_with_the_text_tool_opens_the_editor(self):
        self.canvas.set_tool(Tool.TEXT)

        self._drag((40, 40), (180, 90))

        self.assertEqual(len(self.canvas._items), 1)
        self.assertEqual(self.canvas._items[0].kind, Tool.TEXT)
        self.assertIsNotNone(
            self.canvas._inline_text_editor,
            "the inline text editor did not stay open",
        )

    def test_clicking_with_the_text_tool_opens_the_editor(self):
        self.canvas.set_tool(Tool.TEXT)

        self._drag((60, 60), (60, 60))

        self.assertEqual(len(self.canvas._items), 1)
        self.assertIsNotNone(self.canvas._inline_text_editor)
        rect = self.canvas._items[0]
        self.assertGreaterEqual(rect.end.x() - rect.start.x(), 60)

    def _write_text(self, text: str) -> None:
        """Create a text item and commit it with Escape."""

        from PyQt6.QtGui import QKeyEvent

        self.canvas.set_tool(Tool.TEXT)
        self._drag((40, 40), (200, 90))
        editor = self.canvas._inline_text_editor
        editor.setPlainText(text)
        editor.keyPressEvent(
            QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
            )
        )
        self.app.processEvents()
        self.assertIsNone(self.canvas._inline_text_editor)

    def test_clicking_an_existing_text_with_the_text_tool_edits_it(self):
        """Illustrator edits the text under the pointer instead of grabbing it."""

        self._write_text("Hola")
        self.assertEqual(len(self.canvas._items), 1)

        from PyQt6.QtCore import QPoint
        from PyQt6.QtTest import QTest

        self.canvas.set_tool(Tool.TEXT)
        QTest.mousePress(
            self.canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(120, 60),
        )
        self.app.processEvents()

        editor = self.canvas._inline_text_editor
        self.assertIsNotNone(editor, "clicking the text did not open its editor")
        self.assertEqual(editor.toPlainText(), "Hola")
        self.assertFalse(self.canvas._editing_text_is_new)
        self.assertEqual(len(self.canvas._items), 1, "a second text was created")

    def test_finishing_the_edit_keeps_the_text(self):
        from PyQt6.QtTest import QTest

        self.canvas.set_tool(Tool.TEXT)
        self._drag((40, 40), (200, 90))
        editor = self.canvas._inline_text_editor
        editor.setPlainText("Adiós")
        QTest.keyClick(editor, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        self.app.processEvents()

        self.assertIsNone(self.canvas._inline_text_editor)
        self.assertEqual(self.canvas._items[0].text, "Adiós")


class TextBoxDefaultsTest(unittest.TestCase):
    def test_text_tool_defaults_to_a_filled_red_box(self):
        self.assertEqual(
            MainWindow._default_fill_mode_for_tool(Tool.TEXT),
            FillMode.BORDER_AND_FILL,
        )
        self.assertEqual(MainWindow._default_color_for_tool(Tool.TEXT).name(), "#ff0000")

    def test_cursor_over_text_handles_does_not_raise(self):
        canvas = AnnotationCanvas()
        image = QImage(320, 240, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        canvas.set_image(image)
        canvas.resize(320, 240)
        canvas.show()
        self.app = QApplication.instance() or QApplication([])
        self.app.processEvents()
        self.addCleanup(canvas.close)
        self.addCleanup(canvas.deleteLater)

        from PyQt6.QtCore import QPoint
        from PyQt6.QtGui import QKeyEvent
        from PyQt6.QtTest import QTest

        canvas.set_tool(Tool.TEXT)
        QTest.mousePress(
            canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(40, 40),
        )
        QTest.mouseMove(canvas, QPoint(200, 90))
        QTest.mouseRelease(
            canvas,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(200, 90),
        )
        self.app.processEvents()
        editor = canvas._inline_text_editor
        editor.setPlainText("Hola")
        editor.keyPressEvent(
            QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
            )
        )
        self.app.processEvents()

        canvas.set_tool(Tool.SELECT)
        canvas._select_single_item(0)
        bounds = canvas._items[0].bounds()
        # These used to raise AttributeError (Qt.CursorStyle does not exist).
        for point, expected in (
            (QPoint(bounds.left(), bounds.center().y()), Qt.CursorShape.SizeHorCursor),
            (QPoint(bounds.right(), bounds.center().y()), Qt.CursorShape.SizeHorCursor),
            (QPoint(bounds.center().x(), bounds.top()), Qt.CursorShape.SizeVerCursor),
        ):
            canvas._update_cursor_for_point(point)
            self.assertEqual(canvas.cursor().shape(), expected)


class TextBoxMigrationTest(unittest.TestCase):
    def setUp(self):
        from PyQt6.QtCore import QSettings

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.settings = QSettings(
            os.path.join(self._tmp.name, "settings.ini"), QSettings.Format.IniFormat
        )

    def test_the_old_transparent_box_becomes_filled_and_red(self):
        self.settings.setValue(
            "editor/tool_fill_mode/text", FillMode.BORDER_AND_NO_FILL.value
        )
        self.settings.setValue("editor/tool_color/text", "#ff000000")

        self.assertTrue(migrate_text_box_fill(self.settings))

        self.assertEqual(
            self.settings.value("editor/tool_fill_mode/text"),
            FillMode.BORDER_AND_FILL.value,
        )
        self.assertEqual(
            QColor(self.settings.value("editor/tool_color/text")).name(), "#ff0000"
        )

    def test_a_fill_mode_the_user_chose_is_kept(self):
        self.settings.setValue(
            "editor/tool_fill_mode/text", FillMode.NO_BORDER_AND_NO_FILL.value
        )

        migrate_text_box_fill(self.settings)

        self.assertEqual(
            self.settings.value("editor/tool_fill_mode/text"),
            FillMode.NO_BORDER_AND_NO_FILL.value,
        )

    def test_the_migration_runs_once(self):
        migrate_text_box_fill(self.settings)
        self.settings.setValue(
            "editor/tool_fill_mode/text", FillMode.NO_BORDER_AND_NO_FILL.value
        )

        self.assertFalse(migrate_text_box_fill(self.settings))
        self.assertEqual(
            self.settings.value("editor/tool_fill_mode/text"),
            FillMode.NO_BORDER_AND_NO_FILL.value,
        )


if __name__ == "__main__":
    unittest.main()
