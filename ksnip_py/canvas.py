from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from enum import Enum
from math import atan2, cos, degrees, hypot, pi, radians, sin
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QContextMenuEvent, QFont, QFontMetrics, QIcon, QImage, QKeySequence, QMouseEvent, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygon, QTransform, QWheelEvent
from PyQt6.QtWidgets import QApplication, QButtonGroup, QCheckBox, QColorDialog, QDialog, QDialogButtonBox, QFormLayout, QGraphicsDropShadowEffect, QGraphicsScene, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMenu, QPushButton, QRadioButton, QSizePolicy, QSpinBox, QVBoxLayout

from .callout import (
    CALLOUT_MAX_TEXT_WIDTH,
    CalloutBubble,
    CalloutStyle,
    callout_style,
    text_margins,
)
from .spellcheck import SpellCheckTextEdit, load_spellcheck_scheme


class TextInputDialog(QDialog):
    def __init__(self, parent=None, *, title: str, text: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(420, 220)

        layout = QVBoxLayout(self)
        hint = QLabel(self.tr("Shift+Enter adds a new line. Ctrl+Enter accepts."), self)
        layout.addWidget(hint)

        self.editor = SpellCheckTextEdit(self)
        self.editor.set_spellcheck_color_scheme(load_spellcheck_scheme())
        self.editor.setPlainText(text)
        layout.addWidget(self.editor, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter} and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.accept()
            return
        super().keyPressEvent(event)

    def text(self) -> str:
        return self.editor.toPlainText()


class InlineTextEditor(SpellCheckTextEdit):
    accepted = pyqtSignal()
    canceled = pyqtSignal()
    undo_requested = pyqtSignal()
    redo_requested = pyqtSignal()
    escaped = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._finished = False

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo_requested.emit()
            return
        if event.matches(QKeySequence.StandardKey.Redo):
            self.redo_requested.emit()
            return
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter} and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._emit_accepted()
            return
        if event.key() == Qt.Key.Key_Escape:
            # Escape finishes the edit and keeps the text, like Illustrator;
            # cancelling must be deliberate, so it needs Shift.
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._emit_canceled()
            else:
                # Let the canvas know this was Escape (it returns to Select for
                # callouts), then accept the text as usual.
                self.escaped.emit()
                self._emit_accepted()
            return
        super().keyPressEvent(event)

    def _active_popup_from_own_window(self) -> bool:
        popup = QApplication.activePopupWidget()
        if popup is None:
            return False
        window = self.window()
        widget = popup.parentWidget()
        while widget is not None:
            if widget is window:
                return True
            widget = widget.parentWidget()
        return False

    def focusOutEvent(self, event) -> None:  # noqa: N802
        if event.reason() == Qt.FocusReason.PopupFocusReason or self._active_popup_from_own_window():
            super().focusOutEvent(event)
            return
        if event.reason() == Qt.FocusReason.ActiveWindowFocusReason and not self.toPlainText():
            # Windows re-activates the main window right after the click that
            # creates the editor and gives the focus back to the toolbar button.
            # Finishing here drops the empty text item, so the Text tool looks
            # broken. Keep editing and take the focus again on the next turn.
            if self.isVisible():
                QTimer.singleShot(0, self.setFocus)
            super().focusOutEvent(event)
            return
        self._emit_accepted()
        super().focusOutEvent(event)

    def _emit_accepted(self) -> None:
        if self._finished:
            return
        self._finished = True
        self.accepted.emit()

    def _emit_canceled(self) -> None:
        if self._finished:
            return
        self._finished = True
        self.canceled.emit()


class CutDialog(QDialog):
    def __init__(self, image: QImage, parent=None) -> None:
        super().__init__(parent)
        self._image = image.copy()
        self.setWindowTitle(self.tr("Cut"))

        self.preview = QLabel(self)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(480, 280)

        self.vertical = QRadioButton(self.tr("Vertical"), self)
        self.horizontal = QRadioButton(self.tr("Horizontal"), self)
        self.vertical.setChecked(True)
        orientation_layout = QHBoxLayout()
        orientation_layout.addWidget(self.vertical)
        orientation_layout.addWidget(self.horizontal)

        self.position = QSpinBox(self)
        self.width = QSpinBox(self)
        form = QFormLayout()
        form.addRow(self.tr("Orientation:"), orientation_layout)
        form.addRow(self.tr("Position:"), self.position)
        form.addRow(self.tr("Slice width:"), self.width)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.button(QDialogButtonBox.StandardButton.Apply).setText(self.tr("Apply"))
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.preview, 1)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.vertical.toggled.connect(self._orientation_changed)
        self.position.valueChanged.connect(self._refresh_preview)
        self.width.valueChanged.connect(self._width_changed)
        self._orientation_changed()

    def cut_rect(self) -> QRect:
        if self.vertical.isChecked():
            return QRect(self.position.value(), 0, self.width.value(), self._image.height())
        return QRect(0, self.position.value(), self._image.width(), self.width.value())

    def _orientation_changed(self) -> None:
        extent = self._image.width() if self.vertical.isChecked() else self._image.height()
        default_width = min(100, max(1, extent - 1))
        self.width.blockSignals(True)
        self.width.setRange(1, max(1, extent - 1))
        self.width.setValue(default_width)
        self.width.blockSignals(False)
        self.position.setRange(0, max(0, extent - default_width))
        self.position.setValue(max(0, (extent - default_width) // 2))
        self._refresh_preview()

    def _width_changed(self, width: int) -> None:
        extent = self._image.width() if self.vertical.isChecked() else self._image.height()
        self.position.setMaximum(max(0, extent - width))
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        if self._image.isNull():
            return
        preview = QPixmap.fromImage(self._image).scaled(
            self.preview.size().boundedTo(QSize(760, 480)),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        sx = preview.width() / self._image.width()
        sy = preview.height() / self._image.height()
        cut = self.cut_rect()
        overlay = QRect(round(cut.x() * sx), round(cut.y() * sy), max(1, round(cut.width() * sx)), max(1, round(cut.height() * sy)))
        painter = QPainter(preview)
        painter.fillRect(overlay, QColor(0, 0, 0, 150))
        painter.setPen(QPen(QColor("white"), 1, Qt.PenStyle.DashLine))
        painter.drawRect(overlay.adjusted(0, 0, -1, -1))
        painter.end()
        self.preview.setPixmap(preview)


class RotateDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Rotate Image"))
        self._group = QButtonGroup(self)

        self.rotate_180 = self._radio(self.tr("180°"), checked=True)
        self.rotate_clockwise = self._radio(self.tr("90° Clockwise"))
        self.rotate_counterclockwise = self._radio(self.tr("90° Counter Clockwise"))
        self.rotate_arbitrary = self._radio(self.tr("Arbitrary"))
        self.arbitrary_angle = QSpinBox(self)
        self.arbitrary_angle.setRange(-360, 360)
        self.arbitrary_angle.setValue(45)
        self.arbitrary_angle.setSuffix("°")
        self.arbitrary_angle.setEnabled(False)
        self.rotate_arbitrary.toggled.connect(self.arbitrary_angle.setEnabled)

        rotate_group = QGroupBox(self.tr("Rotate"), self)
        rotate_layout = QGridLayout(rotate_group)
        rotate_layout.addWidget(self.rotate_180, 0, 0, 1, 2)
        rotate_layout.addWidget(self.rotate_clockwise, 1, 0, 1, 2)
        rotate_layout.addWidget(self.rotate_counterclockwise, 2, 0, 1, 2)
        rotate_layout.addWidget(self.rotate_arbitrary, 3, 0, 1, 2)
        rotate_layout.addWidget(self.arbitrary_angle, 4, 1)

        self.flip_horizontal = self._radio(self.tr("Horizontal"))
        self.flip_vertical = self._radio(self.tr("Vertical"))
        flip_group = QGroupBox(self.tr("Flip"), self)
        flip_layout = QVBoxLayout(flip_group)
        flip_layout.addWidget(self.flip_horizontal)
        flip_layout.addWidget(self.flip_vertical)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(rotate_group)
        layout.addWidget(flip_group)
        layout.addWidget(buttons)

    def _radio(self, text: str, *, checked: bool = False) -> QRadioButton:
        button = QRadioButton(text, self)
        button.setChecked(checked)
        self._group.addButton(button)
        return button

    def operation(self) -> tuple[str, int | str]:
        if self.rotate_180.isChecked():
            return "rotate", 180
        if self.rotate_clockwise.isChecked():
            return "rotate", 90
        if self.rotate_counterclockwise.isChecked():
            return "rotate", -90
        if self.rotate_arbitrary.isChecked():
            return "rotate", self.arbitrary_angle.value()
        if self.flip_horizontal.isChecked():
            return "flip", "horizontal"
        return "flip", "vertical"


class ScaleDialog(QDialog):
    def __init__(self, image_size: QSize, parent=None) -> None:
        super().__init__(parent)
        self._base_size = QSize(image_size)
        self.setWindowTitle(self.tr("Scale Image"))

        self.keep_aspect_ratio = QCheckBox(self.tr("Keep Aspect Ratio"), self)
        self.keep_aspect_ratio.setChecked(True)
        self.width_pixel = self._spin("px", 1, max(4000, image_size.width()), image_size.width())
        self.height_pixel = self._spin("px", 1, max(4000, image_size.height()), image_size.height())
        self.width_percent = self._spin("%", 1, 400, 100)
        self.height_percent = self._spin("%", 1, 400, 100)

        pixel_group = QGroupBox(self.tr("Pixel"), self)
        pixel_layout = QFormLayout(pixel_group)
        pixel_layout.addRow(self.tr("Width:"), self.width_pixel)
        pixel_layout.addRow(self.tr("Height:"), self.height_pixel)
        percent_group = QGroupBox(self.tr("Percent"), self)
        percent_layout = QFormLayout(percent_group)
        percent_layout.addRow(self.tr("Width:"), self.width_percent)
        percent_layout.addRow(self.tr("Height:"), self.height_percent)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.keep_aspect_ratio)
        layout.addWidget(pixel_group)
        layout.addWidget(percent_group)
        layout.addWidget(buttons)

        self.width_pixel.valueChanged.connect(self._width_pixel_changed)
        self.height_pixel.valueChanged.connect(self._height_pixel_changed)
        self.width_percent.valueChanged.connect(self._width_percent_changed)
        self.height_percent.valueChanged.connect(self._height_percent_changed)
        self.keep_aspect_ratio.toggled.connect(lambda checked: checked and self._width_pixel_changed(self.width_pixel.value()))

    def new_size(self) -> QSize:
        return QSize(self.width_pixel.value(), self.height_pixel.value())

    def _spin(self, suffix: str, minimum: int, maximum: int, value: int) -> QSpinBox:
        spin = QSpinBox(self)
        spin.setRange(minimum, maximum)
        spin.setSuffix(suffix)
        spin.setValue(value)
        return spin

    @staticmethod
    def _set_silent(spin: QSpinBox, value: int) -> None:
        spin.blockSignals(True)
        spin.setValue(value)
        spin.blockSignals(False)

    def _width_pixel_changed(self, width: int) -> None:
        percent = width / self._base_size.width()
        self._set_silent(self.width_percent, round(percent * 100))
        if self.keep_aspect_ratio.isChecked():
            self._set_silent(self.height_pixel, round(self._base_size.height() * percent))
            self._set_silent(self.height_percent, round(percent * 100))

    def _height_pixel_changed(self, height: int) -> None:
        percent = height / self._base_size.height()
        self._set_silent(self.height_percent, round(percent * 100))
        if self.keep_aspect_ratio.isChecked():
            self._set_silent(self.width_pixel, round(self._base_size.width() * percent))
            self._set_silent(self.width_percent, round(percent * 100))

    def _width_percent_changed(self, percent: int) -> None:
        factor = percent / 100.0
        self._set_silent(self.width_pixel, round(self._base_size.width() * factor))
        if self.keep_aspect_ratio.isChecked():
            self._set_silent(self.height_pixel, round(self._base_size.height() * factor))
            self._set_silent(self.height_percent, percent)

    def _height_percent_changed(self, percent: int) -> None:
        factor = percent / 100.0
        self._set_silent(self.height_pixel, round(self._base_size.height() * factor))
        if self.keep_aspect_ratio.isChecked():
            self._set_silent(self.width_pixel, round(self._base_size.width() * factor))
            self._set_silent(self.width_percent, percent)


class ModifyCanvasDialog(QDialog):
    def __init__(self, image: QImage, parent=None) -> None:
        super().__init__(parent)
        self._image = image.copy()
        self._color = QColor(Qt.GlobalColor.white)
        self.setWindowTitle(self.tr("Modify Canvas"))

        self.preview = QLabel(self)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(480, 280)
        self.restricted = QCheckBox(self.tr("Restricted"), self)
        self.restricted.setToolTip(self.tr("When enabled, the canvas must include the background image."))
        self.restricted.setChecked(True)
        self.color_button = QPushButton(self)
        self.color_button.clicked.connect(self._select_color)

        self.position_x = self._coordinate_spin(0)
        self.position_y = self._coordinate_spin(0)
        self.canvas_width = self._size_spin(image.width())
        self.canvas_height = self._size_spin(image.height())

        form = QFormLayout()
        form.addRow(self.restricted)
        form.addRow(self.tr("Color:"), self.color_button)
        form.addRow(self.tr("X:"), self.position_x)
        form.addRow(self.tr("Y:"), self.position_y)
        form.addRow(self.tr("W:"), self.canvas_width)
        form.addRow(self.tr("H:"), self.canvas_height)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel, self)
        buttons.button(QDialogButtonBox.StandardButton.Apply).setText(self.tr("Apply"))
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.preview, 1)
        layout.addLayout(form)
        layout.addWidget(buttons)

        for spin in (self.position_x, self.position_y, self.canvas_width, self.canvas_height):
            spin.valueChanged.connect(self._values_changed)
        self.restricted.toggled.connect(self._values_changed)
        self._sync_color_button()
        self._refresh_preview()

    def canvas_rect(self) -> QRect:
        return QRect(self.position_x.value(), self.position_y.value(), self.canvas_width.value(), self.canvas_height.value())

    def canvas_color(self) -> QColor:
        return QColor(self._color)

    def _coordinate_spin(self, value: int) -> QSpinBox:
        spin = QSpinBox(self)
        spin.setRange(-9999, 9999)
        spin.setValue(value)
        return spin

    def _size_spin(self, value: int) -> QSpinBox:
        spin = QSpinBox(self)
        spin.setRange(1, 32768)
        spin.setValue(value)
        return spin

    def _values_changed(self) -> None:
        if self.restricted.isChecked():
            x = min(0, self.position_x.value())
            y = min(0, self.position_y.value())
            width = max(self.canvas_width.value(), self._image.width() - x)
            height = max(self.canvas_height.value(), self._image.height() - y)
            for spin, value in ((self.position_x, x), (self.position_y, y), (self.canvas_width, width), (self.canvas_height, height)):
                ScaleDialog._set_silent(spin, value)
        self._refresh_preview()

    def _select_color(self) -> None:
        color = QColorDialog.getColor(self._color, self, self.tr("Canvas Background Color"), QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if color.isValid():
            self._color = QColor(color)
            self._sync_color_button()
            self._refresh_preview()

    def _sync_color_button(self) -> None:
        self.color_button.setText(self._color.name(QColor.NameFormat.HexArgb))
        self.color_button.setStyleSheet(f"background: {self._color.name()};")

    def _refresh_preview(self) -> None:
        rect = self.canvas_rect()
        preview_size = rect.size()
        preview_size.scale(QSize(760, 480), Qt.AspectRatioMode.KeepAspectRatio)
        preview_size = QSize(max(1, preview_size.width()), max(1, preview_size.height()))
        preview = QImage(preview_size, QImage.Format.Format_ARGB32_Premultiplied)
        preview.fill(self._color)
        painter = QPainter(preview)
        painter.scale(preview.width() / rect.width(), preview.height() / rect.height())
        painter.drawImage(QPoint(-rect.x(), -rect.y()), self._image)
        painter.end()
        self.preview.setPixmap(QPixmap.fromImage(preview))


class Tool(str, Enum):
    SELECT = "select"
    DUPLICATE = "duplicate"
    IMAGE = "image"
    STICKER = "sticker"
    PEN = "pen"
    MARKER_PEN = "marker_pen"
    LINE = "line"
    ARROW = "arrow"
    DOUBLE_ARROW = "double_arrow"
    RECT = "rect"
    ELLIPSE = "ellipse"
    MARKER_RECT = "marker_rect"
    MARKER_ELLIPSE = "marker_ellipse"
    CALLOUT = "callout"
    TEXT = "text"
    TEXT_POINTER = "text_pointer"
    TEXT_ARROW = "text_arrow"
    NUMBER = "number"
    NUMBER_POINTER = "number_pointer"
    NUMBER_ARROW = "number_arrow"
    BLUR = "blur"
    PIXELATE = "pixelate"
    CROP = "crop"
    CUT = "cut"


CALLOUT_STYLES = tuple(style.value for style in CalloutStyle)
CALLOUT_DEFAULT_STYLE = "rectangular"

#: Selection handles for callouts are bigger than the rest: the corners and the tail
#: are the only way to reshape the bubble, and 6 px was too small a target.
CALLOUT_HANDLE_SIZE = 10
CALLOUT_HANDLE_HIT_RADIUS = 10


class FillMode(str, Enum):
    BORDER_AND_NO_FILL = "border_and_no_fill"
    BORDER_AND_FILL = "border_and_fill"
    NO_BORDER_AND_NO_FILL = "no_border_and_no_fill"
    NO_BORDER_AND_FILL = "no_border_and_fill"


@dataclass
class CanvasState:
    path: str | None = None
    dirty: bool = False


@dataclass
class OverlayItem:
    kind: Tool
    start: QPoint
    end: QPoint
    color: QColor
    pen_width: int
    arrow_head_size: int = 0
    text: str | None = None
    font_family: str | None = None
    font_point_size: int | None = None
    fill_color: QColor | None = None
    opacity: float = 1.0
    fill_mode: FillMode = FillMode.BORDER_AND_FILL
    bold: bool = False
    italic: bool = False
    underline: bool = False
    text_color: QColor | None = None
    shadow: bool = False
    scaling: float = 1.0
    sticker_path: str | None = None
    image: QImage | None = None
    points: list[QPoint] | None = None
    rotation: int = 0
    number_badge_padding: int = 2
    fixed_size: bool = False
    callout_style: str = CALLOUT_DEFAULT_STYLE
    tail: QPoint | None = None
    callout_base_width: int = 0

    def clone(self) -> "OverlayItem":
        return OverlayItem(
            kind=self.kind,
            start=QPoint(self.start),
            end=QPoint(self.end),
            color=QColor(self.color),
            pen_width=self.pen_width,
            arrow_head_size=self.arrow_head_size,
            text=self.text,
            font_family=self.font_family,
            font_point_size=self.font_point_size,
            fill_color=QColor(self.fill_color) if self.fill_color is not None else None,
            opacity=self.opacity,
            fill_mode=self.fill_mode,
            bold=self.bold,
            italic=self.italic,
            underline=self.underline,
            text_color=QColor(self.text_color) if self.text_color is not None else None,
            shadow=self.shadow,
            scaling=self.scaling,
            sticker_path=self.sticker_path,
            image=self.image.copy() if self.image is not None else None,
            points=[QPoint(point) for point in self.points] if self.points is not None else None,
            rotation=self.rotation,
            number_badge_padding=self.number_badge_padding,
            fixed_size=self.fixed_size,
            callout_style=self.callout_style,
            tail=QPoint(self.tail) if self.tail is not None else None,
            callout_base_width=self.callout_base_width,
        )

    def move_by(self, delta: QPoint) -> None:
        self.start += delta
        self.end += delta
        if self.points is not None:
            self.points = [point + delta for point in self.points]
        if self.tail is not None:
            self.tail = self.tail + delta

    # -- callout geometry --
    def callout_bubble_rect(self) -> QRect:
        return QRect(self.start, self.end).normalized()

    def callout_tail_point(self) -> QPoint:
        if self.tail is not None:
            return QPoint(self.tail)
        bubble = self.callout_bubble_rect()
        return QPoint(bubble.center().x(), bubble.bottom() + max(24, bubble.height() // 3))

    @staticmethod
    def _callout_edge_point(bubble: QRect, target: QPoint) -> QPoint:
        helper = CalloutBubble(QRect(bubble), QPoint(target), CalloutStyle.RECTANGULAR)
        return helper.edge_point(QPoint(target))

    def callout_bubble(self) -> CalloutBubble:
        """The reusable bubble object (geometry, fitting and painting)."""

        return CalloutBubble(
            self.callout_bubble_rect(),
            self.callout_tail_point(),
            callout_style(self.callout_style),
        )

    def callout_tail_polygon(self) -> QPolygon:
        return self.callout_bubble().tail_polygon()

    def text_arrow_label_rect(self) -> QRect:
        lines = (self.text or "").splitlines() or [""]
        font = QFont(self.font_family or QApplication.font().family(), self.font_point_size or 15)
        font.setBold(self.bold)
        font.setItalic(self.italic)
        font.setUnderline(self.underline)
        metrics = QFontMetrics(font)
        width = max(96, max(metrics.horizontalAdvance(line or " ") for line in lines) + 24)
        height = max(34, metrics.lineSpacing() * len(lines) + 10)
        offset_x = 12 if self.end.x() >= self.start.x() else -(width + 12)
        return QRect(self.start.x() + offset_x, self.start.y() - height // 2, width, height)

    def text_pointer_bubble_rect(self) -> QRect:
        lines = (self.text or "").splitlines() or [""]
        font = QFont(self.font_family or QApplication.font().family(), self.font_point_size or 15)
        font.setBold(self.bold)
        font.setItalic(self.italic)
        font.setUnderline(self.underline)
        metrics = QFontMetrics(font)
        width = max(96, max(metrics.horizontalAdvance(line or " ") for line in lines) + 24)
        height = max(34, metrics.lineSpacing() * len(lines) + 16)
        return QRect(self.start, QSize(width, height))

    def number_badge_diameter(self) -> int:
        font = QFont(self.font_family or QApplication.font().family(), self.font_point_size or 20)
        font.setBold(self.bold)
        font.setItalic(self.italic)
        font.setUnderline(self.underline)
        metrics = QFontMetrics(font)
        # Keep a real margin around the glyphs. The previous 5 px adjustment
        # around the glyph bounding box made the badge look like a tight ring,
        # especially for a single digit.
        padding = int(self.number_badge_padding)
        text_width = metrics.horizontalAdvance(self.text or " ")
        text_height = metrics.height()
        return max(24, text_width + 2 * padding, text_height + 2 * padding)

    def number_pointer_bubble_rect(self) -> QRect:
        diameter = self.number_badge_diameter()
        return QRect(self.start, QSize(diameter, diameter))

    def bounds(self) -> QRect:
        if self.kind == Tool.CALLOUT:
            bubble = self.callout_bubble_rect()
            tail = self.callout_tail_point()
            margin = max(4, self.pen_width // 2 + 2)
            return bubble.united(QRect(tail, QSize(1, 1))).adjusted(-margin, -margin, margin, margin)
        if self.kind in (Tool.PEN, Tool.MARKER_PEN) and self.points:
            left = min(point.x() for point in self.points)
            top = min(point.y() for point in self.points)
            right = max(point.x() for point in self.points)
            bottom = max(point.y() for point in self.points)
            margin = max(6, self.pen_width // 2 + 3)
            return QRect(QPoint(left, top), QPoint(right, bottom)).normalized().adjusted(-margin, -margin, margin, margin)
        if self.kind == Tool.TEXT:
            if self.start != self.end:
                return QRect(self.start, self.end).normalized()
            lines = (self.text or "").splitlines() or [""]
            font = QFont()
            if self.font_family:
                font.setFamily(self.font_family)
            font.setPointSize(self.font_point_size or max(10, self.pen_width * 4))
            font.setBold(self.bold)
            font.setItalic(self.italic)
            font.setUnderline(self.underline)
            metrics = QFontMetrics(font)
            width = max(60, max(metrics.horizontalAdvance(line or " ") for line in lines) + 18)
            line_height = max(18, metrics.lineSpacing())
            height = max(28, line_height * len(lines) + 10)
            return QRect(self.start.x(), self.start.y(), width, height)
        if self.kind == Tool.TEXT_ARROW:
            return QRect(self.start, self.end).normalized().united(self.text_arrow_label_rect()).adjusted(-6, -6, 6, 6)
        if self.kind == Tool.TEXT_POINTER:
            bubble = self.text_pointer_bubble_rect()
            return bubble.united(QRect(bubble.center(), self.end).normalized()).adjusted(-6, -6, 6, 6)
        if self.kind == Tool.NUMBER_POINTER:
            bubble = self.number_pointer_bubble_rect()
            return bubble.united(QRect(bubble.center(), self.end).normalized()).adjusted(-6, -6, 6, 6)
        if self.kind == Tool.NUMBER_ARROW:
            radius = (self.number_badge_diameter() + 1) // 2
            bubble = QRect(self.start.x() - radius, self.start.y() - radius, radius * 2, radius * 2)
            return QRect(self.start, self.end).normalized().united(bubble).adjusted(-6, -6, 6, 6)
        if self.kind in (Tool.DUPLICATE, Tool.IMAGE, Tool.STICKER) and self.image is not None:
            return QRect(self.start, self.end).normalized()
        return QRect(self.start, self.end).normalized().adjusted(-6, -6, 6, 6)


@dataclass
class CanvasSnapshot:
    image: QImage
    items: list[OverlayItem]


class AnnotationCanvas(QLabel):
    _MIN_GROUP_SIZE = 8
    _GROUP_CORNERS = frozenset({"top_left", "top_right", "bottom_left", "bottom_right"})
    changed = pyqtSignal()
    zoom_changed = pyqtSignal(int)
    select_tool_requested = pyqtSignal()
    order_reference_finished = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._tool = Tool.SELECT
        self._color = QColor("#df5a17")
        self._pen_width = 3
        self._arrow_head_size = 18
        self._font_family = QFont().family()
        self._font_point_size = 14
        self._fill_color = QColor(246, 189, 96, 80)
        self._text_color = QColor("#ffffff")
        self._opacity = 1.0
        self._fill_mode = FillMode.BORDER_AND_FILL
        self._callout_style = CALLOUT_DEFAULT_STYLE
        self._editor_style_signature: tuple | None = None
        self._editor_top_reset_pending = False
        self._bold = False
        self._italic = False
        self._underline = False
        self._shadow = True
        self._scaling = 1.0
        self._number_seed = 1
        self._number_seed_updates_all = False
        self._number_badge_padding = 2
        self._crop_rect: QRect | None = None
        self._crop_handle: str | None = None
        self._crop_drag_origin: QRect | None = None
        self._switch_to_select_after_drawing = False
        self._select_item_after_drawing = True
        self._illustrator_grab = True
        self._sticker_path: str | None = None
        self._available_sticker_paths: list[str] = []
        self._image = QImage()
        self._image_effect = "none"
        self._effect_cache_key: tuple[int, str] | None = None
        self._effect_cache_image = QImage()
        self._effect_cache_offset = QPoint()
        self._display_cache_key: tuple[int, str, int] | None = None
        self._display_cache_pixmap = QPixmap()
        self._display_cache_offset = QPoint()
        self._items: list[OverlayItem] = []
        self._preview_start: QPoint | None = None
        self._preview_end: QPoint | None = None
        self._last_point: QPoint | None = None
        self._preview_points: list[QPoint] = []
        self._selected_item_indices: list[int] = []
        self._last_placed_sticker_index: int | None = None
        self._primary_selected_item_index: int | None = None
        self._drag_start: QPoint | None = None
        self._active_handle: str | None = None
        self._group_resize_handle: str | None = None
        self._group_resize_bounds: QRect | None = None
        self._group_resize_items: list[tuple[int, OverlayItem]] = []
        self._drag_changed = False
        self._rotate_start_angle: float = 0.0
        self._rotate_start_rotation: int = 0
        self._drag_undo_snapshot: CanvasSnapshot | None = None
        self._undo_stack: list[CanvasSnapshot] = []
        self._redo_stack: list[CanvasSnapshot] = []
        self._zoom_percent = 100
        self._inline_text_editor: InlineTextEditor | None = None
        self._order_reference_mode: str | None = None
        self._editing_text_index: int | None = None
        self._editing_text_original: str | None = None
        self._editing_text_is_new = False
        self._editing_text_original_rect: QRect | None = None
        self._editing_text_min_size: tuple[int, int] | None = None
        self.state = CanvasState()

    @staticmethod
    def _is_line_like(tool: Tool) -> bool:
        return tool in (Tool.LINE, Tool.ARROW, Tool.DOUBLE_ARROW, Tool.TEXT_ARROW, Tool.NUMBER_ARROW)

    @staticmethod
    def _is_shape_like(tool: Tool) -> bool:
        return tool in (Tool.RECT, Tool.ELLIPSE, Tool.MARKER_RECT, Tool.MARKER_ELLIPSE)

    @staticmethod
    def _is_text_like(tool: Tool) -> bool:
        return tool in (Tool.TEXT, Tool.TEXT_POINTER, Tool.TEXT_ARROW, Tool.CALLOUT)

    @staticmethod
    def _is_number_like(tool: Tool) -> bool:
        return tool in (Tool.NUMBER, Tool.NUMBER_POINTER, Tool.NUMBER_ARROW)

    @staticmethod
    def _has_fill(fill_mode: FillMode) -> bool:
        return fill_mode in {FillMode.BORDER_AND_FILL, FillMode.NO_BORDER_AND_FILL}

    @staticmethod
    def _has_border(fill_mode: FillMode) -> bool:
        return fill_mode in {FillMode.BORDER_AND_FILL, FillMode.BORDER_AND_NO_FILL}

    def has_image(self) -> bool:
        return not self._image.isNull()

    def image(self) -> QImage:
        return self._compose_image()

    def background_image(self) -> QImage:
        return self._image.copy()

    def project_metadata(self) -> dict:
        items = []
        for item in self._items:
            payload = self._serialize_item(item)
            bounds = item.bounds()
            payload["svg_bounds"] = [bounds.x(), bounds.y(), bounds.width(), bounds.height()]
            items.append(payload)
        return {
            "image_effect": self._image_effect,
            "zoom_percent": self._zoom_percent,
            "number_seed": self._number_seed,
            "items": items,
        }

    def restore_project(self, image: QImage, metadata: dict, path: str) -> None:
        self.set_image(image, path)
        items_payload = metadata.get("items", [])
        if not isinstance(items_payload, list):
            raise ValueError("Invalid project annotation list")
        self._items = [self._deserialize_item(payload) for payload in items_payload]
        effect = str(metadata.get("image_effect", "none"))
        self._image_effect = effect if effect in {"none", "drop_shadow", "grayscale", "invert", "border"} else "none"
        self._number_seed = max(1, int(metadata.get("number_seed", 1)))
        self._zoom_percent = max(10, min(800, int(metadata.get("zoom_percent", 100))))
        self.state = CanvasState(path=path, dirty=False)
        self._undo_stack = []
        self._redo_stack = []
        self._clear_selection()
        self._effect_cache_key = None
        self._effect_cache_image = QImage()
        self._effect_cache_offset = QPoint()
        self._display_cache_key = None
        self._display_cache_pixmap = QPixmap()
        self._display_cache_offset = QPoint()
        self._refresh()
        self.zoom_changed.emit(self._zoom_percent)

    def image_effect(self) -> str:
        return self._image_effect

    def add_image_item(
        self,
        image: QImage,
        position: QPoint | None = None,
        *,
        fixed_size: bool = False,
    ) -> bool:
        if self._image.isNull() or image.isNull():
            return False
        self._push_undo_state()
        top_left = QPoint(position) if position is not None else QPoint(0, 0)
        bottom_right = QPoint(top_left.x() + image.width(), top_left.y() + image.height())
        self._items.append(
            OverlayItem(
                kind=Tool.IMAGE,
                start=top_left,
                end=bottom_right,
                color=QColor(self._color),
                pen_width=1,
                opacity=1.0,
                shadow=self._shadow,
                scaling=1.0,
                image=image.copy(),
                fixed_size=fixed_size,
            )
        )
        self._select_single_item(len(self._items) - 1)
        self._mark_dirty()
        self._refresh()
        return True

    @staticmethod
    def _serialize_item(item: OverlayItem) -> dict:
        image_payload = None
        if item.image is not None and not item.image.isNull():
            byte_array = QByteArray()
            buffer = QBuffer(byte_array)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            item.image.save(buffer, "PNG")
            image_payload = base64.b64encode(bytes(byte_array)).decode("ascii")
        return {
            "kind": item.kind.value,
            "start": [item.start.x(), item.start.y()],
            "end": [item.end.x(), item.end.y()],
            "color": item.color.name(QColor.NameFormat.HexArgb),
            "pen_width": item.pen_width,
            "arrow_head_size": item.arrow_head_size,
            "text": item.text,
            "font_family": item.font_family,
            "font_point_size": item.font_point_size,
            "fill_color": item.fill_color.name(QColor.NameFormat.HexArgb) if item.fill_color is not None else None,
            "opacity": item.opacity,
            "fill_mode": item.fill_mode.value,
            "bold": item.bold,
            "italic": item.italic,
            "underline": item.underline,
            "text_color": item.text_color.name(QColor.NameFormat.HexArgb) if item.text_color is not None else None,
            "shadow": item.shadow,
            "scaling": item.scaling,
            "rotation": item.rotation,
            "number_badge_padding": item.number_badge_padding,
            "fixed_size": item.fixed_size,
            "sticker_path": item.sticker_path,
            "image_png_base64": image_payload,
            "points": [[point.x(), point.y()] for point in item.points] if item.points is not None else None,
            "callout_style": item.callout_style,
            "tail": [item.tail.x(), item.tail.y()] if item.tail is not None else None,
            "callout_base_width": item.callout_base_width,
        }

    @staticmethod
    def _deserialize_item(payload: dict) -> OverlayItem:
        image = None
        if payload.get("image_png_base64"):
            raw = base64.b64decode(payload["image_png_base64"])
            image = QImage()
            image.loadFromData(raw, "PNG")
        return OverlayItem(
            kind=Tool(payload["kind"]),
            start=QPoint(payload["start"][0], payload["start"][1]),
            end=QPoint(payload["end"][0], payload["end"][1]),
            color=QColor(payload["color"]),
            pen_width=payload["pen_width"],
            arrow_head_size=max(0, int(payload.get("arrow_head_size", 0))),
            text=payload.get("text"),
            font_family=payload.get("font_family"),
            font_point_size=payload.get("font_point_size"),
            fill_color=QColor(payload["fill_color"]) if payload.get("fill_color") else None,
            opacity=payload.get("opacity", 1.0),
            fill_mode=FillMode(payload.get("fill_mode", FillMode.BORDER_AND_FILL.value)),
            bold=payload.get("bold", False),
            italic=payload.get("italic", False),
            underline=payload.get("underline", False),
            text_color=QColor(payload["text_color"]) if payload.get("text_color") else None,
            shadow=payload.get("shadow", False),
            scaling=payload.get("scaling", 1.0),
            rotation=payload.get("rotation", 0),
            number_badge_padding=max(-2, min(40, int(payload.get("number_badge_padding", 2)))),
            fixed_size=bool(payload.get("fixed_size", False)),
            sticker_path=payload.get("sticker_path"),
            image=image,
            points=[QPoint(x, y) for x, y in payload.get("points") or []] or None,
            callout_style=payload.get("callout_style", CALLOUT_DEFAULT_STYLE),
            tail=(QPoint(payload["tail"][0], payload["tail"][1]) if payload.get("tail") else None),
            callout_base_width=max(0, int(payload.get("callout_base_width", 0) or 0)),
        )

    def set_image(self, image: QImage, path: str | None = None, *, dirty: bool = False) -> None:
        self._image = image.copy()
        self._image_effect = "none"
        self._items = []
        self._undo_stack = []
        self._redo_stack = []
        self._clear_selection()
        self._drag_start = None
        self._active_handle = None
        self.state = CanvasState(path=path, dirty=dirty)
        self._preview_start = None
        self._preview_end = None
        self._last_point = None
        self._preview_points = []
        self._crop_rect = self._image.rect() if self._tool == Tool.CROP else None
        self._crop_handle = None
        self._crop_drag_origin = None
        self._refresh()

    def selected_item_count(self) -> int:
        self._normalize_selection()
        return len(self._selected_item_indices)

    def has_single_selected_item(self) -> bool:
        return self.selected_item_count() == 1

    def _normalize_selection(self) -> None:
        valid_indices = [index for index in self._selected_item_indices if 0 <= index < len(self._items)]
        if valid_indices != self._selected_item_indices:
            self._selected_item_indices = valid_indices
        if self._primary_selected_item_index not in self._selected_item_indices:
            self._primary_selected_item_index = self._selected_item_indices[-1] if self._selected_item_indices else None

    def _clear_selection(self) -> None:
        self._selected_item_indices = []
        self._primary_selected_item_index = None

    def _select_single_item(self, index: int | None) -> None:
        if index is None:
            self._clear_selection()
            return
        self._selected_item_indices = [index]
        self._primary_selected_item_index = index

    def _toggle_item_selection(self, index: int) -> None:
        if index in self._selected_item_indices:
            self._selected_item_indices = [item_index for item_index in self._selected_item_indices if item_index != index]
            if self._primary_selected_item_index == index:
                self._primary_selected_item_index = self._selected_item_indices[-1] if self._selected_item_indices else None
            return
        self._selected_item_indices.append(index)
        self._primary_selected_item_index = index

    def _primary_selected_index(self) -> int | None:
        self._normalize_selection()
        return self._primary_selected_item_index

    def _primary_selected_item(self) -> OverlayItem | None:
        index = self._primary_selected_index()
        return self._items[index] if index is not None else None

    def set_tool(self, tool: Tool) -> None:
        was_crop = self._tool == Tool.CROP
        if tool != self._tool:
            # Abandon any half-finished preview or item drag from the previous
            # tool. Leaving these pointers behind made the next Select click
            # behave like a continuation of the old tool.
            self._preview_start = None
            self._preview_end = None
            self._last_point = None
            self._preview_points = []
            self._drag_start = None
            self._active_handle = None
            self._drag_undo_snapshot = None
            self._crop_rect = None
            self._crop_handle = None
            self._crop_drag_origin = None
        self._tool = tool
        if tool == Tool.CROP and self.has_image():
            self._crop_rect = self._image.rect()
            self.setFocus(Qt.FocusReason.OtherFocusReason)
            self._refresh()
        elif was_crop:
            self._refresh()

    def tool(self) -> Tool:
        return self._tool

    def set_color(self, color: QColor) -> None:
        self._color = QColor(color)

    def color(self) -> QColor:
        return QColor(self._color)

    def set_pen_width(self, width: int) -> None:
        self._pen_width = max(1, width)

    def set_arrow_head_size(self, size: int) -> None:
        self._arrow_head_size = max(6, int(size))

    def set_font_family(self, family: str) -> None:
        self._font_family = family

    def set_font_point_size(self, point_size: int) -> None:
        self._font_point_size = max(1, point_size)

    def set_fill_color(self, color: QColor) -> None:
        self._fill_color = QColor(color)

    def set_text_color(self, color: QColor) -> None:
        self._text_color = QColor(color)

    def text_color(self) -> QColor:
        return QColor(self._text_color)

    def set_opacity(self, opacity: float) -> None:
        self._opacity = max(0.0, min(1.0, opacity))

    def set_fill_mode(self, fill_mode: FillMode) -> None:
        self._fill_mode = fill_mode

    def callout_style(self) -> str:
        return self._callout_style

    def set_callout_style(self, style: str) -> None:
        self._callout_style = style if style in CALLOUT_STYLES else CALLOUT_DEFAULT_STYLE

    def apply_callout_style_to_selected_item(self, style: str) -> bool:
        indices = [
            index
            for index in self._selected_item_indices
            if 0 <= index < len(self._items) and self._items[index].kind == Tool.CALLOUT
        ]
        if not indices:
            return False
        if all(self._items[index].callout_style == style for index in indices):
            return False
        self._push_undo_state()
        for index in indices:
            self._items[index].callout_style = style
        self._mark_dirty()
        self._refresh()
        return True

    def set_bold(self, bold: bool) -> None:
        self._bold = bool(bold)

    def set_italic(self, italic: bool) -> None:
        self._italic = bool(italic)

    def set_underline(self, underline: bool) -> None:
        self._underline = bool(underline)

    def set_shadow(self, shadow: bool) -> None:
        self._shadow = bool(shadow)

    def set_scaling(self, scaling: float) -> None:
        self._scaling = max(0.0, scaling)

    def set_number_badge_padding(self, padding: int, *, force: bool = False) -> None:
        """Set the extra space around the digit in every number badge."""
        resolved = max(-2, min(40, int(padding)))
        if resolved == self._number_badge_padding and not force:
            return
        self._number_badge_padding = resolved
        for item in self._items:
            if not self._is_number_like(item.kind):
                continue
            if item.kind == Tool.NUMBER:
                item.number_badge_padding = resolved
                self._resize_number_badge_to_font(item)
            elif item.kind == Tool.NUMBER_POINTER:
                center = item.number_pointer_bubble_rect().center()
                item.number_badge_padding = resolved
                diameter = item.number_badge_diameter()
                bubble = QRect(QPoint(), QSize(diameter, diameter))
                bubble.moveCenter(center)
                item.start = bubble.topLeft()
            else:
                # NUMBER_ARROW keeps start as the badge center.
                item.number_badge_padding = resolved
        self._refresh()

    def set_number_seed(self, value: int) -> None:
        resolved = max(1, int(value))
        if resolved == self._number_seed:
            return
        if self._number_seed_updates_all and any(self._is_number_like(item.kind) for item in self._items):
            self._push_undo_state()
            self._number_seed = resolved
            self._renumber_all_items()
            self._mark_dirty()
            self._refresh()
            return
        self._number_seed = resolved

    def set_number_seed_updates_all(self, enabled: bool) -> None:
        self._number_seed_updates_all = bool(enabled)

    def set_switch_to_select_after_drawing(self, enabled: bool) -> None:
        self._switch_to_select_after_drawing = bool(enabled)

    def set_select_item_after_drawing(self, enabled: bool) -> None:
        self._select_item_after_drawing = bool(enabled)

    def set_illustrator_grab(self, enabled: bool) -> None:
        self._illustrator_grab = bool(enabled)

    def number_seed(self) -> int:
        return self._number_seed

    def set_sticker_paths(self, paths: list[str]) -> None:
        self._available_sticker_paths = [path for path in paths if Path(path).exists()]
        if self._sticker_path not in self._available_sticker_paths:
            self._sticker_path = self._available_sticker_paths[0] if self._available_sticker_paths else None

    def set_sticker_path(self, path: str | None) -> None:
        self._sticker_path = path if path and Path(path).exists() else None

    def sticker_path(self) -> str | None:
        return self._sticker_path

    def zoom_percent(self) -> int:
        return self._zoom_percent

    def set_zoom_percent(self, percent: int) -> None:
        resolved = max(10, min(800, int(percent)))
        if resolved == self._zoom_percent:
            return
        self._zoom_percent = resolved
        self.zoom_changed.emit(self._zoom_percent)
        self._refresh()

    def zoom_in(self) -> None:
        self.set_zoom_percent(self._zoom_percent + 10)

    def zoom_out(self) -> None:
        self.set_zoom_percent(self._zoom_percent - 10)

    def reset_zoom(self) -> None:
        self.set_zoom_percent(100)

    def fit_to_size(self, available_size: QSize) -> None:
        if self._image.isNull() or available_size.width() <= 0 or available_size.height() <= 0:
            return
        width_ratio = available_size.width() / self._image.width()
        height_ratio = available_size.height() / self._image.height()
        factor = min(width_ratio, height_ratio)
        self.set_zoom_percent(max(10, min(800, round(factor * 100))))

    def selected_item_color(self) -> QColor | None:
        item = self._primary_selected_item()
        if item is None:
            return None
        return QColor(item.color)

    def selected_item_pen_width(self) -> int | None:
        item = self._primary_selected_item()
        if item is None:
            return None
        return item.pen_width

    def selected_item_arrow_head_size(self) -> int | None:
        item = self._primary_selected_item()
        if item is None or item.kind != Tool.NUMBER_ARROW:
            return None
        return item.arrow_head_size or max(12, item.pen_width * 5)

    def selected_item_font_family(self) -> str | None:
        item = self._primary_selected_item()
        if item is None or not (self._is_text_like(item.kind) or self._is_number_like(item.kind)):
            return None
        return item.font_family or self._font_family

    def selected_item_font_point_size(self) -> int | None:
        item = self._primary_selected_item()
        if item is None or not (self._is_text_like(item.kind) or self._is_number_like(item.kind)):
            return None
        return item.font_point_size or self._font_point_size

    def selected_item_fill_color(self) -> QColor | None:
        item = self._primary_selected_item()
        if item is None:
            return None
        return QColor(item.fill_color) if item.fill_color is not None else None

    def selected_item_text_color(self) -> QColor | None:
        item = self._primary_selected_item()
        if item is None:
            return None
        return QColor(item.text_color) if item.text_color is not None else None

    def selected_item_opacity(self) -> int | None:
        item = self._primary_selected_item()
        if item is None:
            return None
        return round(item.opacity * 100)

    def selected_item_fill_mode(self) -> FillMode | None:
        item = self._primary_selected_item()
        if item is None or item.kind not in (Tool.RECT, Tool.ELLIPSE, Tool.TEXT, Tool.TEXT_ARROW, Tool.NUMBER, Tool.NUMBER_ARROW):
            return None
        return item.fill_mode

    def selected_item_bold(self) -> bool | None:
        item = self._primary_selected_item()
        if item is None or not (self._is_text_like(item.kind) or self._is_number_like(item.kind)):
            return None
        return item.bold

    def selected_item_italic(self) -> bool | None:
        item = self._primary_selected_item()
        if item is None or not (self._is_text_like(item.kind) or self._is_number_like(item.kind)):
            return None
        return item.italic

    def selected_item_underline(self) -> bool | None:
        item = self._primary_selected_item()
        if item is None or not (self._is_text_like(item.kind) or self._is_number_like(item.kind)):
            return None
        return item.underline

    def selected_item_shadow(self) -> bool | None:
        item = self._primary_selected_item()
        if item is None:
            return None
        return item.shadow

    def selected_item_scaling(self) -> int | None:
        item = self._primary_selected_item()
        if item is None or item.kind not in (Tool.IMAGE, Tool.STICKER):
            return None
        return round(item.scaling * 100)

    def selected_item_number(self) -> int | None:
        item = self._primary_selected_item()
        if item is None or not self._is_number_like(item.kind) or not item.text or not item.text.isdigit():
            return None
        return int(item.text)

    def selected_item_sticker_path(self) -> str | None:
        item = self._primary_selected_item()
        if item is None or item.kind != Tool.STICKER:
            return None
        return item.sticker_path

    def mark_saved(self, path: str | None) -> None:
        self.state.path = path
        self.state.dirty = False
        self.changed.emit()

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def has_selected_item(self) -> bool:
        return self.selected_item_count() > 0

    def selected_item_kind(self) -> Tool | None:
        if not self.has_single_selected_item():
            return None
        item = self._primary_selected_item()
        return item.kind if item is not None else None

    def undo(self) -> None:
        if self._inline_text_editor is not None:
            if self._editing_text_is_new:
                if not self.can_undo():
                    self._finish_inline_text_edit(accept=False)
                    return
                current_snapshot = self._make_snapshot()
                self._finish_inline_text_edit(accept=False)
                self._redo_stack.append(current_snapshot)
                snapshot = self._undo_stack.pop()
                self._restore_snapshot(snapshot)
                self.state.dirty = True
                self.changed.emit()
                self._refresh()
                return
            self._finish_inline_text_edit(accept=True)
        if not self.can_undo():
            return
        self._redo_stack.append(self._make_snapshot())
        snapshot = self._undo_stack.pop()
        self._restore_snapshot(snapshot)
        self.state.dirty = True
        self.changed.emit()
        self._refresh()

    def redo(self) -> None:
        if self._inline_text_editor is not None:
            self._finish_inline_text_edit(accept=True)
        if not self.can_redo():
            return
        self._undo_stack.append(self._make_snapshot())
        snapshot = self._redo_stack.pop()
        self._restore_snapshot(snapshot)
        self.state.dirty = True
        self.changed.emit()
        self._refresh()

    def rotate(self, angle: int) -> bool:
        if self._image.isNull() or angle % 360 == 0:
            return False
        self._push_undo_state()
        transform = QTransform()
        transform.rotate(angle)
        self._image = self._image.transformed(transform, Qt.TransformationMode.SmoothTransformation)
        self._mark_dirty()
        self._refresh()
        return True

    def flip_image(self, direction: str) -> bool:
        if self._image.isNull() or direction not in {"horizontal", "vertical"}:
            return False
        self._push_undo_state()
        self._image = self._image.mirrored(direction == "horizontal", direction == "vertical")
        self._mark_dirty()
        self._refresh()
        return True

    def scale_image(self, factor: float) -> None:
        if self._image.isNull() or factor <= 0:
            return
        self.scale_to_size(
            max(1, round(self._image.width() * factor)),
            max(1, round(self._image.height() * factor)),
        )

    def scale_to_size(self, width: int, height: int) -> bool:
        if self._image.isNull() or width < 1 or height < 1:
            return False
        if width == self._image.width() and height == self._image.height():
            return False
        self._push_undo_state()
        scale_x = width / self._image.width()
        scale_y = height / self._image.height()
        self._image = self._image.scaled(
            width,
            height,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._items = [self._scaled_item(item, scale_x, scale_y) for item in self._items]
        self._mark_dirty()
        self._refresh()
        return True

    def set_image_effect(self, effect: str) -> bool:
        if self._image.isNull() or effect not in {"none", "drop_shadow", "grayscale", "invert", "border"}:
            return False
        if effect == self._image_effect:
            return False
        self._image_effect = effect
        self._mark_dirty()
        self._refresh()
        return True

    def cut_slice(self, rect: QRect) -> bool:
        if self._image.isNull():
            return False
        self._push_undo_state()
        if not self._cut_slice(rect):
            self._undo_stack.pop()
            return False
        self._mark_dirty()
        self._refresh()
        return True

    def modify_canvas_size(self, width: int, height: int, background: QColor | None = None) -> bool:
        if self._image.isNull() or width < 1 or height < 1:
            return False
        rect = QRect(
            (self._image.width() - width) // 2,
            (self._image.height() - height) // 2,
            width,
            height,
        )
        return self.modify_canvas_rect(rect, background)

    def modify_canvas_rect(self, rect: QRect, background: QColor | None = None) -> bool:
        if self._image.isNull() or rect.width() < 1 or rect.height() < 1:
            return False
        if rect == QRect(0, 0, self._image.width(), self._image.height()):
            return False
        self._push_undo_state()
        resized = QImage(rect.size(), QImage.Format.Format_ARGB32_Premultiplied)
        resized.fill(background or QColor("#ffffff"))
        offset = QPoint(-rect.x(), -rect.y())
        painter = QPainter(resized)
        painter.drawImage(offset, self._image)
        painter.end()
        self._image = resized
        for item in self._items:
            item.move_by(offset)
        self._clear_selection()
        self._mark_dirty()
        self._refresh()
        return True

    def _mark_dirty(self, *, notify: bool = True) -> None:
        """Mark the document dirty.

        ``notify`` can be turned off while a drag is in progress: the interface
        only needs to hear about the change once, when the drag ends, instead of
        running the whole action/control refresh on every mouse move.
        """

        self.state.dirty = True
        if notify:
            self.changed.emit()

    def _push_undo_state(self) -> None:
        if self._image.isNull():
            return
        self._undo_stack.append(self._make_snapshot())
        self._redo_stack.clear()

    def _make_snapshot(self) -> CanvasSnapshot:
        return CanvasSnapshot(
            image=self._image.copy(),
            items=[item.clone() for item in self._items],
        )

    def _restore_snapshot(self, snapshot: CanvasSnapshot) -> None:
        self._image = snapshot.image.copy()
        self._items = [item.clone() for item in snapshot.items]
        self._clear_selection()
        self._drag_start = None
        self._active_handle = None
        self._drag_undo_snapshot = None
        self._crop_rect = self._image.rect() if self._tool == Tool.CROP else None
        self._crop_handle = None
        self._crop_drag_origin = None

    def _arm_drag_undo(self) -> None:
        self._drag_undo_snapshot = self._make_snapshot()

    def _commit_drag_undo(self) -> None:
        # kImageAnnotator pushes MoveCommand/ResizeCommand from moveItems() rather
        # than on press, so selecting an item without dragging leaves no undo entry.
        snapshot = self._drag_undo_snapshot
        if snapshot is None:
            return
        self._drag_undo_snapshot = None
        self._undo_stack.append(snapshot)
        self._redo_stack.clear()

    def _compose_image(self) -> QImage:
        if self._image.isNull():
            return QImage()
        composed, offset = self._render_effected_background()
        painter = QPainter(composed)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.translate(offset)
        for item in self._items:
            self._draw_item(painter, item, selected=False)
        painter.end()
        return composed

    def _render_effected_background(self) -> tuple[QImage, QPoint]:
        cache_key = (self._image.cacheKey(), self._image_effect)
        if cache_key == self._effect_cache_key and not self._effect_cache_image.isNull():
            return self._effect_cache_image.copy(), QPoint(self._effect_cache_offset)
        if self._image_effect == "drop_shadow":
            margin = 30
            offset = QPoint(margin, margin)
            result = QImage(self._image.width() + margin * 2, self._image.height() + margin * 2 + 2, QImage.Format.Format_ARGB32_Premultiplied)
            result.fill(Qt.GlobalColor.transparent)
            scene = QGraphicsScene()
            item = scene.addPixmap(QPixmap.fromImage(self._image))
            item.setPos(offset.x(), offset.y())
            shadow = QGraphicsDropShadowEffect()
            shadow.setColor(QColor(0, 0, 0))
            shadow.setBlurRadius(30)
            shadow.setOffset(0, 2)
            item.setGraphicsEffect(shadow)
            scene.setSceneRect(QRectF(result.rect()))
            painter = QPainter(result)
            scene.render(painter, QRectF(result.rect()), QRectF(result.rect()))
            painter.end()
            self._effect_cache_key = cache_key
            self._effect_cache_image = result.copy()
            self._effect_cache_offset = QPoint(offset)
            return result, offset

        result = self._image.copy()
        if self._image_effect == "grayscale":
            # Grayscale8 has no colour channel, so overlays drawn on top of it
            # would lose their colour. kImageAnnotator applies the effect only to
            # the background item; converting back keeps the greyscale look while
            # letting annotations render in colour.
            result = result.convertToFormat(QImage.Format.Format_Grayscale8).convertToFormat(
                QImage.Format.Format_ARGB32_Premultiplied
            )
        elif self._image_effect == "invert":
            result.invertPixels(QImage.InvertMode.InvertRgb)
        elif self._image_effect == "border":
            painter = QPainter(result)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(Qt.GlobalColor.black), 1))
            painter.drawRect(result.rect().adjusted(0, 0, -1, -1))
            painter.end()
        self._effect_cache_key = cache_key
        self._effect_cache_image = result.copy()
        self._effect_cache_offset = QPoint()
        return result, QPoint()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refresh()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and self.has_image():
            delta = event.angleDelta().y()
            if delta == 0:
                delta = event.pixelDelta().y()
            if delta > 0:
                self.zoom_in()
                event.accept()
                return
            if delta < 0:
                self.zoom_out()
                event.accept()
                return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._inline_text_editor is not None and event.key() == Qt.Key.Key_Escape:
            # Fallback for when the editor lost the keyboard focus: Escape still
            # finishes the edit (and returns to Select for callouts).
            self.finish_inline_text_edit()
            event.accept()
            return
        if self._order_reference_mode is not None and event.key() == Qt.Key.Key_Escape:
            self.cancel_order_reference()
            event.accept()
            return
        if self.has_image() and self._tool == Tool.CROP:
            if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
                self.apply_crop_selection()
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape:
                self.cancel_crop_selection()
                event.accept()
                return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._order_reference_mode is not None:
            self._handle_order_reference_press(event)
            return
        if self._inline_text_editor is not None:
            if not self._inline_text_editor.geometry().contains(event.position().toPoint()):
                self._finish_inline_text_edit(accept=True)
            event.accept()
            return
        # Right/middle clicks reach here too and would otherwise start a drag,
        # push an undo snapshot and clear the selection alongside contextMenuEvent.
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        if not self.has_image():
            return
        image_point = self._map_to_image(event.position().toPoint())
        if image_point is None:
            return
        self._last_placed_sticker_index = None

        if self._tool == Tool.CALLOUT and self.has_single_selected_item():
            # The tail tip is a vertex of the tail polygon, where _find_item_at
            # cannot see the item: check the handles first so the tail (and the
            # corners) can be dragged without switching to Select.
            primary_index = self._primary_selected_index()
            if primary_index is not None and self._items[primary_index].kind == Tool.CALLOUT:
                handle = self._find_handle_at(self._items[primary_index], image_point)
                if handle is not None:
                    self._preview_start = None
                    self._preview_end = None
                    self._last_point = None
                    self._preview_points = []
                    self._begin_handle_drag(self._items[primary_index], handle, image_point)
                    self._refresh()
                    event.accept()
                    return

        if self._tool in (Tool.TEXT, Tool.CALLOUT):
            # Clicking an existing text with the Text tool edits it, as in
            # Illustrator, instead of grabbing or creating another one.
            text_index = self._find_item_at(image_point)
            if text_index is not None and self._items[text_index].kind == self._tool:
                self._preview_start = None
                self._preview_end = None
                self._last_point = None
                self._preview_points = []
                self._start_inline_text_edit(text_index, is_new=False, select_all=True)
                event.accept()
                return

        if self._tool == Tool.SELECT:
            # A tool switch can leave a preview coordinate behind; the select
            # path must start from a clean state.
            self._preview_start = None
            self._preview_end = None
            self._last_point = None
            self._preview_points = []
            if self.selected_item_count() >= 2:
                bounds = self.selection_bounds()
                handle = self._group_handle_at(image_point, bounds) if bounds is not None else None
                if handle is not None:
                    self._begin_group_resize(handle)
                    self._refresh()
                    return
            primary_index = self._primary_selected_index()
            if self.has_single_selected_item() and primary_index is not None:
                handle = self._find_handle_at(self._items[primary_index], image_point)
                if handle is not None:
                    self._begin_handle_drag(self._items[primary_index], handle, image_point)
                    self._refresh()
                    return
            previous_selection = list(self._selected_item_indices)
            clicked_index = self._find_item_at(image_point)
            # Ctrl and Shift both extend the selection: Ctrl is the ksnip
            # convention, Shift is what LibreOffice users reach for.
            additive = bool(
                event.modifiers()
                & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            )
            self._active_handle = None
            if additive and clicked_index is not None:
                self._toggle_item_selection(clicked_index)
            else:
                self._select_single_item(clicked_index)
            primary_index = self._primary_selected_index()
            self._drag_start = image_point if self.has_selected_item() else None
            if self.has_single_selected_item() and primary_index is not None:
                self._active_handle = self._find_handle_at(self._items[primary_index], image_point)
                self._arm_drag_undo()
            elif self.has_selected_item():
                self._arm_drag_undo()
            if previous_selection != self._selected_item_indices:
                self.changed.emit()
            self._refresh()
            return

        # A group can also be resized while a drawing tool is active: the click
        # has to land on a handle, so it cannot be confused with drawing.
        if self._tool != Tool.SELECT and self.selected_item_count() >= 2:
            bounds = self.selection_bounds()
            handle = self._group_handle_at(image_point, bounds) if bounds is not None else None
            if handle is not None:
                self._begin_group_resize(handle)
                self._refresh()
                return

        if self._tool == Tool.CROP:
            self._begin_crop_press(image_point)
            return

        if (
            self._tool != Tool.SELECT
            and self._tool not in (Tool.CROP, Tool.CUT, Tool.BLUR, Tool.PIXELATE)
            and self._illustrator_grab
            and image_point is not None
        ):
            grab_index = self._find_item_at(image_point)
            if grab_index is not None:
                additive = bool(
                    event.modifiers()
                    & (
                        Qt.KeyboardModifier.ControlModifier
                        | Qt.KeyboardModifier.ShiftModifier
                    )
                )
                if additive:
                    # Shift+click builds a selection without leaving the tool, so
                    # the group box appears while drawing shapes too.
                    self._toggle_item_selection(grab_index)
                    self.changed.emit()
                    self._refresh()
                    return
                handle = self._find_handle_at(self._items[grab_index], image_point)
                self._select_single_item(grab_index)
                self._begin_handle_drag(self._items[grab_index], handle, image_point)
                self._refresh()
                return

        if self._tool in (Tool.NUMBER, Tool.STICKER):
            item = self._build_click_item(self._tool, image_point)
            if item is not None:
                self._push_undo_state()
                self._items.append(item)
                if self._tool == Tool.STICKER:
                    # Remembered so a double click can drop the copy this press
                    # placed and hand the sticker underneath to the select tool.
                    self._last_placed_sticker_index = len(self._items) - 1
                if self._number_seed_updates_all and self._is_number_like(item.kind):
                    self._renumber_all_items()
                self._select_single_item(len(self._items) - 1)
                self._mark_dirty()
                self._refresh()
                self._request_select_tool_after_drawing(item)
            return

        if self._tool in (
            Tool.DUPLICATE,
            Tool.PEN,
            Tool.MARKER_PEN,
            Tool.LINE,
            Tool.ARROW,
            Tool.DOUBLE_ARROW,
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.MARKER_RECT,
            Tool.MARKER_ELLIPSE,
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW,
            Tool.CALLOUT,
            Tool.BLUR,
            Tool.PIXELATE,
            Tool.CROP,
            Tool.CUT,
        ):
            self._push_undo_state()
        self._preview_start = image_point
        self._preview_end = image_point
        self._last_point = image_point
        self._preview_points = [QPoint(image_point)] if self._tool in (Tool.PEN, Tool.MARKER_PEN) else []
        self._clear_selection()

    def _handle_order_reference_press(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            self.cancel_order_reference()
            event.accept()
            return
        point = self._map_to_image(event.position().toPoint())
        index = self._find_item_at(point) if point is not None else None
        mode = self._order_reference_mode
        self._order_reference_mode = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        placed = False
        if index is not None:
            placed = (
                self.place_selected_items_in_front_of(index)
                if mode == "front"
                else self.place_selected_items_behind(index)
            )
        self.order_reference_finished.emit()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._inline_text_editor is not None:
            event.accept()
            return
        if self._group_resize_handle is not None:
            point = self._map_to_image(event.position().toPoint())
            if point is not None:
                keep_ratio = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                self._drag_group_resize(point, keep_ratio=keep_ratio)
                self._refresh()
            event.accept()
            return
        if self._tool == Tool.CROP:
            image_point = self._map_to_image(event.position().toPoint())
            if self._crop_handle is not None and image_point is not None:
                self._drag_crop_selection(image_point)
            else:
                self._update_cursor_for_point(image_point)
            return
        if not self.has_image() or self._preview_start is None:
            image_point = self._map_to_image(event.position().toPoint())
            if self._drag_start is not None and self.has_selected_item() and image_point is not None:
                if self._active_handle is not None and self.has_single_selected_item():
                    item = self._primary_selected_item()
                    if item is not None:
                        self._commit_drag_undo()
                        if self._active_handle == "rotate":
                            snap = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                            self._rotate_item_to_pointer(item, image_point, snap)
                        else:
                            local_point = image_point
                            if item.rotation % 360 != 0:
                                local_point = self._rotate_point_around(
                                    image_point, self._rotation_center(item), -item.rotation
                                )
                            self._resize_item(item, self._active_handle, local_point)
                        self._drag_changed = True
                        self._mark_dirty(notify=False)
                else:
                    delta = image_point - self._drag_start
                    if delta.manhattanLength() > 0:
                        self._commit_drag_undo()
                        for index in self._selected_item_indices:
                            self._items[index].move_by(delta)
                        self._drag_start = image_point
                        self._drag_changed = True
                        self._mark_dirty(notify=False)
                self._refresh()
                self._update_cursor_for_point(image_point)
                return
            if self._tool == Tool.SELECT:
                self._update_cursor_for_point(image_point)
            return
        image_point = self._map_to_image(event.position().toPoint())
        if image_point is None:
            return

        if self._tool in (Tool.PEN, Tool.MARKER_PEN) and self._last_point is not None:
            if not self._preview_points or self._preview_points[-1] != image_point:
                self._preview_points.append(QPoint(image_point))
            self._last_point = image_point

        self._preview_end = image_point
        self._refresh()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._inline_text_editor is not None:
            event.accept()
            return
        if self._group_resize_handle is not None:
            self._finish_group_resize()
            self._notify_drag_finished()
            self._refresh()
            event.accept()
            return
        if not self.has_image():
            return

        if self._tool == Tool.CROP:
            self._finish_crop_drag()
            return

        if self._tool == Tool.SELECT:
            if self._drag_start is not None or self._active_handle is not None:
                self._drag_start = None
                self._active_handle = None
                self._drag_undo_snapshot = None
                self.setCursor(Qt.CursorShape.ArrowCursor)
                self._notify_drag_finished()
                self._refresh()
            return

        if self._drag_start is not None:
            self._drag_start = None
            self._active_handle = None
            self._drag_undo_snapshot = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self._notify_drag_finished()
            self._refresh()
            return

        if self._preview_start is None:
            return

        image_point = self._map_to_image(event.position().toPoint())
        if image_point is not None:
            self._preview_end = image_point

        if self._tool in (
            Tool.DUPLICATE,
            Tool.PEN,
            Tool.MARKER_PEN,
            Tool.LINE,
            Tool.ARROW,
            Tool.DOUBLE_ARROW,
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.MARKER_RECT,
            Tool.MARKER_ELLIPSE,
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW,
            Tool.CALLOUT,
            Tool.BLUR,
            Tool.PIXELATE,
            Tool.CROP,
            Tool.CUT,
        ) and self._preview_end is not None:
            rect = QRect(self._preview_start, self._preview_end).normalized()
            item = self._build_drag_item(self._tool, QPoint(self._preview_start), QPoint(self._preview_end), rect)
            if item is not None:
                self._items.append(item)
                if self._number_seed_updates_all and self._is_number_like(item.kind):
                    self._renumber_all_items()
                self._select_single_item(len(self._items) - 1)
                if self._tool in (Tool.TEXT, Tool.CALLOUT):
                    self._start_inline_text_edit(len(self._items) - 1, is_new=True)
            elif self._tool == Tool.CROP:
                self._crop_to_rect(rect)
            elif self._tool == Tool.CUT:
                self._cut_slice(rect)
            elif self._tool in (Tool.BLUR, Tool.PIXELATE):
                self._apply_region_effect(rect, self._tool)
                self._clear_selection()
            if item is not None or self._tool in (Tool.CROP, Tool.CUT, Tool.BLUR, Tool.PIXELATE):
                self._mark_dirty()
            if item is not None:
                self._request_select_tool_after_drawing(item)

        self._preview_start = None
        self._preview_end = None
        self._last_point = None
        self._preview_points = []
        self._drag_start = None
        self._active_handle = None
        self._refresh()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self.has_image() or self._tool not in (Tool.SELECT, Tool.STICKER, Tool.CROP):
            super().mouseDoubleClickEvent(event)
            return
        image_point = self._map_to_image(event.position().toPoint())
        if image_point is None:
            super().mouseDoubleClickEvent(event)
            return
        if self._tool == Tool.CROP:
            if self._crop_rect is not None and self._crop_rect.contains(image_point):
                self.apply_crop_selection()
            return
        clicked_index = self._find_item_at(image_point)
        if clicked_index is None:
            super().mouseDoubleClickEvent(event)
            return
        if self._tool == Tool.STICKER:
            if self._last_placed_sticker_index is not None:
                self._discard_last_placed_sticker()
                clicked_index = self._find_item_at(image_point)
                if clicked_index is None:
                    super().mouseDoubleClickEvent(event)
                    return
            if self._items[clicked_index].kind != Tool.STICKER:
                super().mouseDoubleClickEvent(event)
                return
            # Hand the sticker to the select tool so its corner handles can be
            # dragged without reaching for the toolbar.
            self._select_single_item(clicked_index)
            self.select_tool_requested.emit()
            self.changed.emit()
            self._refresh()
            return
        self._select_single_item(clicked_index)
        item = self._primary_selected_item()
        if item is not None and self._is_text_like(item.kind):
            self.edit_selected_text(self)
        else:
            self.changed.emit()
            self._refresh()

    def _discard_last_placed_sticker(self) -> None:
        """Drop the sticker placed by the press that started a double click."""
        index = self._last_placed_sticker_index
        self._last_placed_sticker_index = None
        if index is None or not 0 <= index < len(self._items):
            return
        self._items.pop(index)
        if self._undo_stack:
            # The press pushed a snapshot for the sticker being removed.
            self._undo_stack.pop()
        self._clear_selection()
        self._refresh()

    def _refresh(self) -> None:
        if self._image.isNull():
            self.clear()
            self.setText(self.tr("Take a screenshot or open an image."))
            self.resize(self.sizeHint())
            return

        zoom_factor = self._zoom_percent / 100.0
        # Scaling the whole screenshot is the expensive part of a repaint, and a
        # drag calls this on every mouse move: keep the background ready.
        cache_key = (self._image.cacheKey(), self._image_effect, self._zoom_percent)
        if cache_key != self._display_cache_key or self._display_cache_pixmap.isNull():
            background, effect_offset = self._render_effected_background()
            display_width = max(1, round(background.width() * zoom_factor))
            display_height = max(1, round(background.height() * zoom_factor))
            self._display_cache_pixmap = QPixmap.fromImage(background).scaled(
                display_width,
                display_height,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._display_cache_offset = QPoint(effect_offset)
            self._display_cache_key = cache_key
        effect_offset = self._display_cache_offset
        display = QPixmap(self._display_cache_pixmap)

        sx = zoom_factor
        sy = zoom_factor
        painter = QPainter(display)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.translate(effect_offset.x() * sx, effect_offset.y() * sy)
        # Like Inkscape: every selected item keeps its dashed frame and the whole
        # selection gets the box with the eight handles.
        single_selection = self.has_single_selected_item()
        for index, item in enumerate(self._items):
            self._draw_item_preview(
                painter,
                item,
                sx,
                sy,
                selected=index in self._selected_item_indices,
                show_handles=single_selection and index == self._primary_selected_index(),
            )
        self._draw_group_selection(painter, sx, sy, QPoint())

        if self._tool in (
            Tool.PEN,
            Tool.MARKER_PEN,
            Tool.LINE,
            Tool.ARROW,
            Tool.DOUBLE_ARROW,
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.MARKER_RECT,
            Tool.MARKER_ELLIPSE,
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW,
            Tool.CALLOUT,
            Tool.BLUR,
            Tool.PIXELATE,
            Tool.CROP,
            Tool.CUT,
        ) and self._preview_start is not None and self._preview_end is not None:
            preview_color = QColor(self._color)
            preview_width = max(1, self._pen_width)
            if self._tool == Tool.MARKER_PEN:
                preview_color.setAlpha(110)
                preview_width = self._pen_width
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            pen = QPen(preview_color, preview_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            if self._tool in (Tool.MARKER_RECT, Tool.MARKER_ELLIPSE):
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(self._color))
            start_point, end_point = self._display_points()
            rect = QRect(start_point, end_point).normalized()
            if self._tool == Tool.CUT:
                if rect.height() >= rect.width():
                    rect.setTop(0)
                    rect.setBottom(max(0, round(self._image.height() * zoom_factor) - 1))
                else:
                    rect.setLeft(0)
                    rect.setRight(max(0, round(self._image.width() * zoom_factor) - 1))
            if self._tool in (Tool.PEN, Tool.MARKER_PEN) and self._preview_points:
                points = [QPoint(round(point.x() * sx), round(point.y() * sy)) for point in self._preview_points]
                path = QPainterPath()
                path.moveTo(points[0].x(), points[0].y())
                for point in points[1:]:
                    path.lineTo(point.x(), point.y())
                painter.drawPath(path)
            elif self._tool == Tool.LINE:
                painter.drawLine(start_point, end_point)
            elif self._tool == Tool.ARROW:
                self._draw_arrow(painter, start_point, end_point)
            elif self._tool == Tool.DOUBLE_ARROW:
                self._draw_double_arrow(painter, start_point, end_point)
            elif self._tool in (Tool.NUMBER_POINTER, Tool.NUMBER_ARROW):
                preview_item = self._build_number_drag_item(
                    self._tool,
                    QPoint(self._preview_start),
                    QPoint(self._preview_end),
                    self._peek_next_number_value(),
                )
                self._draw_item_preview(painter, preview_item, sx, sy, selected=False)
            elif self._tool == Tool.CALLOUT:
                preview_rect, preview_tip = self._callout_geometry_from_drag(
                    start_point, end_point
                )
                preview_bubble = CalloutBubble(
                    preview_rect,
                    preview_tip,
                    callout_style(self._callout_style),
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if preview_bubble.style is CalloutStyle.CLOUD:
                    for center, radius in preview_bubble.tail_circles():
                        painter.drawEllipse(center, radius, radius)
                else:
                    preview_tail = preview_bubble.tail_polygon()
                    # Only the two sides: the base sits inside the bubble.
                    painter.drawPolyline(
                        QPolygon([preview_tail[0], preview_tail[2], preview_tail[1]])
                    )
                painter.drawPath(preview_bubble.bubble_path())
            elif self._tool in (Tool.RECT, Tool.CROP, Tool.CUT, Tool.BLUR, Tool.PIXELATE, Tool.TEXT, Tool.TEXT_POINTER, Tool.MARKER_RECT):
                painter.drawRect(rect)
            elif self._tool in (Tool.ELLIPSE, Tool.MARKER_ELLIPSE):
                painter.drawEllipse(rect)
            if self._tool in (Tool.BLUR, Tool.PIXELATE, Tool.CROP, Tool.CUT):
                painter.fillRect(rect, QColor(255, 255, 255, 40))
        if self._tool == Tool.CROP:
            self._draw_crop_selection(painter, sx, sy)
        painter.end()

        self.setPixmap(display)
        if self.size() != display.size():
            self.resize(display.size())
        if self._inline_text_editor is not None and self._editing_text_index is not None and 0 <= self._editing_text_index < len(self._items):
            self._sync_inline_text_editor_style(self._items[self._editing_text_index])
            self._sync_inline_text_editor_geometry()

    def _display_points(self) -> tuple[QPoint, QPoint]:
        sx = self._zoom_percent / 100.0
        sy = self._zoom_percent / 100.0
        start = QPoint(int(self._preview_start.x() * sx), int(self._preview_start.y() * sy))
        end = QPoint(int(self._preview_end.x() * sx), int(self._preview_end.y() * sy))
        return start, end

    def _effect_offset(self) -> QPoint:
        return QPoint(30, 30) if self._image_effect == "drop_shadow" else QPoint()

    def _cut_slice(self, rect: QRect) -> bool:
        """Remove the selected vertical or horizontal slice and join both sides."""
        bounds = self._image.rect()
        cut = rect.normalized().intersected(bounds)
        if cut.width() <= 0 or cut.height() <= 0:
            return False

        vertical = cut.height() >= cut.width()
        if vertical:
            cut.setTop(bounds.top())
            cut.setBottom(bounds.bottom())
        else:
            cut.setLeft(bounds.left())
            cut.setRight(bounds.right())
        source = self._image
        if vertical:
            if cut.width() >= source.width():
                return False
            result = QImage(source.width() - cut.width(), source.height(), source.format())
            painter = QPainter(result)
            left_width = cut.left()
            if left_width > 0:
                painter.drawImage(QPoint(0, 0), source, QRect(0, 0, left_width, source.height()))
            right_x = cut.right() + 1
            right_width = source.width() - right_x
            if right_width > 0:
                painter.drawImage(QPoint(left_width, 0), source, QRect(right_x, 0, right_width, source.height()))
        else:
            if cut.height() >= source.height():
                return False
            result = QImage(source.width(), source.height() - cut.height(), source.format())
            painter = QPainter(result)
            top_height = cut.top()
            if top_height > 0:
                painter.drawImage(QPoint(0, 0), source, QRect(0, 0, source.width(), top_height))
            bottom_y = cut.bottom() + 1
            bottom_height = source.height() - bottom_y
            if bottom_height > 0:
                painter.drawImage(QPoint(0, top_height), source, QRect(0, bottom_y, source.width(), bottom_height))
        painter.end()
        self._image = result
        self._clear_selection()
        return True

    def _crop_handle_at(self, point: QPoint) -> str | None:
        if self._crop_rect is None:
            return None
        rect = self._crop_rect
        radius = max(4, round(10 * 100 / max(1, self._zoom_percent)))
        handles = {
            "top_left": rect.topLeft(),
            "top_right": QPoint(rect.right(), rect.top()),
            "bottom_left": QPoint(rect.left(), rect.bottom()),
            "bottom_right": rect.bottomRight(),
        }
        for name, handle_point in handles.items():
            hit = QRect(
                handle_point.x() - radius,
                handle_point.y() - radius,
                radius * 2,
                radius * 2,
            )
            if hit.contains(point):
                return name
        return None

    def _begin_crop_press(self, point: QPoint) -> None:
        if self._image.isNull():
            return
        if self._crop_rect is None:
            self._crop_rect = self._image.rect()
        handle = self._crop_handle_at(point)
        self._crop_drag_origin = QRect(self._crop_rect)
        self._drag_start = QPoint(point)
        if handle is not None:
            self._crop_handle = handle
        elif self._crop_rect != self._image.rect() and self._crop_rect.contains(point):
            self._crop_handle = "move"
        else:
            # Starting away from a handle begins a new crop rectangle. This
            # keeps a click on the full-image selection from trying to move it.
            self._crop_handle = "new"
            self._crop_rect = QRect(point, point)
        self._refresh()

    @staticmethod
    def _clamp_crop_rect(rect: QRect, bounds: QRect) -> QRect:
        rect = rect.normalized().intersected(bounds)
        if rect.width() < 2:
            rect.setWidth(2)
        if rect.height() < 2:
            rect.setHeight(2)
        return rect.intersected(bounds)

    def _drag_crop_selection(self, point: QPoint) -> None:
        if self._crop_handle is None or self._image.isNull():
            return
        bounds = self._image.rect()
        if self._crop_handle == "new":
            rect = QRect(self._drag_start, point).normalized()
        elif self._crop_handle == "move":
            delta = point - self._drag_start
            rect = QRect(self._crop_drag_origin).translated(delta)
            if rect.left() < bounds.left():
                rect.moveLeft(bounds.left())
            if rect.top() < bounds.top():
                rect.moveTop(bounds.top())
            if rect.right() > bounds.right():
                rect.moveRight(bounds.right())
            if rect.bottom() > bounds.bottom():
                rect.moveBottom(bounds.bottom())
        else:
            rect = QRect(self._crop_drag_origin)
            if "top" in self._crop_handle:
                rect.setTop(point.y())
            if "bottom" in self._crop_handle:
                rect.setBottom(point.y())
            if "left" in self._crop_handle:
                rect.setLeft(point.x())
            if "right" in self._crop_handle:
                rect.setRight(point.x())
            rect = rect.normalized()
        self._crop_rect = self._clamp_crop_rect(rect, bounds)
        self._refresh()

    def _finish_crop_drag(self) -> None:
        if self._crop_rect is not None and not self._image.isNull():
            self._crop_rect = self._clamp_crop_rect(self._crop_rect, self._image.rect())
            if self._crop_rect.width() < 2 or self._crop_rect.height() < 2:
                self._crop_rect = self._image.rect()
        self._crop_handle = None
        self._crop_drag_origin = None
        self._drag_start = None
        self._refresh()

    def apply_crop_selection(self) -> bool:
        if self._tool != Tool.CROP or self._crop_rect is None or self._image.isNull():
            return False
        rect = self._crop_rect.normalized().intersected(self._image.rect())
        if rect.width() < 2 or rect.height() < 2 or rect == self._image.rect():
            return False
        self._push_undo_state()
        if not self._crop_to_rect(rect):
            if self._undo_stack:
                self._undo_stack.pop()
            return False
        self._crop_rect = self._image.rect()
        self._crop_handle = None
        self._crop_drag_origin = None
        self._mark_dirty()
        self._refresh()
        return True

    def cancel_crop_selection(self) -> None:
        self._crop_rect = None
        self._crop_handle = None
        self._crop_drag_origin = None
        self._drag_start = None
        self._refresh()
        self.select_tool_requested.emit()

    def _draw_crop_selection(self, painter: QPainter, sx: float, sy: float) -> None:
        if self._crop_rect is None or self._image.isNull():
            return
        rect = QRect(
            round(self._crop_rect.x() * sx),
            round(self._crop_rect.y() * sy),
            max(1, round(self._crop_rect.width() * sx)),
            max(1, round(self._crop_rect.height() * sy)),
        )
        device = painter.device()
        full = QRect(0, 0, device.width(), device.height())
        dim = QColor(0, 0, 0, 120)
        painter.save()
        painter.fillRect(QRect(0, 0, full.width(), max(0, rect.top())), dim)
        painter.fillRect(
            QRect(0, rect.bottom() + 1, full.width(), max(0, full.height() - rect.bottom() - 1)),
            dim,
        )
        painter.fillRect(QRect(0, rect.top(), max(0, rect.left()), max(0, rect.height())), dim)
        painter.fillRect(
            QRect(rect.right() + 1, rect.top(), max(0, full.width() - rect.right() - 1), max(0, rect.height())),
            dim,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#ffffff"), 1, Qt.PenStyle.DashLine))
        painter.drawRect(rect)
        painter.setPen(QPen(QColor("#1c7ed6"), 1, Qt.PenStyle.SolidLine))
        painter.drawRect(rect)
        inset_x = min(5, max(1, rect.width() // 2))
        inset_y = min(5, max(1, rect.height() // 2))
        for point in (
            QPoint(rect.left() + inset_x, rect.top() + inset_y),
            QPoint(rect.right() - inset_x, rect.top() + inset_y),
            QPoint(rect.left() + inset_x, rect.bottom() - inset_y),
            QPoint(rect.right() - inset_x, rect.bottom() - inset_y),
        ):
            handle = QRect(point.x() - 5, point.y() - 5, 10, 10)
            painter.fillRect(handle, QColor("#ffffff"))
            painter.drawRect(handle)
        painter.restore()

    def _crop_to_rect(self, rect: QRect) -> bool:
        crop = rect.normalized().intersected(self._image.rect())
        if crop.width() <= 0 or crop.height() <= 0:
            return False
        self._image = self._image.copy(crop)
        offset = QPoint(-crop.left(), -crop.top())
        for overlay in self._items:
            overlay.move_by(offset)
        self._clear_selection()
        return True

    def _image_rect_in_widget(self) -> QRect | None:
        if self._image.isNull() or self.width() <= 0 or self.height() <= 0:
            return None
        zoom = self._zoom_percent / 100.0
        offset = self._effect_offset()
        pixmap = self.pixmap()
        if pixmap is None or pixmap.isNull():
            return None
        contents = self.contentsRect()
        pixmap_width = pixmap.width()
        pixmap_height = pixmap.height()
        pixmap_left = contents.left() + max(0, (contents.width() - pixmap_width) // 2)
        pixmap_top = contents.top() + max(0, (contents.height() - pixmap_height) // 2)
        return QRect(
            pixmap_left + round(offset.x() * zoom),
            pixmap_top + round(offset.y() * zoom),
            max(1, round(self._image.width() * zoom)),
            max(1, round(self._image.height() * zoom)),
        )

    def _map_to_image(self, point: QPoint) -> QPoint | None:
        image_rect = self._image_rect_in_widget()
        if image_rect is None or not image_rect.contains(point):
            return None

        x = point.x() - image_rect.x()
        y = point.y() - image_rect.y()
        image_x = round(x * self._image.width() / image_rect.width())
        image_y = round(y * self._image.height() / image_rect.height())
        image_x = max(0, min(self._image.width() - 1, image_x))
        image_y = max(0, min(self._image.height() - 1, image_y))
        return QPoint(image_x, image_y)

    def _find_item_at(self, point: QPoint) -> int | None:
        for index in range(len(self._items) - 1, -1, -1):
            item = self._items[index]
            p = point
            if item.rotation % 360 != 0:
                p = self._rotate_point_around(point, self._rotation_center(item), -item.rotation)
            if item.kind in (Tool.PEN, Tool.MARKER_PEN) and item.points:
                tolerance = max(6, item.pen_width)
                if any(
                    self._point_line_distance(p, start, end) <= tolerance
                    for start, end in zip(item.points, item.points[1:])
                ):
                    return index
            elif item.kind == Tool.LINE:
                if self._point_line_distance(p, item.start, item.end) <= max(6, item.pen_width * 2):
                    return index
            elif item.kind in (Tool.ARROW, Tool.DOUBLE_ARROW):
                if self._point_line_distance(p, item.start, item.end) <= max(8, item.pen_width * 2):
                    return index
            elif item.kind == Tool.TEXT_ARROW:
                if (
                    self._point_line_distance(p, item.start, item.end) <= max(8, item.pen_width * 2)
                    or self._text_arrow_label_rect(item).contains(p)
                ):
                    return index
            elif item.kind == Tool.NUMBER_ARROW:
                radius = (item.number_badge_diameter() + 1) // 2
                bubble_rect = QRect(
                    item.start.x() - radius,
                    item.start.y() - radius,
                    radius * 2,
                    radius * 2,
                )
                if (
                    self._point_line_distance(p, item.start, item.end) <= max(8, item.pen_width * 2)
                    or bubble_rect.contains(p)
                ):
                    return index
            elif item.kind == Tool.NUMBER_POINTER:
                bubble_rect = item.number_pointer_bubble_rect()
                if (
                    bubble_rect.contains(p)
                    or self._point_line_distance(p, bubble_rect.center(), item.end) <= max(8, item.pen_width * 2)
                ):
                    return index
            elif item.kind == Tool.TEXT_POINTER:
                bubble_rect = item.text_pointer_bubble_rect()
                if (
                    bubble_rect.contains(p)
                    or self._point_line_distance(p, bubble_rect.center(), item.end) <= max(8, item.pen_width * 2)
                ):
                    return index
            elif item.kind == Tool.CALLOUT:
                if item.callout_bubble().hit_test(p):
                    return index
            elif item.bounds().contains(p):
                return index
        return None

    def _point_line_distance(self, point: QPoint, start: QPoint, end: QPoint) -> float:
        px, py = point.x(), point.y()
        x1, y1 = start.x(), start.y()
        x2, y2 = end.x(), end.y()
        dx = x2 - x1
        dy = y2 - y1
        if dx == 0 and dy == 0:
            return hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / float(dx * dx + dy * dy)))
        proj_x = x1 + t * dx
        proj_y = y1 + t * dy
        return hypot(px - proj_x, py - proj_y)

    def _draw_item(self, painter: QPainter, item: OverlayItem, selected: bool, show_handles: bool = True) -> None:
        if item.shadow:
            self._draw_shadow(painter, item)
        painter.save()
        if item.rotation % 360 != 0:
            center = self._rotation_center(item)
            painter.translate(center)
            painter.rotate(item.rotation)
            painter.translate(-center)
        painter.setOpacity(item.opacity)
        if item.kind in (Tool.MARKER_PEN, Tool.MARKER_RECT, Tool.MARKER_ELLIPSE):
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        pen_color = item.color if self._has_border(item.fill_mode) else QColor(item.color.red(), item.color.green(), item.color.blue(), 0)
        pen = QPen(pen_color, item.pen_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        if item.kind in (Tool.PEN, Tool.MARKER_PEN) and item.points:
            path = QPainterPath()
            path.moveTo(item.points[0].x(), item.points[0].y())
            for point in item.points[1:]:
                path.lineTo(point.x(), point.y())
            painter.drawPath(path)
        elif item.kind == Tool.LINE:
            painter.drawLine(item.start, item.end)
        elif item.kind == Tool.ARROW:
            self._draw_arrow(painter, item.start, item.end, color=item.color, pen_width=item.pen_width)
        elif item.kind == Tool.DOUBLE_ARROW:
            self._draw_double_arrow(painter, item.start, item.end, color=item.color, pen_width=item.pen_width)
        elif item.kind in (Tool.RECT, Tool.MARKER_RECT):
            painter.setBrush(self._brush_for_item(item))
            painter.drawRect(QRect(item.start, item.end).normalized())
        elif item.kind in (Tool.ELLIPSE, Tool.MARKER_ELLIPSE):
            painter.setBrush(self._brush_for_item(item))
            painter.drawEllipse(QRect(item.start, item.end).normalized())
        elif item.kind == Tool.CALLOUT:
            self._draw_callout(painter, item)
        elif item.kind == Tool.TEXT:
            font = self._text_font(item)
            text_box = item.bounds().adjusted(2, 2, -2, -2)
            if self._has_fill(item.fill_mode):
                painter.setBrush(item.color)
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
            if self._has_border(item.fill_mode):
                painter.drawRoundedRect(text_box, 6, 6)
            painter.setFont(font)
            painter.setPen(QPen(item.text_color or item.color, max(1, item.pen_width // 2)))
            painter.drawText(
                text_box.adjusted(8, 4, -8, -4),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                item.text or "",
            )
        elif item.kind == Tool.TEXT_POINTER:
            self._draw_text_pointer(painter, item)
        elif item.kind == Tool.TEXT_ARROW:
            self._draw_text_arrow(painter, item)
        elif item.kind == Tool.NUMBER:
            self._draw_number_badge(painter, item)
        elif item.kind == Tool.NUMBER_POINTER:
            self._draw_number_pointer(painter, item)
        elif item.kind == Tool.NUMBER_ARROW:
            self._draw_number_arrow(painter, item)
        elif item.kind in (Tool.DUPLICATE, Tool.IMAGE) and item.image is not None and not item.image.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(QRect(item.start, item.end).normalized(), item.image)
        elif item.kind == Tool.STICKER and item.image is not None and not item.image.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(QRect(item.start, item.end).normalized(), item.image)
        painter.restore()

        if selected:
            selection_pen = QPen(QColor("#1c7ed6"), 1, Qt.PenStyle.DashLine)
            painter.setPen(selection_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if show_handles and not item.fixed_size and item.kind not in (Tool.PEN, Tool.MARKER_PEN):
                handle_points = self._rotated_handle_points(item)
                corners = [handle_points[name] for name in ("top_left", "top_right", "bottom_right", "bottom_left") if name in handle_points]
                if corners:
                    painter.drawPolygon(QPolygon(corners))
                elif "start" in handle_points and "end" in handle_points:
                    painter.drawLine(handle_points["start"], handle_points["end"])
                else:
                    painter.drawRect(item.bounds())
                self._draw_selection_handles(painter, item)
            else:
                painter.drawRect(item.bounds())


    def _draw_item_preview(self, painter: QPainter, item: OverlayItem, sx: float, sy: float, selected: bool, show_handles: bool = True) -> None:
        if sx == 1.0 and sy == 1.0:
            # At 100% zoom there is nothing to scale: draw the item directly and
            # save a clone per item per frame.
            self._draw_item(painter, item, selected, show_handles=show_handles)
            return
        scaled = item.clone()
        scaled.start = QPoint(int(item.start.x() * sx), int(item.start.y() * sy))
        scaled.end = QPoint(int(item.end.x() * sx), int(item.end.y() * sy))
        if item.points is not None:
            scaled.points = [QPoint(round(point.x() * sx), round(point.y() * sy)) for point in item.points]
        scaled.pen_width = max(1, int(item.pen_width * max(sx, sy)))
        if item.arrow_head_size:
            scaled.arrow_head_size = max(1, int(item.arrow_head_size * max(sx, sy)))
        self._draw_item(painter, scaled, selected, show_handles=show_handles)

    def delete_selected_item(self) -> bool:
        if not self.has_selected_item():
            return False
        self._push_undo_state()
        for index in sorted(self._selected_item_indices, reverse=True):
            del self._items[index]
        if self._number_seed_updates_all:
            self._renumber_all_items()
        self._clear_selection()
        self._drag_start = None
        self._mark_dirty()
        self._refresh()
        return True

    def duplicate_selected_item(self) -> bool:
        if not self.has_selected_item():
            return False
        self._push_undo_state()
        new_indices: list[int] = []
        for index in self._selected_item_indices:
            duplicated = self._items[index].clone()
            self._assign_next_number_to_item(duplicated)
            duplicated.move_by(QPoint(12, 12))
            self._items.append(duplicated)
            new_indices.append(len(self._items) - 1)
        if self._number_seed_updates_all:
            self._renumber_all_items()
        self._selected_item_indices = new_indices
        self._primary_selected_item_index = new_indices[-1] if new_indices else None
        self._drag_start = None
        self._active_handle = None
        self._mark_dirty()
        self._refresh()
        return True

    def copy_selected_item_to_clipboard(self) -> bool:
        if not self.has_selected_item():
            return False
        # Access QApplication lazily here to avoid widening imports for non-GUI tests.
        from PyQt6.QtGui import QGuiApplication

        payload = {
            "type": "ksnip_py.overlay_items",
            "items": [self._serialize_item(self._items[index]) for index in self._selected_item_indices],
        }
        QGuiApplication.clipboard().setText(json.dumps(payload))
        return True

    def paste_item_from_clipboard(self) -> bool:
        from PyQt6.QtGui import QGuiApplication

        raw = QGuiApplication.clipboard().text()
        if not raw:
            return False
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return False
        if payload.get("type") not in {"ksnip_py.overlay_item", "ksnip_py.overlay_items"}:
            return False
        self._push_undo_state()
        items_payload = payload.get("items")
        if items_payload is None:
            items_payload = [payload["item"]]
        new_indices: list[int] = []
        for item_payload in items_payload:
            item = self._deserialize_item(item_payload)
            self._assign_next_number_to_item(item)
            item.move_by(QPoint(12, 12))
            self._items.append(item)
            new_indices.append(len(self._items) - 1)
        if self._number_seed_updates_all:
            self._renumber_all_items()
        self._selected_item_indices = new_indices
        self._primary_selected_item_index = new_indices[-1] if new_indices else None
        self._drag_start = None
        self._active_handle = None
        self._mark_dirty()
        self._refresh()
        return True

    def bring_selected_item_to_front(self) -> bool:
        if not self.has_selected_item():
            return False
        if not self.can_bring_selected_item_to_front():
            return False
        self._push_undo_state()
        selected = {index: self._items[index] for index in self._selected_item_indices}
        remaining = [item for index, item in enumerate(self._items) if index not in selected]
        ordered_selected = [selected[index] for index in self._selected_item_indices]
        self._items = remaining + ordered_selected
        start = len(remaining)
        self._selected_item_indices = list(range(start, len(self._items)))
        self._primary_selected_item_index = self._selected_item_indices[-1]
        self._drag_start = None
        self._active_handle = None
        self._mark_dirty()
        self._refresh()
        return True

    def send_selected_item_to_back(self) -> bool:
        if not self.has_selected_item():
            return False
        if not self.can_send_selected_item_to_back():
            return False
        self._push_undo_state()
        selected = {index: self._items[index] for index in self._selected_item_indices}
        remaining = [item for index, item in enumerate(self._items) if index not in selected]
        ordered_selected = [selected[index] for index in self._selected_item_indices]
        self._items = ordered_selected + remaining
        self._selected_item_indices = list(range(len(ordered_selected)))
        self._primary_selected_item_index = self._selected_item_indices[-1]
        self._drag_start = None
        self._active_handle = None
        self._mark_dirty()
        self._refresh()
        return True

    def can_bring_selected_item_to_front(self) -> bool:
        return self.has_selected_item() and max(self._selected_item_indices) < len(self._items) - 1

    def can_send_selected_item_to_back(self) -> bool:
        return self.has_selected_item() and min(self._selected_item_indices) > 0

    def bring_selected_item_forward(self) -> bool:
        return self._shift_selected_order(1)

    def send_selected_item_backward(self) -> bool:
        return self._shift_selected_order(-1)

    def _shift_selected_order(self, direction: int) -> bool:
        """Move the selected items one step up (+1) or down (-1) in the stack."""

        indices = sorted(self._selected_item_indices)
        if not indices:
            return False
        if direction > 0 and indices[-1] >= len(self._items) - 1:
            return False
        if direction < 0 and indices[0] <= 0:
            return False
        self._push_undo_state()
        if direction > 0:
            # From the top, so the items never step on each other.
            for index in reversed(indices):
                self._items[index], self._items[index + 1] = self._items[index + 1], self._items[index]
        else:
            for index in indices:
                self._items[index], self._items[index - 1] = self._items[index - 1], self._items[index]
        self._selected_item_indices = [index + direction for index in indices]
        self._primary_selected_item_index = self._selected_item_indices[-1]
        self._drag_start = None
        self._active_handle = None
        self._mark_dirty()
        self._refresh()
        return True

    def can_bring_selected_item_forward(self) -> bool:
        return self.has_selected_item() and max(self._selected_item_indices) < len(self._items) - 1

    def can_send_selected_item_backward(self) -> bool:
        return self.has_selected_item() and min(self._selected_item_indices) > 0

    def reverse_selected_items(self) -> bool:
        """Invert the relative order of the selected items."""

        indices = sorted(self._selected_item_indices)
        if len(indices) < 2:
            return False
        self._push_undo_state()
        reversed_items = [self._items[index] for index in indices][::-1]
        for index, item in zip(indices, reversed_items):
            self._items[index] = item
        self._selected_item_indices = indices
        self._primary_selected_item_index = indices[-1]
        self._drag_start = None
        self._active_handle = None
        self._mark_dirty()
        self._refresh()
        return True

    def can_reverse_selected_items(self) -> bool:
        return len(self._selected_item_indices) >= 2

    def begin_order_reference(self, mode: str) -> bool:
        """Wait for a click on the reference object for "in front of"/"behind"."""

        if mode not in ("front", "behind") or not self.has_selected_item():
            return False
        self._order_reference_mode = mode
        self.setCursor(Qt.CursorShape.CrossCursor)
        return True

    def cancel_order_reference(self) -> bool:
        if self._order_reference_mode is None:
            return False
        self._order_reference_mode = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.order_reference_finished.emit()
        return True

    def place_selected_items_in_front_of(self, reference_index: int) -> bool:
        return self._place_selected_relative_to(reference_index, in_front=True)

    def place_selected_items_behind(self, reference_index: int) -> bool:
        return self._place_selected_relative_to(reference_index, in_front=False)

    def _place_selected_relative_to(self, reference_index: int, *, in_front: bool) -> bool:
        indices = sorted(self._selected_item_indices)
        if not indices or not 0 <= reference_index < len(self._items):
            return False
        if reference_index in indices:
            return False
        self._push_undo_state()
        selected_set = set(indices)
        selected = [self._items[index] for index in indices]
        remaining = [item for index, item in enumerate(self._items) if index not in selected_set]
        position = [index for index in range(len(self._items)) if index not in selected_set].index(reference_index)
        insert_at = position + 1 if in_front else position
        self._items = remaining[:insert_at] + selected + remaining[insert_at:]
        self._selected_item_indices = list(range(insert_at, insert_at + len(selected)))
        self._primary_selected_item_index = self._selected_item_indices[-1]
        self._drag_start = None
        self._active_handle = None
        self._mark_dirty()
        self._refresh()
        return True

    def edit_selected_text(self, parent=None) -> bool:
        item = self._primary_selected_item()
        if not self.has_single_selected_item() or item is None or not self._is_text_like(item.kind):
            return False
        primary_index = self._primary_selected_index()
        if primary_index is None:
            return False
        if item.kind in (Tool.TEXT, Tool.CALLOUT):
            return self._start_inline_text_edit(primary_index, is_new=False, select_all=True)
        dialog = TextInputDialog(parent or self, title=self.tr("Edit text"), text=item.text or "")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        text = dialog.text()
        if not text.strip() or text == (item.text or ""):
            return False
        self._push_undo_state()
        item.text = text
        self._mark_dirty()
        self._refresh()
        return True

    def finish_inline_text_edit(self) -> bool:
        """Commit the text being edited, if any. Used before closing."""

        if self._inline_text_editor is None:
            return False
        return self._finish_inline_text_edit(accept=True)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        if self._inline_text_editor is not None:
            super().contextMenuEvent(event)
            return
        if not self.has_image():
            super().contextMenuEvent(event)
            return
        image_point = self._map_to_image(event.pos())
        if image_point is None:
            super().contextMenuEvent(event)
            return
        clicked_index = self._find_item_at(image_point)
        if clicked_index is None:
            super().contextMenuEvent(event)
            return
        self._select_single_item(clicked_index)
        item = self._primary_selected_item()
        menu = self._build_item_context_menu(item)
        menu.exec(event.globalPos())

    def _build_item_context_menu(self, item: OverlayItem | None) -> QMenu:
        menu = QMenu(self)
        if item is not None and self._is_text_like(item.kind):
            # Text and callouts are edited in place; the menu must be closed
            # first, so the editor is opened on the next event-loop turn.
            edit_action = QAction(self.tr("Edit text"), menu)
            edit_action.triggered.connect(
                lambda: QTimer.singleShot(0, lambda: self.edit_selected_text(self))
            )
            menu.addAction(edit_action)
            menu.addSeparator()
        if item is not None:
            order_menu = menu.addMenu(self.tr("Order"))
            entries = (
                (self.tr("Bring to front"), self.bring_selected_item_to_front, self.can_bring_selected_item_to_front()),
                (self.tr("Bring forward"), self.bring_selected_item_forward, self.can_bring_selected_item_forward()),
                (self.tr("Send backward"), self.send_selected_item_backward, self.can_send_selected_item_backward()),
                (self.tr("Send to back"), self.send_selected_item_to_back, self.can_send_selected_item_to_back()),
            )
            for label, slot, enabled in entries:
                action = QAction(label, order_menu)
                action.setEnabled(enabled)
                action.triggered.connect(lambda checked=False, call=slot: call())
                order_menu.addAction(action)
            order_menu.addSeparator()
            front_action = QAction(self.tr("In front of object..."), order_menu)
            front_action.triggered.connect(lambda: self.begin_order_reference("front"))
            order_menu.addAction(front_action)
            behind_action = QAction(self.tr("Behind object..."), order_menu)
            behind_action.triggered.connect(lambda: self.begin_order_reference("behind"))
            order_menu.addAction(behind_action)
            order_menu.addSeparator()
            reverse_action = QAction(self.tr("Reverse order"), order_menu)
            reverse_action.setEnabled(self.can_reverse_selected_items())
            reverse_action.triggered.connect(self.reverse_selected_items)
            order_menu.addAction(reverse_action)
        return menu

    def apply_font_family_to_selected_text(self, family: str) -> bool:
        item = self._primary_selected_item()
        if not self.has_single_selected_item() or item is None or not (self._is_text_like(item.kind) or self._is_number_like(item.kind)):
            return False
        if item.font_family == family:
            return False
        self._push_undo_state()
        item.font_family = family
        self._resize_number_badge_to_font(item)
        self._mark_dirty()
        self._refresh()
        return True

    def apply_font_point_size_to_selected_text(self, point_size: int) -> bool:
        item = self._primary_selected_item()
        if not self.has_single_selected_item() or item is None or not (self._is_text_like(item.kind) or self._is_number_like(item.kind)):
            return False
        point_size = max(1, point_size)
        if item.font_point_size == point_size:
            return False
        self._push_undo_state()
        item.font_point_size = point_size
        self._resize_number_badge_to_font(item)
        self._mark_dirty()
        self._refresh()
        return True

    def selection_matches_tool(self) -> bool:
        """True when every selected item is of the active tool's kind."""

        if not self.has_selected_item():
            return False
        return all(
            self._items[index].kind == self._tool
            for index in self._selected_item_indices
            if 0 <= index < len(self._items)
        )

    def mirror_selected_items(self, direction: str) -> bool:
        """Mirror the selected items about the centre of the selection."""

        if direction not in {"horizontal", "vertical"}:
            return False
        indices = [index for index in self._selected_item_indices if 0 <= index < len(self._items)]
        if not indices:
            return False
        horizontal = direction == "horizontal"
        bounds = None
        for index in indices:
            item_bounds = self._mirror_bounds(self._items[index])
            bounds = item_bounds if bounds is None else bounds.united(item_bounds)
        center = bounds.center()
        self._push_undo_state()
        for index in indices:
            self._mirror_item(self._items[index], horizontal, center)
        self._mark_dirty()
        self._refresh()
        return True

    def _mirror_bounds(self, item: OverlayItem) -> QRect:
        bounds = self._rotated_item_bounds(item)
        if item.kind == Tool.CALLOUT:
            # The tail is part of the object: include it so the shape flips in
            # place instead of sending the tip far away.
            bounds = bounds.united(QRect(item.callout_tail_point(), QSize(1, 1)))
        return bounds

    @staticmethod
    def _mirror_point(point: QPoint, horizontal: bool, center: QPoint) -> QPoint:
        if horizontal:
            return QPoint(2 * center.x() - point.x(), point.y())
        return QPoint(point.x(), 2 * center.y() - point.y())

    def _mirror_item(self, item: OverlayItem, horizontal: bool, center: QPoint) -> None:
        item.start = self._mirror_point(item.start, horizontal, center)
        item.end = self._mirror_point(item.end, horizontal, center)
        if item.points:
            item.points = [
                self._mirror_point(point, horizontal, center) for point in item.points
            ]
        if item.tail is not None:
            item.tail = self._mirror_point(item.tail, horizontal, center)
        if item.rotation % 360:
            item.rotation = (
                (-item.rotation) % 360 if horizontal else (180 - item.rotation) % 360
            )
        if item.image is not None and not item.image.isNull():
            item.image = item.image.mirrored(horizontal, not horizontal)

    def apply_color_to_selected_item(self, color: QColor) -> bool:
        if not self.has_selected_item():
            return False
        if all(self._items[index].color == color for index in self._selected_item_indices):
            return False
        self._push_undo_state()
        for index in self._selected_item_indices:
            self._items[index].color = QColor(color)
        self._mark_dirty()
        self._refresh()
        return True

    def apply_pen_width_to_selected_item(self, width: int) -> bool:
        if not self.has_selected_item():
            return False
        width = max(1, width)
        if all(self._items[index].pen_width == width for index in self._selected_item_indices):
            return False
        self._push_undo_state()
        for index in self._selected_item_indices:
            self._items[index].pen_width = width
        self._mark_dirty()
        self._refresh()
        return True

    def apply_arrow_head_size_to_selected_item(self, size: int) -> bool:
        item = self._primary_selected_item()
        if item is None or item.kind != Tool.NUMBER_ARROW:
            return False
        size = max(6, int(size))
        if item.arrow_head_size == size:
            return False
        self._push_undo_state()
        item.arrow_head_size = size
        self._mark_dirty()
        self._refresh()
        return True

    def apply_fill_color_to_selected_item(self, color: QColor) -> bool:
        shape_indices = [
            index
            for index in self._selected_item_indices
            if self._items[index].kind in (Tool.RECT, Tool.ELLIPSE)
        ]
        if not shape_indices:
            return False
        if all(self._items[index].fill_color == color for index in shape_indices):
            return False
        self._push_undo_state()
        for index in shape_indices:
            self._items[index].fill_color = QColor(color)
        self._mark_dirty()
        self._refresh()
        return True

    def apply_text_color_to_selected_item(self, color: QColor) -> bool:
        text_indices = [
            index
            for index in self._selected_item_indices
            if self._is_text_like(self._items[index].kind) or self._is_number_like(self._items[index].kind)
        ]
        if not text_indices:
            return False
        if all(self._items[index].text_color == color for index in text_indices):
            return False
        self._push_undo_state()
        for index in text_indices:
            self._items[index].text_color = QColor(color)
        self._mark_dirty()
        self._refresh()
        return True

    def apply_opacity_to_selected_item(self, opacity_percent: int) -> bool:
        if not self.has_selected_item():
            return False
        opacity = max(0.0, min(1.0, opacity_percent / 100.0))
        if all(abs(self._items[index].opacity - opacity) < 0.001 for index in self._selected_item_indices):
            return False
        self._push_undo_state()
        for index in self._selected_item_indices:
            self._items[index].opacity = opacity
        self._mark_dirty()
        self._refresh()
        return True

    def apply_fill_mode_to_selected_item(self, fill_mode: FillMode) -> bool:
        shape_indices = [
            index
            for index in self._selected_item_indices
            if self._items[index].kind in (Tool.RECT, Tool.ELLIPSE, Tool.TEXT, Tool.TEXT_ARROW, Tool.NUMBER, Tool.NUMBER_ARROW)
        ]
        if not shape_indices:
            return False
        if all(self._items[index].fill_mode == fill_mode for index in shape_indices):
            return False
        self._push_undo_state()
        for index in shape_indices:
            self._items[index].fill_mode = fill_mode
        self._mark_dirty()
        self._refresh()
        return True

    def apply_bold_to_selected_text(self, bold: bool) -> bool:
        text_indices = [
            index
            for index in self._selected_item_indices
            if self._is_text_like(self._items[index].kind) or self._is_number_like(self._items[index].kind)
        ]
        if not text_indices:
            return False
        if all(self._items[index].bold == bold for index in text_indices):
            return False
        self._push_undo_state()
        for index in text_indices:
            item = self._items[index]
            item.bold = bold
            self._resize_number_badge_to_font(item)
        self._mark_dirty()
        self._refresh()
        return True

    def apply_italic_to_selected_text(self, italic: bool) -> bool:
        text_indices = [
            index
            for index in self._selected_item_indices
            if self._is_text_like(self._items[index].kind) or self._is_number_like(self._items[index].kind)
        ]
        if not text_indices:
            return False
        if all(self._items[index].italic == italic for index in text_indices):
            return False
        self._push_undo_state()
        for index in text_indices:
            item = self._items[index]
            item.italic = italic
            self._resize_number_badge_to_font(item)
        self._mark_dirty()
        self._refresh()
        return True

    def apply_underline_to_selected_text(self, underline: bool) -> bool:
        text_indices = [
            index
            for index in self._selected_item_indices
            if self._is_text_like(self._items[index].kind) or self._is_number_like(self._items[index].kind)
        ]
        if not text_indices:
            return False
        if all(self._items[index].underline == underline for index in text_indices):
            return False
        self._push_undo_state()
        for index in text_indices:
            item = self._items[index]
            item.underline = underline
            self._resize_number_badge_to_font(item)
        self._mark_dirty()
        self._refresh()
        return True

    def apply_shadow_to_selected_item(self, shadow: bool) -> bool:
        if not self.has_selected_item():
            return False
        if all(self._items[index].shadow == shadow for index in self._selected_item_indices):
            return False
        self._push_undo_state()
        for index in self._selected_item_indices:
            self._items[index].shadow = shadow
        self._mark_dirty()
        self._refresh()
        return True

    def apply_scaling_to_selected_item(self, scaling_percent: int) -> bool:
        item_indices = [
            index
            for index in self._selected_item_indices
            if self._items[index].kind in (Tool.IMAGE, Tool.STICKER) and not self._items[index].fixed_size
        ]
        if not item_indices:
            return False
        scaling = max(0.0, scaling_percent / 100.0)
        if all(abs(self._items[index].scaling - scaling) < 0.001 for index in item_indices):
            return False
        self._push_undo_state()
        for index in item_indices:
            item = self._items[index]
            rect = QRect(item.start, item.end).normalized()
            center = rect.center()
            new_width = max(8, round(rect.width() * scaling / max(item.scaling, 0.01)))
            new_height = max(8, round(rect.height() * scaling / max(item.scaling, 0.01)))
            item.start = QPoint(center.x() - new_width // 2, center.y() - new_height // 2)
            if item.kind == Tool.STICKER:
                item.end = QPoint(item.start.x() + new_width - 1, item.start.y() + new_height - 1)
            else:
                item.end = QPoint(item.start.x() + new_width, item.start.y() + new_height)
            item.scaling = scaling
        self._mark_dirty()
        self._refresh()
        return True

    def apply_number_to_selected_item(self, value: int) -> bool:
        item = self._primary_selected_item()
        if item is None or not self._is_number_like(item.kind):
            return False
        resolved = max(1, int(value))
        if item.text == str(resolved):
            return False
        self._push_undo_state()
        item.text = str(resolved)
        self._resize_number_badge_to_font(item)
        self._mark_dirty()
        self._refresh()
        return True

    def apply_sticker_to_selected_item(self, sticker_path: str) -> bool:
        item = self._primary_selected_item()
        if item is None or item.kind != Tool.STICKER:
            return False
        image = self._load_sticker_image(sticker_path)
        if image is None or image.isNull() or item.sticker_path == sticker_path:
            return False
        self._push_undo_state()
        item.sticker_path = sticker_path
        item.image = image
        self._mark_dirty()
        self._refresh()
        return True

    def _brush_for_item(self, item: OverlayItem):
        if not self._has_fill(item.fill_mode):
            return Qt.BrushStyle.NoBrush
        return item.color

    def _find_handle_at(self, item: OverlayItem, point: QPoint) -> str | None:
        for handle_name, handle_point in self._rotated_handle_points(item).items():
            if item.kind == Tool.CALLOUT:
                radius = CALLOUT_HANDLE_HIT_RADIUS
            elif item.kind == Tool.TEXT:
                radius = 9
            else:
                radius = 6
            if QRect(handle_point.x() - radius, handle_point.y() - radius, radius * 2, radius * 2).contains(point):
                return handle_name
        return None

    def _draw_selection_handles(self, painter: QPainter, item: OverlayItem) -> None:
        pts = self._rotated_handle_points(item)
        painter.save()
        rotate_pt = pts.get("rotate")
        if rotate_pt is not None and "top" in pts:
            painter.setPen(QPen(QColor("#1c7ed6"), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(pts["top"], rotate_pt)
        half = CALLOUT_HANDLE_SIZE // 2 if item.kind == Tool.CALLOUT else 3
        for name, hp in pts.items():
            if name == "rotate":
                painter.setPen(QPen(QColor("#1c7ed6"), 1))
                painter.setBrush(QColor("#ffffff"))
                painter.drawEllipse(QRect(hp.x() - 6, hp.y() - 6, 12, 12))
                painter.setBrush(QColor("#1c7ed6"))
                painter.drawEllipse(QRect(hp.x() - 3, hp.y() - 3, 6, 6))
            else:
                painter.setPen(QPen(QColor("#1c7ed6"), 1))
                painter.setBrush(QColor("#1c7ed6"))
                painter.drawRect(QRect(hp.x() - half, hp.y() - half, half * 2, half * 2))
        painter.restore()

    def _update_cursor_for_point(self, point: QPoint | None) -> None:
        if self._order_reference_mode is not None:
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
        if self._tool == Tool.CROP:
            if point is None or self._crop_rect is None:
                self.setCursor(Qt.CursorShape.ArrowCursor)
                return
            handle = self._crop_handle_at(point)
            if handle in {"top_left", "bottom_right"}:
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif handle in {"top_right", "bottom_left"}:
                self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif self._crop_rect.contains(point) and self._crop_rect != self._image.rect():
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            else:
                self.setCursor(Qt.CursorShape.CrossCursor)
            return
        if self._tool == Tool.SELECT and point is not None and self.selected_item_count() >= 2:
            bounds = self.selection_bounds()
            handle = self._group_handle_at(point, bounds) if bounds is not None else None
            if handle in {"top_left", "bottom_right"}:
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                return
            if handle in {"top_right", "bottom_left"}:
                self.setCursor(Qt.CursorShape.SizeBDiagCursor)
                return
            if handle in {"top", "bottom"}:
                self.setCursor(Qt.CursorShape.SizeVerCursor)
                return
            if handle in {"left", "right"}:
                self.setCursor(Qt.CursorShape.SizeHorCursor)
                return
        if self._tool != Tool.SELECT or point is None or not self.has_single_selected_item():
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        item = self._primary_selected_item()
        if item is None:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        handle = self._find_handle_at(item, point)
        if handle in {"top_left", "bottom_right"}:
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            return
        if handle in {"top_right", "bottom_left"}:
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            return
        if handle in {"top", "bottom"}:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
            return
        if handle in {"left", "right"}:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            return
        if handle == "rotate":
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
        if item.bounds().contains(point):
            self.setCursor(Qt.CursorShape.SizeAllCursor)
            return
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def _rotation_center(self, item: "OverlayItem") -> QPoint:
        if item.kind in (Tool.PEN, Tool.MARKER_PEN) and item.points:
            return item.bounds().center()
        return QRect(item.start, item.end).normalized().center()

    def _rotate_point_around(self, point: QPoint, center: QPoint, angle_deg: float) -> QPoint:
        rad = radians(angle_deg)
        cos_a = cos(rad)
        sin_a = sin(rad)
        dx = point.x() - center.x()
        dy = point.y() - center.y()
        return QPoint(
            round(center.x() + dx * cos_a - dy * sin_a),
            round(center.y() + dx * sin_a + dy * cos_a),
        )

    def _angle_deg(self, center: QPoint, point: QPoint) -> float:
        return degrees(atan2(point.y() - center.y(), point.x() - center.x()))

    def _rotate_item_to_pointer(self, item: "OverlayItem", pointer: QPoint, snap: bool) -> None:
        center = self._rotation_center(item)
        current = self._angle_deg(center, pointer)
        new_rotation = self._rotate_start_rotation + (current - self._rotate_start_angle)
        if snap:
            new_rotation = round(new_rotation / 15.0) * 15
        item.rotation = int(round(new_rotation)) % 360

    # ── multiple selection: one box with eight handles ──

    def selection_bounds(self) -> QRect | None:
        """Union of the selected items, or None when fewer than two are selected."""

        indices = [index for index in self._selected_item_indices if 0 <= index < len(self._items)]
        if len(indices) < 2:
            return None
        bounds = self._rotated_item_bounds(self._items[indices[0]])
        for index in indices[1:]:
            bounds = bounds.united(self._rotated_item_bounds(self._items[index]))
        return bounds

    @staticmethod
    def _item_geometry_rect(item: "OverlayItem") -> QRect:
        """The item's own box, without the pen margins that ``bounds()`` adds.

        Scaling works on this box, so anchoring the group on it keeps the
        opposite corner still while the contents grow.
        """

        if item.kind in (Tool.PEN, Tool.MARKER_PEN) and item.points:
            xs = [point.x() for point in item.points]
            ys = [point.y() for point in item.points]
            return QRect(QPoint(min(xs), min(ys)), QPoint(max(xs), max(ys))).normalized()
        return QRect(item.start, item.end).normalized()

    def _rotated_item_bounds(self, item: "OverlayItem") -> QRect:
        if item.rotation % 360 == 0:
            return self._item_geometry_rect(item)
        center = self._rotation_center(item)
        rect = self._item_geometry_rect(item)
        corners = [
            self._rotate_point_around(QPoint(int(point.x()), int(point.y())), center, item.rotation)
            for point in (rect.topLeft(), rect.topRight(), rect.bottomRight(), rect.bottomLeft())
        ]
        return QPolygon(corners).boundingRect()

    @staticmethod
    def _group_handle_points(bounds: QRect) -> dict[str, QPoint]:
        left, right = bounds.left(), bounds.right()
        top, bottom = bounds.top(), bounds.bottom()
        center_x, center_y = (left + right) // 2, (top + bottom) // 2
        return {
            "top_left": QPoint(left, top),
            "top": QPoint(center_x, top),
            "top_right": QPoint(right, top),
            "left": QPoint(left, center_y),
            "right": QPoint(right, center_y),
            "bottom_left": QPoint(left, bottom),
            "bottom": QPoint(center_x, bottom),
            "bottom_right": QPoint(right, bottom),
        }

    def _group_handle_at(self, point: QPoint, bounds: QRect) -> str | None:
        for name, handle_point in self._group_handle_points(bounds).items():
            if QRect(handle_point.x() - 7, handle_point.y() - 7, 14, 14).contains(point):
                return name
        return None

    def _begin_group_resize(self, handle: str) -> None:
        bounds = self.selection_bounds()
        if bounds is None:
            return
        self._group_resize_handle = handle
        self._group_resize_bounds = QRect(bounds)
        self._group_resize_items = [
            (index, self._items[index].clone()) for index in self._selected_item_indices
        ]
        self._drag_start = None
        self._active_handle = None
        self._arm_drag_undo()

    def _notify_drag_finished(self) -> None:
        if self._drag_changed:
            self._drag_changed = False
            self.changed.emit()

    def _finish_group_resize(self) -> None:
        self._group_resize_handle = None
        self._group_resize_bounds = None
        self._group_resize_items = []

    @staticmethod
    def _map_group_point(
        point: QPoint, bounds: QRect, left: int, top: int, sx: float, sy: float
    ) -> QPoint:
        return QPoint(
            round(left + (point.x() - bounds.left()) * sx),
            round(top + (point.y() - bounds.top()) * sy),
        )

    def _drag_group_resize(self, point: QPoint, *, keep_ratio: bool = False) -> bool:
        original = self._group_resize_bounds
        handle = self._group_resize_handle
        if original is None or handle is None:
            return False
        left, top = original.left(), original.top()
        right, bottom = original.right() + 1, original.bottom() + 1
        width = max(1, original.width())
        height = max(1, original.height())
        if "left" in handle:
            left = min(point.x(), right - self._MIN_GROUP_SIZE)
        if "right" in handle:
            right = max(point.x(), left + self._MIN_GROUP_SIZE)
        if "top" in handle:
            top = min(point.y(), bottom - self._MIN_GROUP_SIZE)
        if "bottom" in handle:
            bottom = max(point.y(), top + self._MIN_GROUP_SIZE)
        sx = (right - left) / width
        sy = (bottom - top) / height
        if keep_ratio and handle in self._GROUP_CORNERS:
            # Follow the edge that changed most, then keep the original ratio.
            if abs(sx - 1) >= abs(sy - 1):
                sy = sx
            else:
                sx = sy
            if "left" in handle:
                left = round(right - width * sx)
            else:
                right = round(left + width * sx)
            if "top" in handle:
                top = round(bottom - height * sy)
            else:
                bottom = round(top + height * sy)
        scale = (sx + sy) / 2
        # One undo entry for the whole gesture, pushed on the first movement.
        self._commit_drag_undo()
        for index, original_item in self._group_resize_items:
            if not 0 <= index < len(self._items):
                continue
            item = self._items[index]
            item.start = self._map_group_point(original_item.start, original, left, top, sx, sy)
            item.end = self._map_group_point(original_item.end, original, left, top, sx, sy)
            if original_item.points:
                item.points = [
                    self._map_group_point(point_item, original, left, top, sx, sy)
                    for point_item in original_item.points
                ]
            # The stroke width is a style, not part of the geometry: keeping it
            # also keeps the box's margins (and therefore its anchor) stable.
            if original_item.tail is not None:
                item.tail = self._map_group_point(original_item.tail, original, left, top, sx, sy)
            if original_item.arrow_head_size:
                item.arrow_head_size = max(1, round(original_item.arrow_head_size * scale))
            if original_item.font_point_size and not original_item.fixed_size:
                item.font_point_size = max(6, round(original_item.font_point_size * scale))
        self._drag_changed = True
        self._mark_dirty(notify=False)
        return True

    def _draw_group_selection(self, painter: QPainter, sx: float, sy: float, offset: QPoint) -> None:
        bounds = self.selection_bounds()
        if bounds is None:
            return
        display = QRect(
            round(bounds.left() * sx) + offset.x(),
            round(bounds.top() * sy) + offset.y(),
            max(1, round(bounds.width() * sx)),
            max(1, round(bounds.height() * sy)),
        )
        painter.save()
        painter.setPen(QPen(QColor("#1c7ed6"), 1, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(display)
        painter.setPen(QPen(QColor("#1c7ed6"), 1))
        painter.setBrush(QColor("#1c7ed6"))
        for point in self._group_handle_points(display).values():
            painter.drawRect(QRect(point.x() - 3, point.y() - 3, 6, 6))
        painter.restore()

    def _begin_handle_drag(self, item: "OverlayItem", handle: str, image_point: QPoint) -> None:
        self._active_handle = handle
        self._drag_start = image_point
        if handle == "rotate":
            center = self._rotation_center(item)
            self._rotate_start_angle = self._angle_deg(center, image_point)
            self._rotate_start_rotation = item.rotation
        self._arm_drag_undo()

    def _rotate_handle_point_local(self, item: "OverlayItem") -> QPoint | None:
        if item.fixed_size:
            return None
        if self._is_line_like(item.kind) or item.kind in (Tool.NUMBER_POINTER, Tool.TEXT_POINTER):
            start = QPoint(item.start)
            end = QPoint(item.end)
            center = QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2)
            dx = end.x() - start.x()
            dy = end.y() - start.y()
            length = hypot(dx, dy) or 1
            perp = QPoint(-dy, dx)
            if perp.y() > 0:
                perp = QPoint(dy, -dx)
            return QPoint(
                center.x() + round(perp.x() * 22 / length),
                center.y() + round(perp.y() * 22 / length),
            )
        bounds = item.callout_bubble_rect() if item.kind == Tool.CALLOUT else item.bounds()
        top_center = QPoint((bounds.left() + bounds.right()) // 2, bounds.top())
        center = bounds.center()
        up_x = top_center.x() - center.x()
        up_y = top_center.y() - center.y()
        up_len = hypot(up_x, up_y) or 1
        return QPoint(
            center.x() + round(up_x * 22 / up_len),
            center.y() + round(up_y * 22 / up_len),
        )

    def _rotated_handle_points(self, item: "OverlayItem") -> dict[str, QPoint]:
        result = dict(self._handle_points(item))
        center = self._rotation_center(item)
        if item.rotation % 360 != 0:
            for name in list(result.keys()):
                result[name] = self._rotate_point_around(result[name], center, item.rotation)
        rotate_local = self._rotate_handle_point_local(item)
        if rotate_local is not None:
            if item.rotation % 360 != 0:
                rotate_local = self._rotate_point_around(rotate_local, center, item.rotation)
            result["rotate"] = rotate_local
        return result

    def _handle_points(self, item: OverlayItem) -> dict[str, QPoint]:
        if item.fixed_size or item.kind in (Tool.PEN, Tool.MARKER_PEN):
            return {}
        if self._is_line_like(item.kind):
            return {
                "start": QPoint(item.start),
                "end": QPoint(item.end),
            }

        if item.kind == Tool.NUMBER_POINTER:
            return {
                "start": item.number_pointer_bubble_rect().center(),
                "end": QPoint(item.end),
            }

        if item.kind == Tool.TEXT_POINTER:
            return {
                "start": item.text_pointer_bubble_rect().center(),
                "end": QPoint(item.end),
            }

        if item.kind == Tool.CALLOUT:
            rect = item.callout_bubble_rect()
            return {
                "top_left": rect.topLeft(),
                "top_right": rect.topRight(),
                "bottom_left": rect.bottomLeft(),
                "bottom_right": rect.bottomRight(),
                "tail": item.callout_tail_point(),
            }
        if item.kind in (
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.MARKER_RECT,
            Tool.MARKER_ELLIPSE,
            Tool.NUMBER,
        ):
            rect = QRect(item.start, item.end).normalized()
            return {
                "top_left": rect.topLeft(),
                "top_right": rect.topRight(),
                "bottom_left": rect.bottomLeft(),
                "bottom_right": rect.bottomRight(),
            }

        if item.kind in (Tool.DUPLICATE, Tool.IMAGE):
            rect = QRect(item.start, item.end).normalized()
            return {
                "top_left": rect.topLeft(),
                "top_right": rect.topRight(),
                "bottom_left": rect.bottomLeft(),
                "bottom_right": rect.bottomRight(),
            }

        bounds = item.bounds()
        if item.kind == Tool.TEXT:
            return {
                "top_left": bounds.topLeft(),
                "top": QPoint(bounds.center().x(), bounds.top()),
                "top_right": bounds.topRight(),
                "left": QPoint(bounds.left(), bounds.center().y()),
                "right": QPoint(bounds.right(), bounds.center().y()),
                "bottom_left": bounds.bottomLeft(),
                "bottom": QPoint(bounds.center().x(), bounds.bottom()),
                "bottom_right": bounds.bottomRight(),
            }
        return {
            "top_left": bounds.topLeft(),
            "top_right": bounds.topRight(),
            "bottom_left": bounds.bottomLeft(),
            "bottom_right": bounds.bottomRight(),
        }

    def _resize_item(self, item: OverlayItem, handle: str, point: QPoint) -> None:
        if item.kind == Tool.CALLOUT and handle == "tail":
            item.tail = QPoint(point)
            return
        if item.kind == Tool.TEXT_POINTER:
            if handle == "start":
                bubble = item.text_pointer_bubble_rect()
                bubble.moveCenter(point)
                item.start = bubble.topLeft()
            elif handle == "end":
                item.end = QPoint(point)
            return
        if item.kind == Tool.NUMBER_POINTER:
            if handle == "start":
                bubble = item.number_pointer_bubble_rect()
                bubble.moveCenter(point)
                item.start = bubble.topLeft()
            elif handle == "end":
                item.end = QPoint(point)
            return
        if self._is_line_like(item.kind):
            if handle == "start":
                item.start = QPoint(point)
            elif handle == "end":
                item.end = QPoint(point)
            return

        if item.kind == Tool.TEXT:
            rect = QRect(item.start, item.end).normalized()
            if handle == "top_left":
                rect.setTopLeft(point)
            elif handle == "top":
                rect.setTop(point.y())
            elif handle == "top_right":
                rect.setTopRight(point)
            elif handle == "left":
                rect.setLeft(point.x())
            elif handle == "right":
                rect.setRight(point.x())
            elif handle == "bottom_left":
                rect.setBottomLeft(point)
            elif handle == "bottom":
                rect.setBottom(point.y())
            elif handle == "bottom_right":
                rect.setBottomRight(point)
            rect = rect.normalized()
            min_width, min_height = self._text_natural_size(item)
            if rect.width() < min_width:
                if handle in {"top_left", "left", "bottom_left"}:
                    rect.setLeft(rect.right() - min_width)
                else:
                    rect.setRight(rect.left() + min_width)
            if rect.height() < min_height:
                if handle in {"top_left", "top", "top_right"}:
                    rect.setTop(rect.bottom() - min_height)
                else:
                    rect.setBottom(rect.top() + min_height)
            item.start = rect.topLeft()
            item.end = rect.bottomRight()
            return

        rect = QRect(item.start, item.end).normalized()
        if handle == "top_left":
            rect.setTopLeft(point)
        elif handle == "top_right":
            rect.setTopRight(point)
        elif handle == "bottom_left":
            rect.setBottomLeft(point)
        elif handle == "bottom_right":
            rect.setBottomRight(point)
        rect = rect.normalized()
        item.start = rect.topLeft()
        item.end = rect.bottomRight()

    def _scaled_item(self, item: OverlayItem, scale_x: float, scale_y: float) -> OverlayItem:
        scaled = item.clone()
        scaled.start = QPoint(round(item.start.x() * scale_x), round(item.start.y() * scale_y))
        scaled.end = QPoint(round(item.end.x() * scale_x), round(item.end.y() * scale_y))
        if item.points is not None:
            scaled.points = [QPoint(round(point.x() * scale_x), round(point.y() * scale_y)) for point in item.points]
        if item.tail is not None:
            scaled.tail = QPoint(round(item.tail.x() * scale_x), round(item.tail.y() * scale_y))
        return scaled

    def _rotated_item(self, item: OverlayItem, angle: int, old_size, new_size) -> OverlayItem:
        rotated = item.clone()
        rotated.start = self._rotate_point(item.start, angle, old_size, new_size)
        rotated.end = self._rotate_point(item.end, angle, old_size, new_size)
        if item.points is not None:
            rotated.points = [self._rotate_point(point, angle, old_size, new_size) for point in item.points]
        if item.tail is not None:
            rotated.tail = self._rotate_point(item.tail, angle, old_size, new_size)
        return rotated

    def _rotate_point(self, point: QPoint, angle: int, old_size, new_size) -> QPoint:
        x = point.x()
        y = point.y()
        if angle == 90:
            return QPoint(new_size.width() - 1 - y, x)
        if angle == 180:
            return QPoint(new_size.width() - 1 - x, new_size.height() - 1 - y)
        if angle == 270:
            return QPoint(y, new_size.height() - 1 - x)
        return QPoint(x, y)

    def _draw_arrow(self, painter: QPainter, start: QPoint, end: QPoint, color: QColor | None = None, pen_width: int | None = None, arrow_head_size: int | None = None) -> None:
        painter.drawLine(start, end)
        self._draw_arrow_head(painter, start, end, color=color, pen_width=pen_width, arrow_head_size=arrow_head_size)

    def _draw_arrow_head(self, painter: QPainter, start: QPoint, end: QPoint, color: QColor | None = None, pen_width: int | None = None, arrow_head_size: int | None = None) -> None:
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        if dx == 0 and dy == 0:
            return

        length = (dx * dx + dy * dy) ** 0.5
        ux = dx / length
        uy = dy / length
        resolved_pen_width = self._pen_width if pen_width is None else pen_width
        arrow_size = max(6, int(arrow_head_size)) if arrow_head_size else max(12, resolved_pen_width * 5)
        px = -uy
        py = ux

        left = QPoint(
            int(end.x() - ux * arrow_size + px * arrow_size * 0.5),
            int(end.y() - uy * arrow_size + py * arrow_size * 0.5),
        )
        right = QPoint(
            int(end.x() - ux * arrow_size - px * arrow_size * 0.5),
            int(end.y() - uy * arrow_size - py * arrow_size * 0.5),
        )
        polygon = QPolygon([end, left, right])
        painter.setBrush(self._color if color is None else color)
        painter.drawPolygon(polygon)

    def _draw_double_arrow(self, painter: QPainter, start: QPoint, end: QPoint, color: QColor | None = None, pen_width: int | None = None) -> None:
        painter.drawLine(start, end)
        self._draw_arrow_head(painter, start, end, color=color, pen_width=pen_width)
        self._draw_arrow_head(painter, end, start, color=color, pen_width=pen_width)

    def _text_font(self, item: OverlayItem) -> QFont:
        font = QFont()
        if item.font_family:
            font.setFamily(item.font_family)
        # Older callouts were saved without a font size and took it from the stroke
        # width (pen_width * 4), which made a thick outline explode the text and the
        # bubble. Keep the old value for normal widths and cap the pathological ones.
        fallback = max(10, min(item.pen_width, 6) * 4)
        font.setPointSize(item.font_point_size or fallback)
        font.setBold(item.bold)
        font.setItalic(item.italic)
        font.setUnderline(item.underline)
        return font

    def _text_natural_size(self, item: OverlayItem) -> tuple[int, int]:
        lines = (item.text or "").splitlines() or [""]
        metrics = QFontMetrics(self._text_font(item))
        width = max(60, max(metrics.horizontalAdvance(line or " ") for line in lines) + 18)
        height = max(28, metrics.lineSpacing() * len(lines) + 10)
        return width, height

    def _fit_callout_to_text(
        self,
        item: OverlayItem,
        *,
        minimum: QRect | None = None,
        cap_reference: QRect | None = None,
    ) -> None:
        if item.kind != Tool.CALLOUT:
            return
        if minimum is not None:
            floor = QRect(minimum)
        elif self._editing_text_original_rect is not None:
            floor = QRect(self._editing_text_original_rect)
        else:
            floor = item.callout_bubble_rect()
        # The width cap always refers to the size the user drew, so growing again
        # after the edit cannot make the bubble wider and wider.
        reference = QRect(cap_reference) if cap_reference is not None else floor
        base_width = item.callout_base_width or reference.width()
        max_width = min(
            CALLOUT_MAX_TEXT_WIDTH,
            max(int(base_width * 1.6), base_width),
        )
        before = item.callout_bubble_rect()
        fitted = item.callout_bubble().fit_text(
            self._text_font(item),
            item.text or "",
            max_width=max_width,
            minimum=floor,
            pen_width=item.pen_width,
        )
        item.start = fitted.topLeft()
        item.end = fitted.bottomRight()
        self._keep_callout_tail_outside(item, before)

    @staticmethod
    def _edge_distance(rect: QRect, unit_x: float, unit_y: float) -> float:
        half_width = max(1.0, rect.width() / 2.0)
        half_height = max(1.0, rect.height() / 2.0)
        return min(half_width / max(abs(unit_x), 0.001), half_height / max(abs(unit_y), 0.001))

    def _keep_callout_tail_outside(self, item: OverlayItem, previous: QRect) -> None:
        """Move the tail with the bubble so the tip never ends up inside it."""

        if item.kind != Tool.CALLOUT:
            return
        bubble = item.callout_bubble_rect()
        tail = item.callout_tail_point()
        previous = QRect(previous).normalized()
        old_center = previous.center()
        dx = tail.x() - old_center.x()
        dy = tail.y() - old_center.y()
        length = hypot(dx, dy)
        if length < 1:
            dx, dy, length = 0.0, 1.0, 1.0
        unit_x, unit_y = dx / length, dy / length
        gap = max(0.0, length - self._edge_distance(previous, unit_x, unit_y))
        center = bubble.center()
        distance = self._edge_distance(bubble, unit_x, unit_y) + gap
        item.tail = QPoint(
            round(center.x() + unit_x * distance),
            round(center.y() + unit_y * distance),
        )

    def _grow_callout_for_editor(self, item: OverlayItem) -> None:
        """Grow the bubble until the editor document really fits (no scrolling)."""

        editor = self._inline_text_editor
        if editor is None:
            return
        for _ in range(4):
            bar = editor.verticalScrollBar()
            if bar is None or bar.maximum() <= 0:
                return
            missing = bar.maximum() + 4
            scale = max(0.1, self._zoom_percent / 100.0)
            extra = max(1, round(missing / scale))
            rect = item.callout_bubble_rect()
            item.end = QPoint(rect.right(), rect.bottom() + extra)
            self._keep_callout_tail_outside(item, rect)
            self._sync_inline_text_editor_geometry()

    def _keep_editor_at_the_top(self) -> None:
        """Avoid the few pixels of scroll that hid the first line while typing."""

        editor = self._inline_text_editor
        if editor is None:
            return
        bar = editor.verticalScrollBar()
        if bar is None:
            return
        line_height = max(12, editor.fontMetrics().lineSpacing())
        if bar.maximum() > line_height:
            editor.ensureCursorVisible()
            return
        bar.setValue(0)
        # Qt scrolls to the caret on a later layout pass (a pixel or two); reset
        # it once the event loop is idle so the first line never moves away.
        if not self._editor_top_reset_pending:
            self._editor_top_reset_pending = True
            QTimer.singleShot(0, self._reset_editor_scroll_later)

    def _reset_editor_scroll_later(self) -> None:
        self._editor_top_reset_pending = False
        editor = self._inline_text_editor
        if editor is None:
            return
        bar = editor.verticalScrollBar()
        if bar is None:
            return
        if bar.maximum() <= max(12, editor.fontMetrics().lineSpacing()):
            bar.setValue(0)

    def _callout_editor_rect(self, item: OverlayItem) -> QRect:
        display = self._item_display_rect(item)
        scale = self._zoom_percent / 100.0
        pad_x, pad_y = item.callout_bubble().text_margins(item.pen_width)
        pad_x = max(4, int(pad_x * scale))
        pad_y = max(4, int(pad_y * scale))
        inner = display.adjusted(pad_x, pad_y, -pad_x, -pad_y)
        metrics = QFontMetrics(self._text_font(item))
        wrapped = metrics.boundingRect(
            QRect(0, 0, max(20, inner.width() - 4), 100000),
            int(Qt.TextFlag.TextWordWrap),
            item.text or " ",
        )
        height = min(
            inner.height(),
            max(metrics.lineSpacing() + 12, wrapped.height() + 20),
        )
        return QRect(
            inner.left(),
            inner.center().y() - height // 2,
            inner.width(),
            height,
        )

    @staticmethod
    def _callout_geometry_from_drag(start: QPoint, end: QPoint) -> tuple[QRect, QPoint]:
        """Split the drag into bubble + tail: the release point is the tail tip.

        The last stretch of the drag becomes the tail, so the tip ends exactly
        where the user released the mouse (the mouth of the character).
        """

        drag = QRect(QPoint(start), QPoint(end)).normalized()
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        length = hypot(dx, dy)
        if length < 8:
            return drag, QPoint(drag.center().x(), drag.bottom() + max(24, drag.height() // 3))
        tail = min(max(28.0, length * 0.26), 130.0)
        tail = min(tail, length * 0.5)
        unit_x, unit_y = dx / length, dy / length
        bubble_end = QPoint(round(end.x() - unit_x * tail), round(end.y() - unit_y * tail))
        bubble = QRect(QPoint(start), bubble_end).normalized()
        if bubble.width() < 40 or bubble.height() < 30:
            # Too small to take a tail out of it: keep the whole drag and point
            # the tail down from the centre, as before.
            return drag, QPoint(drag.center().x(), drag.bottom() + max(24, drag.height() // 3))
        return bubble, QPoint(end)

    def _resize_number_badge_to_font(self, item: OverlayItem) -> None:
        if item.kind != Tool.NUMBER:
            return
        rect = QRect(item.start, item.end).normalized()
        center = rect.center()
        diameter = item.number_badge_diameter()
        resized = QRect(QPoint(), QSize(diameter, diameter))
        resized.moveCenter(center)
        item.start = resized.topLeft()
        item.end = resized.bottomRight()

    def _item_display_rect(self, item: OverlayItem) -> QRect:
        sx = self._zoom_percent / 100.0
        sy = self._zoom_percent / 100.0
        offset = self._effect_offset()
        bounds = item.callout_bubble_rect() if item.kind == Tool.CALLOUT else item.bounds()
        left = int((bounds.left() + offset.x()) * sx)
        top = int((bounds.top() + offset.y()) * sy)
        width = max(40, int(bounds.width() * sx))
        height = max(28, int(bounds.height() * sy))
        return QRect(left, top, width, height)

    def _sync_inline_text_editor_geometry(self) -> None:
        if self._inline_text_editor is None or self._editing_text_index is None:
            return
        if not (0 <= self._editing_text_index < len(self._items)):
            return
        item = self._items[self._editing_text_index]
        if item.kind == Tool.CALLOUT:
            self._inline_text_editor.setGeometry(self._callout_editor_rect(item))
            self._keep_editor_at_the_top()
            return
        rect = self._item_display_rect(item).adjusted(2, 2, -2, -2)
        self._inline_text_editor.setGeometry(rect)

    @staticmethod
    def _color_to_css(color: QColor) -> str:
        return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alphaF():.3f})"

    def _sync_inline_text_editor_style(self, item: OverlayItem) -> None:
        if self._inline_text_editor is None:
            return
        # Re-applying the style repaints the spell-check highlighter, which emits
        # textChanged again: only do it when something actually changed.
        signature = (
            item.kind,
            item.color.name(QColor.NameFormat.HexArgb),
            item.fill_mode.value,
            item.fill_color.name(QColor.NameFormat.HexArgb) if item.fill_color is not None else None,
            item.text_color.name(QColor.NameFormat.HexArgb) if item.text_color is not None else None,
            item.bold,
            item.italic,
            item.underline,
            item.font_family,
            item.font_point_size,
        )
        if signature == self._editor_style_signature:
            return
        self._editor_style_signature = signature
        if item.kind == Tool.CALLOUT:
            self._sync_callout_editor_style(item)
            return
        border_color = QColor(item.color)
        border_color.setAlpha(255)
        border = f"1px solid {self._color_to_css(border_color)}" if self._has_border(item.fill_mode) else "1px dashed rgba(176, 176, 176, 0.95)"
        background_color = QColor(item.color) if self._has_fill(item.fill_mode) else QColor(255, 255, 255, 0)
        text_color = QColor(item.text_color or item.color)
        selection_background = QColor(item.color)
        selection_background.setAlpha(180)
        self._inline_text_editor.setFont(self._text_font(item))
        self._inline_text_editor.set_spellcheck_color_scheme(load_spellcheck_scheme())
        self._inline_text_editor.set_spellcheck_reference_colors(background_color, text_color)
        palette = self._inline_text_editor.palette()
        palette.setColor(QPalette.ColorRole.Base, background_color)
        palette.setColor(QPalette.ColorRole.Text, text_color)
        palette.setColor(QPalette.ColorRole.Highlight, selection_background)
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        self._inline_text_editor.setPalette(palette)
        self._inline_text_editor.viewport().setAutoFillBackground(True)
        self._inline_text_editor.setAutoFillBackground(True)
        self._inline_text_editor.setStyleSheet(
            "QPlainTextEdit {"
            f"background-color: {self._color_to_css(background_color)};"
            f"color: {self._color_to_css(text_color)};"
            f"border: {border};"
            "padding: 4px 8px;"
            f"selection-background-color: {self._color_to_css(selection_background)};"
            "selection-color: rgba(255, 255, 255, 1.0);"
            "}"
        )
        self._inline_text_editor.viewport().setStyleSheet(
            f"background-color: {self._color_to_css(background_color)};"
            f"color: {self._color_to_css(text_color)};"
        )

    def finish_inline_text_edit(self) -> bool:
        """Close an open inline editor (Escape semantics). True if there was one."""

        if self._inline_text_editor is None:
            return False
        self._finish_callout_edit_and_select()
        return True

    def _finish_callout_edit_and_select(self) -> None:
        index = self._editing_text_index
        had_editor = self._inline_text_editor is not None
        is_callout = (
            index is not None
            and 0 <= index < len(self._items)
            and self._items[index].kind == Tool.CALLOUT
        )
        self._finish_inline_text_edit(accept=True)
        if is_callout and had_editor:
            # Escape leaves the callout ready to be dragged with Select, even when
            # the text was not changed (that case closes the editor and returns
            # False, which used to keep the Callout tool active).
            self.select_tool_requested.emit()

    def _sync_callout_editor_style(self, item: OverlayItem) -> None:
        editor = self._inline_text_editor
        if editor is None:
            return
        text_color = QColor(item.text_color or QColor("#000000"))
        fill = QColor(item.fill_color) if item.fill_color is not None else QColor("#ffffff")
        editor.setFont(self._text_font(item))
        text_option = editor.document().defaultTextOption()
        text_option.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        editor.document().setDefaultTextOption(text_option)
        editor.set_spellcheck_color_scheme(load_spellcheck_scheme())
        editor.set_spellcheck_reference_colors(fill, text_color)
        palette = editor.palette()
        # Transparent so the bubble the canvas painted behind stays visible.
        palette.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        palette.setColor(QPalette.ColorRole.Text, text_color)
        palette.setColor(QPalette.ColorRole.Highlight, QColor(item.color))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        editor.setPalette(palette)
        editor.viewport().setAutoFillBackground(False)
        editor.setAutoFillBackground(False)
        editor.setStyleSheet(
            "QPlainTextEdit { background: transparent; border: none; padding: 0px; "
            f"color: {self._color_to_css(text_color)}; "
            "selection-background-color: rgba(28, 126, 214, 0.55); "
            "selection-color: #ffffff; }"
        )
        editor.viewport().setStyleSheet("background: transparent;")

    def _start_inline_text_edit(self, index: int, *, is_new: bool = False, select_all: bool = False) -> bool:
        if not (0 <= index < len(self._items)):
            return False
        item = self._items[index]
        if item.kind not in (Tool.TEXT, Tool.CALLOUT):
            return False
        self._finish_inline_text_edit(accept=True)
        editor = InlineTextEditor(self)
        editor.setFrameStyle(0)
        editor.setLineWrapMode(
            SpellCheckTextEdit.LineWrapMode.WidgetWidth
            if item.kind == Tool.CALLOUT
            else SpellCheckTextEdit.LineWrapMode.NoWrap
        )
        editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        editor.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        editor.setPlainText(item.text or "")
        self._inline_text_editor = editor
        self._editor_style_signature = None
        self._editor_top_reset_pending = False
        self._editing_text_index = index
        self._editing_text_original = item.text or ""
        self._editing_text_is_new = is_new
        self._editing_text_original_rect = QRect(item.start, item.end).normalized()
        base_rect = self._editing_text_original_rect
        self._editing_text_min_size = (max(60, base_rect.width()), max(28, base_rect.height()))
        self._sync_inline_text_editor_style(item)
        editor.textChanged.connect(self._autosize_inline_text_item)
        if item.kind == Tool.CALLOUT:
            # The text already fits from the previous session: refitting here
            # made the bubble grow a little every time it was reopened.
            self._sync_inline_text_editor_geometry()
        else:
            self._autosize_inline_text_item()
            self._sync_inline_text_editor_geometry()
        editor.accepted.connect(lambda: self._finish_inline_text_edit(accept=True))
        editor.canceled.connect(lambda: self._finish_inline_text_edit(accept=False))
        editor.escaped.connect(self._finish_callout_edit_and_select)
        editor.undo_requested.connect(self.undo)
        editor.redo_requested.connect(self.redo)
        editor.show()
        editor.setFocus()
        window = self.window()
        if window is not None:
            window.activateWindow()
        QTimer.singleShot(0, editor.setFocus)
        if select_all:
            editor.selectAll()
        return True

    def _finish_inline_text_edit(self, *, accept: bool) -> bool:
        editor = self._inline_text_editor
        index = self._editing_text_index
        original_text = self._editing_text_original or ""
        is_new = self._editing_text_is_new
        original_rect = QRect(self._editing_text_original_rect) if self._editing_text_original_rect is not None else None
        if editor is None or index is None:
            return False
        self._inline_text_editor = None
        self._editor_style_signature = None
        self._editor_top_reset_pending = False
        self._editing_text_index = None
        self._editing_text_original = None
        self._editing_text_is_new = False
        self._editing_text_original_rect = None
        self._editing_text_min_size = None
        text = editor.toPlainText()
        editor.hide()
        editor.deleteLater()
        if not (0 <= index < len(self._items)):
            self._refresh()
            return False
        item = self._items[index]
        if not accept:
            if is_new and item.kind != Tool.CALLOUT:
                del self._items[index]
                self._clear_selection()
            elif original_rect is not None:
                item.text = original_text
                item.start = original_rect.topLeft()
                item.end = original_rect.bottomRight()
            self._refresh()
            return False
        if not text.strip():
            if is_new and item.kind != Tool.CALLOUT:
                del self._items[index]
                self._clear_selection()
                self._refresh()
                return False
            text = original_text
        if not is_new and text == original_text:
            self._refresh()
            return False
        if not is_new:
            self._push_undo_state()
        item.text = text
        if item.kind == Tool.CALLOUT:
            # Only grow: the size reached while typing must not jump when the
            # edit ends (it already includes the room the editor needed).
            self._fit_callout_to_text(
                item,
                minimum=item.callout_bubble_rect(),
                cap_reference=original_rect,
            )
        if item.kind != Tool.CALLOUT:
            rect = QRect(item.start, item.end).normalized()
            width, height = self._text_natural_size(item)
            item.end = QPoint(
                max(rect.right(), item.start.x() + width),
                max(rect.bottom(), item.start.y() + height),
            )
        self._select_single_item(index)
        self._mark_dirty()
        self._refresh()
        return True

    def _autosize_inline_text_item(self) -> None:
        if self._inline_text_editor is None or self._editing_text_index is None:
            return
        if not (0 <= self._editing_text_index < len(self._items)):
            return
        item = self._items[self._editing_text_index]
        if item.kind == Tool.CALLOUT:
            item.text = self._inline_text_editor.toPlainText()
            self._fit_callout_to_text(item)
            self._sync_inline_text_editor_geometry()
            self._grow_callout_for_editor(item)
            self._keep_editor_at_the_top()
            self._mark_dirty(notify=False)
            self._refresh()
            return
        if item.kind != Tool.TEXT:
            return
        item.text = self._inline_text_editor.toPlainText()
        natural_width, natural_height = self._text_natural_size(item)
        min_width, min_height = self._editing_text_min_size or (60, 28)
        item.end = QPoint(
            item.start.x() + max(min_width, natural_width),
            item.start.y() + max(min_height, natural_height),
        )
        self._sync_inline_text_editor_geometry()

    def _build_click_item(self, tool: Tool, point: QPoint) -> OverlayItem | None:
        if tool == Tool.TEXT:
            dialog = TextInputDialog(self, title=self.tr("Insert text"))
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            text = dialog.text()
            if not text:
                return None
            temp_item = OverlayItem(
                kind=Tool.TEXT,
                start=QPoint(point),
                end=QPoint(point),
                color=QColor(self._color),
                pen_width=self._pen_width,
                text=text,
                font_family=self._font_family,
                font_point_size=self._font_point_size,
                opacity=self._opacity,
                bold=self._bold,
                italic=self._italic,
                underline=self._underline,
                text_color=QColor(self._text_color),
                shadow=self._shadow,
                fill_mode=self._fill_mode,
            )
            width, height = self._text_natural_size(temp_item)
            return OverlayItem(
                kind=Tool.TEXT,
                start=QPoint(point),
                end=QPoint(point.x() + width, point.y() + height),
                color=QColor(self._color),
                pen_width=self._pen_width,
                text=text,
                font_family=self._font_family,
                font_point_size=self._font_point_size,
                opacity=self._opacity,
                bold=self._bold,
                italic=self._italic,
                underline=self._underline,
                text_color=QColor(self._text_color),
                shadow=self._shadow,
                fill_mode=self._fill_mode,
            )
        if tool == Tool.NUMBER:
            value = self._next_number_value()
            item = OverlayItem(
                kind=Tool.NUMBER,
                start=QPoint(point),
                end=QPoint(point),
                color=QColor(self._color),
                pen_width=self._pen_width,
                text=str(value),
                font_family=self._font_family,
                font_point_size=self._font_point_size,
                opacity=self._opacity,
                bold=self._bold,
                italic=self._italic,
                underline=self._underline,
                text_color=QColor(self._text_color),
                shadow=self._shadow,
                # Match the Number Pointer's badge: always draw the filled
                # circle with a border. Using the global fill mode here made the
                # badge look like a thin, tight ring (and could hide the number
                # against a light background).
                fill_mode=FillMode.BORDER_AND_FILL,
                number_badge_padding=self._number_badge_padding,
            )
            self._resize_number_badge_to_font(item)
            return item
        if tool == Tool.STICKER:
            image = self._load_sticker_image(self._sticker_path)
            if image is None or image.isNull():
                return None
            if image.width() >= image.height():
                base_width = 100
                base_height = max(1, round(100 * image.height() / image.width()))
            else:
                base_height = 100
                base_width = max(1, round(100 * image.width() / image.height()))
            width = max(8, round(base_width * self._scaling))
            height = max(8, round(base_height * self._scaling))
            top_left = QPoint(point.x() - width // 2, point.y() - height // 2)
            return OverlayItem(
                kind=Tool.STICKER,
                start=top_left,
                end=QPoint(top_left.x() + width - 1, top_left.y() + height - 1),
                color=QColor(self._color),
                pen_width=self._pen_width,
                opacity=self._opacity,
                shadow=self._shadow,
                scaling=self._scaling,
                sticker_path=self._sticker_path,
                image=image,
            )
        return None

    def _build_drag_item(self, tool: Tool, start: QPoint, end: QPoint, rect: QRect) -> OverlayItem | None:
        if tool in (Tool.PEN, Tool.MARKER_PEN):
            points = [QPoint(point) for point in self._preview_points]
            if len(points) < 2:
                return None
            color = QColor(self._color)
            pen_width = self._pen_width
            if tool == Tool.MARKER_PEN:
                color.setAlpha(110)
                pen_width = self._pen_width
            return OverlayItem(
                kind=tool,
                start=QPoint(points[0]),
                end=QPoint(points[-1]),
                color=color,
                pen_width=pen_width,
                opacity=self._opacity if tool == Tool.PEN else 1.0,
                shadow=self._shadow if tool == Tool.PEN else False,
                points=points,
            )
        if tool == Tool.DUPLICATE:
            bounded = rect.intersected(self._image.rect())
            if bounded.width() < 2 or bounded.height() < 2:
                return None
            composed = self._compose_image()
            _, effect_offset = self._render_effected_background()
            captured = composed.copy(bounded.translated(effect_offset))
            if captured.isNull():
                return None
            return OverlayItem(
                kind=Tool.DUPLICATE,
                start=bounded.topLeft(),
                end=QPoint(bounded.x() + bounded.width(), bounded.y() + bounded.height()),
                color=QColor(self._color),
                pen_width=1,
                opacity=self._opacity,
                shadow=False,
                image=captured,
            )
        if (
            (self._is_line_like(tool) and tool not in (Tool.TEXT_ARROW, Tool.NUMBER_ARROW))
            or self._is_shape_like(tool)
            or tool == Tool.CALLOUT
        ):
            pen_width = self._pen_width
            color = QColor(self._color)
            fill_color = QColor(self._fill_color) if tool in (Tool.RECT, Tool.ELLIPSE) else None
            fill_mode = self._fill_mode
            if tool in (Tool.MARKER_RECT, Tool.MARKER_ELLIPSE):
                pen_width = 1
                fill_color = QColor(color)
                fill_mode = FillMode.NO_BORDER_AND_FILL
            item = OverlayItem(
                kind=tool,
                start=QPoint(start),
                end=QPoint(end),
                color=color,
                pen_width=pen_width,
                fill_color=fill_color,
                opacity=self._opacity,
                fill_mode=fill_mode,
                shadow=self._shadow and tool not in (Tool.MARKER_RECT, Tool.MARKER_ELLIPSE),
            )
            if tool == Tool.CALLOUT:
                item.callout_style = self._callout_style
                # The bubble text uses the text size, not the stroke width: a thick
                # outline must only thicken the border, not grow the whole bubble.
                item.font_point_size = self._font_point_size
                # Comic style: white bubble, black outline and black text.
                item.fill_color = QColor("#ffffff")
                bubble_rect, tail_point = self._callout_geometry_from_drag(
                    QPoint(start), QPoint(end)
                )
                item.start = bubble_rect.topLeft()
                item.end = bubble_rect.bottomRight()
                item.tail = tail_point
                item.callout_base_width = bubble_rect.width()
            return item
        if tool == Tool.TEXT:
            top_left = rect.topLeft()
            width = max(60, rect.width())
            height = max(28, rect.height())
            return OverlayItem(
                kind=Tool.TEXT,
                start=QPoint(top_left),
                end=QPoint(top_left.x() + width, top_left.y() + height),
                color=QColor(self._color),
                pen_width=self._pen_width,
                text="",
                font_family=self._font_family,
                font_point_size=self._font_point_size,
                opacity=self._opacity,
                bold=self._bold,
                italic=self._italic,
                underline=self._underline,
                text_color=QColor(self._text_color),
                shadow=self._shadow,
                fill_mode=self._fill_mode,
            )
        if tool == Tool.TEXT_POINTER:
            dialog = TextInputDialog(self, title=self.tr("Insert text"))
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            text = dialog.text()
            if not text:
                return None
            return OverlayItem(
                kind=tool,
                start=rect.topLeft(),
                end=rect.bottomRight(),
                color=QColor(self._color),
                pen_width=self._pen_width,
                text=text,
                font_family=self._font_family,
                font_point_size=self._font_point_size,
                opacity=self._opacity,
                bold=self._bold,
                italic=self._italic,
                underline=self._underline,
                fill_mode=FillMode.BORDER_AND_FILL,
                text_color=QColor(self._text_color),
                shadow=self._shadow,
            )
        if tool == Tool.TEXT_ARROW:
            dialog = TextInputDialog(self, title=self.tr("Insert text"))
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            text = dialog.text()
            if not text:
                return None
            return OverlayItem(
                kind=tool,
                start=QPoint(start),
                end=QPoint(end),
                color=QColor(self._color),
                pen_width=self._pen_width,
                text=text,
                font_family=self._font_family,
                font_point_size=self._font_point_size,
                opacity=self._opacity,
                bold=self._bold,
                italic=self._italic,
                underline=self._underline,
                text_color=QColor(self._text_color),
                shadow=self._shadow,
                fill_mode=self._fill_mode,
            )
        if tool in (Tool.NUMBER_POINTER, Tool.NUMBER_ARROW):
            return self._build_number_drag_item(tool, start, end, self._next_number_value())
        return None

    def _build_number_drag_item(
        self,
        tool: Tool,
        start: QPoint,
        end: QPoint,
        value: int,
    ) -> OverlayItem:
        item = OverlayItem(
            kind=tool,
            start=QPoint(start),
            end=QPoint(end),
            color=QColor(self._color),
            pen_width=self._pen_width,
            arrow_head_size=self._arrow_head_size if tool == Tool.NUMBER_ARROW else 0,
            text=str(value),
            font_family=self._font_family,
            font_point_size=self._font_point_size,
            opacity=self._opacity,
            bold=self._bold,
            italic=self._italic,
            underline=self._underline,
            fill_mode=self._fill_mode if tool == Tool.NUMBER_ARROW else FillMode.BORDER_AND_FILL,
            text_color=QColor(self._text_color),
            shadow=self._shadow,
            number_badge_padding=self._number_badge_padding,
        )
        if tool == Tool.NUMBER_POINTER:
            bubble = item.number_pointer_bubble_rect()
            bubble.moveCenter(start)
            item.start = bubble.topLeft()
        return item

    def _peek_next_number_value(self) -> int:
        if self._number_seed_updates_all:
            return self._number_seed + sum(1 for item in self._items if self._is_number_like(item.kind))
        return self._number_seed

    def _next_number_value(self) -> int:
        if self._number_seed_updates_all:
            return self._peek_next_number_value()
        value = self._peek_next_number_value()
        self._number_seed += 1
        return value

    def _request_select_tool_after_drawing(self, item: OverlayItem | None = None) -> None:
        if self._switch_to_select_after_drawing:
            if not self._select_item_after_drawing and (item is None or item.kind != Tool.DUPLICATE):
                self._clear_selection()
            self.select_tool_requested.emit()

    def _renumber_all_items(self) -> None:
        value = self._number_seed
        for item in self._items:
            if not self._is_number_like(item.kind):
                continue
            item.text = str(value)
            self._resize_number_badge_to_font(item)
            value += 1

    def _assign_next_number_to_item(self, item: OverlayItem) -> None:
        if not self._is_number_like(item.kind):
            return
        item.text = str(self._next_number_value())
        self._resize_number_badge_to_font(item)

    def _text_box_size(self, item: OverlayItem) -> tuple[int, int]:
        width = max(96, len(item.text or "") * max(8, (item.font_point_size or self._font_point_size) - 2) + 24)
        height = max(34, (item.font_point_size or self._font_point_size) + 18)
        return width, height

    def _draw_shadow(self, painter: QPainter, item: OverlayItem) -> None:
        if item.kind in (Tool.DUPLICATE, Tool.IMAGE, Tool.STICKER) and item.image is not None and not item.image.isNull():
            shadow_image = item.image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            shadow_painter = QPainter(shadow_image)
            shadow_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            shadow_painter.fillRect(shadow_image.rect(), QColor(63, 63, 63, 190))
            shadow_painter.end()
            painter.save()
            if item.rotation % 360 != 0:
                center = self._rotation_center(item)
                painter.translate(center)
                painter.rotate(item.rotation)
                painter.translate(-center)
            painter.setOpacity(item.opacity)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(item.bounds().translated(2, 2), shadow_image)
            painter.restore()
            return
        shadow = item.clone()
        shadow.move_by(QPoint(4, 4))
        shadow.shadow = False
        shadow.color = QColor(0, 0, 0, 80)
        shadow.text_color = QColor(0, 0, 0, 120)
        if shadow.fill_color is not None:
            shadow.fill_color = QColor(0, 0, 0, 50)
        painter.save()
        painter.setOpacity(min(item.opacity, 0.35))
        self._draw_item(painter, shadow, False, show_handles=False)
        painter.restore()

    def _load_sticker_image(self, sticker_path: str | None) -> QImage | None:
        if not sticker_path:
            return None
        path = Path(sticker_path)
        if path.suffix.lower() != ".svg":
            image = QImage(sticker_path)
            if not image.isNull():
                return image
        pixmap = QIcon(sticker_path).pixmap(512, 512)
        if pixmap.isNull():
            pixmap = QPixmap(sticker_path)
        if pixmap.isNull():
            image = QImage(sticker_path)
            return image if not image.isNull() else None
        return pixmap.toImage()

    def _text_arrow_label_rect(self, item: OverlayItem) -> QRect:
        return item.text_arrow_label_rect()

    def _circle_edge_point(self, center: QPoint, radius: int, target: QPoint) -> QPoint:
        dx = target.x() - center.x()
        dy = target.y() - center.y()
        if dx == 0 and dy == 0:
            return QPoint(center.x() + radius, center.y())
        length = (dx * dx + dy * dy) ** 0.5
        return QPoint(int(center.x() + dx / length * radius), int(center.y() + dy / length * radius))

    def _is_editing_item(self, item: OverlayItem) -> bool:
        if self._inline_text_editor is None or self._editing_text_index is None:
            return False
        if not 0 <= self._editing_text_index < len(self._items):
            return False
        return self._items[self._editing_text_index] is item

    def _draw_callout(self, painter: QPainter, item: OverlayItem) -> None:
        fill = QColor(item.fill_color) if item.fill_color is not None else QColor(item.color)
        item.callout_bubble().paint(
            painter,
            fill=fill if self._has_fill(item.fill_mode) else None,
            border=QColor(item.color) if self._has_border(item.fill_mode) else None,
            pen_width=item.pen_width,
            font=self._text_font(item),
            text="" if self._is_editing_item(item) else (item.text or ""),
            text_color=item.text_color or QColor("#000000"),
        )

    def _draw_text_pointer(self, painter: QPainter, item: OverlayItem) -> None:
        bubble_rect = item.text_pointer_bubble_rect()
        painter.setBrush(item.color)
        painter.drawRoundedRect(bubble_rect, 8, 8)
        tip = item.end
        center = bubble_rect.center()
        dx = tip.x() - center.x()
        dy = tip.y() - center.y()
        if dx == 0 and dy == 0:
            dx = 1
        half_width = max(1.0, bubble_rect.width() / 2.0)
        half_height = max(1.0, bubble_rect.height() / 2.0)
        scale = min(half_width / max(abs(dx), 0.001), half_height / max(abs(dy), 0.001))
        base_center = QPoint(round(center.x() + dx * scale), round(center.y() + dy * scale))
        length = max(1.0, hypot(dx, dy))
        base_half_width = max(6.0, min(bubble_rect.width(), bubble_rect.height()) * 0.18)
        perpendicular_x = -dy / length * base_half_width
        perpendicular_y = dx / length * base_half_width
        triangle = QPolygon(
            [
                QPoint(round(base_center.x() + perpendicular_x), round(base_center.y() + perpendicular_y)),
                QPoint(round(base_center.x() - perpendicular_x), round(base_center.y() - perpendicular_y)),
                tip,
            ]
        )
        painter.drawPolygon(triangle)
        font = QFont(item.font_family or self._font_family, item.font_point_size or self._font_point_size)
        font.setBold(item.bold)
        font.setItalic(item.italic)
        font.setUnderline(item.underline)
        painter.setFont(font)
        painter.setPen(QPen(item.text_color or QColor("#111111")))
        painter.drawText(
            bubble_rect.adjusted(10, 8, -10, -8),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            item.text or "",
        )

    def _draw_text_arrow(self, painter: QPainter, item: OverlayItem) -> None:
        label_rect = self._text_arrow_label_rect(item)
        arrow_start = QPoint(label_rect.right(), label_rect.center().y()) if item.end.x() >= item.start.x() else QPoint(label_rect.left(), label_rect.center().y())
        self._draw_arrow(
            painter,
            arrow_start,
            item.end,
            color=item.color,
            pen_width=item.pen_width,
        )
        painter.setBrush(item.color if self._has_fill(item.fill_mode) else Qt.BrushStyle.NoBrush)
        if self._has_border(item.fill_mode):
            painter.drawRoundedRect(label_rect, 8, 8)
        font = QFont(item.font_family or self._font_family, item.font_point_size or self._font_point_size)
        font.setBold(item.bold)
        font.setItalic(item.italic)
        font.setUnderline(item.underline)
        painter.setFont(font)
        painter.setPen(QPen(item.text_color or QColor("#111111")))
        painter.drawText(
            label_rect.adjusted(10, 4, -10, -4),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            item.text or "",
        )

    def _draw_number_badge(self, painter: QPainter, item: OverlayItem) -> None:
        rect = QRect(item.start, item.end).normalized()
        self._draw_number_circle(painter, item, rect)

    def _draw_number_circle(self, painter: QPainter, item: OverlayItem, rect: QRect) -> None:
        painter.setBrush(item.color if self._has_fill(item.fill_mode) else Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(
                item.color if self._has_border(item.fill_mode) else Qt.GlobalColor.transparent,
                item.pen_width,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        if self._has_border(item.fill_mode):
            painter.drawEllipse(rect)
        font = QFont(item.font_family or self._font_family, item.font_point_size or self._font_point_size)
        font.setBold(item.bold)
        font.setItalic(item.italic)
        font.setUnderline(item.underline)
        painter.setFont(font)
        painter.setPen(QPen(item.text_color or QColor("white"), max(1, item.pen_width // 2)))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, item.text or "")

    def _draw_number_pointer(self, painter: QPainter, item: OverlayItem) -> None:
        bubble_rect = item.number_pointer_bubble_rect()
        diameter = bubble_rect.width()
        center = bubble_rect.center()
        tail_tip = item.end
        tail_base = self._circle_edge_point(center, diameter // 2 - 2, tail_tip)
        dx = tail_tip.x() - center.x()
        dy = tail_tip.y() - center.y()
        if dx == 0 and dy == 0:
            dx = 1
        length = max(1.0, hypot(dx, dy))
        half_width = max(4.0, diameter * 0.18)
        perpendicular_x = -dy / length * half_width
        perpendicular_y = dx / length * half_width
        tail_left = QPoint(
            round(tail_base.x() + perpendicular_x),
            round(tail_base.y() + perpendicular_y),
        )
        tail_right = QPoint(
            round(tail_base.x() - perpendicular_x),
            round(tail_base.y() - perpendicular_y),
        )
        painter.setBrush(item.color if self._has_fill(item.fill_mode) else Qt.BrushStyle.NoBrush)
        if self._has_border(item.fill_mode):
            painter.drawEllipse(bubble_rect)
            triangle = QPolygon([tail_left, tail_right, tail_tip])
            painter.drawPolygon(triangle)
        font = QFont(item.font_family or self._font_family, item.font_point_size or self._font_point_size)
        font.setBold(item.bold)
        font.setItalic(item.italic)
        font.setUnderline(item.underline)
        painter.setFont(font)
        painter.setPen(QPen(item.text_color or QColor("white"), max(1, item.pen_width // 2)))
        painter.drawText(bubble_rect, Qt.AlignmentFlag.AlignCenter, item.text or "")

    def _draw_number_arrow(self, painter: QPainter, item: OverlayItem) -> None:
        diameter = item.number_badge_diameter()
        bubble_rect = QRect(QPoint(), QSize(diameter, diameter))
        bubble_rect.moveCenter(item.start)
        bubble_center = bubble_rect.center()
        arrow_start = self._circle_edge_point(bubble_center, max(1, diameter // 2 - 2), item.end)
        self._draw_arrow(
            painter,
            arrow_start,
            item.end,
            color=item.color,
            pen_width=item.pen_width,
            arrow_head_size=item.arrow_head_size or None,
        )
        # Paint the shared Number badge last so the shaft begins cleanly at its
        # edge and never crosses the circle or the number.
        self._draw_number_circle(painter, item, bubble_rect)

    def _apply_region_effect(self, rect: QRect, tool: Tool) -> None:
        rect = rect.intersected(self._image.rect())
        if rect.isEmpty():
            return

        region = self._image.copy(rect)
        if tool == Tool.BLUR:
            processed = self._box_blur(region, radius=max(2, self._pen_width))
        else:
            processed = self._pixelate(region, block_size=max(4, self._pen_width * 2))

        painter = QPainter(self._image)
        painter.drawImage(rect.topLeft(), processed)
        painter.end()

    def _pixelate(self, image: QImage, block_size: int) -> QImage:
        small = image.scaled(
            max(1, image.width() // block_size),
            max(1, image.height() // block_size),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        return small.scaled(
            image.width(),
            image.height(),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )

    def _box_blur(self, image: QImage, radius: int) -> QImage:
        source = image.convertToFormat(QImage.Format.Format_ARGB32)
        result = QImage(source.size(), QImage.Format.Format_ARGB32)
        width = source.width()
        height = source.height()

        for y in range(height):
            for x in range(width):
                r = g = b = a = count = 0
                for oy in range(max(0, y - radius), min(height, y + radius + 1)):
                    for ox in range(max(0, x - radius), min(width, x + radius + 1)):
                        color = source.pixelColor(ox, oy)
                        r += color.red()
                        g += color.green()
                        b += color.blue()
                        a += color.alpha()
                        count += 1
                result.setPixelColor(x, y, QColor(r // count, g // count, b // count, a // count))
        return result
