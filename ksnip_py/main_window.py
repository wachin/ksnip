from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re
import sys
import time

from PyQt6.QtCore import QBuffer, QByteArray, QEvent, QEventLoop, QIODevice, QPoint, QRect, QRectF, QSettings, QSize, QThread, QTimer, Qt, QUrl
from PyQt6.QtGui import QAction, QActionGroup, QColor, QCursor, QDesktopServices, QFont, QGuiApplication, QIcon, QIconEngine, QImage, QKeySequence, QPainter, QPalette, QPen, QPixmap, QPolygon
from PyQt6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewDialog
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QColorDialog,
    QDialog,
    QFontComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QMenu,
    QProgressDialog,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QSystemTrayIcon,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .about_dialog import AboutDialog
from .canvas import AnnotationCanvas, CutDialog, FillMode, ModifyCanvasDialog, RotateDialog, ScaleDialog, Tool
from .color_picker import ColorPaletteMenu
from .file_dialogs import get_open_file_name, get_save_file_name
from .capture import (
    CursorCaptureIndicator,
    grab_active_window,
    grab_current_screen,
    grab_fullscreen,
    grab_last_rectangular_area,
    grab_portal,
    grab_rectangular_area,
    grab_window_under_cursor,
    grab_x11_cursor,
    has_last_rectangular_area,
    is_wayland_session,
    portal_capture_was_canceled,
    portal_failure_message,
)
from . import diagnostics
from . import ocr_rapidocr
from .ocr_backend import OcrBackend, OcrOptions, OcrWorker
from .platform_support import (
    paddleocr_importable as _paddleocr_importable,
    forced_rapidocr_backend as _forced_rapidocr_backend,
    running_on_windows as _running_on_windows,
    windows_packaged_build as _windows_packaged_build,
)
from .ocr_plugins import discover_ocr_plugins
from .ocr_result_dialog import OcrResultDialog
from .pin_window import PinWindow
from .project_io import export_svg, load_project, save_project
from .settings_dialog import SettingsData, SettingsDialog
from .spellcheck import (
    load_spellcheck_scheme,
    prewarm_spell_checking,
    refresh_spellcheck_surface,
    reset_spell_checking,
    save_spellcheck_scheme,
)
from .sticker_picker import StickerPickerDialog
from .theme import THEME_DARK, THEME_LIGHT, THEME_SYSTEM, init_theme_manager, normalize_theme, theme_manager
from .uploader import ScriptUploader, UploadWorker
from .watermark import WatermarkPreparer, WatermarkStore, random_watermark_position
from .download_manager import show_download_manager
from .linguistics import (
    shared_service as shared_linguistic_service,
    toolkit_available,
    toolkit_supported_platform,
)
from .menu_style import SolidMenu, apply_large_icon_menu_style


def _default_ocr_backend() -> str:
    """Backend used when the user has not chosen one.

    PaddleOCR is only offered when the package is already importable; a Debian
    installation uses the Script backend configured by the optional OCR plugin.
    """

    return "paddleocr" if _paddleocr_importable() else "script"


class _TintedDisabledIconEngine(QIconEngine):
    """Return theme-tinted pixmaps for enabled and disabled actions."""

    def __init__(
        self,
        icon: QIcon,
        enabled_color: QColor | None = None,
        disabled_color: QColor = QColor("#5c5c5c"),
    ) -> None:
        super().__init__()
        self._icon = icon
        self._enabled_color = QColor(enabled_color) if enabled_color is not None else None
        self._disabled_color = QColor(disabled_color)

    @staticmethod
    def _tint_pixmap(pixmap: QPixmap, color: QColor) -> QPixmap:
        image = pixmap.toImage().convertToFormat(
            QImage.Format.Format_ARGB32_Premultiplied
        )
        painter = QPainter(image)
        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_SourceIn
        )
        painter.fillRect(image.rect(), color)
        painter.end()
        return QPixmap.fromImage(image)

    def pixmap(
        self,
        size: QSize,
        mode: QIcon.Mode,
        state: QIcon.State,
    ) -> QPixmap:
        pixmap = self._icon.pixmap(size, QIcon.Mode.Normal, state)
        if mode == QIcon.Mode.Disabled:
            return self._tint_pixmap(pixmap, self._disabled_color)
        if (
            mode in (QIcon.Mode.Normal, QIcon.Mode.Active)
            and self._enabled_color is not None
        ):
            return self._tint_pixmap(pixmap, self._enabled_color)
        return pixmap

    def paint(self, painter, rect, mode, state) -> None:  # noqa: ANN001
        painter.drawPixmap(rect, self.pixmap(rect.size(), mode, state))

    def clone(self) -> QIconEngine:
        return _TintedDisabledIconEngine(
            self._icon,
            self._enabled_color,
            self._disabled_color,
        )

    def availableSizes(self):  # noqa: N802
        return self._icon.availableSizes()


def migrate_normalized_sticker_scaling(settings: QSettings) -> bool:
    migration_key = "editor/normalized_sticker_size_v1"
    migrated = str(settings.value(migration_key, "false")).lower() in {"true", "1", "yes"}
    if migrated:
        return False
    settings.setValue("editor/scaling_percent", 100)
    settings.setValue(migration_key, True)
    settings.sync()
    return True


def migrate_open_directory_default(settings: QSettings) -> bool:
    """Migrate the old Open-directory combo to the new checkbox.

    Older builds offered "Open file dialogs in: Capture save location /
    Directory of the last opened file". The checkbox replaces that combo and is
    enabled once for existing installations.
    """

    key = "open/remember_last_directory"
    if settings.contains(key):
        return False
    # The old "Open file dialogs in" combo is replaced by an explicit checkbox.
    # Enable it once for existing installations; the user can uncheck it later.
    settings.setValue(key, True)
    settings.sync()
    return True


def migrate_text_box_fill(settings: QSettings) -> bool:
    """Fill new text boxes instead of leaving them transparent.

    The Text tool used to create a border-only box, so white text over a busy
    screenshot was hard to read. The new default is a red box with white text.
    Only the old defaults are replaced, so a choice the user made is kept.
    """

    key = "editor/text_box_fill_v1"
    if str(settings.value(key, "false")).lower() in {"true", "1", "yes"}:
        return False
    stored_mode = settings.value("editor/tool_fill_mode/text")
    if stored_mode is None or str(stored_mode) == FillMode.BORDER_AND_NO_FILL.value:
        settings.setValue("editor/tool_fill_mode/text", FillMode.BORDER_AND_FILL.value)
    stored_color = settings.value("editor/tool_color/text")
    color = QColor(str(stored_color)) if stored_color is not None else QColor()
    if not color.isValid() or color == QColor(Qt.GlobalColor.black):
        settings.setValue(
            "editor/tool_color/text",
            QColor(Qt.GlobalColor.red).name(QColor.NameFormat.HexArgb),
        )
    settings.setValue(key, True)
    settings.sync()
    return True


class MainWindow(QMainWindow):
    MAX_RECENT_IMAGES = 10
    _NUMBER_TOOLS = frozenset({Tool.NUMBER, Tool.NUMBER_POINTER, Tool.NUMBER_ARROW})

    @classmethod
    def _font_settings_prefix(cls, tool: Tool) -> str:
        # All number tools share one badge font, so Number, Number Pointer and
        # Number Arrow cannot drift to different badge sizes.
        if tool in cls._NUMBER_TOOLS:
            return "editor/tool_font/number_badge"
        return f"editor/tool_font/{tool.value}"

    def __init__(self) -> None:
        super().__init__()
        self._settings = QSettings()
        self._theme_manager = theme_manager() or init_theme_manager(QApplication.instance())
        self._current_theme = self._theme_manager.mode
        self._icon_names_by_cache_key: dict[int, str] = {}
        self._themed_icon_names: dict[int, tuple[str, str]] = {}
        self._theme_icon_labels: dict[QLabel, str] = {}
        self._docks_collapsed = False
        self._property_toolbar_has_controls = False
        self._editor_visible = True
        migrate_normalized_sticker_scaling(self._settings)
        migrate_open_directory_default(self._settings)
        migrate_text_box_fill(self._settings)
        self._recent_image_paths = self._load_recent_image_paths()
        self._pin_windows: list[PinWindow] = []
        self._watermark_store = WatermarkStore()
        self._watermark_preparer = WatermarkPreparer()
        self._script_uploader = ScriptUploader()
        self._ocr_backend = OcrBackend()
        self._ocr_prewarm_done = False
        self._ocr_prewarm_family = ""
        self._ocr_prewarm_profile = ""
        self._ocr_plugins = discover_ocr_plugins()
        self._ocr_plugin = self._ocr_plugins[0] if self._ocr_plugins else None
        self._ocr_thread: QThread | None = None
        self._ocr_worker: OcrWorker | None = None
        self._ocr_progress: QProgressDialog | None = None
        self._ocr_outcome: tuple[str, str] | None = None
        self._ocr_suppress_feedback = False
        self._upload_thread: QThread | None = None
        self._upload_worker: UploadWorker | None = None
        self._upload_progress: QProgressDialog | None = None
        self._upload_result = None
        self._upload_suppress_feedback = False
        self._tray_icon: QSystemTrayIcon | None = None
        self._allow_quit = False
        self._restoring_from_tray = False
        self._tray_restore_state = Qt.WindowState.WindowNoState
        self._order_reference_message_active = False
        self._reported_selection_count = 0
        self._capture_delay_override_seconds: int | None = None
        self._capture_cursor_override: bool | None = None
        self._last_capture_used_portal = False
        self._cli_direct_save = False
        self._cli_save_path: str | None = None
        self._cli_upload = False
        self._quit_after_capture = False
        self._first_image_window_adjusted = False
        self._tool_group_buttons: dict[str, QToolButton] = {}
        self._startup_position: QPoint | None = None
        self._first_show_handled = False

        # Persist the window position a short moment after the user stops
        # dragging it, so the remembered location survives even when the app
        # is configured to close to the system tray (which skips closeEvent).
        self._position_save_timer = QTimer(self)
        self._position_save_timer.setSingleShot(True)
        self._position_save_timer.setInterval(300)
        self._position_save_timer.timeout.connect(self._persist_window_position)

        # The window manager only knows the decoration size once the window is
        # mapped, so the first placement lands shifted by the frame margins and
        # the saved position would creep up on every start. Re-apply the
        # requested point until the window holds still.
        self._pending_position: QPoint | None = None
        self._position_fix_ticks = 0
        self._position_fix_stable = 0
        self._position_fix_timer = QTimer(self)
        self._position_fix_timer.setInterval(self.POSITION_FIX_INTERVAL_MS)
        self._position_fix_timer.timeout.connect(self._apply_position_fix)

        self._capture_geometry_save_timer = QTimer(self)
        self._capture_geometry_save_timer.setSingleShot(True)
        self._capture_geometry_save_timer.setInterval(300)
        self._capture_geometry_save_timer.timeout.connect(self._persist_capture_geometry)

        self.setWindowTitle("ksnip")
        self._apply_window_icon()

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._handle_current_tab_changed)
        self.setCentralWidget(self.tabs)

        self.status_label = QLabel(self.tr("Ready"))
        self.statusBar().addPermanentWidget(self.status_label)

        self._build_actions()
        self._build_tab_context_menu()
        self._build_toolbar()
        self._build_menus()
        self._theme_manager.theme_changed.connect(self._on_theme_changed)
        QGuiApplication.clipboard().dataChanged.connect(self._update_actions)
        self._restore_ui_settings()
        self._setup_tray_icon()
        self._apply_shortcuts()
        self._update_actions()
        self.new_tab()
        self._apply_tool_selection_from_settings()
        self._ocr_started_at: float | None = None
        self._ocr_option_label = ""
        self._ocr_watchdog = QTimer(self)
        self._ocr_watchdog.setInterval(10000)
        self._ocr_watchdog.timeout.connect(self._log_ocr_heartbeat)
        diagnostics.install_exception_hook()
        diagnostics.install_qt_message_handler()
        self._resume_diagnostics()

    def _icon_base_path(self) -> Path:
        return Path(__file__).resolve().parent / "icons"

    def _use_dark_icons(self) -> bool:
        manager = getattr(self, "_theme_manager", None)
        if manager is not None:
            return manager.resolved == THEME_DARK
        window_color = self.palette().color(self.backgroundRole())
        return window_color.lightness() < 128

    def _icon_tint_colors(self) -> tuple[QColor | None, QColor]:
        """Return the (enabled, disabled) tint used for icons that come from Qt.

        Enabled icons keep their own colours on purpose: forcing a single colour
        turned the multi-colour system icons (print, print preview, quit) into
        solid silhouettes, which looked like a black shape covering the glyph in
        the light theme. Only the disabled state is tinted, so it matches the
        disabled menu text.
        """

        disabled = QColor("#5c5c5c") if self._use_dark_icons() else QColor("#cccccc")
        return None, disabled

    def _load_icon(self, name: str) -> QIcon:
        base_path = self._icon_base_path()
        variant_order = ("dark", "light") if self._use_dark_icons() else ("light", "dark")
        candidates = [base_path / f"{name}.svg", base_path / f"{name}.png"]
        for variant in variant_order:
            candidates.extend(
                [
                    base_path / variant / f"{name}.svg",
                    base_path / variant / f"{name}.png",
                    base_path / "kimageannotator" / variant / f"{name}.svg",
                ]
            )
        for candidate in candidates:
            if candidate.exists():
                icon = QIcon(
                    _TintedDisabledIconEngine(
                        QIcon(str(candidate)),
                        *self._icon_tint_colors(),
                    )
                )
                self._icon_names_by_cache_key[icon.cacheKey()] = name
                return icon
        return QIcon()

    def _load_first_icon(self, *names: str) -> QIcon:
        for name in names:
            icon = self._load_icon(name)
            if not icon.isNull():
                return icon
        return QIcon()

    def _themed_icon(self, theme_name: str, fallback_name: str) -> QIcon:
        """Load a packaged icon, with a desktop-theme icon only as fallback.

        The packaged dark/light variants are the only reliable way to follow
        the application's own theme choice.  A system icon theme can otherwise
        keep a light or dark glyph that does not match the selected palette.
        """
        icon = self._load_icon(fallback_name)
        if icon.isNull():
            icon = QIcon(
                _TintedDisabledIconEngine(
                    QIcon.fromTheme(theme_name),
                    *self._icon_tint_colors(),
                )
            )
        if not icon.isNull():
            self._themed_icon_names[icon.cacheKey()] = (theme_name, fallback_name)
        return icon

    def _system_icon(self, theme_name: str) -> QIcon:
        return QIcon(
            _TintedDisabledIconEngine(
                QIcon.fromTheme(theme_name),
                *self._icon_tint_colors(),
            )
        )

    def _standard_icon(self, standard: QStyle.StandardPixmap) -> QIcon:
        return QIcon(
            _TintedDisabledIconEngine(
                self.style().standardIcon(standard),
                *self._icon_tint_colors(),
            )
        )

    def _apply_window_icon(self) -> None:
        icon_path = self._icon_base_path() / "ksnip.svg"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

    def _default_sticker_paths(self) -> list[str]:
        stickers_dir = Path(__file__).resolve().parent / "stickers"
        if not stickers_dir.exists():
            return []
        return [str(path) for path in sorted(stickers_dir.glob("*.svg"))]

    # The properties bar sits right under the main toolbar, so its icons and
    # controls follow the same 20 px rhythm instead of looking one size smaller.
    _PROPERTY_ICON_SIZE = 22
    _PROPERTY_CONTROL_HEIGHT = 28

    def _configure_toolbar(
        self,
        toolbar: QToolBar,
        *,
        icon_size: int = 20,
        style: Qt.ToolButtonStyle = Qt.ToolButtonStyle.ToolButtonIconOnly,
    ) -> None:
        toolbar.setIconSize(QSize(icon_size, icon_size))
        toolbar.setToolButtonStyle(style)

    def _make_icon_label(self, icon_name: str, tooltip: str, *, size: int = 16) -> QLabel:
        label = QLabel(self)
        icon = self._load_icon(icon_name)
        if not icon.isNull():
            label.setPixmap(icon.pixmap(size, size))
        label.setToolTip(tooltip)
        self._theme_icon_labels[label] = icon_name
        return label

    def _make_tool_toggle(self, icon_name: str, tooltip: str, checked: bool, slot) -> QToolButton:
        button = QToolButton(self)
        button.setCheckable(True)
        button.setChecked(checked)
        button.setToolTip(tooltip)
        icon = self._load_icon(icon_name)
        if not icon.isNull():
            button.setIcon(icon)
            button.setIconSize(QSize(self._PROPERTY_ICON_SIZE, self._PROPERTY_ICON_SIZE))
        button.toggled.connect(slot)
        return button

    def _make_capture_menu_button(self) -> QToolButton:
        button = QToolButton(self)
        button.setText(self.tr("New"))
        button.setToolTip(self.tr("New Screenshot"))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        icon = self._load_icon("drawRect")
        if not icon.isNull():
            button.setIcon(icon)

        menu = QMenu(button)
        menu.addAction(self.new_capture_rect_action)
        menu.addAction(self.new_capture_last_rect_action)
        menu.addAction(self.new_capture_full_action)
        menu.addAction(self.new_capture_current_action)
        menu.addAction(self.new_capture_active_action)
        menu.addAction(self.new_capture_under_cursor_action)
        menu.addAction(self.new_capture_portal_action)
        menu.addSeparator()
        menu.addAction(self.capture_cursor_action)
        menu.addAction(self.capture_cursor_arrow_action)
        button.setMenu(menu)
        return button

    def _make_tool_action(self, icon_name: str, text: str, tool: Tool, group_name: str | None = None) -> QAction:
        action = QAction(self._load_icon(icon_name), text, self)
        action.setCheckable(True)
        if group_name is None:
            action.triggered.connect(lambda: self.set_tool(tool))
        else:
            action.triggered.connect(lambda: self._select_group_tool(group_name, action, tool))
        self.tool_action_group.addAction(action)
        return action

    def _make_image_effect_action(self, icon_name: str, text: str, effect: str) -> QAction:
        action = QAction(self._load_icon(icon_name), text, self)
        action.setCheckable(True)
        action.triggered.connect(lambda checked=False: checked and self.apply_image_effect(effect))
        self.image_effect_action_group.addAction(action)
        return action

    def _set_tool_group_default_action(self, group_name: str, action: QAction) -> None:
        button = self._tool_group_buttons.get(group_name)
        if button is not None:
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

    def _select_group_tool(self, group_name: str, action: QAction, tool: Tool) -> None:
        self._set_tool_group_default_action(group_name, action)
        self.set_tool(tool)

    @staticmethod
    def _normalized_callout_style(style: str) -> str:
        return style if style in {"rectangular", "round", "cloud"} else "rectangular"

    def _callout_icon_name(self, style: str) -> str:
        for value, icon_name, _label in self.callout_styles:
            if value == style:
                return icon_name
        return "calloutRectangular"

    def _choose_callout_style(self, style: str) -> None:
        """Pick the callout variant and show it on the group button face."""

        self._callout_style = self._normalized_callout_style(style)
        action = self.callout_style_actions.get(self._callout_style)
        if action is not None and not action.isChecked():
            action.setChecked(True)
        self.callout_action.setIcon(self._load_icon(self._callout_icon_name(self._callout_style)))
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_callout_style(self._callout_style)
            canvas.apply_callout_style_to_selected_item(self._callout_style)
            if canvas.tool() != Tool.CALLOUT:
                self.set_tool(Tool.CALLOUT)
        self._settings.setValue("editor/callout_style", self._callout_style)

    def _make_tool_group_widget(self, group_name: str, main_action: QAction, menu_actions: list[QAction], *, enable_menu: bool = True) -> QWidget:
        host = QWidget(self)
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        main_button = QToolButton(host)
        main_button.setDefaultAction(main_action)
        main_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        main_button.setAutoRaise(False)
        main_button.setIconSize(QSize(24, 24))
        main_button.setFixedSize(30, 30)
        layout.addWidget(main_button)

        menu_button = QToolButton(host)
        menu_button.setArrowType(Qt.ArrowType.DownArrow)
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_button.setAutoRaise(False)
        menu_button.setFixedSize(14, 30)
        menu_button.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0px; }")
        menu = QMenu(menu_button)
        for action in menu_actions:
            menu.addAction(action)
        menu_button.setMenu(menu)
        menu_button.setEnabled(enable_menu)
        layout.addWidget(menu_button)

        self._tool_group_buttons[group_name] = main_button
        return host

    def _make_actions_icon_only(self, toolbar: QToolBar, *actions: QAction) -> None:
        """Hide the label of some actions while the toolbar keeps text elsewhere.

        Qt sets the button style per toolbar; changing it on the individual
        buttons keeps the capture button and Crop/Cut labelled.
        """

        for action in actions:
            button = toolbar.widgetForAction(action)
            if isinstance(button, QToolButton):
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

    def _make_arrange_button(self) -> QToolButton:
        """Toolbar drop-down with every stacking-order command."""

        button = QToolButton(self)
        button.setIcon(self._load_icon("arrange"))
        button.setIconSize(QSize(20, 20))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setAutoRaise(False)
        button.setFixedSize(30, 30)
        menu = QMenu(button)
        # Same tight rows as the Text fill mode menu: only the vertical padding
        # drops, the 32 px icons and the font stay as they are.
        apply_large_icon_menu_style(menu, padding=4)
        menu.addAction(self.bring_to_front_action)
        menu.addAction(self.bring_forward_action)
        menu.addAction(self.send_backward_action)
        menu.addAction(self.send_to_back_action)
        menu.addSeparator()
        menu.addAction(self.in_front_of_action)
        menu.addAction(self.behind_object_action)
        menu.addSeparator()
        menu.addAction(self.reverse_order_action)
        button.setMenu(menu)
        button.setToolTip(
            self.tr("Arrange the selected annotation: Bring to front, forward, backward and to back")
        )
        return button

    def _make_action_button(self, action: QAction, parent: QWidget | None = None, *, enabled: bool = True) -> QToolButton:
        button = QToolButton(parent or self)
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setAutoRaise(False)
        button.setIconSize(QSize(24, 24))
        button.setFixedSize(30, 30)
        button.setEnabled(enabled)
        return button

    def _make_single_tool_widget(self, action: QAction, *, enabled: bool = True) -> QWidget:
        host = QWidget(self)
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._make_action_button(action, host, enabled=enabled))
        spacer = QWidget(host)
        spacer.setFixedSize(14, 30)
        layout.addWidget(spacer)
        return host

    def _make_property_group(self, *widgets: QWidget) -> QWidget:
        host = QWidget(self)
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        for widget in widgets:
            layout.addWidget(widget)
        host.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        return host

    def _property_icon_label(self, icon_name: str, tooltip: str) -> QLabel:
        return self._make_icon_label(icon_name, tooltip, size=self._PROPERTY_ICON_SIZE)

    def _sync_toolbox_color_button(self, color: QColor | None = None) -> None:
        if not hasattr(self, "toolbox_color_button"):
            return
        resolved = color
        canvas = self.current_canvas()
        if resolved is None and canvas is not None and canvas.tool() == Tool.SELECT:
            selected_color = canvas.selected_item_color()
            if selected_color is not None:
                resolved = QColor(selected_color)
        if resolved is None:
            selected_color = canvas.selected_item_color() if canvas is not None else None
            resolved = QColor(selected_color) if selected_color is not None else QColor("#df5a17")
        self.toolbox_color_button.setStyleSheet(
            f"QToolButton {{ background: {resolved.name()}; border: 1px solid #666; min-width: 22px; min-height: 22px; max-width: 22px; max-height: 22px; }}"
        )
        if hasattr(self, "toolbox_color_palette"):
            self.toolbox_color_palette.select_color(resolved)

    def _sync_property_color_buttons(self) -> None:
        if not hasattr(self, "property_color_button"):
            return
        canvas = self.current_canvas()
        stroke = QColor("#df5a17")
        secondary = QColor("#ffffff")
        if canvas is not None:
            if canvas.tool() == Tool.SELECT:
                selected_color = canvas.selected_item_color()
                if selected_color is not None:
                    stroke = QColor(selected_color)
                else:
                    stroke = canvas.color()
                selected_text_color = canvas.selected_item_text_color()
                if selected_text_color is not None:
                    secondary = QColor(selected_text_color)
                else:
                    secondary = canvas.text_color()
            else:
                stroke = canvas.color()
                secondary = canvas.text_color()
            side = self._PROPERTY_CONTROL_HEIGHT
            self.property_color_button.setStyleSheet(
                f"QToolButton {{ background: {stroke.name()}; border: 1px solid #666; "
                f"min-width: {side}px; min-height: {side}px; "
                f"max-width: {side}px; max-height: {side}px; }}"
            )
            if hasattr(self, "property_text_color_button"):
                self.property_text_color_button.setStyleSheet(
                    f"QToolButton {{ background: {secondary.name()}; border: 1px solid #666; "
                    f"min-width: {side}px; min-height: {side}px; "
                    f"max-width: {side}px; max-height: {side}px; }}"
                )
            if hasattr(self, "property_color_palette"):
                self.property_color_palette.select_color(stroke)
            if hasattr(self, "property_text_color_palette"):
                self.property_text_color_palette.select_color(secondary)

    def _fill_mode_icon_name(self, fill_mode: FillMode | None) -> str:
        if fill_mode == FillMode.BORDER_AND_NO_FILL:
            return "fillType_borderAndNoFill"
        if fill_mode == FillMode.NO_BORDER_AND_NO_FILL:
            return "fillType_noBorderAndNoFill"
        return "fillType_borderAndFill"

    def _sync_fill_mode_button(self) -> None:
        if not hasattr(self, "fill_mode_button"):
            return
        fill_mode = self.fill_mode.currentData()
        if fill_mode is None:
            fill_mode = FillMode.BORDER_AND_FILL
        self.fill_mode_button.setIcon(self._load_icon(self._fill_mode_icon_name(fill_mode)))
        for mode, action in getattr(self, "fill_mode_menu_actions", {}).items():
            if action.isChecked() != (mode == fill_mode):
                action.setChecked(mode == fill_mode)
            action.setIcon(self._fill_mode_action_icon(mode, checked=mode == fill_mode))

    def _fill_mode_action_icon(self, fill_mode: FillMode, *, checked: bool) -> QIcon:
        # A styled QMenu does not paint its check column, so the active mode
        # carries a small check badge on the icon instead.
        icon = self._load_icon(self._fill_mode_icon_name(fill_mode))
        if not checked:
            return icon
        scale = 2
        side = 32
        pixmap = QPixmap(side * scale, side * scale)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(0, 0, side, side, icon.pixmap(side, side))
        radius = 7
        box = QRect(side - radius * 2 - 1, side - radius * 2 - 1, radius * 2, radius * 2)
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.setBrush(QColor("#1c7ed6"))
        painter.drawEllipse(box)
        painter.setPen(
            QPen(
                QColor("#ffffff"),
                2,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        center = box.center()
        painter.drawLine(box.left() + 4, center.y(), center.x() - 1, box.bottom() - 4)
        painter.drawLine(center.x() - 1, box.bottom() - 4, box.right() - 4, box.top() + 5)
        painter.end()
        return QIcon(pixmap)

    def _update_fill_mode_popup(self, tool: Tool | None) -> None:
        if not hasattr(self, "fill_mode_button") or not hasattr(self, "fill_mode_menu"):
            return
        options = self._fill_mode_options_for_tool(tool)
        allowed = {mode for _, mode in options}
        for mode, action in self.fill_mode_menu_actions.items():
            action.setVisible(mode in allowed)
        if len(options) > 1:
            self.fill_mode_button.setMenu(self.fill_mode_menu)
            self.fill_mode_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        else:
            self.fill_mode_button.setMenu(None)
            self.fill_mode_button.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)

    def _choose_fill_mode(self, fill_mode: FillMode) -> None:
        index = self.fill_mode.findData(fill_mode)
        if index < 0:
            return
        if self.fill_mode.currentIndex() == index:
            self._apply_fill_mode(index)
        else:
            self.fill_mode.setCurrentIndex(index)

    def _current_fill_mode_value(self) -> FillMode:
        fill_mode = self.fill_mode.currentData() if hasattr(self, "fill_mode") else None
        return fill_mode if isinstance(fill_mode, FillMode) else FillMode.BORDER_AND_FILL

    def _fill_mode_options_for_tool(self, tool: Tool | None) -> list[tuple[str, FillMode]]:
        if tool in {Tool.TEXT, Tool.NUMBER, Tool.NUMBER_ARROW, Tool.CALLOUT}:
            return [
                ("Border and Fill", FillMode.BORDER_AND_FILL),
                ("Border and No Fill", FillMode.BORDER_AND_NO_FILL),
                ("No Border and No Fill", FillMode.NO_BORDER_AND_NO_FILL),
            ]
        if tool in {Tool.TEXT_ARROW, Tool.RECT, Tool.ELLIPSE}:
            return [
                ("Border and Fill", FillMode.BORDER_AND_FILL),
                ("Border and No Fill", FillMode.BORDER_AND_NO_FILL),
            ]
        return []

    def _refresh_fill_mode_choices(self, tool: Tool | None) -> None:
        if not hasattr(self, "fill_mode"):
            return
        options = self._fill_mode_options_for_tool(tool)
        current_mode = self.fill_mode.currentData()
        self.fill_mode.blockSignals(True)
        self.fill_mode.clear()
        for label, mode in options:
            self.fill_mode.addItem(label, mode)
        if options:
            allowed_modes = [mode for _, mode in options]
            target_mode = current_mode if current_mode in allowed_modes else allowed_modes[0]
            self.fill_mode.setCurrentIndex(max(0, self.fill_mode.findData(target_mode)))
        self.fill_mode.blockSignals(False)
        self.fill_mode_button.setEnabled(len(options) > 1)
        self._update_fill_mode_popup(tool)
        self._sync_fill_mode_button()

    def _sync_auxiliary_property_controls(self) -> None:
        if not hasattr(self, "blur_strength"):
            return
        if self.blur_strength.value() != self.stroke_width.value():
            self.blur_strength.blockSignals(True)
            self.blur_strength.setValue(self.stroke_width.value())
            self.blur_strength.blockSignals(False)
        if hasattr(self, "shadow_state_button"):
            self.shadow_state_button.setIcon(self._load_icon("check" if self.shadow_state_button.isChecked() else "disabled"))
        if hasattr(self, "sticker_picker_button"):
            self._sync_sticker_button()

    def _cycle_fill_mode(self) -> None:
        if self.fill_mode_button.menu() is not None:
            # The Text tool opens its drop-down here instead of cycling.
            return
        if self.fill_mode.count() == 0:
            return
        next_index = (self.fill_mode.currentIndex() + 1) % self.fill_mode.count()
        self.fill_mode.setCurrentIndex(next_index)

    def _open_sticker_picker(self) -> None:
        canvas = self.current_canvas()
        current_path = None
        if canvas is not None:
            current_path = canvas.selected_item_sticker_path() or canvas.sticker_path()
        dialog = StickerPickerDialog(self, settings=self._settings, current_path=current_path)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_path():
            self._select_sticker(dialog.selected_path())

    def _sync_sticker_button(self) -> None:
        canvas = self.current_canvas()
        sticker_path = canvas.selected_item_sticker_path() if canvas is not None else None
        if not sticker_path and canvas is not None:
            sticker_path = canvas.sticker_path()
        if not sticker_path:
            paths = self._default_sticker_paths()
            sticker_path = paths[0] if paths else None
        if sticker_path:
            self.sticker_picker_button.setIcon(QIcon(sticker_path))

    def _select_sticker(self, sticker_path: str) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.tool() == Tool.SELECT and canvas.apply_sticker_to_selected_item(sticker_path):
            self.status_label.setText(self.tr("Updated selected sticker"))
        else:
            canvas.set_sticker_path(sticker_path)
        self._sync_sticker_button()

    def _effective_property_tool(self) -> Tool | None:
        canvas = self.current_canvas()
        if canvas is None:
            return None
        tool = canvas.tool()
        if tool == Tool.SELECT and canvas.has_selected_item():
            selected_kind = canvas.selected_item_kind()
            if selected_kind is not None:
                return selected_kind
        return tool

    def _update_property_toolbar_for_tool(self) -> None:
        if not hasattr(self, "_property_groups") or not hasattr(self, "properties_toolbar"):
            return
        tool = self._effective_property_tool()
        if tool is None:
            tool = Tool.SELECT
        self._refresh_fill_mode_choices(tool)
        show_stroke = tool in {
            Tool.ARROW,
            Tool.DOUBLE_ARROW,
            Tool.LINE,
            Tool.PEN,
            Tool.MARKER_PEN,
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.NUMBER,
            Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW,
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.MARKER_RECT,
            Tool.MARKER_ELLIPSE,
            Tool.CALLOUT,
        }
        show_width = tool in {
            Tool.ARROW,
            Tool.DOUBLE_ARROW,
            Tool.LINE,
            Tool.PEN,
            Tool.MARKER_PEN,
            Tool.TEXT,
            Tool.TEXT_ARROW,
            Tool.NUMBER,
            Tool.NUMBER_ARROW,
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.CALLOUT,
        }
        show_text_color = tool in {
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.NUMBER,
            Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW,
            Tool.CALLOUT,
        }
        show_fill_mode = tool in {
            Tool.TEXT,
            Tool.TEXT_ARROW,
            Tool.NUMBER,
            Tool.NUMBER_ARROW,
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.CALLOUT,
        }
        show_opacity = tool in {
            Tool.DUPLICATE,
            Tool.ARROW,
            Tool.DOUBLE_ARROW,
            Tool.LINE,
            Tool.PEN,
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.NUMBER,
            Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW,
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.IMAGE,
            Tool.STICKER,
            Tool.CALLOUT,
        }
        show_font = tool in {
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.NUMBER,
            Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW,
            Tool.CALLOUT,
        }
        show_style = show_font
        show_number = tool in {Tool.NUMBER, Tool.NUMBER_POINTER, Tool.NUMBER_ARROW}
        show_blur = tool in {Tool.BLUR, Tool.PIXELATE}
        show_shadow = tool in {
            Tool.ARROW,
            Tool.DOUBLE_ARROW,
            Tool.LINE,
            Tool.PEN,
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.NUMBER,
            Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW,
            Tool.RECT,
            Tool.ELLIPSE,
            Tool.IMAGE,
            Tool.STICKER,
            Tool.CALLOUT,
        }
        show_scaling = tool == Tool.STICKER
        show_sticker = tool == Tool.STICKER
        visibility = {
            "stroke": show_stroke,
            "width": show_width,
            "arrow_head": tool == Tool.NUMBER_ARROW,
            "text_color": show_text_color,
            "fill_mode": show_fill_mode,
            "font": show_font,
            "style": show_style,
            "number": show_number,
            "blur": show_blur,
            "sticker": show_sticker,
            "shadow": show_shadow,
            "scaling": show_scaling,
            "opacity": show_opacity,
        }
        # KImageAnnotator keeps the Item Settings row and its drag handle
        # visible even when Selection has no configurable item.
        visibility["handle"] = True

        self.stroke_width.blockSignals(True)
        if tool == Tool.MARKER_PEN:
            self.stroke_width.setMaximum(100)
        else:
            self.stroke_width.setMaximum(20 if tool not in {Tool.BLUR, Tool.PIXELATE} else 60)
        self.stroke_width.blockSignals(False)

        show_alpha = tool not in {Tool.MARKER_PEN, Tool.MARKER_RECT, Tool.MARKER_ELLIPSE}
        if hasattr(self, "property_color_palette"):
            self.property_color_palette.set_show_alpha(show_alpha)
        if hasattr(self, "toolbox_color_palette"):
            self.toolbox_color_palette.set_show_alpha(show_alpha)

        self._render_property_toolbar(visibility)

    def _build_property_toolbar_actions(self) -> None:
        """Add every group to the toolbar once; rendering only toggles them."""

        if self._property_toolbar_actions:
            return
        for name, widget in self._property_order:
            self._property_toolbar_separators[name] = self.properties_toolbar.addSeparator()
            self._property_toolbar_actions[name] = self.properties_toolbar.addWidget(widget)

    def _render_property_toolbar(self, visibility: dict[str, bool]) -> None:
        # Rebuilding the toolbar (clear + addWidget) on every tool change made the
        # bar flicker and left ghost strips behind the menus, so the groups are
        # added once and only their visibility changes.
        self._build_property_toolbar_actions()
        first_visible = True
        for name, widget in self._property_order:
            visible = bool(visibility.get(name, False))
            widget.setVisible(visible)
            action = self._property_toolbar_actions.get(name)
            if action is not None:
                action.setVisible(visible)
            separator = self._property_toolbar_separators.get(name)
            if separator is not None:
                separator.setVisible(visible and not first_visible)
            if visible:
                first_visible = False
        self._property_toolbar_has_controls = not first_visible
        show_bar = (
            self._property_toolbar_has_controls
            and not self._docks_collapsed
            and self._editor_visible
        )
        if self.properties_toolbar.isVisible() != show_bar:
            self.properties_toolbar.setVisible(show_bar)

    def _build_actions(self) -> None:
        self.tool_action_group = QActionGroup(self)
        self.tool_action_group.setExclusive(True)

        self.new_capture_rect_action = QAction(self._load_icon("drawRect"), self.tr("Rect Area"), self)
        self.new_capture_rect_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.new_capture_rect_action.triggered.connect(self.capture_rect_area)
        self.new_capture_last_rect_action = QAction(self._load_icon("lastRect"), self.tr("Last Rect Area"), self)
        self.new_capture_last_rect_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.new_capture_last_rect_action.triggered.connect(self.capture_last_rect_area)
        self.new_capture_full_action = QAction(self._load_icon("fullScreen"), self.tr("Full Screen"), self)
        self.new_capture_full_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.new_capture_full_action.triggered.connect(self.capture_fullscreen)
        self.new_capture_current_action = QAction(self._load_icon("currentScreen"), self.tr("Current Screen"), self)
        self.new_capture_current_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.new_capture_current_action.triggered.connect(self.capture_current_screen)
        self.new_capture_active_action = QAction(self._load_icon("activeWindow"), self.tr("Active Window"), self)
        self.new_capture_active_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.new_capture_active_action.triggered.connect(self.capture_active_window)
        self.new_capture_under_cursor_action = QAction(self._load_icon("windowUnderCursor"), self.tr("Window Under Cursor"), self)
        self.new_capture_under_cursor_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.new_capture_under_cursor_action.triggered.connect(self.capture_window_under_cursor)
        self.new_capture_portal_action = QAction(self._load_icon("wayland"), self.tr("Portal"), self)
        self.new_capture_portal_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.new_capture_portal_action.triggered.connect(self.capture_portal)
        self.capture_cursor_action = QAction(self._load_icon("includeCursor"), self.tr("Include Mouse Cursor"), self)
        self.capture_cursor_action.setCheckable(True)
        self.capture_cursor_action.setChecked(self._setting_bool("capture/include_cursor", False))
        self.capture_cursor_action.setToolTip(
            self.tr("Include the mouse cursor in new captures. Requires a capture delay greater than 0.")
        )
        self.capture_cursor_action.toggled.connect(self._set_capture_include_cursor)
        self.capture_cursor_arrow_action = QAction(self.tr("Use Arrow Pointer"), self)
        self.capture_cursor_arrow_action.setCheckable(True)
        self.capture_cursor_arrow_action.setChecked(self._setting_bool("capture/cursor_arrow", True))
        self.capture_cursor_arrow_action.setToolTip(
            self.tr("Use a standard arrow instead of the actual pointer shape, such as the text I-beam.")
        )
        self.capture_cursor_arrow_action.toggled.connect(self._set_capture_cursor_arrow)

        self.open_action = QAction(self._themed_icon("document-open", "open"), self.tr("Open"), self)
        self.open_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.open_image)

        self.save_action = QAction(self._load_icon("save"), self.tr("Save"), self)
        self.save_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.triggered.connect(self.save_image)

        self.save_as_action = QAction(self._load_icon("saveAs"), self.tr("Save As..."), self)
        self.save_as_action.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.save_as_action.triggered.connect(self.save_image_as)

        self.save_all_action = QAction(self._load_icon("save"), self.tr("Save All"), self)
        self.save_all_action.triggered.connect(self.save_all_images)

        self.export_svg_action = QAction(self._themed_icon("image-x-generic", "saveAs"), self.tr("Export as SVG..."), self)
        self.export_svg_action.triggered.connect(self.export_current_svg)

        self.print_action = QAction(self._system_icon("document-print"), self.tr("Print"), self)
        self.print_action.setEnabled(False)
        self.print_action.setShortcut(QKeySequence.StandardKey.Print)
        self.print_action.triggered.connect(self.print_current_image)

        self.print_preview_action = QAction(self._system_icon("document-print-preview"), self.tr("Print Preview"), self)
        self.print_preview_action.setEnabled(False)
        self.print_preview_action.triggered.connect(self.preview_current_image)

        self.copy_action = QAction(self._load_icon("copy"), self.tr("Copy"), self)
        self.copy_action.setShortcut(QKeySequence.StandardKey.Copy)
        self.copy_action.triggered.connect(self.copy_image)

        self.copy_data_uri_action = QAction(self._themed_icon("edit-copy", "copy"), self.tr("Copy as data URI"), self)
        self.copy_data_uri_action.triggered.connect(self.copy_image_as_data_uri)

        self.copy_path_action = QAction(self._themed_icon("edit-copy", "copy"), self.tr("Copy Path"), self)
        self.copy_path_action.triggered.connect(self.copy_image_path)

        self.rename_action = QAction(self._themed_icon("edit-rename", "text"), self.tr("Rename"), self)
        self.rename_action.setShortcut("F2")
        self.rename_action.triggered.connect(self.rename_current_image)

        self.delete_image_action = QAction(self._load_icon("delete"), self.tr("Delete Image..."), self)
        self.delete_image_action.triggered.connect(self.delete_current_image_file)

        self.open_directory_action = QAction(self._load_icon("folder"), self.tr("Open Directory"), self)
        self.open_directory_action.triggered.connect(self.open_image_directory)

        self.copy_item_action = QAction(self._themed_icon("edit-copy", "copy"), self.tr("Copy Item"), self)
        self.copy_item_action.setShortcut("Ctrl+Shift+C")
        self.copy_item_action.triggered.connect(self.copy_selected_item)

        self.close_tab_action = QAction(self._themed_icon("window-close", "delete"), self.tr("Close Tab"), self)
        self.close_tab_action.setShortcut(QKeySequence.StandardKey.Close)
        self.close_tab_action.triggered.connect(lambda: self.close_tab(self.tabs.currentIndex()))

        # Right-click context menu on the tab bar (mirrors the original ksnip tab menu).
        self._context_tab_index = -1
        self._ctx_close = QAction(self.close_tab_action.icon(), self.tr("Close"), self)
        self._ctx_close.setShortcut(QKeySequence.StandardKey.Close)
        self._ctx_close.triggered.connect(self._tab_ctx_close)
        self._ctx_close_others = QAction(self.tr("Close Other"), self)
        self._ctx_close_others.triggered.connect(self._tab_ctx_close_others)
        self._ctx_close_all = QAction(self.tr("Close All"), self)
        self._ctx_close_all.triggered.connect(self._tab_ctx_close_all)
        self._ctx_close_left = QAction(self.tr("Close All to the Left"), self)
        self._ctx_close_left.triggered.connect(self._tab_ctx_close_left)
        self._ctx_close_right = QAction(self.tr("Close All to the Right"), self)
        self._ctx_close_right.triggered.connect(self._tab_ctx_close_right)
        self._ctx_save = QAction(self.save_action.icon(), self.tr("Save"), self)
        self._ctx_save.triggered.connect(self._tab_ctx_save)
        self._ctx_save_as = QAction(self.save_as_action.icon(), self.tr("Save As..."), self)
        self._ctx_save_as.triggered.connect(self._tab_ctx_save_as)
        self._ctx_save_all = QAction(self.save_all_action.icon(), self.tr("Save All"), self)
        self._ctx_save_all.triggered.connect(self.save_all_images)
        self._ctx_rename = QAction(self.rename_action.icon(), self.tr("Rename"), self)
        self._ctx_rename.triggered.connect(self._tab_ctx_rename)
        self._ctx_open_dir = QAction(self.open_directory_action.icon(), self.tr("Open Directory"), self)
        self._ctx_open_dir.triggered.connect(self._tab_ctx_open_dir)
        self._ctx_copy = QAction(self.copy_action.icon(), self.tr("Copy"), self)
        self._ctx_copy.triggered.connect(self._tab_ctx_copy)
        self._ctx_copy_path = QAction(self.copy_path_action.icon(), self.tr("Copy Path"), self)
        self._ctx_copy_path.triggered.connect(self._tab_ctx_copy_path)
        self._ctx_delete = QAction(self.delete_image_action.icon(), self.tr("Delete"), self)
        self._ctx_delete.triggered.connect(self._tab_ctx_delete)

        self.pen_action = QAction(self._load_first_icon("pen", "markerPen"), self.tr("Pen"), self)
        self.pen_action.setCheckable(True)
        self.pen_action.triggered.connect(lambda: self.set_tool(Tool.PEN))
        self.tool_action_group.addAction(self.pen_action)

        self.marker_pen_action = self._make_tool_action("markerPen", self.tr("Marker Pen"), Tool.MARKER_PEN, "marker")

        self.line_action = QAction(self._load_icon("line"), self.tr("Line"), self)
        self.line_action.setCheckable(True)
        self.line_action.triggered.connect(lambda: self.set_tool(Tool.LINE))
        self.tool_action_group.addAction(self.line_action)

        self.arrow_action = QAction(self._load_icon("arrow"), self.tr("Arrow"), self)
        self.arrow_action.setCheckable(True)
        self.arrow_action.triggered.connect(lambda: self._select_group_tool("arrow", self.arrow_action, Tool.ARROW))
        self.tool_action_group.addAction(self.arrow_action)

        self.double_arrow_action = self._make_tool_action("doubleArrow", self.tr("Double Arrow"), Tool.DOUBLE_ARROW, "arrow")

        self.rect_action = QAction(self._load_icon("rect"), self.tr("Rectangle"), self)
        self.rect_action.setCheckable(True)
        self.rect_action.triggered.connect(lambda: self._select_group_tool("shape", self.rect_action, Tool.RECT))
        self.tool_action_group.addAction(self.rect_action)

        self.ellipse_action = QAction(self._load_icon("ellipse"), self.tr("Ellipse"), self)
        self.ellipse_action.setCheckable(True)
        self.ellipse_action.triggered.connect(lambda: self._select_group_tool("shape", self.ellipse_action, Tool.ELLIPSE))
        self.tool_action_group.addAction(self.ellipse_action)

        self.callout_styles = (
            ("rectangular", "calloutRectangular", self.tr("Rectangular Callout")),
            ("round", "calloutRound", self.tr("Round Callout")),
            ("cloud", "calloutCloud", self.tr("Cloud Callout")),
        )
        self._callout_style = self._normalized_callout_style(
            str(self._settings.value("editor/callout_style", "rectangular"))
        )
        self.callout_action = self._make_tool_action(
            self._callout_icon_name(self._callout_style), self.tr("Callout"), Tool.CALLOUT
        )
        self.callout_style_action_group = QActionGroup(self)
        self.callout_style_action_group.setExclusive(True)
        self.callout_style_actions: dict[str, QAction] = {}
        for style, icon_name, label in self.callout_styles:
            action = QAction(self._load_icon(icon_name), label, self)
            action.setCheckable(True)
            action.setChecked(style == self._callout_style)
            action.triggered.connect(
                lambda _checked=False, value=style: self._choose_callout_style(value)
            )
            self.callout_style_action_group.addAction(action)
            self.callout_style_actions[style] = action

        self.text_action = QAction(self._load_icon("text"), self.tr("Text"), self)
        self.text_action.setCheckable(True)
        self.text_action.triggered.connect(lambda: self._select_group_tool("text", self.text_action, Tool.TEXT))
        self.tool_action_group.addAction(self.text_action)

        self.text_pointer_action = self._make_tool_action("textPointer", self.tr("Text Pointer"), Tool.TEXT_POINTER, "text")
        self.text_arrow_action = self._make_tool_action("textArrow", self.tr("Text Arrow"), Tool.TEXT_ARROW, "text")

        self.blur_action = QAction(self._load_icon("blur"), self.tr("Blur"), self)
        self.blur_action.setCheckable(True)
        self.blur_action.triggered.connect(lambda: self._select_group_tool("effect", self.blur_action, Tool.BLUR))
        self.tool_action_group.addAction(self.blur_action)

        self.pixelate_action = QAction(self._load_icon("pixelate"), self.tr("Pixelate"), self)
        self.pixelate_action.setCheckable(True)
        self.pixelate_action.triggered.connect(lambda: self._select_group_tool("effect", self.pixelate_action, Tool.PIXELATE))
        self.tool_action_group.addAction(self.pixelate_action)

        self.crop_action = QAction(self._load_icon("crop"), self.tr("Crop"), self)
        self.crop_action.setCheckable(True)
        self.crop_action.triggered.connect(lambda: self.set_tool(Tool.CROP))
        self.tool_action_group.addAction(self.crop_action)

        self.cut_action = QAction(self._load_icon("cut"), self.tr("Cut"), self)
        self.cut_action.triggered.connect(self.cut_image)

        self.select_action = QAction(self._load_icon("select"), self.tr("Select"), self)
        self.select_action.setCheckable(True)
        self.select_action.triggered.connect(lambda: self.set_tool(Tool.SELECT))
        self.tool_action_group.addAction(self.select_action)

        self.duplicate_tool_action = self._make_tool_action("duplicate", self.tr("Duplicate"), Tool.DUPLICATE)
        self.duplicate_tool_action.setShortcut("U")

        self.marker_rect_action = self._make_tool_action("markerRect", self.tr("Marker Rectangle"), Tool.MARKER_RECT, "marker")
        self.marker_ellipse_action = self._make_tool_action("markerEllipse", self.tr("Marker Ellipse"), Tool.MARKER_ELLIPSE, "marker")
        self.number_action = self._make_tool_action("number", self.tr("Number"), Tool.NUMBER, "number")
        self.number_pointer_action = self._make_tool_action("numberPointer", self.tr("Number Pointer"), Tool.NUMBER_POINTER, "number")
        self.number_arrow_action = self._make_tool_action("numberArrow", self.tr("Number Arrow"), Tool.NUMBER_ARROW, "number")
        self.sticker_action = QAction(self._load_icon("sticker"), self.tr("Sticker"), self)
        self.sticker_action.setCheckable(True)
        self.sticker_action.triggered.connect(lambda: self.set_tool(Tool.STICKER))
        self.tool_action_group.addAction(self.sticker_action)

        # Match the single-key annotation shortcuts exposed by kImageAnnotator.
        for action, shortcut in (
            (self.select_action, "S"),
            (self.duplicate_tool_action, "U"),
            (self.arrow_action, "A"),
            (self.double_arrow_action, "D"),
            (self.line_action, "L"),
            (self.pen_action, "P"),
            (self.marker_pen_action, "M"),
            (self.marker_rect_action, "J"),
            (self.marker_ellipse_action, "K"),
            (self.text_action, "T"),
            (self.text_pointer_action, "C"),
            (self.text_arrow_action, "H"),
            (self.number_action, "N"),
            (self.number_pointer_action, "O"),
            (self.number_arrow_action, "W"),
            (self.blur_action, "B"),
            (self.pixelate_action, "X"),
            (self.rect_action, "R"),
            (self.ellipse_action, "E"),
            (self.callout_action, "Q"),
            (self.sticker_action, "I"),
        ):
            action.setShortcut(shortcut)

        self.color_action = QAction(self._load_icon("color"), self.tr("Color"), self)
        self.color_action.triggered.connect(self.select_color)

        self.undo_action = QAction(self._load_icon("undo"), self.tr("Undo"), self)
        self.undo_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.undo_action.triggered.connect(self.undo)

        self.redo_action = QAction(self._load_icon("redo"), self.tr("Redo"), self)
        self.redo_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.redo_action.setShortcut(QKeySequence.StandardKey.Redo)
        self.redo_action.triggered.connect(self.redo)

        self.paste_action = QAction(self._load_icon("paste"), self.tr("Paste"), self)
        self.paste_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.paste_action.setShortcut(QKeySequence.StandardKey.Paste)
        self.paste_action.triggered.connect(self.paste_image)

        self.paste_embedded_action = QAction(self._load_icon("pasteEmbedded"), self.tr("Paste Embedded"), self)
        self.paste_embedded_action.setShortcut("Ctrl+Shift+V")
        self.paste_embedded_action.triggered.connect(self.paste_embedded_image)

        self.paste_item_action = QAction(self._themed_icon("edit-paste", "paste"), self.tr("Paste Item"), self)
        self.paste_item_action.setShortcut("Ctrl+Alt+V")
        self.paste_item_action.triggered.connect(self.paste_item)

        self.delete_action = QAction(self._load_icon("delete"), self.tr("Delete Item"), self)
        self.delete_action.setShortcut(QKeySequence.StandardKey.Delete)
        self.delete_action.triggered.connect(self.delete_selected_item)

        self.duplicate_action = QAction(self._load_icon("duplicate"), self.tr("Duplicate Item"), self)
        self.duplicate_action.setShortcut("Ctrl+D")
        self.duplicate_action.triggered.connect(self.duplicate_selected_item)

        self.edit_text_action = QAction(self._themed_icon("document-edit", "text"), self.tr("Edit Text..."), self)
        self.edit_text_action.triggered.connect(self.edit_selected_text)

        self.bring_to_front_action = QAction(self._load_icon("arrangeToFront"), self.tr("Bring To Front"), self)
        self.bring_to_front_action.setShortcut(QKeySequence("Ctrl+Shift+Up"))
        self.bring_to_front_action.triggered.connect(self.bring_selected_item_to_front)

        self.bring_forward_action = QAction(self._load_icon("arrangeForward"), self.tr("Bring Forward"), self)
        self.bring_forward_action.setShortcut(QKeySequence("Ctrl+Up"))
        self.bring_forward_action.triggered.connect(self.bring_selected_item_forward)

        self.send_backward_action = QAction(self._load_icon("arrangeBackward"), self.tr("Send Backward"), self)
        self.send_backward_action.setShortcut(QKeySequence("Ctrl+Down"))
        self.send_backward_action.triggered.connect(self.send_selected_item_backward)

        self.send_to_back_action = QAction(self._load_icon("arrangeToBack"), self.tr("Send To Back"), self)
        self.send_to_back_action.setShortcut(QKeySequence("Ctrl+Shift+Down"))
        self.send_to_back_action.triggered.connect(self.send_selected_item_to_back)

        self.in_front_of_action = QAction(self._load_icon("arrangeInFrontOf"), self.tr("In Front of Object..."), self)
        self.in_front_of_action.triggered.connect(lambda: self._begin_order_reference("front"))

        self.behind_object_action = QAction(self._load_icon("arrangeBehind"), self.tr("Behind Object..."), self)
        self.behind_object_action.triggered.connect(lambda: self._begin_order_reference("behind"))

        self.reverse_order_action = QAction(self._load_icon("arrangeReverse"), self.tr("Reverse Order"), self)
        self.reverse_order_action.triggered.connect(self.reverse_selected_items)

        self.rotate_action = QAction(self._load_icon("rotate"), self.tr("Rotate"), self)
        self.rotate_action.triggered.connect(self.rotate_image)

        self.mirror_horizontal_action = QAction(
            self._load_icon("mirrorHorizontal"), self.tr("Mirror horizontally"), self
        )
        self.mirror_horizontal_action.setToolTip(
            self.tr("Mirror the selected annotations horizontally (or the image)")
        )
        self.mirror_horizontal_action.triggered.connect(
            lambda: self.mirror_selected_items("horizontal")
        )

        self.mirror_vertical_action = QAction(
            self._load_icon("mirrorVertical"), self.tr("Mirror vertically"), self
        )
        self.mirror_vertical_action.setToolTip(
            self.tr("Mirror the selected annotations vertically (or the image)")
        )
        self.mirror_vertical_action.triggered.connect(
            lambda: self.mirror_selected_items("vertical")
        )

        self.scale_action = QAction(self._load_icon("scale"), self.tr("Scale"), self)
        self.scale_action.triggered.connect(self.scale_image)

        self.image_effect_action_group = QActionGroup(self)
        self.image_effect_action_group.setExclusive(True)
        self.no_effect_action = self._make_image_effect_action("disabled", self.tr("No Effect"), "none")
        self.drop_shadow_effect_action = self._make_image_effect_action("dropShadow", self.tr("Drop Shadow"), "drop_shadow")
        self.grayscale_action = self._make_image_effect_action("grayscale", self.tr("Grayscale"), "grayscale")
        self.invert_color_action = self._make_image_effect_action("invertColor", self.tr("Invert Color"), "invert")
        self.border_effect_action = self._make_image_effect_action("border", self.tr("Border"), "border")
        self.no_effect_action.setChecked(True)

        self.modify_canvas_action = QAction(self._load_icon("modifycanvas"), self.tr("Modify Canvas..."), self)
        self.modify_canvas_action.triggered.connect(self.modify_canvas)

        self.toggle_docks_action = QAction(self._load_icon("panels"), self.tr("Hide Docks"), self)
        self.toggle_docks_action.setShortcut("Tab")
        self.toggle_docks_action.triggered.connect(self.toggle_docks)

        self.pin_action = QAction(self._load_icon("pin"), self.tr("Pin"), self)
        self.pin_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.pin_action.triggered.connect(self.pin_image)

        self.add_watermark_action = QAction(self._themed_icon("insert-image", "pasteEmbedded"), self.tr("Add Watermark"), self)
        self.add_watermark_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.add_watermark_action.setShortcut("Shift+W")
        self.add_watermark_action.triggered.connect(self.add_watermark)

        self.upload_action = QAction(self._load_icon("uploadCloud"), self.tr("Upload"), self)
        self.upload_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.upload_action.triggered.connect(self.upload_image)

        self.ocr_action = QAction(self._themed_icon("edit-find", "text"), self.tr("OCR Text Recognition"), self)
        self.ocr_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        # With the integrated engine this runs the small model; without it, the
        # backend configured in Settings -> OCR (an external script or a plugin).
        self.ocr_action.triggered.connect(lambda _checked=False: self._run_default_ocr())
        self.ocr_text_large_action = QAction(
            self._themed_icon("edit-find", "text"),
            self.tr("Text OCR (large model)"),
            self,
        )
        self.ocr_text_large_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.ocr_text_large_action.triggered.connect(
            lambda: self.run_ocr(ocr_rapidocr.BACKEND_ID, models="medium")
        )
        self.ocr_structure_action = QAction(self._themed_icon("edit-find", "text"), self.tr("OCR Text Recognition (tables + Markdown)"), self)
        self.ocr_structure_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.ocr_structure_action.triggered.connect(
            lambda: self._run_tables_ocr("small_both")
        )
        self.ocr_tables_large_action = QAction(
            self._themed_icon("edit-find", "text"),
            self.tr("Tables + Markdown (large model)"),
            self,
        )
        self.ocr_tables_large_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.ocr_tables_large_action.triggered.connect(
            lambda: self._run_tables_ocr("medium")
        )

        # What OCR can actually do in this build. The packaged Windows builds
        # cannot install PaddleOCR (no Python interpreter), so the integrated
        # RapidOCR engine is the only built-in option there.
        self.ocr_engine_available = ocr_rapidocr.available()
        if self.ocr_engine_available:
            # The measured times and accuracies come from docs/ocr-performance-windows.md
            # (Windows 10, Intel Kaby Lake, 4 logical cores) and are repeated in the
            # labels so the user can pick without opening the documentation.
            self.ocr_action.setText(
                self.tr(
                    "Text OCR (small model, 1-4 s, accuracy 0.99, weaker on symbols) ⬅"
                )
            )
            self.ocr_action.setToolTip(
                self.tr(
                    "Fastest: integrated RapidOCR with the small PP-OCRv6 models (about "
                    "1-4 s per capture, accuracy 0.99 on ordinary text). Rare symbols, "
                    "Cyrillic, Arabic or Chinese can come out worse than with the large "
                    "model."
                )
            )
            self.ocr_text_large_action.setText(
                self.tr("Text OCR (large model, 33-105 s, accuracy 0.99-1.0)")
            )
            self.ocr_text_large_action.setToolTip(
                self.tr(
                    "Most precise: integrated RapidOCR with the large PP-OCRv6 models "
                    "(about 33-105 s per capture). It reads rare symbols, diacritics and "
                    "non-Latin scripts noticeably better."
                )
            )
            self.ocr_structure_action.setText(
                self.tr(
                    "Tables + Markdown (small model, 3-5 s, accuracy 0.99, weaker on symbols) ⬅"
                )
            )
            self.ocr_structure_action.setToolTip(
                self.tr(
                    "Fastest table reading: small PP-OCRv6 models with the SLANet+ table "
                    "model (about 3-5 s, accuracy 0.99 on the clean samples). Tables full "
                    "of rare symbols or non-Latin text degrade more than with the large "
                    "model."
                )
            )
            self.ocr_tables_large_action.setText(
                self.tr("Tables + Markdown (large model, 66-80 s, accuracy 1.0)")
            )
            self.ocr_tables_large_action.setToolTip(
                self.tr(
                    "Most precise table reading: large PP-OCRv6 models with the SLANet+ "
                    "table model (about 66-80 s). It keeps the rare glyphs and the "
                    "diacritics that the small model loses."
                )
            )
            tables = ocr_rapidocr.table_available()
            self.ocr_structure_action.setVisible(tables)
            self.ocr_tables_large_action.setVisible(tables)
        if not self.ocr_engine_available:
            self.ocr_text_large_action.setVisible(False)
            self.ocr_tables_large_action.setVisible(False)
        if _running_on_windows():
            # Tables and layout need the integrated table engine on Windows;
            # without it the action could only fail.
            self.ocr_structure_action.setVisible(ocr_rapidocr.table_available())
            if ocr_rapidocr.table_available():
                self.ocr_structure_action.setToolTip(
                    self.tr("Recognise the table and convert it to Markdown")
                )
        self._refresh_ocr_table_action()

        self.update_watermark_action = QAction(self._themed_icon("document-open", "pasteEmbedded"), self.tr("Update Watermark Image..."), self)
        self.update_watermark_action.triggered.connect(self.update_watermark_image)

        self.rotate_watermark_action = QAction(self._load_icon("rotate"), self.tr("Rotate Watermark"), self)
        self.rotate_watermark_action.setCheckable(True)
        self.rotate_watermark_action.setChecked(self._setting_bool("watermark/rotate", True))
        self.rotate_watermark_action.toggled.connect(self._set_rotate_watermark)

        self.settings_action = QAction(self._load_icon("settings"), self.tr("Settings"), self)
        self.settings_action.triggered.connect(self.open_settings_dialog)

        self.model_manager_action = QAction(self._load_icon("model_manager"), self.tr("Model Manager…"), self)
        self.model_manager_action.setToolTip(self.tr("Download and manage OCR models and other components"))
        self.model_manager_action.triggered.connect(self.open_model_manager)
        if _windows_packaged_build() and not self.ocr_engine_available:
            # Nothing can be installed in this build and the engine is absent:
            # an empty manager only wastes the user's time.
            self.model_manager_action.setVisible(False)

        self.start_log_action = QAction(
            self._themed_icon("document-save", "document-open"),
            self.tr("Start logging to file…"),
            self,
        )
        self.start_log_action.setToolTip(
            self.tr("Record what the application does, for diagnosing OCR problems")
        )
        self.start_log_action.triggered.connect(self.start_logging)
        self.stop_log_action = QAction(
            self._themed_icon("process-stop", "document-save"),
            self.tr("Stop logging"),
            self,
        )
        self.stop_log_action.triggered.connect(self.stop_logging)
        self.open_log_folder_action = QAction(
            self._load_icon("document-open"),
            self.tr("Open log folder"),
            self,
        )
        self.open_log_folder_action.triggered.connect(self.open_log_folder)
        self.dictionaries_action = QAction(
            self._load_icon("pyqt6_linguistic_tools"),
            self.tr("Dictionary Download Manager…"),
            self,
        )
        self.dictionaries_action.setToolTip(
            self.tr("Download spell-check and thesaurus dictionaries")
        )
        self.dictionaries_action.triggered.connect(self.open_dictionary_manager)
        if not toolkit_available():
            # Without the bundled toolkit there is nothing to download from the
            # application: on Linux spell checking uses the distribution's
            # hunspell packages instead.
            self.dictionaries_action.setEnabled(False)
            if toolkit_supported_platform():
                self.dictionaries_action.setToolTip(
                    self.tr(
                        "Requires the bundled linguistic toolkit (libs/pyqt6-linguistic-tools)."
                    )
                )
            else:
                self.dictionaries_action.setToolTip(
                    self.tr(
                        "Windows only. On Linux, spell checking uses the hunspell "
                        "packages of your distribution."
                    )
                )

        self.about_action = QAction(self._themed_icon("help-about", "ksnip"), self.tr("About"), self)
        self.about_action.triggered.connect(self.show_about)

        self.clear_recent_images_action = QAction(self._themed_icon("edit-clear-history", "delete"), self.tr("Clear Recent Images"), self)
        self.clear_recent_images_action.triggered.connect(self.clear_recent_images)

        self.quit_action = QAction(self._standard_icon(QStyle.StandardPixmap.SP_DialogCloseButton), self.tr("Quit"), self)
        self.quit_action.triggered.connect(self.quit_application)

        self.zoom_out_action = QAction(self._themed_icon("zoom-out", "zoom"), self.tr("Zoom Out"), self)
        self.zoom_out_action.setShortcut(QKeySequence.StandardKey.ZoomOut)
        self.zoom_out_action.triggered.connect(self.zoom_out_current_canvas)
        self.zoom_reset_action = QAction(self._load_icon("resetZoom"), self.tr("Reset Zoom"), self)
        self.zoom_reset_action.setShortcut(QKeySequence("Ctrl+0"))
        self.zoom_reset_action.triggered.connect(self.reset_zoom_current_canvas)
        self.zoom_in_action = QAction(self._themed_icon("zoom-in", "zoom"), self.tr("Zoom In"), self)
        self.zoom_in_action.setShortcut(QKeySequence.StandardKey.ZoomIn)
        self.zoom_in_action.triggered.connect(self.zoom_in_current_canvas)
        self.zoom_fit_action = QAction(self._load_icon("fitImage"), self.tr("Fit Image"), self)
        self.zoom_fit_action.setShortcut(QKeySequence("Ctrl+F"))
        self.zoom_fit_action.triggered.connect(self.fit_current_canvas)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main", self)
        toolbar.setMovable(False)
        self._configure_toolbar(toolbar, icon_size=20, style=Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)
        self.main_toolbar = toolbar

        self.capture_menu_button = self._make_capture_menu_button()
        toolbar.addWidget(self.capture_menu_button)
        toolbar.addSeparator()
        toolbar.addAction(self.save_action)
        toolbar.addAction(self.copy_action)
        toolbar.addSeparator()
        toolbar.addAction(self.undo_action)
        toolbar.addAction(self.redo_action)
        toolbar.addAction(self.crop_action)
        toolbar.addAction(self.cut_action)
        # Save, Copy, Undo and Redo are universally recognised: an icon is enough
        # and the toolbar gains room for the rest. Their tooltips still name them.
        self._make_actions_icon_only(
            toolbar,
            self.save_action,
            self.copy_action,
            self.undo_action,
            self.redo_action,
            self.crop_action,
        )
        toolbar.addSeparator()
        toolbar.addWidget(self._make_icon_label("clock", self.tr("Capture delay")))

        self.capture_delay_toolbar = QSpinBox(self)
        self.capture_delay_toolbar.setRange(0, 60)
        self.capture_delay_toolbar.setSuffix("s")
        self.capture_delay_toolbar.setButtonSymbols(QSpinBox.ButtonSymbols.UpDownArrows)
        self.capture_delay_toolbar.setFixedWidth(68)
        self.capture_delay_toolbar.setValue(self._setting_int("capture/delay_seconds", 0))
        self.capture_delay_toolbar.valueChanged.connect(self._apply_capture_delay)
        toolbar.addWidget(self.capture_delay_toolbar)
        toolbar.addSeparator()

        self.capture_cursor_toggle = QCheckBox(self)
        self.capture_cursor_toggle.setChecked(self._setting_bool("capture/include_cursor", False))
        self.capture_cursor_toggle.setAccessibleName(self.tr("Include Mouse Cursor"))
        self.capture_cursor_toggle.setFixedSize(18, 18)
        self.capture_cursor_icon = QLabel(self)
        self.capture_cursor_icon.setFixedSize(22, 22)
        self.capture_cursor_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cursor_host = QWidget(self)
        cursor_layout = QHBoxLayout(cursor_host)
        cursor_layout.setContentsMargins(0, 0, 0, 0)
        cursor_layout.setSpacing(2)
        cursor_layout.addWidget(self.capture_cursor_toggle)
        cursor_layout.addWidget(self.capture_cursor_icon)
        cursor_host.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.capture_cursor_toggle.toggled.connect(self._set_capture_include_cursor)
        self._sync_capture_cursor_toolbar()
        toolbar.addWidget(cursor_host)

        toolbar.addSeparator()
        toolbar.addAction(self.mirror_horizontal_action)
        toolbar.addAction(self.mirror_vertical_action)
        self._make_actions_icon_only(
            toolbar, self.mirror_horizontal_action, self.mirror_vertical_action
        )
        self.arrange_button = self._make_arrange_button()
        toolbar.addWidget(self.arrange_button)

        properties_toolbar = QToolBar("Properties", self)
        properties_toolbar.setMovable(False)
        self._configure_toolbar(
            properties_toolbar,
            icon_size=self._PROPERTY_ICON_SIZE,
            style=Qt.ToolButtonStyle.ToolButtonIconOnly,
        )
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, properties_toolbar)
        self.properties_toolbar = properties_toolbar

        self.property_handle_group = self._make_property_group(QLabel("::", self))

        self.property_color_button = QToolButton(self)
        self.property_color_button.setToolTip(self.tr("Stroke color"))
        self.property_color_button.setFixedSize(self._PROPERTY_CONTROL_HEIGHT, self._PROPERTY_CONTROL_HEIGHT)
        self.property_color_palette = ColorPaletteMenu(parent=self.property_color_button)
        self.property_color_palette.color_selected.connect(self._apply_selected_color)
        self.property_color_button.setMenu(self.property_color_palette)
        self.property_color_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.property_stroke_group = self._make_property_group(
            self._property_icon_label("color", self.tr("Stroke color")),
            self.property_color_button,
        )

        self.stroke_width = QSpinBox()
        self.stroke_width.setRange(1, 60)
        self.stroke_width.setValue(3)
        self.stroke_width.setFixedWidth(52)
        self.stroke_width.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.stroke_width.setToolTip(self.tr("Stroke width: changes the thickness of the line or arrow shaft."))
        self.stroke_width.valueChanged.connect(self._apply_stroke_width)
        self.property_width_group = self._make_property_group(self._property_icon_label("width", self.tr("Stroke width")), self.stroke_width)

        self.arrow_head_size = QSpinBox()
        self.arrow_head_size.setRange(6, 100)
        self.arrow_head_size.setValue(self._setting_int("editor/number_arrow_head_size", 18))
        self.arrow_head_size.setSuffix(" px")
        self.arrow_head_size.setFixedWidth(68)
        self.arrow_head_size.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.arrow_head_size.setToolTip(self.tr("Arrowhead size: changes the size of the triangular arrow tip."))
        self.arrow_head_size.valueChanged.connect(self._apply_arrow_head_size)
        self.property_arrow_head_group = self._make_property_group(
            self._property_icon_label("arrow", self.tr("Arrowhead size")),
            self.arrow_head_size,
        )

        self.fill_mode = QComboBox()
        self.fill_mode.hide()
        self.fill_mode.currentIndexChanged.connect(self._apply_fill_mode)
        self.fill_mode_button = QToolButton(self)
        self.fill_mode_button.setToolTip(self.tr("Fill mode"))
        self.fill_mode_button.setIconSize(QSize(self._PROPERTY_ICON_SIZE, self._PROPERTY_ICON_SIZE))
        self.fill_mode_button.setFixedSize(self._PROPERTY_CONTROL_HEIGHT, self._PROPERTY_CONTROL_HEIGHT)
        self.fill_mode_button.clicked.connect(self._cycle_fill_mode)
        self.fill_mode_menu = QMenu(self.fill_mode_button)
        # Tighter rows than the Arrange menu: only the vertical padding drops,
        # so the 32 px icons and the font stay as they are.
        apply_large_icon_menu_style(self.fill_mode_menu, padding=4)
        self.fill_mode_menu_group = QActionGroup(self.fill_mode_menu)
        self.fill_mode_menu_group.setExclusive(True)
        self.fill_mode_menu_actions: dict[FillMode, QAction] = {}
        # All three modes exist as actions; each tool hides the ones it lacks.
        for label, fill_mode_option in self._fill_mode_options_for_tool(Tool.NUMBER):
            action = self.fill_mode_menu.addAction(
                self._load_icon(self._fill_mode_icon_name(fill_mode_option)),
                self.tr(label),
            )
            action.setCheckable(True)
            self.fill_mode_menu_group.addAction(action)
            action.triggered.connect(
                lambda _checked=False, mode=fill_mode_option: self._choose_fill_mode(mode)
            )
            self.fill_mode_menu_actions[fill_mode_option] = action
        self.property_fill_mode_group = self._make_property_group(
            self._property_icon_label("fillType_borderAndFill", self.tr("Fill mode")),
            self.fill_mode_button,
        )

        self.property_text_color_button = QToolButton(self)
        self.property_text_color_button.setToolTip(self.tr("Text color"))
        self.property_text_color_button.setFixedSize(self._PROPERTY_CONTROL_HEIGHT, self._PROPERTY_CONTROL_HEIGHT)
        self.property_text_color_palette = ColorPaletteMenu(parent=self.property_text_color_button)
        self.property_text_color_palette.color_selected.connect(self._apply_selected_text_color)
        self.property_text_color_button.setMenu(self.property_text_color_palette)
        self.property_text_color_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.property_text_color_group = self._make_property_group(
            self._property_icon_label("textColor", self.tr("Text color")),
            self.property_text_color_button,
        )

        self.font_family = QFontComboBox()
        self.font_family.setMaximumWidth(132)
        self.font_family.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.font_family.setToolTip(self.tr("Font family used by the text or number."))
        self.font_family.currentFontChanged.connect(self._apply_font_family)

        self.font_size = QSpinBox()
        self.font_size.setRange(6, 144)
        self.font_size.setValue(14)
        self.font_size.setFixedWidth(52)
        self.font_size.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.font_size.setToolTip(self.tr("Font size of the text or number."))
        self.font_size.valueChanged.connect(self._apply_font_size)
        self.property_font_group = self._make_property_group(
            self._property_icon_label("text", self.tr("Font")),
            self.font_family,
            self.font_size,
        )

        self.bold_button = self._make_tool_toggle("bold", self.tr("Bold"), False, self._apply_bold)
        self.italic_button = self._make_tool_toggle("italic", self.tr("Italic"), False, self._apply_italic)
        self.underline_button = self._make_tool_toggle("underline", self.tr("Underline"), False, self._apply_underline)
        self.bold_button.setFixedSize(self._PROPERTY_CONTROL_HEIGHT, self._PROPERTY_CONTROL_HEIGHT)
        self.italic_button.setFixedSize(self._PROPERTY_CONTROL_HEIGHT, self._PROPERTY_CONTROL_HEIGHT)
        self.underline_button.setFixedSize(self._PROPERTY_CONTROL_HEIGHT, self._PROPERTY_CONTROL_HEIGHT)
        self.property_style_group = self._make_property_group(self.bold_button, self.italic_button, self.underline_button)

        self.number_value = QSpinBox()
        self.number_value.setRange(1, 999)
        self.number_value.setValue(1)
        self.number_value.setFixedWidth(48)
        self.number_value.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.number_value.setToolTip(self.tr("Number value used by the next numbered annotation."))
        self.number_value.valueChanged.connect(self._apply_number_value)

        self.number_badge_padding = QSpinBox()
        self.number_badge_padding.setRange(-2, 40)
        self.number_badge_padding.setSuffix(" px")
        self.number_badge_padding.setFixedWidth(60)
        self.number_badge_padding.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.number_badge_padding.setValue(self._setting_int("editor/number_badge_padding", 2))
        self.number_badge_padding.setToolTip(self.tr("Number badge margin:"))
        self.number_badge_padding.valueChanged.connect(self._apply_number_badge_padding)
        self.property_number_group = self._make_property_group(
            self._property_icon_label("number", self.tr("Number")),
            self.number_value,
            self.number_badge_padding,
        )

        self.blur_strength = QSpinBox()
        self.blur_strength.setRange(1, 60)
        self.blur_strength.setValue(10)
        self.blur_strength.setFixedWidth(52)
        self.blur_strength.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.blur_strength.setToolTip(self.tr("Effect strength: controls the intensity of blur or pixelation."))
        self.blur_strength.valueChanged.connect(self._apply_blur_strength)
        self.property_blur_group = self._make_property_group(self._property_icon_label("obfuscateFactor", self.tr("Effect strength")), self.blur_strength)

        self.sticker_picker_button = QToolButton(self)
        self.sticker_picker_button.setIcon(self._load_icon("sticker"))
        self.sticker_picker_button.setIconSize(QSize(self._PROPERTY_ICON_SIZE, self._PROPERTY_ICON_SIZE))
        self.sticker_picker_button.setToolTip(self.tr("Select Sticker"))
        self.sticker_picker_button.setFixedSize(self._PROPERTY_CONTROL_HEIGHT, self._PROPERTY_CONTROL_HEIGHT)
        self.sticker_picker_button.clicked.connect(self._open_sticker_picker)
        self.property_sticker_group = self._make_property_group(self._property_icon_label("sticker", self.tr("Sticker")), self.sticker_picker_button)

        self.shadow_state_button = QToolButton(self)
        self.shadow_state_button.setCheckable(True)
        self.shadow_state_button.setChecked(self._setting_bool("editor/shadow_enabled", True))
        self.shadow_state_button.setFixedSize(self._PROPERTY_CONTROL_HEIGHT, self._PROPERTY_CONTROL_HEIGHT)
        self.shadow_state_button.setToolTip(self.tr("Item shadow"))
        self.shadow_state_button.setIconSize(QSize(self._PROPERTY_ICON_SIZE, self._PROPERTY_ICON_SIZE))
        self.shadow_state_button.toggled.connect(self._apply_shadow_enabled)
        self.property_shadow_group = self._make_property_group(self._property_icon_label("dropShadow", self.tr("Item shadow")), self.shadow_state_button)

        self.scaling = QSpinBox()
        self.scaling.setRange(0, 500)
        self.scaling.setValue(self._setting_int("editor/scaling_percent", 100))
        self.scaling.setSuffix("%")
        self.scaling.setSingleStep(10)
        self.scaling.setFixedWidth(62)
        self.scaling.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.scaling.setToolTip(self.tr("Sticker scale as a percentage of its original insertion size."))
        self.scaling.valueChanged.connect(self._apply_scaling)
        self.property_scaling_group = self._make_property_group(self._property_icon_label("scale", self.tr("Scale")), self.scaling)

        self.opacity = QSpinBox()
        self.opacity.setRange(0, 100)
        self.opacity.setValue(100)
        self.opacity.setSuffix("%")
        self.opacity.setFixedWidth(62)
        self.opacity.setFixedHeight(self._PROPERTY_CONTROL_HEIGHT)
        self.opacity.setToolTip(self.tr("Opacity: 0% is transparent and 100% is fully visible."))
        self.opacity.valueChanged.connect(self._apply_opacity)
        self.property_opacity_group = self._make_property_group(self._property_icon_label("opacity", self.tr("Opacity")), self.opacity)
        self._property_order = [
            ("handle", self.property_handle_group),
            ("stroke", self.property_stroke_group),
            ("width", self.property_width_group),
            ("arrow_head", self.property_arrow_head_group),
            ("fill_mode", self.property_fill_mode_group),
            ("text_color", self.property_text_color_group),
            ("font", self.property_font_group),
            ("style", self.property_style_group),
            ("number", self.property_number_group),
            ("blur", self.property_blur_group),
            ("sticker", self.property_sticker_group),
            ("shadow", self.property_shadow_group),
            ("scaling", self.property_scaling_group),
            ("opacity", self.property_opacity_group),
        ]
        self._property_toolbar_actions: dict[str, QAction] = {}
        self._property_toolbar_separators: dict[str, QAction] = {}
        self._property_groups = {
            "handle": self.property_handle_group,
            "stroke": self.property_stroke_group,
            "width": self.property_width_group,
            "arrow_head": self.property_arrow_head_group,
            "fill_mode": self.property_fill_mode_group,
            "text_color": self.property_text_color_group,
            "font": self.property_font_group,
            "style": self.property_style_group,
            "number": self.property_number_group,
            "blur": self.property_blur_group,
            "sticker": self.property_sticker_group,
            "shadow": self.property_shadow_group,
            "scaling": self.property_scaling_group,
            "opacity": self.property_opacity_group,
        }
        self._sync_property_color_buttons()
        self._sync_fill_mode_button()
        self._sync_auxiliary_property_controls()
        self._update_property_toolbar_for_tool()

        self.left_toolbar = QToolBar("Tools", self)
        self.left_toolbar.setMovable(False)
        self.left_toolbar.setOrientation(Qt.Orientation.Vertical)
        self._configure_toolbar(self.left_toolbar, icon_size=24, style=Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.left_toolbar)
        toolbox_host = QWidget(self)
        toolbox_layout = QVBoxLayout(toolbox_host)
        toolbox_layout.setContentsMargins(4, 4, 4, 4)
        toolbox_layout.setSpacing(4)

        # Keep the synchronized palette object for programmatic color changes,
        # but do not render the old duplicate header above the vertical tools.
        self.toolbox_color_button = QToolButton(toolbox_host)
        self.toolbox_color_button.setToolTip(self.tr("Stroke color"))
        self.toolbox_color_palette = ColorPaletteMenu(parent=self.toolbox_color_button)
        self.toolbox_color_palette.color_selected.connect(self._apply_selected_color)
        self.toolbox_color_button.setMenu(self.toolbox_color_palette)
        self.toolbox_color_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.toolbox_color_button.setFixedSize(24, 24)

        tools_panel = QWidget(toolbox_host)
        tools_layout = QVBoxLayout(tools_panel)
        tools_layout.setContentsMargins(0, 0, 0, 0)
        tools_layout.setSpacing(4)
        tools_layout.addWidget(self._make_single_tool_widget(self.select_action))
        tools_layout.addWidget(self._make_single_tool_widget(self.duplicate_tool_action))
        tools_layout.addWidget(
            self._make_tool_group_widget(
                "arrow",
                self.arrow_action,
                [self.arrow_action, self.double_arrow_action, self.line_action],
            )
        )
        tools_layout.addWidget(self._make_single_tool_widget(self.pen_action))
        tools_layout.addWidget(
            self._make_tool_group_widget(
                "marker",
                self.marker_pen_action,
                [self.marker_pen_action, self.marker_rect_action, self.marker_ellipse_action],
            )
        )
        tools_layout.addWidget(
            self._make_tool_group_widget(
                "text",
                self.text_action,
                [self.text_action, self.text_pointer_action, self.text_arrow_action],
            )
        )
        tools_layout.addWidget(
            self._make_tool_group_widget(
                "number",
                self.number_action,
                [self.number_action, self.number_pointer_action, self.number_arrow_action],
            )
        )
        tools_layout.addWidget(
            self._make_tool_group_widget(
                "effect",
                self.blur_action,
                [self.blur_action, self.pixelate_action],
            )
        )
        tools_layout.addWidget(
            self._make_tool_group_widget(
                "shape",
                self.rect_action,
                [self.rect_action, self.ellipse_action],
            )
        )
        tools_layout.addWidget(
            self._make_tool_group_widget(
                "callout",
                self.callout_action,
                [
                    self.callout_style_actions[style]
                    for style, _icon_name, _label in self.callout_styles
                ],
            )
        )
        tools_layout.addWidget(self._make_single_tool_widget(self.sticker_action))
        tools_layout.addStretch(1)
        toolbox_layout.addWidget(tools_panel)
        toolbox_layout.addStretch(1)
        self.left_toolbar.addWidget(toolbox_host)
        self._sync_toolbox_color_button(QColor("#df5a17"))

        self.zoom_out_button = QToolButton(self)
        self.zoom_out_button.setText("-")
        self.zoom_out_button.setToolTip(self.tr("Zoom Out (%1)").replace("%1", self.zoom_out_action.shortcut().toString()))
        self.zoom_out_button.setFixedSize(22, 22)
        self.zoom_out_button.clicked.connect(self.zoom_out_current_canvas)
        self.zoom_out_button.hide()

        self.zoom_reset_button = QToolButton(self)
        self.zoom_reset_button.setDefaultAction(self.zoom_reset_action)
        self.zoom_reset_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.zoom_reset_button.setFixedSize(22, 22)

        self.zoom_fit_button = QToolButton(self)
        self.zoom_fit_button.setDefaultAction(self.zoom_fit_action)
        self.zoom_fit_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.zoom_fit_button.setFixedSize(22, 22)

        self.zoom_in_button = QToolButton(self)
        self.zoom_in_button.setText("+")
        self.zoom_in_button.setToolTip(self.tr("Zoom In (%1)").replace("%1", self.zoom_in_action.shortcut().toString()))
        self.zoom_in_button.setFixedSize(22, 22)
        self.zoom_in_button.clicked.connect(self.zoom_in_current_canvas)
        self.zoom_in_button.hide()

        self.zoom_spinbox = QSpinBox(self)
        self.zoom_spinbox.setRange(10, 800)
        self.zoom_spinbox.setSingleStep(10)
        self.zoom_spinbox.setSuffix("%")
        self.zoom_spinbox.setValue(100)
        self.zoom_spinbox.setButtonSymbols(QSpinBox.ButtonSymbols.UpDownArrows)
        self.zoom_spinbox.setFixedWidth(72)
        self.zoom_spinbox.setFixedHeight(22)
        self.zoom_spinbox.valueChanged.connect(self.set_current_canvas_zoom)

        # Ksnip keeps its compact zoom controls on the left of the bottom bar.
        # Normal status-bar widgets occupy that side; permanent widgets (such as
        # the status message) remain right-aligned.
        zoom_controls = QWidget(self)
        zoom_layout = QHBoxLayout(zoom_controls)
        zoom_layout.setContentsMargins(2, 0, 0, 0)
        zoom_layout.setSpacing(3)
        zoom_layout.addWidget(self._make_icon_label("zoom", self.tr("Zoom")))
        zoom_layout.addWidget(self.zoom_spinbox)
        zoom_layout.addWidget(self.zoom_fit_button)
        zoom_layout.addWidget(self.zoom_reset_button)
        self.statusBar().addWidget(zoom_controls)

        # The original annotator exposes Modify Canvas and Image Effect as
        # compact controls at the right edge of its bottom bar.
        bottom_tools = QWidget(self)
        bottom_tools_layout = QHBoxLayout(bottom_tools)
        bottom_tools_layout.setContentsMargins(2, 0, 2, 0)
        bottom_tools_layout.setSpacing(3)
        bottom_tools_layout.addWidget(QLabel("⋮", bottom_tools))

        self.bottom_modify_canvas_button = QToolButton(bottom_tools)
        self.bottom_modify_canvas_button.setDefaultAction(self.modify_canvas_action)
        self.bottom_modify_canvas_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.bottom_modify_canvas_button.setFixedSize(22, 22)
        bottom_tools_layout.addWidget(self.bottom_modify_canvas_button)

        self.bottom_effect_button = QToolButton(bottom_tools)
        self.bottom_effect_button.setIcon(self.no_effect_action.icon())
        self.bottom_effect_button.setToolTip(self.tr("Image Effect: %1").replace("%1", self.no_effect_action.text()))
        self.bottom_effect_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.bottom_effect_button.setFixedSize(22, 22)
        bottom_effect_menu = QMenu(self.bottom_effect_button)
        bottom_effect_menu.addAction(self.no_effect_action)
        bottom_effect_menu.addAction(self.drop_shadow_effect_action)
        bottom_effect_menu.addSeparator()
        bottom_effect_menu.addAction(self.grayscale_action)
        bottom_effect_menu.addAction(self.invert_color_action)
        bottom_effect_menu.addAction(self.border_effect_action)
        bottom_effect_menu.triggered.connect(self._sync_bottom_effect_button)
        self.bottom_effect_button.setMenu(bottom_effect_menu)
        bottom_tools_layout.addWidget(self.bottom_effect_button)
        self.statusBar().addPermanentWidget(bottom_tools)

        self.controls_toolbar = QToolBar(self.tr("Controls"), self)
        self.controls_toolbar.setObjectName("annotationControlsToolbar")
        self.controls_toolbar.setMovable(False)
        self._configure_toolbar(self.controls_toolbar, icon_size=20, style=Qt.ToolButtonStyle.ToolButtonIconOnly)
        for action in (
            self.undo_action,
            self.redo_action,
            self.crop_action,
            self.scale_action,
            self.rotate_action,
            self.modify_canvas_action,
            self.cut_action,
        ):
            self.controls_toolbar.addAction(action)
        self.addToolBar(Qt.ToolBarArea.BottomToolBarArea, self.controls_toolbar)
        self.controls_toolbar.setVisible(self._setting_bool("editor/show_controls_widget", False))

        self.bold = self.bold_button
        self.italic = self.italic_button
        self.select_action.setChecked(True)
        self._set_tool_group_default_action("arrow", self.arrow_action)
        self._set_tool_group_default_action("marker", self.marker_pen_action)
        self._set_tool_group_default_action("text", self.text_action)
        self._set_tool_group_default_action("number", self.number_action)
        self._set_tool_group_default_action("effect", self.blur_action)
        self._set_tool_group_default_action("shape", self.rect_action)

    def _sync_theme_actions(self) -> None:
        action = self.theme_actions.get(self._current_theme)
        if action is not None:
            action.setChecked(True)

    def _set_theme(self, theme: str) -> None:
        resolved = normalize_theme(theme)
        self._settings.setValue("application/theme", resolved)
        self._settings.sync()
        self._current_theme = resolved
        self._sync_theme_actions()
        self._theme_manager.set_mode(resolved)

    def _on_theme_changed(self, mode: str, _resolved: str) -> None:
        self._current_theme = mode
        self._sync_theme_actions()
        self._repolish_theme()
        self._refresh_theme_icons()
        self._sync_fill_mode_button()

    def _refresh_theme_icons(self) -> None:
        for action in self.findChildren(QAction):
            key = action.icon().cacheKey()
            name = self._icon_names_by_cache_key.get(key)
            if name:
                action.setIcon(self._load_icon(name))
                continue
            themed = self._themed_icon_names.get(key)
            if themed:
                action.setIcon(self._themed_icon(*themed))
        for button in self.findChildren(QToolButton):
            if button.defaultAction() is not None:
                continue
            key = button.icon().cacheKey()
            name = self._icon_names_by_cache_key.get(key)
            if name:
                button.setIcon(self._load_icon(name))
                continue
            themed = self._themed_icon_names.get(key)
            if themed:
                button.setIcon(self._themed_icon(*themed))
        for menu in self.findChildren(QMenu):
            key = menu.icon().cacheKey()
            name = self._icon_names_by_cache_key.get(key)
            if name:
                menu.setIcon(self._load_icon(name))
                continue
            themed = self._themed_icon_names.get(key)
            if themed:
                menu.setIcon(self._themed_icon(*themed))
        for label, name in list(self._theme_icon_labels.items()):
            icon = self._load_icon(name)
            if not icon.isNull():
                label.setPixmap(icon.pixmap(16, 16))
        self._sync_capture_cursor_toolbar()

    def _repolish_theme(self) -> None:
        app = QApplication.instance()
        if app is None:
            return
        for widget in app.allWidgets():
            style = widget.style()
            style.unpolish(widget)
            style.polish(widget)
            widget.update()

    def _top_menu(self, title: str) -> SolidMenu:
        menu = SolidMenu(self)
        menu.setTitle(title)
        self.menuBar().addMenu(menu)
        return menu

    def _build_menus(self) -> None:
        file_menu = self._top_menu(self.tr("&File"))
        self.file_menu = file_menu
        new_capture_menu = file_menu.addMenu(self._load_icon("drawRect"), self.tr("New Screenshot"))
        new_capture_menu.addAction(self.new_capture_rect_action)
        new_capture_menu.addAction(self.new_capture_last_rect_action)
        new_capture_menu.addAction(self.new_capture_full_action)
        new_capture_menu.addAction(self.new_capture_current_action)
        new_capture_menu.addAction(self.new_capture_active_action)
        new_capture_menu.addAction(self.new_capture_under_cursor_action)
        new_capture_menu.addAction(self.new_capture_portal_action)
        new_capture_menu.addSeparator()
        new_capture_menu.addAction(self.capture_cursor_action)
        new_capture_menu.addAction(self.capture_cursor_arrow_action)
        file_menu.addSeparator()
        file_menu.addAction(self.open_action)
        self.recent_images_menu = file_menu.addMenu(self.tr("Recent Images"))
        self.recent_images_menu.aboutToShow.connect(self._populate_recent_images_menu)
        file_menu.addAction(self.save_action)
        file_menu.addAction(self.save_as_action)
        file_menu.addAction(self.save_all_action)
        file_menu.addAction(self.export_svg_action)
        file_menu.addAction(self.upload_action)
        file_menu.addSeparator()
        file_menu.addAction(self.print_action)
        file_menu.addAction(self.print_preview_action)
        file_menu.addSeparator()
        file_menu.addAction(self.close_tab_action)
        file_menu.addSeparator()
        file_menu.addAction(self.quit_action)

        edit_menu = self._top_menu(self.tr("&Edit"))
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.copy_action)
        edit_menu.addAction(self.copy_data_uri_action)
        edit_menu.addAction(self.copy_path_action)
        edit_menu.addAction(self.rename_action)
        edit_menu.addAction(self.paste_action)
        edit_menu.addAction(self.paste_embedded_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.crop_action)
        edit_menu.addAction(self.cut_action)
        edit_menu.addAction(self.scale_action)
        edit_menu.addAction(self.rotate_action)
        edit_menu.addAction(self.mirror_horizontal_action)
        edit_menu.addAction(self.mirror_vertical_action)
        effects_menu = edit_menu.addMenu(self._load_icon("effect"), self.tr("Effects"))
        effects_menu.addAction(self.no_effect_action)
        effects_menu.addAction(self.drop_shadow_effect_action)
        effects_menu.addSeparator()
        effects_menu.addAction(self.grayscale_action)
        effects_menu.addAction(self.invert_color_action)
        effects_menu.addAction(self.border_effect_action)
        edit_menu.addAction(self.add_watermark_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.delete_image_action)
        edit_menu.addAction(self.delete_action)
        annotation_edit_menu = edit_menu.addMenu(self.tr("Annotation Items"))
        annotation_edit_menu.addAction(self.copy_item_action)
        annotation_edit_menu.addAction(self.paste_item_action)
        annotation_edit_menu.addAction(self.duplicate_action)
        annotation_edit_menu.addAction(self.edit_text_action)
        annotation_edit_menu.addSeparator()
        annotation_edit_menu.addAction(self.bring_to_front_action)
        annotation_edit_menu.addAction(self.bring_forward_action)
        annotation_edit_menu.addAction(self.send_backward_action)
        annotation_edit_menu.addAction(self.send_to_back_action)
        annotation_edit_menu.addSeparator()
        annotation_edit_menu.addAction(self.in_front_of_action)
        annotation_edit_menu.addAction(self.behind_object_action)
        annotation_edit_menu.addSeparator()
        annotation_edit_menu.addAction(self.reverse_order_action)

        view_menu = self._top_menu(self.tr("&View"))
        view_menu.addAction(self.open_directory_action)
        view_menu.addAction(self.toggle_docks_action)
        view_menu.addAction(self.modify_canvas_action)
        theme_menu = view_menu.addMenu(self.tr("Theme"))
        self.theme_action_group = QActionGroup(self)
        self.theme_action_group.setExclusive(True)
        self.theme_actions: dict[str, QAction] = {}
        for theme, label in (
            (THEME_SYSTEM, self.tr("System")),
            (THEME_LIGHT, self.tr("Light")),
            (THEME_DARK, self.tr("Dark")),
        ):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setData(theme)
            action.triggered.connect(lambda _checked=False, value=theme: self._set_theme(value))
            self.theme_action_group.addAction(action)
            theme_menu.addAction(action)
            self.theme_actions[theme] = action
        self._sync_theme_actions()
        zoom_menu = view_menu.addMenu(self.tr("Zoom"))
        zoom_menu.addAction(self.zoom_in_action)
        zoom_menu.addAction(self.zoom_out_action)
        zoom_menu.addAction(self.zoom_reset_action)
        zoom_menu.addAction(self.zoom_fit_action)

        options_menu = self._top_menu(self.tr("&Options"))
        options_menu.addAction(self.pin_action)
        options_menu.addAction(self.ocr_action)
        options_menu.addAction(self.ocr_text_large_action)
        options_menu.addAction(self.ocr_structure_action)
        options_menu.addAction(self.ocr_tables_large_action)
        options_menu.addAction(self.settings_action)
        options_menu.addSeparator()
        options_menu.addAction(self.model_manager_action)
        options_menu.addAction(self.dictionaries_action)
        diagnostics_menu = options_menu.addMenu(self.tr("Diagnostics"))
        diagnostics_menu.addAction(self.start_log_action)
        diagnostics_menu.addAction(self.stop_log_action)
        diagnostics_menu.addAction(self.open_log_folder_action)

        watermark_menu = options_menu.addMenu(self.tr("Watermark"))
        watermark_menu.addAction(self.update_watermark_action)
        watermark_menu.addAction(self.rotate_watermark_action)

        annotation_tools_menu = options_menu.addMenu(self.tr("Annotation Tools"))
        for action in (
            self.select_action,
            self.duplicate_tool_action,
            self.pen_action,
            self.marker_pen_action,
            self.marker_rect_action,
            self.marker_ellipse_action,
            self.line_action,
            self.arrow_action,
            self.double_arrow_action,
            self.rect_action,
            self.ellipse_action,
            self.text_action,
            self.text_pointer_action,
            self.text_arrow_action,
            self.number_action,
            self.number_pointer_action,
            self.number_arrow_action,
            self.blur_action,
            self.pixelate_action,
            self.sticker_action,
            self.color_action,
        ):
            annotation_tools_menu.addAction(action)

        help_menu = self._top_menu(self.tr("&Help"))
        help_menu.addAction(self.about_action)

    def current_canvas(self) -> AnnotationCanvas | None:
        return self._canvas_from_tab_widget(self.tabs.currentWidget())

    def current_scroll_area(self) -> QScrollArea | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, QScrollArea) else None

    def _canvas_from_tab_widget(self, widget: QWidget | None) -> AnnotationCanvas | None:
        if isinstance(widget, AnnotationCanvas):
            return widget
        if isinstance(widget, QScrollArea):
            inner = widget.widget()
            return inner if isinstance(inner, AnnotationCanvas) else None
        return None

    def _setup_tray_icon(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._tray_icon = None
            return
        tray_icon = QSystemTrayIcon(self)
        icon = self.windowIcon()
        if icon.isNull():
            icon = QIcon.fromTheme("ksnip")
        if icon.isNull():
            icon = self.style().standardIcon(self.style().StandardPixmap.SP_ComputerIcon)
        tray_icon.setIcon(icon)
        tray_icon.setToolTip("ksnip PyQt6")
        tray_icon.activated.connect(self._handle_tray_activated)

        menu = QMenu(self)
        menu.addAction(self.tr("Show Editor"), self.show_from_tray)
        menu.addSeparator()
        menu.addAction(self.new_capture_rect_action)
        menu.addAction(self.new_capture_last_rect_action)
        menu.addAction(self.new_capture_full_action)
        menu.addAction(self.new_capture_current_action)
        menu.addAction(self.new_capture_active_action)
        menu.addAction(self.new_capture_under_cursor_action)
        menu.addAction(self.new_capture_portal_action)
        menu.addSeparator()
        menu.addAction(self.open_action)
        menu.addAction(self.save_action)
        menu.addAction(self.paste_action)
        menu.addAction(self.copy_action)
        menu.addAction(self.upload_action)
        menu.addAction(self.ocr_action)
        menu.addAction(self.ocr_text_large_action)
        menu.addAction(self.ocr_structure_action)
        menu.addAction(self.ocr_tables_large_action)
        menu.addSeparator()
        menu.addAction(self.quit_action)
        tray_icon.setContextMenu(menu)
        self._tray_icon = tray_icon
        self._apply_tray_settings()

    TITLE_BAR_CLEARANCE = 32
    MINIMUM_VISIBLE_WIDTH = 200
    MINIMUM_VISIBLE_HEIGHT = 120
    POSITION_FIX_TOLERANCE = 64
    POSITION_FIX_INTERVAL_MS = 80
    POSITION_FIX_MAX_TICKS = 25

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._first_show_handled:
            # Repositioning on every show would make restores from the tray
            # jump to the center; placement is decided once, at startup.
            return
        self._first_show_handled = True
        # Loading the spelling dictionary takes seconds on Windows. Do it once,
        # shortly after the window appears, while the user is not typing.
        if QGuiApplication.platformName() != "offscreen":
            QTimer.singleShot(1500, prewarm_spell_checking)
            # Loading the OCR models takes a few seconds on Windows: warm the
            # engine in the background so the first OCR does not pay for it.
            if self._setting_bool("ocr/prewarm", self._prewarm_default()):
                QTimer.singleShot(3000, self._prewarm_ocr_engine)
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self._startup_position = None
            return
        available = screen.availableGeometry()
        if self._startup_position is None:
            self._center_window(available)
            return
        position = self._startup_position
        self._startup_position = None
        target = self._clamp_position_to_screens(position)
        if target is None:
            self._center_window(available)
            return
        self._place_window(target)
        # Store the clamped value so a position that no longer fits any
        # connected screen is not retried on every start.
        self._settings.setValue("window/position", f"{target.x()},{target.y()}")

    def _center_window(self, available: QRect) -> None:
        frame = self.frameGeometry()
        position = available.center() - QPoint(frame.width() // 2, frame.height() // 2)
        position.setY(max(available.top() + self.TITLE_BAR_CLEARANCE, position.y()))
        self._place_window(position)

    def _prewarm_ocr_engine(self) -> None:
        """Build the integrated OCR engine in the background after start-up."""

        from . import ocr_rapidocr

        if self._ocr_prewarm_done or QGuiApplication.platformName() == "offscreen":
            return
        if not self._setting_bool("ocr/prewarm", self._prewarm_default()):
            return
        if not ocr_rapidocr.available():
            return
        family = str(
            self._settings.value("ocr/rapidocr_language", ocr_rapidocr.DEFAULT_FAMILY)
        )
        if not ocr_rapidocr.models_ready(family):
            return
        backend = str(self._settings.value("ocr/backend", _default_ocr_backend()))
        uses_rapidocr = backend in (
            ocr_rapidocr.BACKEND_ID,
            "rapidocr_structure",
            "rapidocr_structure_html",
        ) or (backend.startswith("paddleocr") and not _paddleocr_importable())
        if not uses_rapidocr:
            return
        self._ocr_prewarm_done = True
        self._ocr_prewarm_family = family
        self._ocr_prewarm_profile = str(
            self._settings.value("ocr/rapidocr_speed", ocr_rapidocr.DEFAULT_PROFILE)
        )
        ocr_rapidocr.prewarm(family, tables=False)

    def _place_window(self, target: QPoint) -> None:
        """Move the window and correct the shift the frame decoration adds.

        The window manager places the window before it knows the decoration
        size, so the client area ends up shifted by the title bar height and
        border width. Re-applying the position once the frame exists keeps the
        stored value stable instead of creeping up on every start.
        """
        self._pending_position = QPoint(target)
        self._position_fix_ticks = 0
        self._position_fix_stable = 0
        self.move(target)
        self._position_fix_timer.start()

    def _apply_position_fix(self) -> None:
        """Undo the decoration-sized shift the window manager applies.

        The window manager places the window before it knows the decoration
        size and corrects itself a moment later, so the requested point is
        re-applied until the position holds still.
        """
        target = self._pending_position
        if target is None or not self.isVisible():
            self._stop_position_fix()
            return
        delta = self.pos() - target
        if delta.isNull():
            self._position_fix_stable += 1
            if self._position_fix_stable >= 2:
                self._stop_position_fix()
            return
        self._position_fix_stable = 0
        self._position_fix_ticks += 1
        # A larger delta means the user or the window manager moved the window
        # somewhere else on purpose; only the decoration shift is corrected.
        if abs(delta.x()) > self.POSITION_FIX_TOLERANCE:
            self._stop_position_fix()
            return
        if abs(delta.y()) > self.POSITION_FIX_TOLERANCE:
            self._stop_position_fix()
            return
        if self._position_fix_ticks > self.POSITION_FIX_MAX_TICKS:
            self._stop_position_fix()
            return
        self.move(target)

    def _stop_position_fix(self) -> None:
        self._pending_position = None
        self._position_fix_timer.stop()

    def _discard_pending_position_if_moved_away(self) -> None:
        """Drop the startup placement once the window is moved somewhere else."""
        target = self._pending_position
        if target is None:
            return
        delta = self.pos() - target
        if abs(delta.x()) > self.POSITION_FIX_TOLERANCE:
            self._stop_position_fix()
        elif abs(delta.y()) > self.POSITION_FIX_TOLERANCE:
            self._stop_position_fix()

    def _clamp_position_to_screens(self, position: QPoint | None) -> QPoint | None:
        """Fit a remembered position into a screen that is still connected.

        The saved point is the top-left corner of the client area. A position
        is usable when enough of the window would land on one of the screens;
        otherwise the caller centers the window instead. Usable positions are
        clamped so that the title bar stays reachable, which also covers
        screens that were disconnected after the position was saved.
        """
        if position is None or not self._is_meaningful_position(position):
            return None
        width = max(self.width(), self.minimumWidth())
        height = max(self.height(), self.minimumHeight())
        best_area = 0
        best_screen: QRect | None = None
        for screen in QGuiApplication.screens():
            available = screen.availableGeometry()
            # The remembered point is where the title bar was, so the screen
            # holding it wins even when most of the window hangs off the edge.
            if available.contains(position):
                best_screen = available
                break
            overlap = available.intersected(QRect(position, QSize(width, height)))
            if overlap.width() <= 0 or overlap.height() <= 0:
                continue
            area = overlap.width() * overlap.height()
            if area > best_area:
                best_area = area
                best_screen = available
        if best_screen is None:
            return None
        left = best_screen.left()
        top = best_screen.top() + self.TITLE_BAR_CLEARANCE
        max_x = max(left, best_screen.right() - width + 1)
        max_y = max(top, best_screen.bottom() - height + 1)
        return QPoint(
            min(max(position.x(), left), max_x),
            min(max(position.y(), top), max_y),
        )

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        self._discard_pending_position_if_moved_away()
        if self._setting_bool("application/remember_position", True):
            # Debounce: only persist once the user stops dragging.
            self._position_save_timer.start()
        if self._setting_bool("application/remember_capture_geometry", False) and self._editor_visible:
            self._capture_geometry_save_timer.start()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._setting_bool("application/remember_capture_geometry", False) and self._editor_visible:
            self._capture_geometry_save_timer.start()

    @staticmethod
    def _is_meaningful_position(position: QPoint) -> bool:
        """Reject the origin a window reports before it has been placed.

        An origin of 0,0 is not a position a user can pick on X11, because the
        window manager would draw the title bar off-screen.
        """
        return position.x() != 0 or position.y() != 0

    def _persist_window_position(self) -> None:
        if not self._setting_bool("application/remember_position", True):
            return
        # Before the first show the window still sits at the Qt default origin,
        # and saving that would overwrite a good position with 0,0. Negative
        # coordinates are legitimate on multi-monitor layouts, so they are kept.
        if not self._first_show_handled or not self.isVisible():
            return
        # While the startup placement is still being corrected the window sits
        # at the shifted position, so the requested one is stored instead.
        pos = self._pending_position or self.pos()
        if not self._is_meaningful_position(pos):
            return
        self._settings.setValue("window/position", f"{pos.x()},{pos.y()}")
        self._settings.sync()

    def _persist_capture_geometry(self) -> None:
        if not self._setting_bool("application/remember_capture_geometry", False):
            return
        if not self._editor_visible:
            return
        self._settings.setValue("window/capture_geometry", self.saveGeometry())

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._should_close_to_tray():
            event.ignore()
            self.hide_to_tray(self._first_time_tray_message(self.tr("ksnip PyQt6 is still running in the system tray.")))
            return
        # Text that is still being edited belongs to the document: commit it
        # before asking about unsaved changes, so closing never drops it.
        self._commit_inline_text_edits()
        if not self._confirm_close_all_tabs():
            event.ignore()
            return
        if not self._abort_ocr_for_shutdown():
            event.ignore()
            return
        self._abort_upload_for_shutdown()
        self.close_all_pin_windows()
        self._save_ui_settings()
        super().closeEvent(event)

    def _commit_inline_text_edits(self) -> None:
        """Finish any text being edited in any tab."""

        for index in range(self.tabs.count()):
            canvas = self.tabs.widget(index)
            if isinstance(canvas, AnnotationCanvas):
                canvas.finish_inline_text_edit()

    def _abort_ocr_for_shutdown(self) -> bool:
        # A QThread destroyed while running aborts the process, so the worker must
        # finish before the window goes away. Script backends die instantly via
        # killpg; Paddle runs in-process and cannot be interrupted, so if it is
        # still busy we keep the window open rather than hang or crash.
        if self._ocr_thread is None:
            return True
        if self._ocr_worker is not None:
            self._ocr_worker.cancel()
        self._ocr_suppress_feedback = True
        self._ocr_thread.quit()
        finished = self._ocr_thread.wait(3_000)
        if not finished:
            self._ocr_suppress_feedback = False
            self._show_error(
                self.tr("OCR is still running; ksnip cannot close until it finishes.")
            )
            return False
        self._finish_ocr()
        self._ocr_suppress_feedback = False
        return True

    def _abort_upload_for_shutdown(self) -> None:
        # A QThread destroyed while running aborts the process, so the script is
        # killed and its thread joined before the window goes away.
        if self._upload_thread is None:
            return
        self._upload_suppress_feedback = True
        if self._upload_worker is not None:
            self._upload_worker.cancel()
        self._upload_thread.quit()
        self._upload_thread.wait(10_000)
        # Drain the queued thread.finished here: leaving it posted would run
        # _finish_upload after this method clears the flag, opening a modal
        # result dialog on a window that is closing.
        self._finish_upload()
        self._upload_suppress_feedback = False

    def changeEvent(self, event) -> None:  # noqa: N802
        if (
            event.type() == QEvent.Type.WindowStateChange
            and not self._restoring_from_tray
            and self._should_minimize_to_tray()
            and self.isMinimized()
        ):
            # Hiding while the native minimize is still in flight lets Windows
            # map the window again, so it never reaches the tray. Wait one turn
            # of the event loop and hide only if it is still minimized.
            QTimer.singleShot(0, self._hide_to_tray_when_settled)
        super().changeEvent(event)

    def _hide_to_tray_when_settled(self) -> None:
        if self._restoring_from_tray or not self.isMinimized():
            return
        self.hide_to_tray(
            self._first_time_tray_message(
                self.tr("ksnip PyQt6 was minimized to the system tray.")
            )
        )

    def _first_time_tray_message(self, message: str) -> str | None:
        """Return the hint message only once per installation.

        The user already knows where the tray icon lives after the first
        notification, so repeat announcements would only be noise.
        """
        if self._setting_bool("tray/hint_shown", False):
            return None
        self._settings.setValue("tray/hint_shown", True)
        return message

    def new_tab(self, image: QImage | None = None, path: str | None = None, title: str = "Untitled") -> AnnotationCanvas:
        canvas = AnnotationCanvas()
        canvas.changed.connect(self._sync_tab_title)
        canvas.changed.connect(self._update_actions)
        canvas.changed.connect(self._sync_item_controls)
        canvas.zoom_changed.connect(self._sync_zoom_controls)
        canvas.select_tool_requested.connect(lambda: self.set_tool(Tool.SELECT))
        canvas.order_reference_finished.connect(self._finish_order_reference)
        canvas.set_pen_width(self.stroke_width.value())
        initial_font = self._stored_font_for_tool(self._current_tool())
        canvas.set_font_family(initial_font.family())
        canvas.set_font_point_size(initial_font.pointSize())
        canvas.set_text_color(self._stored_text_color_for_tool(self._current_tool()))
        canvas.set_fill_mode(self._current_fill_mode_value())
        canvas.set_callout_style(self._callout_style)
        canvas.set_bold(initial_font.bold())
        canvas.set_italic(initial_font.italic())
        canvas.set_underline(initial_font.underline())
        canvas.set_shadow(self.shadow_state_button.isChecked())
        canvas.set_scaling(self.scaling.value() / 100.0)
        canvas.set_arrow_head_size(self.arrow_head_size.value())
        canvas.set_number_seed_updates_all(self._setting_bool("editor/number_seed_updates_all", False))
        canvas.set_number_badge_padding(self._setting_int("editor/number_badge_padding", 2))
        canvas.set_switch_to_select_after_drawing(self._setting_bool("editor/switch_to_select_after_drawing", False))
        canvas.set_select_item_after_drawing(self._setting_bool("editor/select_item_after_drawing", True))
        canvas.set_illustrator_grab(self._setting_bool("editor/illustrator_style_grab", True))
        canvas.set_number_seed(1)
        canvas.set_sticker_paths(self._default_sticker_paths())
        if self._default_sticker_paths():
            canvas.set_sticker_path(self._default_sticker_paths()[0])
        canvas.set_tool(self._current_tool())
        if image is not None:
            canvas.set_image(image, path)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(False)
        scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        scroll_area.setBackgroundRole(canvas.backgroundRole())
        scroll_area.setWidget(canvas)
        index = self.tabs.addTab(scroll_area, title)
        self.tabs.setCurrentIndex(index)
        self._update_actions()
        self._sync_item_controls()
        self._sync_zoom_controls(canvas.zoom_percent())
        return canvas

    def set_tool(self, tool: Tool) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_tool(tool)
            if tool == Tool.CALLOUT:
                canvas.set_callout_style(self._callout_style)

        if tool == Tool.LINE:
            self._set_tool_group_default_action("arrow", self.line_action)
        elif tool == Tool.ARROW:
            self._set_tool_group_default_action("arrow", self.arrow_action)
        elif tool == Tool.DOUBLE_ARROW:
            self._set_tool_group_default_action("arrow", self.double_arrow_action)
        elif tool == Tool.PEN:
            self.pen_action.setChecked(True)
        elif tool == Tool.MARKER_PEN:
            self._set_tool_group_default_action("marker", self.marker_pen_action)
        elif tool == Tool.MARKER_RECT:
            self._set_tool_group_default_action("marker", self.marker_rect_action)
        elif tool == Tool.MARKER_ELLIPSE:
            self._set_tool_group_default_action("marker", self.marker_ellipse_action)
        elif tool == Tool.TEXT:
            self._set_tool_group_default_action("text", self.text_action)
        elif tool == Tool.TEXT_POINTER:
            self._set_tool_group_default_action("text", self.text_pointer_action)
        elif tool == Tool.TEXT_ARROW:
            self._set_tool_group_default_action("text", self.text_arrow_action)
        elif tool == Tool.NUMBER:
            self._set_tool_group_default_action("number", self.number_action)
        elif tool == Tool.NUMBER_POINTER:
            self._set_tool_group_default_action("number", self.number_pointer_action)
        elif tool == Tool.NUMBER_ARROW:
            self._set_tool_group_default_action("number", self.number_arrow_action)
        elif tool == Tool.BLUR:
            self._set_tool_group_default_action("effect", self.blur_action)
        elif tool == Tool.PIXELATE:
            self._set_tool_group_default_action("effect", self.pixelate_action)
        elif tool == Tool.RECT:
            self._set_tool_group_default_action("shape", self.rect_action)
        elif tool == Tool.ELLIPSE:
            self._set_tool_group_default_action("shape", self.ellipse_action)
        elif tool == Tool.CALLOUT:
            self._set_tool_group_default_action("callout", self.callout_action)
        elif tool == Tool.STICKER:
            self.sticker_action.setChecked(True)
        self.select_action.setChecked(tool == Tool.SELECT)
        self.pen_action.setChecked(tool == Tool.PEN)
        self.marker_pen_action.setChecked(tool == Tool.MARKER_PEN)
        self.line_action.setChecked(tool == Tool.LINE)
        self.arrow_action.setChecked(tool == Tool.ARROW)
        self.double_arrow_action.setChecked(tool == Tool.DOUBLE_ARROW)
        self.rect_action.setChecked(tool == Tool.RECT)
        self.ellipse_action.setChecked(tool == Tool.ELLIPSE)
        self.callout_action.setChecked(tool == Tool.CALLOUT)
        self.marker_rect_action.setChecked(tool == Tool.MARKER_RECT)
        self.marker_ellipse_action.setChecked(tool == Tool.MARKER_ELLIPSE)
        self.text_action.setChecked(tool == Tool.TEXT)
        self.text_pointer_action.setChecked(tool == Tool.TEXT_POINTER)
        self.text_arrow_action.setChecked(tool == Tool.TEXT_ARROW)
        self.number_action.setChecked(tool == Tool.NUMBER)
        self.number_pointer_action.setChecked(tool == Tool.NUMBER_POINTER)
        self.number_arrow_action.setChecked(tool == Tool.NUMBER_ARROW)
        self.blur_action.setChecked(tool == Tool.BLUR)
        self.pixelate_action.setChecked(tool == Tool.PIXELATE)
        self.sticker_action.setChecked(tool == Tool.STICKER)
        self.crop_action.setChecked(tool == Tool.CROP)
        self._settings.setValue("editor/tool", tool.value)
        self._update_property_toolbar_for_tool()
        self._restore_fill_mode_for_tool(tool)
        self._restore_color_for_tool(tool)
        self._restore_text_color_for_tool(tool)
        self._restore_font_for_tool(tool)
        self._restore_width_for_tool(tool)
        self._restore_shadow_and_opacity_for_tool(tool)
        self._sync_item_controls()
        if tool == Tool.CROP:
            self.status_label.setText(
                self.tr("Drag the crop handles, then press Enter to crop or Esc to cancel.")
            )

    @staticmethod
    def _default_fill_mode_for_tool(tool: Tool) -> FillMode:
        if tool in {
            Tool.RECT,
            Tool.NUMBER,
            Tool.NUMBER_ARROW,
            Tool.TEXT_POINTER,
            Tool.NUMBER_POINTER,
            Tool.TEXT,
            Tool.CALLOUT,
        }:
            return FillMode.BORDER_AND_FILL
        if tool == Tool.TEXT_ARROW:
            return FillMode.NO_BORDER_AND_NO_FILL
        return FillMode.BORDER_AND_NO_FILL

    def _restore_fill_mode_for_tool(self, tool: Tool) -> None:
        options = self._fill_mode_options_for_tool(tool)
        if not options:
            return
        allowed_modes = [mode for _, mode in options]
        default_mode = self._default_fill_mode_for_tool(tool)
        # Text Arrow has NoBorderAndNoFill as its C++ default, although that
        # entry is deliberately hidden by ItemSettingsWidgetConfigurator.
        # Fall back to the first selectable entry when a mode is unavailable.
        fallback = default_mode if default_mode in allowed_modes else allowed_modes[0]
        stored = self._settings.value(f"editor/tool_fill_mode/{tool.value}")
        try:
            fill_mode = FillMode(str(stored)) if stored is not None else fallback
        except ValueError:
            fill_mode = fallback
        if fill_mode not in allowed_modes:
            fill_mode = fallback
        index = self.fill_mode.findData(fill_mode)
        self.fill_mode.blockSignals(True)
        self.fill_mode.setCurrentIndex(index if index >= 0 else 0)
        self.fill_mode.blockSignals(False)
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_fill_mode(fill_mode)
        self._sync_fill_mode_button()

    @staticmethod
    def _default_width_for_tool(tool: Tool) -> int:
        defaults = {
            Tool.MARKER_PEN: 30,
            Tool.ARROW: 6,
            Tool.DOUBLE_ARROW: 6,
            Tool.NUMBER: 5,
            Tool.TEXT: 2,
            Tool.TEXT_ARROW: 2,
            Tool.NUMBER_POINTER: 1,
            Tool.TEXT_POINTER: 1,
            Tool.DUPLICATE: 1,
            Tool.CALLOUT: 2,
        }
        return defaults.get(tool, 3)

    @staticmethod
    def _default_color_for_tool(tool: Tool) -> QColor:
        if tool == Tool.CALLOUT:
            return QColor(Qt.GlobalColor.black)
        if tool in {Tool.MARKER_PEN, Tool.MARKER_RECT, Tool.MARKER_ELLIPSE}:
            return QColor(Qt.GlobalColor.yellow)
        if tool == Tool.LINE:
            return QColor(Qt.GlobalColor.blue)
        if tool == Tool.RECT:
            return QColor(Qt.GlobalColor.gray)
        if tool == Tool.TEXT:
            # A filled box keeps the white text readable over the screenshot.
            return QColor(Qt.GlobalColor.red)
        if tool in {Tool.BLUR, Tool.PIXELATE}:
            return QColor(Qt.GlobalColor.white)
        if tool == Tool.DUPLICATE:
            return QColor(Qt.GlobalColor.green)
        return QColor(Qt.GlobalColor.red)

    def _restore_color_for_tool(self, tool: Tool) -> None:
        color_tools = {
            Tool.ARROW, Tool.DOUBLE_ARROW, Tool.LINE, Tool.PEN, Tool.MARKER_PEN,
            Tool.TEXT, Tool.TEXT_POINTER, Tool.TEXT_ARROW, Tool.NUMBER, Tool.NUMBER_POINTER,
            Tool.NUMBER_ARROW, Tool.RECT, Tool.ELLIPSE, Tool.MARKER_RECT, Tool.MARKER_ELLIPSE,
            Tool.CALLOUT,
        }
        if tool not in color_tools:
            return
        stored = self._settings.value(f"editor/tool_color/{tool.value}")
        color = QColor(stored) if stored is not None else self._default_color_for_tool(tool)
        if not color.isValid():
            color = self._default_color_for_tool(tool)
        if tool in {Tool.MARKER_PEN, Tool.MARKER_RECT, Tool.MARKER_ELLIPSE}:
            color.setAlpha(255)
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_color(color)
        self._sync_toolbox_color_button(color)
        self._sync_property_color_buttons()

    @staticmethod
    def _text_color_tools() -> set[Tool]:
        return {
            Tool.TEXT, Tool.TEXT_POINTER, Tool.TEXT_ARROW,
            Tool.NUMBER, Tool.NUMBER_POINTER, Tool.NUMBER_ARROW, Tool.CALLOUT,
        }

    def _stored_text_color_for_tool(self, tool: Tool) -> QColor:
        default = QColor(Qt.GlobalColor.black) if tool == Tool.CALLOUT else QColor(Qt.GlobalColor.white)
        if tool not in self._text_color_tools():
            return default
        stored = self._settings.value(f"editor/tool_text_color/{tool.value}")
        color = QColor(stored) if stored is not None else default
        return color if color.isValid() else default

    def _restore_text_color_for_tool(self, tool: Tool) -> None:
        if tool not in self._text_color_tools():
            return
        color = self._stored_text_color_for_tool(tool)
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_text_color(color)
        self._sync_property_color_buttons()

    def _stored_font_for_tool(self, tool: Tool) -> QFont:
        point_size = 20 if tool in {Tool.NUMBER, Tool.NUMBER_POINTER, Tool.NUMBER_ARROW} else 15
        font = QFont(QGuiApplication.font().family(), point_size)
        font.setBold(True)
        if tool not in self._text_color_tools():
            return font
        prefix = self._font_settings_prefix(tool)
        family = self._settings.value(f"{prefix}/family")
        if isinstance(family, str) and family:
            font.setFamily(family)
        font.setPointSize(max(6, min(144, self._setting_int(f"{prefix}/size", point_size))))
        font.setBold(self._setting_bool(f"{prefix}/bold", True))
        font.setItalic(self._setting_bool(f"{prefix}/italic", False))
        font.setUnderline(self._setting_bool(f"{prefix}/underline", False))
        return font

    def _restore_font_for_tool(self, tool: Tool) -> None:
        if tool not in self._text_color_tools():
            return
        font = self._stored_font_for_tool(tool)
        self.font_family.blockSignals(True)
        self.font_family.setCurrentFont(font)
        self.font_family.blockSignals(False)
        self.font_size.blockSignals(True)
        self.font_size.setValue(font.pointSize())
        self.font_size.blockSignals(False)
        for button, checked in (
            (self.bold_button, font.bold()),
            (self.italic_button, font.italic()),
            (self.underline_button, font.underline()),
        ):
            button.blockSignals(True)
            button.setChecked(checked)
            button.blockSignals(False)
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_font_family(font.family())
            canvas.set_font_point_size(font.pointSize())
            canvas.set_bold(font.bold())
            canvas.set_italic(font.italic())
            canvas.set_underline(font.underline())

    def _restore_width_for_tool(self, tool: Tool) -> None:
        width_tools = {
            Tool.ARROW, Tool.DOUBLE_ARROW, Tool.LINE, Tool.PEN, Tool.MARKER_PEN,
            Tool.TEXT, Tool.TEXT_ARROW, Tool.NUMBER, Tool.NUMBER_ARROW,
            Tool.RECT, Tool.ELLIPSE,
        }
        if tool not in width_tools:
            return
        width = self._setting_int(f"editor/tool_width/{tool.value}", self._default_width_for_tool(tool))
        width = max(self.stroke_width.minimum(), min(self.stroke_width.maximum(), width))
        self.stroke_width.blockSignals(True)
        self.stroke_width.setValue(width)
        self.stroke_width.blockSignals(False)
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_pen_width(width)

    @staticmethod
    def _default_shadow_for_tool(tool: Tool) -> bool:
        return tool in {
            Tool.PEN, Tool.LINE, Tool.NUMBER, Tool.NUMBER_POINTER, Tool.NUMBER_ARROW,
            Tool.ARROW, Tool.DOUBLE_ARROW, Tool.RECT, Tool.ELLIPSE, Tool.STICKER, Tool.TEXT,
            Tool.CALLOUT,
        }

    def _restore_shadow_and_opacity_for_tool(self, tool: Tool) -> None:
        shadow_tools = {
            Tool.ARROW, Tool.DOUBLE_ARROW, Tool.LINE, Tool.PEN, Tool.TEXT, Tool.TEXT_POINTER,
            Tool.TEXT_ARROW, Tool.NUMBER, Tool.NUMBER_POINTER, Tool.NUMBER_ARROW,
            Tool.RECT, Tool.ELLIPSE, Tool.IMAGE, Tool.STICKER, Tool.CALLOUT,
        }
        opacity_tools = shadow_tools | {Tool.DUPLICATE}
        canvas = self.current_canvas()
        if tool in shadow_tools:
            shadow = self._setting_bool(
                f"editor/tool_shadow/{tool.value}", self._default_shadow_for_tool(tool)
            )
            self.shadow_state_button.blockSignals(True)
            self.shadow_state_button.setChecked(shadow)
            self.shadow_state_button.blockSignals(False)
            if canvas is not None:
                canvas.set_shadow(shadow)
        if tool in opacity_tools:
            opacity = self._setting_int(f"editor/tool_opacity/{tool.value}", 100)
            opacity = max(self.opacity.minimum(), min(self.opacity.maximum(), opacity))
            self.opacity.blockSignals(True)
            self.opacity.setValue(opacity)
            self.opacity.blockSignals(False)
            if canvas is not None:
                canvas.set_opacity(opacity / 100.0)
        self._sync_auxiliary_property_controls()

    def select_color(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        options = QColorDialog.ColorDialogOption(0)
        effective_tool = self._effective_property_tool()
        if effective_tool not in {Tool.MARKER_PEN, Tool.MARKER_RECT, Tool.MARKER_ELLIPSE}:
            options |= QColorDialog.ColorDialogOption.ShowAlphaChannel
        color = QColorDialog.getColor(canvas.color(), self, self.tr("Select color"), options)
        if color.isValid():
            self._apply_selected_color(color)

    def _apply_selected_color(self, color: QColor) -> None:
        canvas = self.current_canvas()
        if canvas is None or not color.isValid():
            return
        # A shape that was just drawn stays selected while its tool is active:
        # changing the colour has to reach it without switching to Select first.
        if (
            canvas.tool() == Tool.SELECT or canvas.selection_matches_tool()
        ) and canvas.apply_color_to_selected_item(color):
            self.status_label.setText(self.tr("Updated selected item color"))
        else:
            canvas.set_color(color)
            self._settings.setValue(
                f"editor/tool_color/{canvas.tool().value}", color.name(QColor.NameFormat.HexArgb)
            )
        self._sync_toolbox_color_button(color)
        self._sync_property_color_buttons()

    def select_fill_color(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        color = QColorDialog.getColor(parent=self)
        if not color.isValid():
            return
        alpha = self.opacity.value() / 100.0
        color.setAlphaF(alpha)
        if canvas.tool() == Tool.SELECT and canvas.apply_fill_color_to_selected_item(color):
            self.status_label.setText(self.tr("Updated selected item fill"))
            self._sync_property_color_buttons()
            return
        canvas.set_fill_color(color)
        self._sync_property_color_buttons()

    def select_text_color(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        color = QColorDialog.getColor(canvas.text_color(), self, self.tr("Select text color"), QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if not color.isValid():
            return
        self._apply_selected_text_color(color)

    def _apply_selected_text_color(self, color: QColor) -> None:
        canvas = self.current_canvas()
        if canvas is None or not color.isValid():
            return
        if canvas.tool() == Tool.SELECT and canvas.apply_text_color_to_selected_item(color):
            self.status_label.setText(self.tr("Updated selected text color"))
        else:
            canvas.set_text_color(color)
            if canvas.tool() in self._text_color_tools():
                self._settings.setValue(
                    f"editor/tool_text_color/{canvas.tool().value}",
                    color.name(QColor.NameFormat.HexArgb),
                )
        self._sync_property_color_buttons()

    def _apply_stroke_width(self, width: int) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            updated_selected = canvas.apply_pen_width_to_selected_item(width)
            canvas.set_pen_width(width)
            if updated_selected:
                self.status_label.setText(self.tr("Updated selected item width to %1").replace("%1", str(width)))
        self._sync_auxiliary_property_controls()
        self._settings.setValue("editor/pen_width", width)
        if canvas is not None and canvas.tool() != Tool.SELECT:
            self._settings.setValue(f"editor/tool_width/{canvas.tool().value}", width)

    def _apply_arrow_head_size(self, size: int) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            updated_selected = canvas.apply_arrow_head_size_to_selected_item(size)
            canvas.set_arrow_head_size(size)
            if updated_selected:
                self.status_label.setText(
                    self.tr("Updated selected arrowhead size to %1").replace("%1", str(size))
                )
        self._settings.setValue("editor/number_arrow_head_size", size)

    def _apply_font_family(self, font) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        family = font.family()
        if canvas.tool() == Tool.SELECT and canvas.apply_font_family_to_selected_text(family):
            self.status_label.setText(self.tr("Updated selected text font"))
            return
        canvas.set_font_family(family)
        self._settings.setValue("editor/font_family", family)
        if canvas.tool() in self._text_color_tools():
            self._settings.setValue(f"{self._font_settings_prefix(canvas.tool())}/family", family)

    def _apply_font_size(self, size: int) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        updated_selected = canvas.apply_font_point_size_to_selected_text(size)
        canvas.set_font_point_size(size)
        if updated_selected:
            self.status_label.setText(self.tr("Updated selected text size to %1").replace("%1", str(size)))
        self._settings.setValue("editor/font_point_size", size)
        if canvas.tool() in self._text_color_tools():
            self._settings.setValue(f"{self._font_settings_prefix(canvas.tool())}/size", size)

    def _apply_opacity(self, opacity: int) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.tool() == Tool.SELECT and canvas.apply_opacity_to_selected_item(opacity):
            self.status_label.setText(self.tr("Updated selected item opacity to %1%").replace("%1", str(opacity)))
            return
        canvas.set_opacity(opacity / 100.0)
        self._settings.setValue("editor/opacity_percent", opacity)
        self._settings.setValue(f"editor/tool_opacity/{canvas.tool().value}", opacity)

    def _apply_capture_delay(self, seconds: int) -> None:
        self._settings.setValue("capture/delay_seconds", max(0, int(seconds)))

    def _apply_fill_mode(self, index: int) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        fill_mode = self.fill_mode.itemData(index)
        if fill_mode is None:
            return
        self._sync_fill_mode_button()
        if (
            canvas.tool() == Tool.SELECT or canvas.selection_matches_tool()
        ) and canvas.apply_fill_mode_to_selected_item(fill_mode):
            self.status_label.setText(self.tr("Updated selected item fill mode"))
            return
        canvas.set_fill_mode(fill_mode)
        self._settings.setValue("editor/fill_mode", fill_mode.value)
        self._settings.setValue(f"editor/tool_fill_mode/{canvas.tool().value}", fill_mode.value)

    def _apply_bold(self, checked: bool) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.tool() == Tool.SELECT and canvas.apply_bold_to_selected_text(checked):
            self.status_label.setText(self.tr("Updated selected text bold style"))
            return
        canvas.set_bold(checked)
        self._settings.setValue("editor/bold", checked)
        if canvas.tool() in self._text_color_tools():
            self._settings.setValue(f"{self._font_settings_prefix(canvas.tool())}/bold", checked)

    def _apply_italic(self, checked: bool) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.tool() == Tool.SELECT and canvas.apply_italic_to_selected_text(checked):
            self.status_label.setText(self.tr("Updated selected text italic style"))
            return
        canvas.set_italic(checked)
        self._settings.setValue("editor/italic", checked)
        if canvas.tool() in self._text_color_tools():
            self._settings.setValue(f"{self._font_settings_prefix(canvas.tool())}/italic", checked)

    def _apply_underline(self, checked: bool) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            if canvas.tool() == Tool.SELECT and canvas.apply_underline_to_selected_text(checked):
                self.status_label.setText(self.tr("Updated selected text underline style"))
                return
            canvas.set_underline(checked)
        self._settings.setValue("editor/underline", checked)
        if canvas is not None and canvas.tool() in self._text_color_tools():
            self._settings.setValue(f"{self._font_settings_prefix(canvas.tool())}/underline", checked)

    def _apply_shadow_enabled(self, checked: bool) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            if canvas.tool() == Tool.SELECT and canvas.apply_shadow_to_selected_item(checked):
                self.status_label.setText(self.tr("Updated selected item shadow"))
            else:
                canvas.set_shadow(checked)
        self._sync_auxiliary_property_controls()
        self._settings.setValue("editor/shadow_enabled", checked)
        if canvas is not None and canvas.tool() != Tool.SELECT:
            self._settings.setValue(f"editor/tool_shadow/{canvas.tool().value}", checked)

    def _apply_scaling(self, value: int) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            if canvas.tool() == Tool.SELECT and canvas.apply_scaling_to_selected_item(value):
                self.status_label.setText(self.tr("Updated selected item scale to %1%").replace("%1", str(value)))
            else:
                canvas.set_scaling(value / 100.0)
        self._settings.setValue("editor/scaling_percent", value)

    def _apply_number_value(self, value: int) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            if canvas.tool() == Tool.SELECT and canvas.apply_number_to_selected_item(value):
                self.status_label.setText(self.tr("Updated selected number to %1").replace("%1", str(value)))
            else:
                canvas.set_number_seed(value)

    def _apply_number_badge_padding(self, value: int) -> None:
        self._settings.setValue("editor/number_badge_padding", value)
        for index in range(self.tabs.count()):
            canvas = self._canvas_from_tab_widget(self.tabs.widget(index))
            if canvas is not None:
                canvas.set_number_badge_padding(value, force=True)

    def _apply_blur_strength(self, value: int) -> None:
        if self.stroke_width.value() != value:
            self.stroke_width.blockSignals(True)
            self.stroke_width.setValue(value)
            self.stroke_width.blockSignals(False)
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.set_pen_width(value)
        self._settings.setValue("editor/pen_width", value)

    def _sync_item_controls(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.tool() == Tool.SELECT and canvas.has_selected_item():
            selected_width = canvas.selected_item_pen_width()
            if selected_width is not None and self.stroke_width.value() != selected_width:
                self.stroke_width.blockSignals(True)
                self.stroke_width.setValue(selected_width)
                self.stroke_width.blockSignals(False)

            selected_arrow_head_size = canvas.selected_item_arrow_head_size()
            if selected_arrow_head_size is not None and self.arrow_head_size.value() != selected_arrow_head_size:
                self.arrow_head_size.blockSignals(True)
                self.arrow_head_size.setValue(selected_arrow_head_size)
                self.arrow_head_size.blockSignals(False)

            selected_font_size = canvas.selected_item_font_point_size()
            if selected_font_size is not None and self.font_size.value() != selected_font_size:
                self.font_size.blockSignals(True)
                self.font_size.setValue(selected_font_size)
                self.font_size.blockSignals(False)

            selected_font_family = canvas.selected_item_font_family()
            if selected_font_family is not None and self.font_family.currentFont().family() != selected_font_family:
                self.font_family.blockSignals(True)
                self.font_family.setCurrentFont(QFont(selected_font_family))
                self.font_family.blockSignals(False)

            selected_opacity = canvas.selected_item_opacity()
            if selected_opacity is not None and self.opacity.value() != selected_opacity:
                self.opacity.blockSignals(True)
                self.opacity.setValue(selected_opacity)
                self.opacity.blockSignals(False)

            selected_fill_mode = canvas.selected_item_fill_mode()
            if selected_fill_mode is not None:
                index = self.fill_mode.findData(selected_fill_mode)
                if index >= 0 and self.fill_mode.currentIndex() != index:
                    self.fill_mode.blockSignals(True)
                    self.fill_mode.setCurrentIndex(index)
                    self.fill_mode.blockSignals(False)
                    self._sync_fill_mode_button()

            selected_bold = canvas.selected_item_bold()
            if selected_bold is not None and self.bold.isChecked() != selected_bold:
                self.bold.blockSignals(True)
                self.bold.setChecked(selected_bold)
                self.bold.blockSignals(False)

            selected_italic = canvas.selected_item_italic()
            if selected_italic is not None and self.italic.isChecked() != selected_italic:
                self.italic.blockSignals(True)
                self.italic.setChecked(selected_italic)
                self.italic.blockSignals(False)

            selected_underline = canvas.selected_item_underline()
            if selected_underline is not None and self.underline_button.isChecked() != selected_underline:
                self.underline_button.blockSignals(True)
                self.underline_button.setChecked(selected_underline)
                self.underline_button.blockSignals(False)

            selected_shadow = canvas.selected_item_shadow()
            if selected_shadow is not None and self.shadow_state_button.isChecked() != selected_shadow:
                self.shadow_state_button.blockSignals(True)
                self.shadow_state_button.setChecked(selected_shadow)
                self.shadow_state_button.blockSignals(False)

            selected_scaling = canvas.selected_item_scaling()
            if selected_scaling is not None and self.scaling.value() != selected_scaling:
                self.scaling.blockSignals(True)
                self.scaling.setValue(selected_scaling)
                self.scaling.blockSignals(False)

            selected_number = canvas.selected_item_number()
            if selected_number is not None and self.number_value.value() != selected_number:
                self.number_value.blockSignals(True)
                self.number_value.setValue(selected_number)
                self.number_value.blockSignals(False)

            selected_color = canvas.selected_item_color()
            if selected_color is not None:
                self._sync_toolbox_color_button(selected_color)
                self._sync_property_color_buttons()
                self._sync_fill_mode_button()
                self._sync_auxiliary_property_controls()
        else:
            if self.number_value.value() != canvas.number_seed():
                self.number_value.blockSignals(True)
                self.number_value.setValue(canvas.number_seed())
                self.number_value.blockSignals(False)
        self._sync_toolbox_color_button()
        self._sync_property_color_buttons()
        self._sync_fill_mode_button()
        self._sync_auxiliary_property_controls()
        self._update_property_toolbar_for_tool()

    def set_current_canvas_zoom(self, percent: int) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        canvas.set_zoom_percent(percent)

    def zoom_in_current_canvas(self) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.zoom_in()

    def zoom_out_current_canvas(self) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.zoom_out()

    def reset_zoom_current_canvas(self) -> None:
        canvas = self.current_canvas()
        if canvas is not None:
            canvas.reset_zoom()

    def fit_current_canvas(self) -> None:
        canvas = self.current_canvas()
        scroll_area = self.current_scroll_area()
        if canvas is None or scroll_area is None:
            return
        canvas.fit_to_size(scroll_area.viewport().size())

    def _sync_zoom_controls(self, percent: int) -> None:
        if self.zoom_spinbox.value() == percent:
            return
        self.zoom_spinbox.blockSignals(True)
        self.zoom_spinbox.setValue(percent)
        self.zoom_spinbox.blockSignals(False)

    def capture_fullscreen(self) -> None:
        self._settings.setValue("capture/default_mode", "full")
        result = self._capture_with_preferences(grab_fullscreen, portal_interactive=False)
        if result is None:
            self._handle_capture_failure("Unable to capture full screen.")
            return
        self._load_capture_result(result, "Full Screen")

    def capture_current_screen(self) -> None:
        self._settings.setValue("capture/default_mode", "current")
        result = self._capture_with_preferences(grab_current_screen)
        if result is None:
            self._handle_capture_failure("Unable to capture current screen.")
            return
        self._load_capture_result(result, "Current Screen")

    def capture_rect_area(self) -> None:
        self._settings.setValue("capture/default_mode", "rect")
        result = self._capture_with_preferences(
            lambda: grab_rectangular_area(magnifier=self._setting_bool("capture/magnifying_glass", True))
        )
        if result is None:
            self._handle_capture_failure("Capture canceled", critical=False)
            return
        self._load_capture_result(result, "Rect Area")

    def capture_last_rect_area(self) -> None:
        self._settings.setValue("capture/default_mode", "last_rect")
        result = self._capture_with_preferences(grab_last_rectangular_area)
        if result is None:
            if has_last_rectangular_area():
                self._handle_capture_failure("Unable to capture the last rectangular area.")
            else:
                self._handle_capture_failure("No previous rectangular area capture is available yet.")
            return
        self._load_capture_result(result, "Last Rect Area")

    def capture_active_window(self) -> None:
        self._settings.setValue("capture/default_mode", "active")
        result = self._capture_with_preferences(grab_active_window)
        if result is None:
            self._handle_capture_failure("Unable to capture active window.")
            return
        self._load_capture_result(result, "Active Window")

    def capture_window_under_cursor(self) -> None:
        self._settings.setValue("capture/default_mode", "under_cursor")
        result = self._capture_with_preferences(grab_window_under_cursor)
        if result is None:
            self._handle_capture_failure("Unable to capture window under cursor.")
            return
        self._load_capture_result(result, "Window Under Cursor")

    def capture_portal(self) -> None:
        self._settings.setValue("capture/default_mode", "portal")
        result = self._capture_with_preferences(
            lambda: grab_portal(
                interactive=True,
                scale=self._setting_bool("capture/scale_generic_wayland", False),
            ),
            allow_forced_portal=False,
        )
        if result is None:
            message = portal_failure_message()
            if portal_capture_was_canceled():
                self._handle_capture_failure(self.tr("Portal capture canceled."), critical=False)
            else:
                self._handle_capture_failure(message)
            return
        self._load_capture_result(result, "Portal")

    def _set_capture_include_cursor(self, checked: bool) -> None:
        enabled = bool(checked)
        self._settings.setValue("capture/include_cursor", enabled)
        if hasattr(self, "capture_cursor_action"):
            self.capture_cursor_action.blockSignals(True)
            self.capture_cursor_action.setChecked(enabled)
            self.capture_cursor_action.blockSignals(False)
        if hasattr(self, "capture_cursor_toggle"):
            self.capture_cursor_toggle.blockSignals(True)
            self.capture_cursor_toggle.setChecked(enabled)
            self.capture_cursor_toggle.blockSignals(False)
        self._sync_capture_cursor_toolbar()
        if enabled and self._setting_int("capture/delay_seconds", 0) <= 0:
            self.status_label.setText(self.tr("Set a capture delay to include the mouse cursor."))

    def _style_capture_cursor_toggle(self) -> None:
        if not hasattr(self, "capture_cursor_toggle"):
            return
        app = QApplication.instance()
        palette = app.palette() if app is not None else self.palette()
        fill = palette.color(QPalette.ColorRole.Base).name()
        border = palette.color(QPalette.ColorRole.WindowText).name()
        highlight = palette.color(QPalette.ColorRole.Highlight).name()
        check_icon = self._icon_base_path() / "kimageannotator" / "dark" / "check.svg"
        image = f"image: url({check_icon.as_posix()});" if check_icon.exists() else ""
        self.capture_cursor_toggle.setStyleSheet(
            "QCheckBox { margin: 0px; padding: 0px; }"
            "QCheckBox::indicator {"
            " width: 16px; height: 16px;"
            f" border: 1px solid {border}; border-radius: 3px;"
            f" background-color: {fill};"
            " }"
            f"QCheckBox::indicator:hover {{ border-color: {highlight}; }}"
            "QCheckBox::indicator:checked {"
            f" background-color: {highlight}; border-color: {highlight};"
            f" {image}"
            " }"
        )

    def _sync_capture_cursor_toolbar(self) -> None:
        if not hasattr(self, "capture_cursor_toggle") or not hasattr(self, "capture_cursor_icon"):
            return
        self._style_capture_cursor_toggle()
        enabled = self.capture_cursor_toggle.isChecked()
        icon = self._load_icon("captureCursor" if enabled else "captureCursorOff")
        self.capture_cursor_icon.setPixmap(icon.pixmap(18, 18))
        tooltip = self.tr(
            "Capture the mouse cursor (also in Options > Settings > Image Grabber > "
            "Capture mouse cursor on screenshot). Requires a capture delay."
        )
        self.capture_cursor_toggle.setToolTip(tooltip)
        self.capture_cursor_icon.setToolTip(tooltip)

    def _set_capture_cursor_arrow(self, checked: bool) -> None:
        self._settings.setValue("capture/cursor_arrow", bool(checked))

    @staticmethod
    def _arrow_cursor_image() -> QImage:
        image = QImage(28, 28, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(QColor("#ffffff"))
        painter.setPen(QPen(QColor("#111111"), 1.5))
        painter.drawPolygon(
            QPolygon(
                [
                    QPoint(3, 2),
                    QPoint(3, 23),
                    QPoint(8, 18),
                    QPoint(12, 26),
                    QPoint(16, 24),
                    QPoint(12, 16),
                    QPoint(20, 16),
                ]
            )
        )
        painter.end()
        return image

    def _capture_with_preferences(self, capture_fn, *, portal_interactive: bool = True, allow_forced_portal: bool = True):
        use_portal = allow_forced_portal and (
            self._setting_bool("capture/force_generic_wayland", False) or is_wayland_session()
        )
        self._last_capture_used_portal = use_portal or not allow_forced_portal
        if use_portal:
            capture_fn = lambda: grab_portal(
                interactive=portal_interactive,
                scale=self._setting_bool("capture/scale_generic_wayland", False),
            )
        was_visible = self.isVisible() and not self.isMinimized()
        should_hide = self._setting_bool("capture/hide_main_window", True) and was_visible
        if should_hide:
            self.hide()
            QGuiApplication.processEvents()

        delay_seconds = (
            self._capture_delay_override_seconds
            if self._capture_delay_override_seconds is not None
            else self._setting_int("capture/delay_seconds", 0)
        )
        self._capture_delay_override_seconds = None
        include_cursor = (
            self._capture_cursor_override
            if self._capture_cursor_override is not None
            else self._setting_bool("capture/include_cursor", False)
        ) and delay_seconds > 0
        self._capture_cursor_override = None
        delay_ms = max(0, delay_seconds * 1000)
        if was_visible:
            delay_ms = max(delay_ms, max(0, self._setting_int("capture/implicit_delay_ms", 200)))
        if delay_ms > 0:
            self._wait_for_capture_delay(delay_ms, blink_cursor=include_cursor)

        # Read the pointer after the delay but before the selection overlay
        # replaces it with a crosshair. This preserves the arrow the user
        # positioned during the delay; the selection can then include it if the
        # chosen rectangle contains that position.
        pending_cursor = grab_x11_cursor() if include_cursor else None
        if pending_cursor is not None and self._setting_bool("capture/cursor_arrow", True):
            pending_cursor = (self._arrow_cursor_image(), QCursor.pos() - QPoint(3, 2))

        try:
            result = capture_fn()
            if result is not None and pending_cursor is not None and result.mode != "portal":
                cursor_image, cursor_global_position = pending_cursor
                cursor_position = cursor_global_position - result.global_origin
                cursor_rect = QRectF(cursor_position.x(), cursor_position.y(), cursor_image.width(), cursor_image.height())
                capture_rect = QRectF(0, 0, result.pixmap.width(), result.pixmap.height())
                if cursor_rect.intersects(capture_rect):
                    result.cursor_image = cursor_image
                    result.cursor_position = cursor_position
        finally:
            if should_hide and self._setting_bool("capture/show_main_window_after_capture", True):
                self.showNormal()
                self.raise_()
                self.activateWindow()

        return result

    def _wait_for_capture_delay(self, delay_ms: int, *, blink_cursor: bool = False) -> None:
        indicator = CursorCaptureIndicator() if blink_cursor else None
        if indicator is not None:
            indicator.start()
        try:
            loop = QEventLoop(self)
            QTimer.singleShot(delay_ms, loop.quit)
            loop.exec()
        finally:
            if indicator is not None:
                indicator.stop()

    def _load_capture_result(self, result, title: str) -> None:
        if self._cli_direct_save or self._cli_upload:
            self._process_cli_capture(result)
            return
        self._load_capture(result.pixmap.toImage(), title)
        canvas = self.current_canvas()
        if canvas is not None and result.cursor_image is not None and result.cursor_position is not None:
            # Movable but not resizable: the cursor is part of the screenshot,
            # not a resizable annotation. Keeping it as a fixed-size item lets
            # the user drag it somewhere else after capturing.
            canvas.add_image_item(result.cursor_image, position=result.cursor_position, fixed_size=True)
        if self._setting_bool("saver/auto_save", False):
            self._auto_save_current_capture()
        if self._setting_bool("capture/auto_copy_new_captures", False):
            copied_image = canvas.image() if canvas is not None else result.pixmap.toImage()
            QGuiApplication.clipboard().setImage(copied_image)
            self.status_label.setText(
                self.tr("Loaded %1 capture and copied it to clipboard").replace("%1", title.lower())
            )

    def _process_cli_capture(self, result) -> None:
        image = self._capture_image_with_cursor(result)
        if self._cli_direct_save:
            self._save_cli_capture(image)
        if self._cli_upload:
            self._upload_cli_capture(image)
        self._finish_cli_capture()

    @staticmethod
    def _capture_image_with_cursor(result) -> QImage:
        """Return the capture with an optional cursor baked into the pixels.

        The cursor intentionally is not inserted as an editable image item:
        doing that selected it, put resize handles on the pointer and made the
        bottom-right corner awkward to use. Cursor capture is an image
        property, so it belongs in the base image.
        """
        image = result.pixmap.toImage()
        if result.cursor_image is not None and result.cursor_position is not None:
            image = image.copy()
            painter = QPainter(image)
            painter.drawImage(result.cursor_position, result.cursor_image)
            painter.end()
        return image

    def _save_cli_capture(self, image: QImage) -> bool:
        path = Path(self._cli_save_path).expanduser() if self._cli_save_path else self._next_auto_save_path()
        if not path.suffix:
            path = path.with_suffix(".png")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            print(f"Unable to create capture directory {path.parent}: {error}", file=sys.stderr)
            return False
        quality = self._setting_int("saver/quality_factor", 50) if self._setting_bool("saver/quality_enabled", False) else -1
        if not image.save(str(path), None, quality):
            print(f"Unable to save screenshot to {path}", file=sys.stderr)
            return False
        print(path)
        return True

    def _upload_cli_capture(self, image: QImage) -> bool:
        result = self._script_uploader.upload(
            image,
            script_path=str(self._settings.value("upload/script_path", "")),
            copy_output_filter=str(self._settings.value("upload/output_filter", "")),
            stop_on_stderr=self._setting_bool("upload/stop_on_stderr", False),
        )
        if not result.ok:
            print(f"Upload failed: {result.message}", file=sys.stderr)
            if result.output:
                print(result.output, file=sys.stderr)
            return False
        print("Upload finished")
        if result.output:
            print(result.output)
            if self._setting_bool("upload/copy_output", False):
                QGuiApplication.clipboard().setText(result.output)
        return True

    def _finish_cli_capture(self) -> None:
        should_quit = self._quit_after_capture
        self._cli_direct_save = False
        self._cli_save_path = None
        self._cli_upload = False
        self._quit_after_capture = False
        if should_quit:
            QTimer.singleShot(0, QApplication.quit)

    def _handle_capture_failure(self, message: str, *, critical: bool = True) -> None:
        if self._last_capture_used_portal:
            self._last_capture_used_portal = False
            if portal_capture_was_canceled():
                message = self.tr("Portal capture canceled.")
                critical = False
            else:
                message = portal_failure_message()
                critical = True
        if self._quit_after_capture:
            print(message, file=sys.stderr)
            self._finish_cli_capture()
        elif critical:
            self._show_error(message)
        else:
            self.status_label.setText(message)

    def _load_capture(self, image: QImage, title: str) -> None:
        canvas = self.current_canvas()
        if canvas is None or canvas.has_image():
            canvas = self.new_tab()
        canvas.set_image(image, dirty=True)
        self.tabs.setTabText(self.tabs.currentIndex(), title)
        self._sync_tab_title()
        self.status_label.setText(self.tr("Loaded %1 capture").replace("%1", title.lower()))
        self._update_actions()
        self._schedule_resize_to_content()

    def _auto_save_current_capture(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        path = self._next_auto_save_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._show_error(f"Unable to create capture directory {path.parent}: {error}")
            return
        self._save_canvas_to_path(canvas, self.tabs.currentIndex(), str(path))

    def _next_auto_save_path(self, now: datetime | None = None) -> Path:
        now = now or datetime.now()
        template = str(
            self._settings.value(
                "saver/location",
                str(Path.home() / "Pictures" / "$Y$M$D-$T.png"),
            )
        ).strip()
        if not template:
            template = str(Path.home() / "Pictures" / "$Y$M$D-$T.png")
        replacements = {
            "$Y": now.strftime("%Y"),
            "$M": now.strftime("%m"),
            "$D": now.strftime("%d"),
            "$h": now.strftime("%H"),
            "$m": now.strftime("%M"),
            "$s": now.strftime("%S"),
            "$T": now.strftime("%H%M%S"),
        }
        for token, value in replacements.items():
            template = template.replace(token, value)

        counter = max(1, self._setting_int("saver/counter", 1))
        counter_pattern = re.compile(r"#+")

        def with_counter(value: int) -> str:
            return counter_pattern.sub(lambda match: str(value).zfill(len(match.group(0))), template)

        candidate = Path(with_counter(counter)).expanduser()
        if not candidate.suffix:
            candidate = candidate.with_suffix(".png")
        overwrite = self._setting_bool("saver/overwrite", False)
        if counter_pattern.search(template):
            while candidate.exists() and not overwrite:
                counter += 1
                candidate = Path(with_counter(counter)).expanduser()
                if not candidate.suffix:
                    candidate = candidate.with_suffix(".png")
            self._settings.setValue("saver/counter", counter + 1)
        elif candidate.exists() and not overwrite:
            stem, suffix = candidate.stem, candidate.suffix
            index = 1
            while candidate.exists():
                candidate = candidate.with_name(f"{stem}-{index}{suffix}")
                index += 1
        return candidate

    def open_image(self) -> None:
        path, _ = get_open_file_name(
            self,
            self.tr("Open image"),
            self._default_open_directory(),
            self.tr("Ksnip Projects (*.ksnip);;Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"),
            self._open_default_filter(),
        )
        if not path:
            return
        self._open_image_path(path)

    def _open_default_filter(self) -> str:
        key = str(self._settings.value("open/default_filter", "image")).lower()
        if key == "ksnip":
            return self.tr("Ksnip Projects (*.ksnip)")
        return self.tr("Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")

    def save_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        if canvas.state.path:
            self._save_canvas_to_path(canvas, self.tabs.currentIndex(), canvas.state.path)
            return
        self.save_image_as()

    def save_image_as(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        default_suffix, default_filter = self._default_save_spec()
        suggested_path = canvas.state.path or str(
            Path(self._default_image_directory()) / f"Untitled{default_suffix}"
        )
        path, selected_filter = get_save_file_name(
            self,
            self.tr("Save image as"),
            suggested_path,
            self.tr("Ksnip Project (*.ksnip);;PNG (*.png);;JPEG (*.jpg *.jpeg);;BMP (*.bmp);;WebP (*.webp)"),
            default_filter,
        )
        if not path:
            return
        if not Path(path).suffix:
            suffix_by_filter = {
                "Ksnip Project": ".ksnip", "PNG": ".png", "JPEG": ".jpg",
                "BMP": ".bmp", "WebP": ".webp",
            }
            path += next((suffix for name, suffix in suffix_by_filter.items() if selected_filter.startswith(name)), ".png")
        self._save_canvas_to_path(canvas, self.tabs.currentIndex(), path)

    def _default_save_spec(self) -> tuple[str, str]:
        if str(self._settings.value("saver/default_format", "png")).lower() == "ksnip":
            return ".ksnip", self.tr("Ksnip Project (*.ksnip)")
        return ".png", self.tr("PNG (*.png)")

    def export_current_svg(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        suggested = Path(canvas.state.path).with_suffix(".svg") if canvas.state.path else Path(self._default_image_directory()) / "Untitled.svg"
        path, _ = get_save_file_name(self, self.tr("Export as SVG"), str(suggested), "SVG (*.svg)")
        if not path:
            return
        if not Path(path).suffix:
            path += ".svg"
        try:
            export_svg(path, canvas)
        except (OSError, ValueError) as error:
            self._show_error(self.tr("Unable to export SVG: %1").replace("%1", str(error)))
            return
        self.status_label.setText(self.tr("Exported SVG to %1").replace("%1", path))

    def save_all_images(self) -> None:
        saved_count = 0
        failed_paths: list[str] = []
        for index in range(self.tabs.count()):
            canvas = self._canvas_from_tab_widget(self.tabs.widget(index))
            if canvas is None or not canvas.has_image():
                continue
            if canvas.state.path and not canvas.state.dirty:
                continue

            path = canvas.state.path
            if not path:
                self.tabs.setCurrentIndex(index)
                suggested_name = self.tabs.tabText(index).replace(" *", "").strip()
                default_suffix, default_filter = self._default_save_spec()
                if not Path(suggested_name).suffix:
                    suggested_name = f"{suggested_name or 'Untitled'}{default_suffix}"
                path, selected_filter = get_save_file_name(
                    self,
                    self.tr("Save image as"),
                    str(Path(self._default_image_directory()) / suggested_name),
                    self.tr("Ksnip Project (*.ksnip);;PNG (*.png);;JPEG (*.jpg *.jpeg);;BMP (*.bmp);;WebP (*.webp)"),
                    default_filter,
                )
                if not path:
                    self.status_label.setText(
                        f"Save All canceled after saving {saved_count} image(s)"
                    )
                    return
                if not Path(path).suffix:
                    suffix_by_filter = {
                        "Ksnip Project": ".ksnip", "PNG": ".png", "JPEG": ".jpg",
                        "BMP": ".bmp", "WebP": ".webp",
                    }
                    path += next(
                        (suffix for name, suffix in suffix_by_filter.items() if selected_filter.startswith(name)),
                        default_suffix,
                    )

            if not self._save_canvas_to_path(canvas, index, path, show_status=False, report_errors=False):
                failed_paths.append(str(path))
                continue
            saved_count += 1

        if failed_paths:
            self.status_label.setText(
                self.tr("Saved %1 image(s), failed %2")
                .replace("%1", str(saved_count))
                .replace("%2", str(len(failed_paths)))
            )
            self._show_error(
                self.tr("Save All stopped early; these could not be saved:\n%1")
                .replace("%1", "\n".join(failed_paths))
            )
            return
        self.status_label.setText(self.tr("Saved %1 image(s)").replace("%1", str(saved_count)))

    def _save_canvas_to_path(
        self,
        canvas: AnnotationCanvas,
        tab_index: int,
        path: str,
        *,
        show_status: bool = True,
        report_errors: bool = True,
    ) -> bool:
        def report(message: str) -> None:
            # Save All summarizes its failures once at the end; per-tab dialogs
            # would stack up and block the remaining tabs.
            if report_errors:
                self._show_error(message)

        if Path(path).suffix.lower() == ".ksnip":
            try:
                save_project(path, canvas)
            except (OSError, ValueError) as error:
                report(self.tr("Unable to save Ksnip project: %1").replace("%1", str(error)))
                return False
            companion_format = str(self._settings.value("saver/project_companion_format", "png")).lower()
            companion_specs = {
                "png": (".png", "PNG"),
                "jpg": (".jpg", "JPEG"),
                "jpeg": (".jpg", "JPEG"),
                "webp": (".webp", "WEBP"),
                "bmp": (".bmp", "BMP"),
            }
            companion_suffix, qt_format = companion_specs.get(companion_format, companion_specs["png"])
            companion_path = str(Path(path).with_suffix(companion_suffix))
            quality = self._setting_int("saver/quality_factor", 50) if self._setting_bool("saver/quality_enabled", False) else -1
            if not canvas.image().save(companion_path, qt_format, quality):
                report(
                    self.tr("The Ksnip project was saved, but its companion image could not be saved to %1")
                    .replace("%1", companion_path)
                )
                return False
            canvas.mark_saved(path)
            self._store_recent_image_path(path)
            self.tabs.setTabText(tab_index, Path(path).name)
            if show_status:
                self.status_label.setText(
                    self.tr("Saved %1 and companion image %2")
                    .replace("%1", str(path))
                    .replace("%2", companion_path)
                )
            return True
        quality = self._setting_int("saver/quality_factor", 50) if self._setting_bool("saver/quality_enabled", False) else -1
        if not canvas.image().save(path, None, quality):
            report(f"Unable to save image to {path}")
            return False
        canvas.mark_saved(path)
        self._store_recent_image_path(path)
        self.tabs.setTabText(tab_index, Path(path).name)
        if show_status:
            self.status_label.setText(self.tr("Saved %1").replace("%1", str(path)))
        return True

    def copy_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        QGuiApplication.clipboard().setImage(canvas.image())
        self.status_label.setText(self.tr("Copied image to clipboard"))

    def print_current_image(self) -> None:
        if self.current_canvas() is None or not self.current_canvas().has_image():
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        dialog = QPrintDialog(printer, self)
        if dialog.exec():
            if self._paint_current_image_to_printer(printer):
                self.status_label.setText(self.tr("Sent image to printer"))
            else:
                self._show_error("Unable to render the image for printing.")

    def preview_current_image(self) -> None:
        if self.current_canvas() is None or not self.current_canvas().has_image():
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        preview = QPrintPreviewDialog(printer, self)
        preview.setWindowTitle(self.tr("Print Preview"))
        preview.paintRequested.connect(self._paint_current_image_to_printer)
        preview.exec()

    def _paint_current_image_to_printer(self, printer: QPrinter) -> bool:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return False
        image = canvas.image()
        page_rect = printer.pageLayout().paintRectPixels(printer.resolution())
        scaled_size = image.size()
        scaled_size.scale(page_rect.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRectF(
            page_rect.x() + (page_rect.width() - scaled_size.width()) / 2,
            page_rect.y() + (page_rect.height() - scaled_size.height()) / 2,
            scaled_size.width(),
            scaled_size.height(),
        )
        painter = QPainter()
        if not painter.begin(printer):
            return False
        painter.drawImage(target, image)
        painter.end()
        return True

    def rename_current_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        current_name = Path(canvas.state.path).name if canvas.state.path else self.tabs.tabText(self.tabs.currentIndex()).replace(" *", "")
        name, accepted = QInputDialog.getText(self, self.tr("Rename"), self.tr("New name:"), text=current_name)
        if accepted:
            self._rename_current_image_to(name)

    def _rename_current_image_to(self, name: str) -> bool:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return False
        resolved_name = name.strip()
        if not resolved_name or resolved_name in {".", ".."} or Path(resolved_name).name != resolved_name:
            self._show_error("Enter a valid file name without directory separators.")
            return False

        old_path = Path(canvas.state.path) if canvas.state.path else None
        if old_path is not None:
            if not Path(resolved_name).suffix and old_path.suffix:
                resolved_name += old_path.suffix
            new_path = old_path.with_name(resolved_name)
            if new_path == old_path:
                return True
            # Windows file systems are case-insensitive: "photo.png" -> "Photo.png"
            # points at the same file, so exists() is true and the rename has to go
            # through a temporary name instead of being refused.
            same_file = os.path.normcase(str(new_path)) == os.path.normcase(str(old_path))
            if new_path.exists() and not (same_file and new_path.name != old_path.name):
                self._show_error(
                    self.tr("A file named %1 already exists.").replace("%1", new_path.name)
                )
                diagnostics.error(
                    "image-rename-failed", old=str(old_path), new=str(new_path),
                    error="target exists",
                )
                return False
            try:
                if same_file and new_path.name != old_path.name:
                    temporary = old_path.with_name(
                        f"{old_path.name}.renaming-{os.getpid()}"
                    )
                    old_path.rename(temporary)
                    temporary.rename(new_path)
                else:
                    old_path.rename(new_path)
            except OSError as error:
                diagnostics.error(
                    "image-rename-failed", old=str(old_path), new=str(new_path),
                    error=str(error),
                )
                self._show_error(
                    self.tr("Unable to rename %1: %2").replace("%1", old_path.name).replace("%2", str(error))
                )
                return False
            diagnostics.event("image-rename", old=str(old_path), new=str(new_path))
            canvas.state.path = str(new_path)
            self._remove_recent_image_path(str(old_path))
            self._store_recent_image_path(str(new_path))

        if old_path is None:
            diagnostics.event("image-rename", old="", new=resolved_name)
        suffix = " *" if canvas.state.dirty else ""
        self.tabs.setTabText(self.tabs.currentIndex(), f"{resolved_name}{suffix}")
        self.status_label.setText(self.tr("Renamed to %1").replace("%1", resolved_name))
        self._update_window_title()
        self._update_actions()
        return True

    def delete_current_image_file(self) -> None:
        self._delete_current_image_file(confirm=True)

    def _delete_current_image_file(self, *, confirm: bool) -> bool:
        canvas = self.current_canvas()
        if canvas is None or not canvas.state.path:
            return False
        path = Path(canvas.state.path)
        if confirm:
            reply = QMessageBox.question(
                self,
                self.tr("Delete Image"),
                self.tr("The item '%1' will be deleted.\nDo you want to continue?").replace("%1", path),
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if reply != QMessageBox.StandardButton.Ok:
                return False
        try:
            path.unlink()
        except OSError as error:
            self._show_error(self.tr("Unable to delete %1: %2").replace("%1", path).replace("%2", str(error)))
            return False

        index = self.tabs.currentIndex()
        self._remove_recent_image_path(str(path))
        self.tabs.removeTab(index)
        self.status_label.setText(self.tr("Deleted %1").replace("%1", path.name))
        if self.tabs.count() > 0:
            self._handle_current_tab_changed(self.tabs.currentIndex())
        self._update_actions()
        self._update_property_toolbar_for_tool()
        return True

    def copy_image_as_data_uri(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        buffer = QBuffer(self)
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
            self._show_error("Unable to encode image as a Data URI")
            return
        try:
            if not canvas.image().save(buffer, "PNG"):
                self._show_error("Unable to encode image as a Data URI")
                return
            encoded = bytes(buffer.data().toBase64()).decode("ascii")
        finally:
            buffer.close()
        QGuiApplication.clipboard().setText(f"data:image/png;base64,{encoded}")
        self.status_label.setText(self.tr("Copied image as a base64 encoded Data URI"))

    def copy_image_path(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.state.path:
            return
        QGuiApplication.clipboard().setText(canvas.state.path)
        self.status_label.setText(self.tr("Copied path %1").replace("%1", str(canvas.state.path)))

    def open_image_directory(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.state.path:
            return
        directory = str(Path(canvas.state.path).expanduser().parent)
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(directory)):
            self._show_error(f"Unable to open directory {directory}")
            return
        self.status_label.setText(self.tr("Opened directory %1").replace("%1", str(directory)))

    def copy_selected_item(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.copy_selected_item_to_clipboard():
            self.status_label.setText(self.tr("Copied selected item(s)"))

    def paste_image(self) -> None:
        image = QGuiApplication.clipboard().image()
        if image.isNull():
            self._show_error("Clipboard does not contain an image.")
            return
        canvas = self.current_canvas()
        if canvas is None or canvas.has_image():
            canvas = self.new_tab()
        canvas.set_image(image, dirty=True)
        self.tabs.setTabText(self.tabs.currentIndex(), "Clipboard")
        self._sync_tab_title()
        self.status_label.setText(self.tr("Loaded image from clipboard"))
        self._update_actions()
        self._schedule_resize_to_content()

    def paste_embedded_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        image = QGuiApplication.clipboard().image()
        if image.isNull():
            self._show_error("Clipboard does not contain an image.")
            return
        base_size = canvas.image().size()
        position = QPoint(
            max(0, (base_size.width() - image.width()) // 2),
            max(0, (base_size.height() - image.height()) // 2),
        )
        if canvas.add_image_item(image, position=position):
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Pasted embedded image from clipboard"))

    def modify_canvas(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        dialog = ModifyCanvasDialog(canvas.background_image(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        rect = dialog.canvas_rect()
        if canvas.modify_canvas_rect(rect, dialog.canvas_color()):
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(
                self.tr("Canvas modified: %1 × %2 px at (%3, %4)")
                .replace("%1", str(rect.width()))
                .replace("%2", str(rect.height()))
                .replace("%3", str(rect.x()))
                .replace("%4", str(rect.y()))
            )

    def toggle_docks(self) -> None:
        self._set_docks_collapsed(self.main_toolbar.isVisible())

    def _set_docks_collapsed(self, collapsed: bool) -> None:
        self._docks_collapsed = collapsed
        self.main_toolbar.setVisible(not collapsed)
        self.properties_toolbar.setVisible(
            not collapsed and self._property_toolbar_has_controls and self._editor_visible
        )
        self.left_toolbar.setVisible(not collapsed and self._editor_visible)
        self.toggle_docks_action.setText(self.tr("Show Docks") if collapsed else self.tr("Hide Docks"))

    def paste_item(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        if canvas.paste_item_from_clipboard():
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Pasted item from clipboard"))
            return
        self._show_error("Clipboard does not contain a ksnip PyQt6 item.")

    def undo(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        canvas.undo()
        self._sync_tab_title()
        self._update_actions()

    def redo(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        canvas.redo()
        self._sync_tab_title()
        self._update_actions()

    def delete_selected_item(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.delete_selected_item():
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Deleted selected item"))

    def duplicate_selected_item(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.duplicate_selected_item():
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Duplicated selected item"))

    def edit_selected_text(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.edit_selected_text(self):
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Updated text item"))

    def bring_selected_item_to_front(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.bring_selected_item_to_front():
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Brought selected item to front"))

    def send_selected_item_to_back(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.send_selected_item_to_back():
            self._sync_tab_title()
            self._update_actions()

    def bring_selected_item_forward(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.bring_selected_item_forward():
            self._sync_tab_title()
            self._update_actions()

    def send_selected_item_backward(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.send_selected_item_backward():
            self._sync_tab_title()
            self._update_actions()

    def reverse_selected_items(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.reverse_selected_items():
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Sent selected item to back"))

    def mirror_selected_items(self, direction: str) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        if canvas.mirror_selected_items(direction):
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Mirrored selected items"))
            return
        if canvas.flip_image(direction):
            self._sync_tab_title()
            self._update_actions()
            side = self.tr("Horizontal") if direction == "horizontal" else self.tr("Vertical")
            self.status_label.setText(
                self.tr("Flipped image: %1").replace("%1", side)
            )

    def rotate_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        dialog = RotateDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        operation, value = dialog.operation()
        if operation == "rotate":
            changed = canvas.rotate(int(value))
            message = self.tr("Rotated image by %1 degrees").replace("%1", str(value))
        else:
            changed = canvas.flip_image(str(value))
            direction = self.tr("Horizontal") if value == "horizontal" else self.tr("Vertical")
            message = self.tr("Flipped image: %1").replace("%1", direction)
        if not changed:
            return
        self._sync_tab_title()
        self._update_actions()
        self.status_label.setText(message)

    def scale_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        dialog = ScaleDialog(canvas.background_image().size(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_size = dialog.new_size()
        if not canvas.scale_to_size(new_size.width(), new_size.height()):
            return
        self._sync_tab_title()
        self._update_actions()
        self.status_label.setText(
            self.tr("Scaled image to %1 × %2 px")
            .replace("%1", str(new_size.width()))
            .replace("%2", str(new_size.height()))
        )

    def apply_image_effect(self, effect: str) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            return
        if canvas.set_image_effect(effect):
            labels = {
                "none": self.tr("No Effect"),
                "drop_shadow": self.tr("Drop Shadow"),
                "grayscale": self.tr("Grayscale"),
                "invert": self.tr("Invert Color"),
                "border": self.tr("Border"),
            }
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Image effect: %1").replace("%1", labels[effect]))

    def _sync_bottom_effect_button(self, action: QAction | None = None) -> None:
        if not hasattr(self, "bottom_effect_button"):
            return
        selected = action or self.image_effect_action_group.checkedAction() or self.no_effect_action
        self.bottom_effect_button.setIcon(selected.icon())
        self.bottom_effect_button.setToolTip(self.tr("Image Effect: %1").replace("%1", selected.text()))

    def cut_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        dialog = CutDialog(canvas.background_image(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if canvas.cut_slice(dialog.cut_rect()):
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Image slice removed"))

    def pin_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        title = self.tabs.tabText(self.tabs.currentIndex()).replace(" *", "") or "Pinned Image"
        pin_window = PinWindow(QPixmap.fromImage(canvas.image()), title)
        pin_window.close_other_requested.connect(self.close_other_pin_windows)
        pin_window.close_all_requested.connect(self.close_all_pin_windows)
        pin_window.destroyed.connect(lambda _=None, window=pin_window: self._forget_pin_window(window))
        self._pin_windows.append(pin_window)
        pin_window.show()
        pin_window.raise_()
        pin_window.activateWindow()
        self.status_label.setText(self.tr("Pinned current image"))

    def open_settings_dialog(self) -> None:
        previous_language = str(self._settings.value("application/language", ""))
        dialog = SettingsDialog(self._current_settings_data(), self._watermark_store, self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        settings_data = dialog.settings_data()
        self._apply_settings_data(settings_data)
        if previous_language != settings_data.application_language:
            self.status_label.setText(self.tr("Language changed. Restart ksnip to apply it."))
        else:
            self.status_label.setText(self.tr("Settings updated"))

    def open_model_manager(self) -> None:
        if self._ocr_plugin is not None:
            try:
                self._ocr_plugin.open_model_manager(self, self._settings)
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(
                    self,
                    self.tr("Model Manager"),
                    self.tr("The OCR plugin failed to open: %1").replace("%1", str(exc)),
                )
            self._refresh_ocr_table_action()
            return
        show_download_manager(self)
        self.status_label.setText(self.tr("Model Manager opened"))

    def open_dictionary_manager(self) -> None:
        """Open the toolkit's verified dictionary download manager.

        Windows has no system Hunspell installation, so spell checking there
        depends on dictionaries downloaded from the bundled catalog.  Linux
        distributions ship hunspell packages, and the action stays available
        because the toolkit also reads them.
        """

        service = shared_linguistic_service()
        if service is None:
            QMessageBox.information(
                self,
                self.tr("Dictionary Download Manager"),
                self.tr(
                    "The bundled linguistic toolkit is not available in this "
                    "installation. Install the libs/pyqt6-linguistic-tools "
                    "submodule, or install the hunspell packages of your system."
                ),
            )
            return
        try:
            from pyqt6_linguistic_tools import load_bundled_dictionary_catalog
            from pyqt6_linguistic_tools.qt import DictionaryDownloadManagerDialog
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                self.tr("Dictionary Download Manager"),
                self.tr("The dictionary manager could not be loaded: %1").replace(
                    "%1", str(exc)
                ),
            )
            return

        try:
            catalog = load_bundled_dictionary_catalog()
            dialog = DictionaryDownloadManagerDialog(service, catalog=catalog, parent=self)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                self.tr("Dictionary Download Manager"),
                self.tr("The dictionary manager could not be opened: %1").replace(
                    "%1", str(exc)
                ),
            )
            return

        dialog.exec()
        # A dictionary installed now has to work without restarting the app.
        reset_spell_checking()
        self.status_label.setText(self.tr("Dictionaries updated"))

    def _begin_order_reference(self, mode: str) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.begin_order_reference(mode):
            return
        message = (
            self.tr("Click the object to place the selected item in front of it.")
            if mode == "front"
            else self.tr("Click the object to place the selected item behind it.")
        )
        self._order_reference_message_active = True
        self.status_label.setText(message)

    def _finish_order_reference(self) -> None:
        if self._order_reference_message_active:
            self.status_label.clear()
            self._order_reference_message_active = False
        self._update_actions()

    def show_from_tray(self) -> None:
        diagnostics.event("tray-show")
        # A window hidden while minimized still carries the minimized flag.
        # Several window managers emit a transient WindowStateChange right
        # after the window is mapped again, which changeEvent would interpret
        # as a fresh minimize and immediately re-hide the window ("opens and
        # closes at once"). Suppress that path while restoring.
        self._restoring_from_tray = True
        try:
            # Restore the layout the window had before hiding. Calling
            # showNormal() unconditionally brought a maximized window back at
            # its small normal size on Windows, because hiding drops the
            # maximized state there.
            state = self._tray_restore_state
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
            if state & Qt.WindowState.WindowFullScreen:
                self.showFullScreen()
            elif state & Qt.WindowState.WindowMaximized:
                self.showMaximized()
            else:
                self.showNormal()
            self.raise_()
            self.activateWindow()
            self.show()
        finally:
            QTimer.singleShot(0, self._finish_restore_from_tray)

    def _finish_restore_from_tray(self) -> None:
        self._restoring_from_tray = False
        self._tray_restore_state = Qt.WindowState.WindowNoState

    def hide_to_tray(self, message: str | None = None) -> None:
        # Remember how the window was shown: a maximized window must come back
        # maximized, not as a normal-size copy of itself.
        self._tray_restore_state = self.windowState() & (
            Qt.WindowState.WindowMaximized | Qt.WindowState.WindowFullScreen
        )
        # Fluxbox (and some other lightweight window managers) leave a ghost
        # empty frame behind when a window is withdrawn while it is still
        # iconified. Restore the window state first, then withdraw it while
        # it is mapped; no events are processed in between, so nothing
        # flashes on screen.
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        # Closing or minimizing to the tray does not reach closeEvent(), so this
        # is where the last capture geometry has to be remembered.
        self._persist_capture_geometry()
        diagnostics.event("tray-hide")
        self.hide()
        # Drop the minimized flag while hidden so a later restore cannot
        # replay a stale WindowStateChange that re-triggers hide_to_tray.
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        if self._tray_icon is not None and message and self._setting_bool("tray/notifications", True):
            self._tray_icon.showMessage("ksnip PyQt6", message, QSystemTrayIcon.MessageIcon.Information)

    def quit_application(self) -> None:
        self._allow_quit = True
        if not self.close():
            # The user canceled the unsaved-changes confirmation. Keep the
            # process and tray workflow alive instead of calling app.quit().
            self._allow_quit = False
            return
        if self._tray_icon is not None:
            self._tray_icon.hide()
        app = QGuiApplication.instance()
        if app is not None:
            app.quit()

    def add_watermark(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        watermark = self._watermark_store.load()
        if watermark.isNull():
            self._show_error("Watermark image required. Use 'Update Watermark Image…' first.")
            return
        prepared = self._watermark_preparer.prepare(
            watermark,
            canvas.image().size(),
            self.rotate_watermark_action.isChecked(),
        )
        x, y = random_watermark_position(prepared, canvas.image().size())
        if canvas.add_image_item(prepared.toImage(), position=QPoint(x, y)):
            self._sync_tab_title()
            self._update_actions()
            self.status_label.setText(self.tr("Added watermark"))

    def update_watermark_image(self) -> None:
        path, _ = get_open_file_name(
            self,
            self.tr("Select watermark image"),
            self._default_image_directory(),
            self.tr("Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"),
        )
        if not path:
            return
        if not self._watermark_store.save_from_path(path):
            self._show_error(f"Unable to load watermark image: {path}")
            return
        self._settings.setValue("paths/last_image_dir", str(Path(path).parent))
        self.status_label.setText(self.tr("Updated watermark image"))

    def upload_image(self) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        if self._setting_bool("upload/confirm", False):
            reply = QMessageBox.question(
                self,
                self.tr("Upload Image"),
                self.tr("Upload the current image?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        script_path = self._settings.value("upload/script_path", "")
        if not isinstance(script_path, str) or not script_path:
            self._show_error("No upload script configured. Open Settings and set an upload script first.")
            return
        if self._upload_thread is not None:
            return

        self._upload_thread = QThread(self)
        self._upload_worker = UploadWorker(
            self._script_uploader,
            canvas.image(),
            script_path,
            copy_output_filter=str(self._settings.value("upload/output_filter", "")),
            stop_on_stderr=self._setting_bool("upload/stop_on_stderr", False),
        )
        self._upload_worker.moveToThread(self._upload_thread)
        self._upload_thread.started.connect(self._upload_worker.run)
        self._upload_worker.finished.connect(self._store_upload_result)
        self._upload_worker.cancelled.connect(self._handle_upload_cancelled)
        self._upload_thread.finished.connect(self._finish_upload)
        self._upload_progress = QProgressDialog(self.tr("Uploading image..."), self.tr("Cancel"), 0, 0, self)
        self._upload_progress.setWindowTitle(self.tr("Upload"))
        self._upload_progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._upload_progress.canceled.connect(self._cancel_upload)
        self._upload_progress.show()
        self.status_label.setText(self.tr("Uploading image..."))
        self._upload_thread.start()

    def _cancel_upload(self) -> None:
        if self._upload_worker is not None:
            self._upload_worker.cancel()

    def _store_upload_result(self, result) -> None:
        self._upload_result = result
        if self._upload_thread is not None:
            self._upload_thread.quit()

    def _handle_upload_cancelled(self) -> None:
        self._upload_result = None
        if self._upload_thread is not None:
            self._upload_thread.quit()

    def _finish_upload(self) -> None:
        # Runs on the GUI thread only after the worker thread has stopped, so no
        # wait() happens from inside the worker's own signal chain and the modal
        # result dialog cannot keep the thread alive.
        if self._upload_thread is None and self._upload_progress is None and self._upload_result is None:
            return  # already drained; _abort_upload_for_shutdown calls this directly
        if self._upload_progress is not None:
            self._upload_progress.close()
            self._upload_progress.deleteLater()
            self._upload_progress = None
        result = self._upload_result
        self._upload_result = None
        # deleteLater() would never run: the worker's thread is already finished.
        self._upload_worker = None
        if self._upload_thread is not None:
            self._upload_thread.deleteLater()
            self._upload_thread = None
        if self._upload_suppress_feedback:
            return
        if result is None:
            self.status_label.setText(self.tr("Upload canceled"))
            return
        if not result.ok:
            self.status_label.setText(self.tr("Upload failed"))
            self._show_error(result.message)
            return
        if self._setting_bool("upload/copy_output", False) and result.output:
            QGuiApplication.clipboard().setText(result.output)
        self.status_label.setText(self.tr("Upload finished successfully"))
        if result.output:
            QMessageBox.information(self, self.tr("Upload Successful"), result.output)

    def _refresh_ocr_table_action(self) -> None:
        """Show the tables action when either engine can produce Markdown tables.

        Besides the integrated table engine, the optional OCR plugin configures
        a structure script; the core's Script backend then runs that script in
        table mode, so the action is useful without the integrated engine.
        """

        tables = ocr_rapidocr.table_available()
        script = bool(str(self._settings.value("ocr/structure_script_path", "") or ""))
        self.ocr_structure_action.setVisible(tables or script)
        if script and not tables:
            self.ocr_structure_action.setText(
                self.tr("OCR Text Recognition (tables + Markdown)")
            )
            self.ocr_structure_action.setToolTip(
                self.tr("Recognise the table and convert it to Markdown")
            )
        if not self.ocr_engine_available:
            self.ocr_text_large_action.setVisible(False)
            self.ocr_tables_large_action.setVisible(False)

    def _run_default_ocr(self) -> None:
        """Menu "OCR Text Recognition": small models when they are available."""

        if self.ocr_engine_available:
            self.run_ocr(ocr_rapidocr.BACKEND_ID, models="small_both")
        else:
            self.run_ocr(None)

    def _run_tables_ocr(self, models: str) -> None:
        """Menu "Tables + Markdown": integrated engine, or the plugin's script.

        It must not go through the in-process PaddleOCR backends: when PaddleOCR
        happens to be installed (a source checkout), those take over with
        PP-StructureV3, ignore the small/large selection and take minutes instead
        of seconds. A configured structure script (the optional OCR plugin) runs
        the same Markdown mode in its own launcher.
        """

        if not ocr_rapidocr.table_available() and str(
            self._settings.value("ocr/structure_script_path", "") or ""
        ):
            self.run_ocr("paddleocr_structure")
            return
        self.run_ocr("rapidocr_structure", models=models)

    def run_ocr(self, backend: str | None = None, models: str | None = None) -> None:
        canvas = self.current_canvas()
        if canvas is None or not canvas.has_image():
            return
        if not self._setting_bool("ocr/enabled", True):
            self._show_error("OCR is disabled. Enable it in Settings first.")
            return
        if self._ocr_thread is not None:
            self.status_label.setText(
                self.tr("An OCR task is already running; wait for it to finish.")
            )
            return

        # If a specific backend is requested (via menu action), use it.
        # Otherwise fall back to the configured backend in settings.
        used_backend = backend or str(self._settings.value("ocr/backend", _default_ocr_backend()))
        # On Windows PaddleOCR is never used: any PaddleOCR backend becomes the
        # integrated RapidOCR one before anything else looks at it.
        used_backend = _forced_rapidocr_backend(used_backend)
        if used_backend in ("paddleocr", "paddleocr_structure", "paddleocr_structure_html"):
            if not _paddleocr_importable():
                wants_tables = used_backend in (
                    "paddleocr_structure",
                    "paddleocr_structure_html",
                )
                if wants_tables and ocr_rapidocr.table_available():
                    used_backend = (
                        "rapidocr_structure_html"
                        if used_backend == "paddleocr_structure_html"
                        else "rapidocr_structure"
                    )
                elif wants_tables and str(
                    self._settings.value("ocr/structure_script_path", "") or ""
                ):
                    # The structure backend delegates to that script and keeps
                    # the requested Markdown or HTML output mode.
                    pass
                elif not wants_tables and ocr_rapidocr.available():
                    used_backend = ocr_rapidocr.BACKEND_ID
                elif str(self._settings.value("ocr/script_path", "") or ""):
                    used_backend = "script"
                else:
                    self._show_error(
                        self.tr(
                            "OCR is not available in this build. Install the optional "
                            "OCR plugin package or configure an external OCR script in "
                            "Settings → OCR."
                        )
                    )
                    return

        options = OcrOptions(
            backend=used_backend,
            language=str(self._settings.value("ocr/language", "english")),
            rapidocr_language=str(self._settings.value("ocr/rapidocr_language", ocr_rapidocr.DEFAULT_FAMILY)),
            rapidocr_speed=str(self._settings.value("ocr/rapidocr_speed", ocr_rapidocr.DEFAULT_PROFILE)),
            rapidocr_models=models or "",
            script_path=str(self._settings.value("ocr/script_path", "")),
            structure_script_path=str(self._settings.value("ocr/structure_script_path", "")),
            structure_formulas=self._setting_bool("ocr/structure_formulas", False),
        )
        self._ocr_thread = QThread(self)
        self._ocr_worker = OcrWorker(canvas.image(), self._ocr_backend, options)
        self._ocr_worker.moveToThread(self._ocr_thread)
        self._ocr_thread.started.connect(self._ocr_worker.run)
        self._ocr_worker.finished.connect(self._store_ocr_result)
        self._ocr_worker.failed.connect(self._store_ocr_failure)
        self._ocr_worker.cancelled.connect(self._store_ocr_cancellation)
        self._ocr_thread.finished.connect(self._finish_ocr)
        # Importing onnxruntime for the first time in the worker thread crashes on
        # Windows; do it here, in the UI thread, before the thread starts.
        if self.ocr_engine_available:
            ocr_rapidocr.preload()
        self._ocr_option_label = self._ocr_variant_name(options)
        self._ocr_started_at = time.perf_counter()
        ocr_path = canvas.state.path if canvas is not None else ""
        rapidocr_backend = options.backend in (
            ocr_rapidocr.BACKEND_ID,
            "rapidocr_structure",
            "rapidocr_structure_html",
        )
        diagnostics.event(
            "ocr-start",
            option=self._ocr_option_label,
            backend=options.backend,
            models=(
                options.rapidocr_models
                or ocr_rapidocr.model_set_for_profile(options.rapidocr_speed)
                if rapidocr_backend
                else ""
            ),
            profile=options.rapidocr_speed if rapidocr_backend else "",
            language=options.rapidocr_language if rapidocr_backend else options.language,
            image=ocr_path or "<unsaved capture>",
            click_time=datetime.now().isoformat(timespec="milliseconds"),
        )
        self._ocr_watchdog.start()
        self._ocr_progress = QProgressDialog(
            self._ocr_progress_message(options.backend), self.tr("Cancel"), 0, 0, self
        )
        rapidocr_progress = options.backend in (
            ocr_rapidocr.BACKEND_ID,
            "rapidocr_structure",
            "rapidocr_structure_html",
        )
        self._ocr_progress.setWindowTitle(
            "RapidOCR" if rapidocr_progress else self.tr("OCR")
        )
        self._ocr_progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._ocr_progress.canceled.connect(self._cancel_ocr)
        self._ocr_progress.show()
        self.status_label.setText(self.tr("Running OCR..."))
        self._ocr_thread.start()

    def _ocr_progress_message(self, backend: str) -> str:
        """Describe the running OCR, which differs greatly in cost per backend."""
        if backend in ("paddleocr_structure", "paddleocr_structure_html"):
            if not _paddleocr_importable():
                return self.tr(
                    "Running OCR table recognition…\n"
                    "The configured OCR script handles the table."
                )
            return self.tr(
                "Running OCR layout and table recognition…\n"
                "First run loads several models and may take 1–3 minutes on CPU."
            )
        if backend in ("rapidocr_structure", "rapidocr_structure_html"):
            return self.tr(
                "Running OCR table recognition with the integrated engine…\n"
                "The first run loads the models and may take a few seconds."
            )
        if backend == ocr_rapidocr.BACKEND_ID:
            return self.tr(
                "Running OCR with the integrated RapidOCR engine…\n"
                "The first run loads the models and may take a few seconds."
            )
        return self.tr("Running OCR text recognition...")

    def _cancel_ocr(self) -> None:
        if self._ocr_worker is not None:
            self._ocr_worker.cancel()

    def _store_ocr_result(self, text: str) -> None:
        self._ocr_outcome = ("finished", text)
        self._quit_ocr_thread()

    def _store_ocr_failure(self, message: str) -> None:
        self._ocr_outcome = ("failed", message)
        self._quit_ocr_thread()

    def _store_ocr_cancellation(self) -> None:
        self._ocr_outcome = None
        self._quit_ocr_thread()

    def _quit_ocr_thread(self) -> None:
        if self._ocr_thread is not None:
            self._ocr_thread.quit()

    def _finish_ocr(self) -> None:
        # Runs on the GUI thread only after the worker thread has stopped, so no
        # wait() happens inside the worker's own signal chain and the modal
        # result dialog cannot keep the thread alive.
        if self._ocr_thread is None and self._ocr_progress is None and self._ocr_outcome is None:
            return  # already drained; closeEvent calls this directly
        if self._ocr_progress is not None:
            self._ocr_progress.close()
            self._ocr_progress.deleteLater()
            self._ocr_progress = None
        outcome = self._ocr_outcome
        self._ocr_outcome = None
        # deleteLater() would never run: the worker's thread is already finished.
        self._ocr_worker = None
        if self._ocr_thread is not None:
            self._ocr_thread.deleteLater()
            self._ocr_thread = None
        elapsed = (
            time.perf_counter() - self._ocr_started_at
            if self._ocr_started_at is not None
            else 0.0
        )
        self._ocr_started_at = None
        self._ocr_watchdog.stop()
        if outcome is None:
            diagnostics.event(
                "ocr-cancelled", option=self._ocr_option_label, elapsed_s=f"{elapsed:.2f}"
            )
        else:
            kind, payload = outcome
            if kind == "failed":
                diagnostics.error(
                    "ocr-failed",
                    option=self._ocr_option_label,
                    elapsed_s=f"{elapsed:.2f}",
                    message=payload,
                )
            else:
                diagnostics.event(
                    "ocr-finish",
                    option=self._ocr_option_label,
                    elapsed_s=f"{elapsed:.2f}",
                    characters=len(payload),
                    end_time=datetime.now().isoformat(timespec="milliseconds"),
                )
        if self._ocr_suppress_feedback:
            return
        if outcome is None:
            self.status_label.setText(self.tr("OCR canceled"))
            return
        kind, payload = outcome
        if kind == "failed":
            self.status_label.setText(self.tr("OCR failed"))
            self._show_error(payload)
            return
        self._present_ocr_result(payload)

    def _prewarm_default(self) -> bool:
        """The start-up pre-warm is off on Windows: the first OCR must not race it."""

        return not _running_on_windows()

    def _ocr_variant_name(self, options) -> str:
        if options.backend not in (
            ocr_rapidocr.BACKEND_ID,
            "rapidocr_structure",
            "rapidocr_structure_html",
        ):
            return options.backend
        models = options.rapidocr_models or ocr_rapidocr.model_set_for_profile(
            options.rapidocr_speed
        )
        kind = "tables" if options.backend != ocr_rapidocr.BACKEND_ID else "text"
        return f"{kind}/{models}"

    def _log_ocr_heartbeat(self) -> None:
        if self._ocr_started_at is None:
            return
        diagnostics.event(
            "ocr-heartbeat",
            option=self._ocr_option_label,
            elapsed_s=f"{time.perf_counter() - self._ocr_started_at:.1f}",
        )

    def _resume_diagnostics(self) -> None:
        if not self._setting_bool("diagnostics/active", False):
            return
        stored = str(self._settings.value("diagnostics/path", "") or "")
        if not stored:
            return
        try:
            diagnostics.start(
                stored,
                version=QGuiApplication.applicationVersion() or "unknown",
                archive=False,
                extra={"resumed": "true"},
            )
        except OSError:
            self._settings.setValue("diagnostics/active", False)

    def start_logging(self) -> None:
        from PyQt6.QtWidgets import QFileDialog

        suggested = diagnostics.log_directory() / time.strftime(
            "ksnip-pyqt6-%Y%m%d-%H%M%S.log"
        )
        path, _selected = QFileDialog.getSaveFileName(
            self,
            self.tr("Save diagnostic log"),
            str(suggested),
            self.tr("Log files (*.log);;All files (*)"),
        )
        if not path:
            return
        try:
            saved = diagnostics.start(
                path,
                version=QGuiApplication.applicationVersion() or "unknown",
                extra={
                    "ocr_backend": str(self._settings.value("ocr/backend", "")),
                    "ocr_prewarm": str(
                        self._setting_bool("ocr/prewarm", self._prewarm_default())
                    ),
                    "ocr_speed": str(
                        self._settings.value(
                            "ocr/rapidocr_speed", ocr_rapidocr.DEFAULT_PROFILE
                        )
                    ),
                    "ocr_language": str(
                        self._settings.value(
                            "ocr/rapidocr_language", ocr_rapidocr.DEFAULT_FAMILY
                        )
                    ),
                },
            )
        except OSError as error:
            self._show_error(str(error))
            return
        self._settings.setValue("diagnostics/active", True)
        self._settings.setValue("diagnostics/path", str(saved))
        self._sync_diagnostics_actions()
        self.status_label.setText(self.tr("Logging to %1").replace("%1", str(saved)))

    def stop_logging(self) -> None:
        diagnostics.event("logging-stopped-by-user")
        diagnostics.stop()
        self._settings.setValue("diagnostics/active", False)
        self._sync_diagnostics_actions()
        self.status_label.setText(self.tr("Logging stopped"))

    def open_log_folder(self) -> None:
        folder = (
            diagnostics.log_path().parent
            if diagnostics.log_path()
            else diagnostics.log_directory()
        )
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _sync_diagnostics_actions(self) -> None:
        self.stop_log_action.setEnabled(diagnostics.is_active())

    def _present_ocr_result(self, text: str) -> None:
        if self._setting_bool("ocr/copy_to_clipboard", False) and text:
            QGuiApplication.clipboard().setText(text)
        dialog = OcrResultDialog(text, self)
        dialog.exec()
        self.status_label.setText(self.tr("OCR finished"))

    def _set_rotate_watermark(self, checked: bool) -> None:
        self._settings.setValue("watermark/rotate", checked)

    def close_tab(self, index: int) -> None:
        if index < 0:
            return
        page = self.tabs.widget(index)
        canvas = self._canvas_from_tab_widget(page)
        if canvas is not None and not self._confirm_discard_canvas(canvas):
            return
        self.tabs.removeTab(index)
        # removeTab only detaches the page; Qt keeps it parented to the internal
        # QStackedWidget, so without this the canvas and its image leak per close.
        if page is not None:
            page.deleteLater()
        if self.tabs.count() == 0:
            self.status_label.setText(self.tr("Ready"))
        self._update_actions()
        self._update_property_toolbar_for_tool()

    def _build_tab_context_menu(self) -> None:
        self.tab_context_menu = QMenu(self)
        self.tab_context_menu.addAction(self._ctx_close)
        self.tab_context_menu.addAction(self._ctx_close_others)
        self.tab_context_menu.addAction(self._ctx_close_all)
        self.tab_context_menu.addAction(self._ctx_close_left)
        self.tab_context_menu.addAction(self._ctx_close_right)
        self.tab_context_menu.addSeparator()
        self.tab_context_menu.addAction(self._ctx_save)
        self.tab_context_menu.addAction(self._ctx_save_as)
        self.tab_context_menu.addAction(self._ctx_save_all)
        self.tab_context_menu.addSeparator()
        self.tab_context_menu.addAction(self._ctx_rename)
        self.tab_context_menu.addAction(self._ctx_open_dir)
        self.tab_context_menu.addAction(self._ctx_copy)
        self.tab_context_menu.addAction(self._ctx_copy_path)
        self.tab_context_menu.addAction(self._ctx_delete)
        self.tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._show_tab_context_menu)

    def _show_tab_context_menu(self, position: QPoint) -> None:
        tab_bar = self.tabs.tabBar()
        index = tab_bar.tabAt(position)
        if index < 0:
            return
        self._context_tab_index = index
        self._update_tab_context_actions(index)
        self.tab_context_menu.popup(tab_bar.mapToGlobal(position))

    def _update_tab_context_actions(self, index: int) -> None:
        canvas = self._canvas_from_tab_widget(self.tabs.widget(index))
        has_image = canvas is not None and canvas.has_image()
        has_path = canvas is not None and bool(canvas.state.path)
        self._ctx_save.setEnabled(has_image)
        self._ctx_save_as.setEnabled(has_image)
        self._ctx_save_all.setEnabled(
            any(
                (c := self._canvas_from_tab_widget(self.tabs.widget(i))) is not None
                and c.has_image()
                for i in range(self.tabs.count())
            )
        )
        self._ctx_rename.setEnabled(has_image)
        self._ctx_open_dir.setEnabled(has_path)
        self._ctx_copy.setEnabled(has_image)
        self._ctx_copy_path.setEnabled(has_path)
        self._ctx_delete.setEnabled(has_path)
        self._ctx_close_others.setEnabled(self.tabs.count() > 1)
        self._ctx_close_left.setEnabled(index > 0)
        self._ctx_close_right.setEnabled(index < self.tabs.count() - 1)
        self._ctx_close_all.setEnabled(self.tabs.count() > 0)

    def _tab_ctx_close(self) -> None:
        if self._context_tab_index >= 0:
            self.close_tab(self._context_tab_index)

    def _tab_ctx_close_others(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        for i in range(self.tabs.count() - 1, -1, -1):
            if i != index:
                self.close_tab(i)

    def _tab_ctx_close_all(self) -> None:
        while self.tabs.count() > 0:
            self.close_tab(0)

    def _tab_ctx_close_left(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        for i in range(index - 1, -1, -1):
            self.close_tab(i)

    def _tab_ctx_close_right(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        while self.tabs.count() > index + 1:
            self.close_tab(index + 1)

    def _tab_ctx_save(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        self.tabs.setCurrentIndex(index)
        self.save_image()

    def _tab_ctx_save_as(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        self.tabs.setCurrentIndex(index)
        self.save_image_as()

    def _tab_ctx_rename(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        self.tabs.setCurrentIndex(index)
        self.rename_current_image()

    def _tab_ctx_open_dir(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        self.tabs.setCurrentIndex(index)
        self.open_image_directory()

    def _tab_ctx_copy(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        self.tabs.setCurrentIndex(index)
        self.copy_image()

    def _tab_ctx_copy_path(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        self.tabs.setCurrentIndex(index)
        self.copy_image_path()

    def _tab_ctx_delete(self) -> None:
        index = self._context_tab_index
        if index < 0:
            return
        self.tabs.setCurrentIndex(index)
        self.delete_current_image_file()

    def _sync_tab_title(self) -> None:
        canvas = self.current_canvas()
        if canvas is None:
            self._update_window_title()
            return
        index = self.tabs.currentIndex()
        name = Path(canvas.state.path).name if canvas.state.path else self.tabs.tabText(index).replace(" *", "") or "Untitled"
        suffix = " *" if canvas.state.dirty else ""
        self.tabs.setTabText(index, f"{name}{suffix}")
        self._update_window_title()

    def _update_window_title(self) -> None:
        canvas = self.current_canvas()
        title = "ksnip"
        if canvas is not None and canvas.state.path:
            title += f" [{canvas.state.path}]"
        if canvas is not None and canvas.state.dirty:
            title = f"*{title} - Unsaved"
        self.setWindowTitle(title)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            canvas = self.current_canvas()
            if canvas is not None and canvas.finish_inline_text_edit():
                event.accept()
                return
        super().keyPressEvent(event)

    def _apply_editor_visibility(self, has_image: bool) -> None:
        if has_image == self._editor_visible:
            return
        self._editor_visible = has_image
        self.tabs.setVisible(has_image)
        self.statusBar().setVisible(has_image)
        if has_image:
            self._set_docks_collapsed(self._docks_collapsed)
            self.controls_toolbar.setVisible(self._setting_bool("editor/show_controls_widget", False))
        else:
            self.left_toolbar.setVisible(False)
            self.properties_toolbar.setVisible(False)
            self.controls_toolbar.setVisible(False)
            delay = max(0, self._setting_int("application/resize_delay_ms", 10))
            QTimer.singleShot(delay, self._collapse_to_empty)

    def _collapse_to_empty(self) -> None:
        if self._editor_visible:
            return
        # Always return to the compact toolbar-only window, even when the editor
        # was maximized or full-screen. Skipping that case left a large blank
        # area below the toolbar, which looked like the mini window had dropped
        # a bottom panel.
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        self.resize(self.sizeHint())
        # showNormal() is asynchronous on some window managers; re-apply the
        # compact size once the normal state has been processed.
        QTimer.singleShot(0, self._resize_empty_now)

    def _resize_empty_now(self) -> None:
        if not self._editor_visible and not (self.isMaximized() or self.isFullScreen()):
            self.resize(self.sizeHint())

    def _update_actions(self) -> None:
        canvas = self.current_canvas()
        has_image = canvas is not None and canvas.has_image()
        self._apply_editor_visibility(has_image)
        has_selected_item = canvas is not None and canvas.has_selected_item()
        can_edit_text = canvas is not None and canvas.selected_item_kind() in (
            Tool.TEXT,
            Tool.TEXT_POINTER,
            Tool.TEXT_ARROW,
            Tool.CALLOUT,
        )
        self.save_action.setEnabled(has_image)
        self.save_as_action.setEnabled(has_image)
        self.export_svg_action.setEnabled(has_image)
        self.save_all_action.setEnabled(
            any(
                (tab_canvas := self._canvas_from_tab_widget(self.tabs.widget(index))) is not None
                and tab_canvas.has_image()
                for index in range(self.tabs.count())
            )
        )
        self.print_action.setEnabled(has_image)
        self.print_preview_action.setEnabled(has_image)
        self.copy_action.setEnabled(has_image)
        self.copy_data_uri_action.setEnabled(has_image)
        has_path = canvas is not None and bool(canvas.state.path)
        self.copy_path_action.setEnabled(has_path)
        self.rename_action.setEnabled(has_image)
        self.delete_image_action.setEnabled(has_path)
        self.open_directory_action.setEnabled(has_path)
        self.copy_item_action.setEnabled(has_selected_item)
        self.paste_action.setEnabled(True)
        clipboard_mime_data = QGuiApplication.clipboard().mimeData()
        self.paste_embedded_action.setEnabled(
            has_image and clipboard_mime_data is not None and clipboard_mime_data.hasImage()
        )
        self.paste_item_action.setEnabled(has_image)
        self.undo_action.setEnabled(canvas is not None and canvas.can_undo())
        self.redo_action.setEnabled(canvas is not None and canvas.can_redo())
        self.pin_action.setEnabled(has_image)
        self.add_watermark_action.setEnabled(has_image)
        self.upload_action.setEnabled(has_image)
        enabled = has_image and self._setting_bool("ocr/enabled", True)
        self.ocr_action.setEnabled(enabled)
        self.ocr_text_large_action.setEnabled(enabled)
        self.ocr_structure_action.setEnabled(enabled)
        self.ocr_tables_large_action.setEnabled(enabled)
        self.new_capture_last_rect_action.setEnabled(has_last_rectangular_area())
        self.delete_action.setEnabled(has_selected_item)
        self.duplicate_action.setEnabled(has_selected_item)
        self.edit_text_action.setEnabled(can_edit_text)
        self.bring_to_front_action.setEnabled(canvas is not None and canvas.can_bring_selected_item_to_front())
        self.bring_forward_action.setEnabled(canvas is not None and canvas.can_bring_selected_item_forward())
        self.send_backward_action.setEnabled(canvas is not None and canvas.can_send_selected_item_backward())
        self.send_to_back_action.setEnabled(canvas is not None and canvas.can_send_selected_item_to_back())
        self.in_front_of_action.setEnabled(has_selected_item)
        self.behind_object_action.setEnabled(has_selected_item)
        self.reverse_order_action.setEnabled(canvas is not None and canvas.can_reverse_selected_items())
        selection_count = canvas.selected_item_count() if canvas is not None else 0
        if selection_count != self._reported_selection_count:
            self._reported_selection_count = selection_count
            if selection_count >= 2:
                self.status_label.setText(
                    self.tr("%1 elements selected").replace("%1", str(selection_count))
                )
        self.rotate_action.setEnabled(has_image)
        self.mirror_horizontal_action.setEnabled(has_image)
        self.mirror_vertical_action.setEnabled(has_image)
        self.scale_action.setEnabled(has_image)
        self.crop_action.setEnabled(has_image)
        self.cut_action.setEnabled(has_image)
        self.grayscale_action.setEnabled(has_image)
        self.invert_color_action.setEnabled(has_image)
        self.border_effect_action.setEnabled(has_image)
        self.no_effect_action.setEnabled(has_image)
        self.drop_shadow_effect_action.setEnabled(has_image)
        if canvas is not None:
            effect_actions = {
                "none": self.no_effect_action,
                "drop_shadow": self.drop_shadow_effect_action,
                "grayscale": self.grayscale_action,
                "invert": self.invert_color_action,
                "border": self.border_effect_action,
            }
            effect_actions[canvas.image_effect()].setChecked(True)
        self._sync_bottom_effect_button()
        self.modify_canvas_action.setEnabled(has_image)
        self.bottom_effect_button.setEnabled(has_image)
        self.close_tab_action.setEnabled(canvas is not None)
        self.recent_images_menu.setEnabled(bool(self._recent_image_paths))
        self.zoom_spinbox.setEnabled(has_image)
        self.zoom_in_action.setEnabled(has_image)
        self.zoom_out_action.setEnabled(has_image)
        self.zoom_reset_action.setEnabled(has_image)
        self.zoom_in_button.setEnabled(has_image)
        self.zoom_out_button.setEnabled(has_image)
        self.zoom_reset_button.setEnabled(has_image)
        self.zoom_fit_button.setEnabled(has_image)

    def _handle_current_tab_changed(self, index: int) -> None:
        del index
        self._update_window_title()
        self._update_actions()
        self._sync_item_controls()
        canvas = self.current_canvas()
        if canvas is not None:
            self._sync_zoom_controls(canvas.zoom_percent())

    def _open_image_path(self, path: str) -> bool:
        if Path(path).suffix.lower() == ".ksnip":
            return self._open_project_path(path)
        image = QImage(path)
        if image.isNull():
            self._remove_recent_image_path(path)
            self._show_error(f"Unable to open image: {path}")
            return False
        title = Path(path).name
        canvas = self.current_canvas()
        if canvas is None or canvas.has_image():
            canvas = self.new_tab()
        canvas.set_image(image, path)
        diagnostics.event(
            "image-open",
            path=str(path),
            size=f"{image.width()}x{image.height()}",
        )
        self._store_recent_image_path(path)
        self.tabs.setTabText(self.tabs.currentIndex(), title)
        self._update_window_title()
        self.status_label.setText(self.tr("Opened %1").replace("%1", title))
        self._update_actions()
        self._schedule_resize_to_content()
        return True

    def _open_project_path(self, path: str) -> bool:
        try:
            image, metadata = load_project(path)
        except (OSError, ValueError) as error:
            self._remove_recent_image_path(path)
            self._show_error(self.tr("Unable to open Ksnip project: %1").replace("%1", str(error)))
            return False
        canvas = self.current_canvas()
        if canvas is None or canvas.has_image():
            canvas = self.new_tab()
        try:
            canvas.restore_project(image, metadata, path)
            canvas.set_number_badge_padding(
                self._setting_int("editor/number_badge_padding", 2), force=True
            )
        except (TypeError, ValueError, KeyError) as error:
            self._show_error(self.tr("Unable to restore Ksnip project: %1").replace("%1", str(error)))
            return False
        title = Path(path).name
        self._store_recent_image_path(path)
        self.tabs.setTabText(self.tabs.currentIndex(), title)
        self._update_window_title()
        self._update_actions()
        self._sync_bottom_effect_button()
        self._schedule_resize_to_content()
        self.status_label.setText(self.tr("Opened %1").replace("%1", title))
        return True

    def _open_image_data(self, data: bytes, title: str = "stdin") -> bool:
        image = QImage.fromData(data)
        if image.isNull():
            self._show_error(self.tr("Unable to open image data."))
            return False
        canvas = self.current_canvas()
        if canvas is None or canvas.has_image():
            canvas = self.new_tab()
        canvas.set_image(image, dirty=True)
        self.tabs.setTabText(self.tabs.currentIndex(), title)
        self._update_window_title()
        self.status_label.setText(self.tr("Opened image from standard input"))
        self._update_actions()
        self._schedule_resize_to_content()
        return True

    def _schedule_resize_to_content(self) -> None:
        if self._setting_bool("application/remember_capture_geometry", False):
            geom = self._settings.value("window/capture_geometry")
            if geom is not None:
                if isinstance(geom, str):
                    geom = QByteArray.fromHex(geom.encode("utf-8"))
                if isinstance(geom, QByteArray) and not geom.isEmpty():
                    self.restoreGeometry(geom)
                    self._first_image_window_adjusted = True
                    return
        mode = str(self._settings.value("application/first_image_window_mode", "maximize"))
        if mode == "maximize":
            if self._first_image_window_adjusted:
                return
            self._first_image_window_adjusted = True
            delay = max(0, self._setting_int("application/resize_delay_ms", 10))
            QTimer.singleShot(delay, self.showMaximized)
            return
        delay = max(0, self._setting_int("application/resize_delay_ms", 10))
        QTimer.singleShot(delay, self._resize_window_to_content)

    def _resize_window_to_content(self) -> None:
        canvas = self.current_canvas()
        screen = QGuiApplication.primaryScreen()
        if canvas is None or not canvas.has_image() or screen is None:
            return
        image_size = canvas.image().size()
        available = screen.availableGeometry().size()
        side_width = self.left_toolbar.sizeHint().width() if self.left_toolbar.isVisible() else 0
        toolbar_height = sum(
            toolbar.sizeHint().height()
            for toolbar in (self.main_toolbar, self.properties_toolbar)
            if toolbar.isVisible()
        )
        chrome_width = side_width + 48
        chrome_height = self.menuBar().sizeHint().height() + toolbar_height + self.statusBar().sizeHint().height() + 96
        max_width = max(480, int(available.width() * 0.95))
        max_height = max(320, int(available.height() * 0.95))
        controls_width = max(self.main_toolbar.sizeHint().width(), self.properties_toolbar.sizeHint().width()) + side_width + 48
        controls_height = self.menuBar().sizeHint().height() + toolbar_height + self.statusBar().sizeHint().height() + 240
        desired_width = min(max(760, controls_width, image_size.width() + chrome_width), max_width)
        desired_height = min(max(520, controls_height, image_size.height() + chrome_height), max_height)
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        self.resize(desired_width, desired_height)

    def open_recent_image(self, path: str) -> None:
        if not Path(path).exists():
            self._remove_recent_image_path(path)
            self._show_error(f"Recent image no longer exists: {path}")
            return
        self._open_image_path(path)

    def clear_recent_images(self) -> None:
        self._recent_image_paths.clear()
        self._settings.remove("recent_images")
        self._update_actions()

    def _populate_recent_images_menu(self) -> None:
        self.recent_images_menu.clear()
        for index, path in enumerate(self._recent_image_paths[: self.MAX_RECENT_IMAGES], start=1):
            action = QAction(path, self.recent_images_menu)
            if index < 10:
                action.setShortcut(f"Ctrl+{index}")
            action.triggered.connect(lambda checked=False, selected_path=path: self.open_recent_image(selected_path))
            self.recent_images_menu.addAction(action)
        if self._recent_image_paths:
            self.recent_images_menu.addSeparator()
            self.recent_images_menu.addAction(self.clear_recent_images_action)
        self.recent_images_menu.setEnabled(bool(self._recent_image_paths))

    def _store_recent_image_path(self, path: str) -> None:
        resolved = str(Path(path).expanduser())
        self._recent_image_paths = [item for item in self._recent_image_paths if item != resolved]
        self._recent_image_paths.insert(0, resolved)
        self._recent_image_paths = self._recent_image_paths[: self.MAX_RECENT_IMAGES]
        self._settings.setValue("recent_images/paths", self._recent_image_paths)
        parent = str(Path(resolved).parent)
        self._settings.setValue("paths/last_directory", parent)
        self._settings.setValue("paths/last_image_dir", parent)
        self._settings.setValue("paths/last_opened_image_dir", parent)
        self._update_actions()

    def _remove_recent_image_path(self, path: str) -> None:
        resolved = str(Path(path).expanduser())
        if resolved not in self._recent_image_paths:
            return
        self._recent_image_paths = [item for item in self._recent_image_paths if item != resolved]
        self._settings.setValue("recent_images/paths", self._recent_image_paths)
        self._update_actions()

    def _load_recent_image_paths(self) -> list[str]:
        raw_paths = self._settings.value("recent_images/paths", [])
        if isinstance(raw_paths, str):
            return [raw_paths] if raw_paths else []
        if isinstance(raw_paths, (list, tuple)):
            return [str(path) for path in raw_paths if path]
        return []

    def _default_open_directory(self) -> str:
        if self._setting_bool("open/remember_last_directory", True):
            # last_opened_image_dir is the directory of the last image opened
            # or saved. last_directory and last_image_dir remain as fallbacks
            # for settings written by previous versions.
            for key in ("paths/last_opened_image_dir", "paths/last_directory", "paths/last_image_dir"):
                configured = self._settings.value(key, "")
                if isinstance(configured, str) and configured and Path(configured).is_dir():
                    return configured
        return self._capture_save_directory()

    def _capture_save_directory(self) -> str:
        configured = str(
            self._settings.value(
                "saver/location",
                str(Path.home() / "Pictures" / "$Y$M$D-$T.png"),
            )
        ).strip()
        if not configured:
            return str(Path.home())
        now = datetime.now()
        for token, value in {
            "$Y": now.strftime("%Y"),
            "$M": now.strftime("%m"),
            "$D": now.strftime("%d"),
            "$h": now.strftime("%H"),
            "$m": now.strftime("%M"),
            "$s": now.strftime("%S"),
            "$T": now.strftime("%H%M%S"),
        }.items():
            configured = configured.replace(token, value)
        configured = re.sub(r"#+", "1", configured)
        path = Path(configured).expanduser()
        directory = path if configured.endswith(("/", "\\")) or path.is_dir() else path.parent
        return str(directory)

    def _default_image_directory(self) -> str:
        if not self._setting_bool("saver/remember_directory", True):
            return self._capture_save_directory()
        configured = self._settings.value("paths/last_image_dir", "")
        if isinstance(configured, str) and configured:
            return configured
        return self._capture_save_directory()

    def _current_settings_data(self) -> SettingsData:
        return SettingsData(
            tool=self._current_tool(),
            pen_width=self.stroke_width.value(),
            font_family=self.font_family.currentFont().family(),
            font_point_size=self.font_size.value(),
            fill_mode=self._current_fill_mode_value(),
            opacity_percent=self.opacity.value(),
            bold=self.bold.isChecked(),
            italic=self.italic.isChecked(),
            number_tool_seed_updates_all=self._setting_bool("editor/number_seed_updates_all", False),
            number_badge_padding=self._setting_int("editor/number_badge_padding", 2),
            switch_to_select_after_drawing=self._setting_bool("editor/switch_to_select_after_drawing", False),
            illustrator_style_grab=self._setting_bool("editor/illustrator_style_grab", True),
            select_item_after_drawing=self._setting_bool("editor/select_item_after_drawing", True),
            remember_annotation_tool=self._setting_bool("editor/remember_tool", False),
            show_controls_widget=self._setting_bool("editor/show_controls_widget", False),
            rotate_watermark=self.rotate_watermark_action.isChecked(),
            capture_delay_seconds=self._setting_int("capture/delay_seconds", 0),
            capture_implicit_delay_ms=self._setting_int("capture/implicit_delay_ms", 200),
            capture_include_cursor=self._setting_bool("capture/include_cursor", False),
            show_magnifying_glass=self._setting_bool("capture/magnifying_glass", True),
            force_generic_wayland=self._setting_bool("capture/force_generic_wayland", False),
            scale_generic_wayland=self._setting_bool("capture/scale_generic_wayland", False),
            hide_main_window_during_capture=self._setting_bool("capture/hide_main_window", True),
            show_main_window_after_capture=self._setting_bool("capture/show_main_window_after_capture", True),
            auto_copy_new_captures=self._setting_bool("capture/auto_copy_new_captures", False),
            application_remember_position=self._setting_bool("application/remember_position", True),
            application_remember_capture_geometry=self._setting_bool("application/remember_capture_geometry", False),
            application_auto_hide_tabs=self._setting_bool("application/auto_hide_tabs", False),
            application_capture_on_startup=self._setting_bool("application/capture_on_startup", False),
            application_auto_hide_docks=self._setting_bool("application/auto_hide_docks", False),
            application_first_image_window_mode=str(
                self._settings.value("application/first_image_window_mode", "maximize")
            ),
            application_single_instance=self._setting_bool("application/single_instance", True),
            application_resize_delay_ms=self._setting_int("application/resize_delay_ms", 10),
            application_language=str(self._settings.value("application/language", "")),
            saver_prompt_discard=self._setting_bool("saver/prompt_discard", True),
            saver_remember_directory=self._setting_bool("saver/remember_directory", True),
            open_remember_directory=self._setting_bool("open/remember_last_directory", True),
            open_default_filter=str(self._settings.value("open/default_filter", "image")),
            saver_quality_enabled=self._setting_bool("saver/quality_enabled", False),
            saver_quality_factor=self._setting_int("saver/quality_factor", 50),
            saver_auto_save=self._setting_bool("saver/auto_save", False),
            saver_location=str(self._settings.value("saver/location", str(Path.home() / "Pictures" / "$Y$M$D-$T.png"))),
            saver_overwrite=self._setting_bool("saver/overwrite", False),
            saver_default_format=str(self._settings.value("saver/default_format", "png")),
            saver_project_companion_format=str(self._settings.value("saver/project_companion_format", "png")),
            use_tray_icon=self._setting_bool("tray/use", True),
            minimize_to_tray=self._setting_bool("tray/minimize", True),
            close_to_tray=self._setting_bool("tray/close", True),
            start_minimized_to_tray=self._setting_bool("tray/start_minimized", False),
            tray_notifications=self._setting_bool("tray/notifications", True),
            tray_default_action=str(self._settings.value("tray/default_action", "show")),
            tray_default_capture_mode=str(self._settings.value("tray/default_capture_mode", "rect")),
            shortcuts_enabled=self._setting_bool("shortcuts/enabled", True),
            shortcuts={key: sequence.toString(QKeySequence.SequenceFormat.NativeText) for key, sequence in self._current_shortcuts().items()},
            upload_confirm_before_uploading=self._setting_bool("upload/confirm", False),
            upload_script_path=str(self._settings.value("upload/script_path", "")),
            upload_copy_output=self._setting_bool("upload/copy_output", False),
            upload_output_filter=str(self._settings.value("upload/output_filter", "")),
            upload_stop_on_stderr=self._setting_bool("upload/stop_on_stderr", False),
            ocr_enabled=self._setting_bool("ocr/enabled", True),
            ocr_prewarm=self._setting_bool("ocr/prewarm", self._prewarm_default()),
            ocr_rapidocr_speed=str(
                self._settings.value("ocr/rapidocr_speed", ocr_rapidocr.DEFAULT_PROFILE)
            ),
            ocr_backend=str(self._settings.value("ocr/backend", _default_ocr_backend())),
            ocr_language=str(self._settings.value("ocr/language", "english")),
            ocr_rapidocr_language=str(
                self._settings.value("ocr/rapidocr_language", ocr_rapidocr.DEFAULT_FAMILY)
            ),
            ocr_copy_to_clipboard=self._setting_bool("ocr/copy_to_clipboard", False),
            ocr_script_path=str(self._settings.value("ocr/script_path", "")),
            ocr_structure_formulas=self._setting_bool("ocr/structure_formulas", False),
            spellcheck_scheme=[
                (
                    name,
                    fill.name(QColor.NameFormat.HexRgb),
                    underline.name(QColor.NameFormat.HexRgb),
                )
                for name, fill, underline in load_spellcheck_scheme(self._settings)
            ],
        )

    def _current_tool(self) -> Tool:
        for tool, action in (
            (Tool.SELECT, self.select_action),
            (Tool.PEN, self.pen_action),
            (Tool.MARKER_PEN, self.marker_pen_action),
            (Tool.LINE, self.line_action),
            (Tool.ARROW, self.arrow_action),
            (Tool.DOUBLE_ARROW, self.double_arrow_action),
            (Tool.RECT, self.rect_action),
            (Tool.ELLIPSE, self.ellipse_action),
            (Tool.CALLOUT, self.callout_action),
            (Tool.MARKER_RECT, self.marker_rect_action),
            (Tool.MARKER_ELLIPSE, self.marker_ellipse_action),
            (Tool.TEXT, self.text_action),
            (Tool.TEXT_POINTER, self.text_pointer_action),
            (Tool.TEXT_ARROW, self.text_arrow_action),
            (Tool.NUMBER, self.number_action),
            (Tool.NUMBER_POINTER, self.number_pointer_action),
            (Tool.NUMBER_ARROW, self.number_arrow_action),
            (Tool.BLUR, self.blur_action),
            (Tool.PIXELATE, self.pixelate_action),
            (Tool.STICKER, self.sticker_action),
            (Tool.CROP, self.crop_action),
        ):
            if action.isChecked():
                return tool
        return Tool.SELECT

    def _apply_settings_data(self, data: SettingsData) -> None:
        self._settings.setValue("editor/tool", data.tool.value)
        self._settings.setValue("editor/pen_width", data.pen_width)
        self._settings.setValue("editor/font_family", data.font_family)
        self._settings.setValue("editor/font_point_size", data.font_point_size)
        self._settings.setValue("editor/fill_mode", data.fill_mode.value)
        self._settings.setValue("editor/opacity_percent", data.opacity_percent)
        self._settings.setValue("editor/bold", data.bold)
        self._settings.setValue("editor/italic", data.italic)
        self._settings.setValue("editor/number_seed_updates_all", data.number_tool_seed_updates_all)
        self._settings.setValue("editor/number_badge_padding", data.number_badge_padding)
        self._settings.setValue("editor/switch_to_select_after_drawing", data.switch_to_select_after_drawing)
        self._settings.setValue("editor/select_item_after_drawing", data.select_item_after_drawing)
        self._settings.setValue("editor/illustrator_style_grab", data.illustrator_style_grab)
        self._settings.setValue("editor/remember_tool", data.remember_annotation_tool)
        self._settings.setValue("editor/show_controls_widget", data.show_controls_widget)
        self.controls_toolbar.setVisible(data.show_controls_widget)
        self._settings.setValue("watermark/rotate", data.rotate_watermark)
        self._settings.setValue("capture/delay_seconds", data.capture_delay_seconds)
        self._settings.setValue("capture/implicit_delay_ms", data.capture_implicit_delay_ms)
        self._settings.setValue("capture/include_cursor", data.capture_include_cursor)
        self.capture_cursor_action.blockSignals(True)
        self.capture_cursor_action.setChecked(data.capture_include_cursor)
        self.capture_cursor_action.blockSignals(False)
        self.capture_cursor_toggle.blockSignals(True)
        self.capture_cursor_toggle.setChecked(data.capture_include_cursor)
        self.capture_cursor_toggle.blockSignals(False)
        self._sync_capture_cursor_toolbar()
        self._settings.setValue("capture/magnifying_glass", data.show_magnifying_glass)
        self._settings.setValue("capture/force_generic_wayland", data.force_generic_wayland)
        self._settings.setValue("capture/scale_generic_wayland", data.scale_generic_wayland)
        self._settings.setValue("capture/hide_main_window", data.hide_main_window_during_capture)
        self._settings.setValue("capture/show_main_window_after_capture", data.show_main_window_after_capture)
        self._settings.setValue("capture/auto_copy_new_captures", data.auto_copy_new_captures)
        self._settings.setValue("application/remember_position", data.application_remember_position)
        self._settings.setValue("application/remember_capture_geometry", data.application_remember_capture_geometry)
        self._settings.setValue("application/auto_hide_tabs", data.application_auto_hide_tabs)
        self._settings.setValue("application/capture_on_startup", data.application_capture_on_startup)
        self._settings.setValue("application/auto_hide_docks", data.application_auto_hide_docks)
        self._settings.setValue("application/first_image_window_mode", data.application_first_image_window_mode)
        self._settings.setValue("application/single_instance", data.application_single_instance)
        self._settings.setValue("application/resize_delay_ms", data.application_resize_delay_ms)
        self._settings.setValue("application/language", data.application_language)
        if not data.application_remember_position:
            self._settings.remove("window/geometry")
            self._settings.remove("window/position")
        if not data.application_remember_capture_geometry:
            self._settings.remove("window/capture_geometry")
        self.tabs.tabBar().setAutoHide(data.application_auto_hide_tabs)
        self._settings.setValue("saver/prompt_discard", data.saver_prompt_discard)
        self._settings.setValue("saver/remember_directory", data.saver_remember_directory)
        self._settings.setValue("open/remember_last_directory", data.open_remember_directory)
        self._settings.setValue("open/default_filter", data.open_default_filter)
        self._settings.setValue("saver/quality_enabled", data.saver_quality_enabled)
        self._settings.setValue("saver/quality_factor", data.saver_quality_factor)
        self._settings.setValue("saver/auto_save", data.saver_auto_save)
        self._settings.setValue("saver/location", data.saver_location)
        self._settings.setValue("saver/overwrite", data.saver_overwrite)
        self._settings.setValue("saver/default_format", data.saver_default_format)
        self._settings.setValue("saver/project_companion_format", data.saver_project_companion_format)
        self._settings.setValue("tray/use", data.use_tray_icon)
        self._settings.setValue("tray/minimize", data.minimize_to_tray)
        self._settings.setValue("tray/close", data.close_to_tray)
        self._settings.setValue("tray/start_minimized", data.start_minimized_to_tray)
        self._settings.setValue("tray/notifications", data.tray_notifications)
        self._settings.setValue("tray/default_action", data.tray_default_action)
        self._settings.setValue("tray/default_capture_mode", data.tray_default_capture_mode)
        self._settings.setValue("shortcuts/enabled", data.shortcuts_enabled)
        for key, value in data.shortcuts.items():
            self._settings.setValue(f"shortcuts/{key}", value)
        self._settings.setValue("upload/confirm", data.upload_confirm_before_uploading)
        self._settings.setValue("upload/script_path", data.upload_script_path)
        self._settings.setValue("upload/copy_output", data.upload_copy_output)
        self._settings.setValue("upload/output_filter", data.upload_output_filter)
        self._settings.setValue("upload/stop_on_stderr", data.upload_stop_on_stderr)
        previous_ocr_family = self._ocr_prewarm_family
        self._settings.setValue("ocr/enabled", data.ocr_enabled)
        self._settings.setValue("ocr/prewarm", data.ocr_prewarm)
        self._settings.setValue("ocr/backend", data.ocr_backend)
        self._settings.setValue("ocr/language", data.ocr_language)
        self._settings.setValue("ocr/rapidocr_language", data.ocr_rapidocr_language)
        self._settings.setValue("ocr/rapidocr_speed", data.ocr_rapidocr_speed)
        self._settings.setValue("ocr/copy_to_clipboard", data.ocr_copy_to_clipboard)
        self._settings.setValue("ocr/script_path", data.ocr_script_path)
        self._settings.setValue("ocr/structure_formulas", data.ocr_structure_formulas)
        save_spellcheck_scheme(
            [(name, QColor(fill), QColor(underline)) for name, fill, underline in data.spellcheck_scheme],
            self._settings,
        )
        # A new language family means a new engine: warm it in the background.
        if (
            data.ocr_prewarm
            and (
                data.ocr_rapidocr_language != previous_ocr_family
                or data.ocr_rapidocr_speed != self._ocr_prewarm_profile
            )
            and self._ocr_prewarm_family
        ):
            self._ocr_prewarm_done = False
            QTimer.singleShot(0, self._prewarm_ocr_engine)
        # Open editors keep their highlighter: apply the new scheme at once.
        refresh_spellcheck_surface()

        self.capture_delay_toolbar.blockSignals(True)
        self.capture_delay_toolbar.setValue(data.capture_delay_seconds)
        self.capture_delay_toolbar.blockSignals(False)

        self.stroke_width.blockSignals(True)
        self.stroke_width.setValue(data.pen_width)
        self.stroke_width.blockSignals(False)

        self.font_family.blockSignals(True)
        self.font_family.setCurrentFont(QFont(data.font_family))
        self.font_family.blockSignals(False)

        self.font_size.blockSignals(True)
        self.font_size.setValue(data.font_point_size)
        self.font_size.blockSignals(False)

        self.number_badge_padding.blockSignals(True)
        self.number_badge_padding.setValue(data.number_badge_padding)
        self.number_badge_padding.blockSignals(False)

        fill_mode_index = self.fill_mode.findData(data.fill_mode)
        if fill_mode_index >= 0:
            self.fill_mode.blockSignals(True)
            self.fill_mode.setCurrentIndex(fill_mode_index)
            self.fill_mode.blockSignals(False)
        self._sync_fill_mode_button()
        self._sync_auxiliary_property_controls()

        self.opacity.blockSignals(True)
        self.opacity.setValue(data.opacity_percent)
        self.opacity.blockSignals(False)

        self.bold.blockSignals(True)
        self.bold.setChecked(data.bold)
        self.bold.blockSignals(False)

        self.italic.blockSignals(True)
        self.italic.setChecked(data.italic)
        self.italic.blockSignals(False)
        self.underline_button.setChecked(self._setting_bool("editor/underline", False))
        self.shadow_state_button.setChecked(self._setting_bool("editor/shadow_enabled", True))
        self.scaling.setValue(self._setting_int("editor/scaling_percent", 100))
        self.arrow_head_size.setValue(self._setting_int("editor/number_arrow_head_size", 18))

        self.rotate_watermark_action.blockSignals(True)
        self.rotate_watermark_action.setChecked(data.rotate_watermark)
        self.rotate_watermark_action.blockSignals(False)

        self._apply_shortcuts_from_mapping(data.shortcuts)
        self.set_tool(data.tool)
        self._apply_defaults_to_canvases(data)
        self._apply_tray_settings()

    def _apply_defaults_to_canvases(self, data: SettingsData) -> None:
        sticker_paths = self._default_sticker_paths()
        for index in range(self.tabs.count()):
            canvas = self._canvas_from_tab_widget(self.tabs.widget(index))
            if canvas is None:
                continue
            canvas.set_pen_width(data.pen_width)
            canvas.set_text_color(self._stored_text_color_for_tool(data.tool))
            font = self._stored_font_for_tool(data.tool)
            canvas.set_font_family(font.family())
            canvas.set_font_point_size(font.pointSize())
            canvas.set_fill_mode(data.fill_mode)
            canvas.set_opacity(data.opacity_percent / 100.0)
            canvas.set_bold(font.bold())
            canvas.set_italic(font.italic())
            canvas.set_underline(font.underline())
            canvas.set_number_seed_updates_all(data.number_tool_seed_updates_all)
            canvas.set_number_badge_padding(data.number_badge_padding, force=True)
            canvas.set_switch_to_select_after_drawing(data.switch_to_select_after_drawing)
            canvas.set_select_item_after_drawing(data.select_item_after_drawing)
            canvas.set_illustrator_grab(data.illustrator_style_grab)
            canvas.set_shadow(self.shadow_state_button.isChecked())
            canvas.set_scaling(self.scaling.value() / 100.0)
            canvas.set_arrow_head_size(self.arrow_head_size.value())
            canvas.set_sticker_paths(sticker_paths)
            if sticker_paths and canvas.sticker_path() is None:
                canvas.set_sticker_path(sticker_paths[0])

    def _restore_ui_settings(self) -> None:
        if self._setting_bool("application/remember_position", True):
            position = self._settings.value("window/position")
            if position is not None and isinstance(position, str):
                parts = position.split(",")
                if len(parts) == 2:
                    try:
                        self._startup_position = QPoint(int(parts[0]), int(parts[1]))
                    except ValueError:
                        self._startup_position = None
        self.tabs.tabBar().setAutoHide(self._setting_bool("application/auto_hide_tabs", False))
        self._set_docks_collapsed(self._setting_bool("application/auto_hide_docks", False))

        self.stroke_width.setValue(self._setting_int("editor/pen_width", 3))
        self.font_size.setValue(self._setting_int("editor/font_point_size", 14))
        self.opacity.setValue(self._setting_int("editor/opacity_percent", 100))
        self.bold.setChecked(self._setting_bool("editor/bold", False))
        self.italic.setChecked(self._setting_bool("editor/italic", False))
        self.underline_button.setChecked(self._setting_bool("editor/underline", False))
        self.shadow_state_button.setChecked(self._setting_bool("editor/shadow_enabled", True))
        self.scaling.setValue(self._setting_int("editor/scaling_percent", 100))
        # Numbering belongs to each canvas/project. Older versions persisted the
        # last used value globally, causing every new capture to continue at 10,
        # 20, etc. Discard that legacy preference and start new canvases at 1.
        self._settings.remove("editor/number_seed")
        self.number_value.setValue(1)

        stored_font_family = self._settings.value("editor/font_family", "")
        if isinstance(stored_font_family, str) and stored_font_family:
            self.font_family.setCurrentFont(QFont(stored_font_family))

        stored_fill_mode = self._settings.value("editor/fill_mode", FillMode.BORDER_AND_FILL.value)
        legacy_map = {
            "stroke_only": FillMode.BORDER_AND_NO_FILL,
            "fill_only": FillMode.NO_BORDER_AND_FILL,
            "stroke_and_fill": FillMode.BORDER_AND_FILL,
        }
        if stored_fill_mode in legacy_map:
            fill_mode = legacy_map[stored_fill_mode]
        else:
            fill_mode = FillMode(stored_fill_mode) if stored_fill_mode in {mode.value for mode in FillMode} else FillMode.BORDER_AND_FILL
        fill_mode_index = self.fill_mode.findData(fill_mode)
        if fill_mode_index >= 0:
            self.fill_mode.setCurrentIndex(fill_mode_index)
        self._sync_fill_mode_button()
        self._sync_auxiliary_property_controls()

    def _apply_tray_settings(self) -> None:
        if self._tray_icon is None:
            return
        if self._setting_bool("tray/use", True):
            self._tray_icon.show()
        else:
            self._tray_icon.hide()

    def _apply_tool_selection_from_settings(self) -> None:
        if not self._setting_bool("editor/remember_tool", False):
            self.set_tool(Tool.PEN)
            return
        stored_tool = self._settings.value("editor/tool", Tool.PEN.value)
        try:
            tool = Tool(stored_tool)
        except ValueError:
            tool = Tool.PEN
        if tool == Tool.CUT:
            tool = Tool.SELECT
        self.set_tool(tool)

    def _shortcut_defaults(self) -> dict[str, QKeySequence]:
        return {
            "capture_rect": QKeySequence("Ctrl+Shift+R"),
            "capture_last_rect": QKeySequence("Ctrl+Shift+L"),
            "capture_full": QKeySequence("Ctrl+Shift+F"),
            "capture_current": QKeySequence("Ctrl+Shift+S"),
            "capture_active": QKeySequence("Ctrl+Shift+A"),
            "capture_under_cursor": QKeySequence("Ctrl+Shift+U"),
            "capture_portal": QKeySequence("Alt+Shift+T"),
            "open": QKeySequence(QKeySequence.StandardKey.Open),
            "save": QKeySequence(QKeySequence.StandardKey.Save),
            "paste": QKeySequence(QKeySequence.StandardKey.Paste),
            "pin": QKeySequence("Ctrl+Shift+P"),
            "watermark": QKeySequence("Shift+W"),
            "upload": QKeySequence("Ctrl+Shift+U"),
            "ocr": QKeySequence("Ctrl+Shift+T"),
        }

    def _shortcut_actions(self) -> dict[str, QAction]:
        return {
            "capture_rect": self.new_capture_rect_action,
            "capture_last_rect": self.new_capture_last_rect_action,
            "capture_full": self.new_capture_full_action,
            "capture_current": self.new_capture_current_action,
            "capture_active": self.new_capture_active_action,
            "capture_under_cursor": self.new_capture_under_cursor_action,
            "capture_portal": self.new_capture_portal_action,
            "open": self.open_action,
            "save": self.save_action,
            "paste": self.paste_action,
            "pin": self.pin_action,
            "watermark": self.add_watermark_action,
            "upload": self.upload_action,
            "ocr": self.ocr_action,
        }

    def _current_shortcuts(self) -> dict[str, QKeySequence]:
        return {key: action.shortcut() for key, action in self._shortcut_actions().items()}

    def _apply_shortcuts(self) -> None:
        mapping: dict[str, str] = {}
        for key, default_sequence in self._shortcut_defaults().items():
            stored = self._settings.value(f"shortcuts/{key}", default_sequence.toString(QKeySequence.SequenceFormat.NativeText))
            mapping[key] = str(stored) if stored is not None else ""
        self._apply_shortcuts_from_mapping(mapping)

    def _apply_shortcuts_from_mapping(self, mapping: dict[str, str]) -> None:
        defaults = self._shortcut_defaults()
        shortcuts_enabled = self._setting_bool("shortcuts/enabled", True)
        for key, action in self._shortcut_actions().items():
            value = mapping.get(key, defaults[key].toString(QKeySequence.SequenceFormat.NativeText))
            action.setShortcut(QKeySequence(value) if value and shortcuts_enabled else QKeySequence())
        self._refresh_shortcut_tooltips()

    def _refresh_shortcut_tooltips(self) -> None:
        for action in self.findChildren(QAction):
            base = action.property("ksnip_tooltip_base")
            if not isinstance(base, str) or not base:
                base = (action.toolTip() or action.text()).replace("&", "")
                action.setProperty("ksnip_tooltip_base", base)
            shortcut = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            action.setToolTip(f"{base} ({shortcut})" if shortcut else base)

        if hasattr(self, "capture_menu_button"):
            base = self.tr("New Screenshot")
            shortcut = self.new_capture_rect_action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            self.capture_menu_button.setToolTip(f"{base} ({shortcut})" if shortcut else base)

    def _save_ui_settings(self) -> None:
        if self._setting_bool("application/remember_position", True) and self._first_show_handled:
            pos = self.pos()
            if self._is_meaningful_position(pos):
                self._settings.setValue("window/position", f"{pos.x()},{pos.y()}")
        if self._setting_bool("application/remember_capture_geometry", False) and self._editor_visible:
            self._settings.setValue("window/capture_geometry", self.saveGeometry())
        self._settings.setValue("editor/pen_width", self.stroke_width.value())
        self._settings.setValue("editor/font_family", self.font_family.currentFont().family())
        self._settings.setValue("editor/font_point_size", self.font_size.value())
        self._settings.setValue("editor/opacity_percent", self.opacity.value())
        self._settings.setValue("editor/fill_mode", self._current_fill_mode_value().value)
        self._settings.setValue("editor/bold", self.bold.isChecked())
        self._settings.setValue("editor/italic", self.italic.isChecked())
        self._settings.setValue("editor/underline", self.underline_button.isChecked())
        self._settings.setValue("editor/shadow_enabled", self.shadow_state_button.isChecked())
        self._settings.setValue("editor/scaling_percent", self.scaling.value())
        self._settings.setValue("editor/number_arrow_head_size", self.arrow_head_size.value())

    def _should_minimize_to_tray(self) -> bool:
        return (
            self._tray_icon is not None
            and self._tray_icon.isVisible()
            and self._setting_bool("tray/use", True)
            and self._setting_bool("tray/minimize", True)
        )

    def _should_close_to_tray(self) -> bool:
        return (
            not self._allow_quit
            and self._tray_icon is not None
            and self._tray_icon.isVisible()
            and self._setting_bool("tray/use", True)
            and self._setting_bool("tray/close", True)
        )

    def _tray_capture_action(self) -> QAction:
        mode = str(self._settings.value("tray/default_capture_mode", "rect"))
        return {
            "rect": self.new_capture_rect_action,
            "last_rect": self.new_capture_last_rect_action,
            "full": self.new_capture_full_action,
            "current": self.new_capture_current_action,
            "active": self.new_capture_active_action,
            "under_cursor": self.new_capture_under_cursor_action,
            "portal": self.new_capture_portal_action,
        }.get(mode, self.new_capture_rect_action)

    def _trigger_tray_default_action(self) -> None:
        action = str(self._settings.value("tray/default_action", "show"))
        if action == "capture":
            self._tray_capture_action().trigger()
            return
        self.show_from_tray()

    def _handle_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Context:
            return
        # A double click must always restore the window. Windows sends Trigger and
        # then DoubleClick, so this also undoes the hide of the first event.
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._trigger_tray_default_action()
            return
        action = str(self._settings.value("tray/default_action", "show"))
        if action != "show":
            self._trigger_tray_default_action()
            return
        # With the Show action a single click toggles the window like the taskbar
        # button: hide it when it is already in front, restore it otherwise.
        if self.isVisible() and not self.isMinimized():
            self.hide_to_tray()
        else:
            self._trigger_tray_default_action()

    def close_other_pin_windows(self, current_window: PinWindow) -> None:
        for pin_window in list(self._pin_windows):
            if pin_window is not current_window:
                pin_window.close()

    def close_all_pin_windows(self) -> None:
        for pin_window in list(self._pin_windows):
            pin_window.close()

    def _forget_pin_window(self, window: PinWindow) -> None:
        self._pin_windows = [pin_window for pin_window in self._pin_windows if pin_window is not window]

    def _setting_int(self, key: str, default: int) -> int:
        value = self._settings.value(key, default)
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _setting_bool(self, key: str, default: bool) -> bool:
        value = self._settings.value(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)

    def _confirm_discard_canvas(self, canvas: AnnotationCanvas) -> bool:
        if not canvas.state.dirty or not self._setting_bool("saver/prompt_discard", True):
            return True
        reply = QMessageBox.question(
            self,
            self.tr("Unsaved changes"),
            self.tr("Close this tab and discard unsaved changes?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _confirm_close_all_tabs(self) -> bool:
        if not self._setting_bool("saver/prompt_discard", True):
            return True
        dirty_canvases = []
        for index in range(self.tabs.count()):
            canvas = self._canvas_from_tab_widget(self.tabs.widget(index))
            if canvas is not None and canvas.state.dirty:
                dirty_canvases.append(canvas)
        if not dirty_canvases:
            return True
        reply = QMessageBox.question(
            self,
            self.tr("Unsaved changes"),
            self.tr("Close ksnip PyQt6 and discard unsaved changes in open tabs?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _show_error(self, message: str) -> None:
        QMessageBox.critical(self, "ksnip PyQt6", message)

    def show_about(self) -> None:
        AboutDialog(self).exec()
