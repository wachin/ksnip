from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# On Windows, importing onnxruntime AFTER PyQt6 loads its native libraries crashes
# the process with an access violation (0xC0000005) inside onnxruntime's pybind
# module; it looked exactly like a hang (the window vanished without a traceback).
# Import it here, before the PyQt6 imports below, so the OCR worker only uses the
# already-loaded module.
if sys.platform == "win32":
    try:
        import onnxruntime  # noqa: F401
    except Exception:  # noqa: BLE001 - the OCR engine is optional
        pass

from PyQt6.QtCore import QLibraryInfo, QSettings, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from . import ocr_rapidocr
from .main_window import MainWindow
from .i18n import load_translation
from .linguistics import install_toolkit_translations, toolkit_available, toolkit_error
from .single_instance import SingleInstanceController
from .theme import THEME_SYSTEM, init_theme_manager, normalize_theme


def configure_qt_platform_theme() -> None:
    """Use qt6ct on Linux when its platform theme is available.

    The qt6ct plugin must live in the Qt plugin path of the Python process.
    Debian system PyQt6 satisfies that; a pip PyQt6 wheel may bundle a different
    Qt ABI and cannot load the distribution plugin.
    """

    if not sys.platform.startswith("linux"):
        return
    current = os.environ.get("QT_QPA_PLATFORMTHEME", "")
    if current and current not in {"qt5ct", "qt6ct"}:
        # Respect an explicit gtk3, kde, lxqt, etc. selection.
        return
    plugin_path = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
    if (plugin_path / "platformthemes" / "libqt6ct.so").exists():
        os.environ["QT_QPA_PLATFORMTHEME"] = "qt6ct"


def _non_negative_int(value: str) -> int:
    resolved = int(value)
    if resolved < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return resolved


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ksnip-pyqt6", description="Ksnip Screenshot Tool")
    parser.add_argument("image", nargs="?", help="Edit an existing image in ksnip")
    parser.add_argument("-e", "--edit", metavar="IMAGE", help="Edit an existing image in ksnip")
    capture_modes = parser.add_mutually_exclusive_group()
    capture_modes.add_argument("-r", "--rectarea", action="store_const", const="rect", dest="capture_mode", help="Capture a rectangular area")
    capture_modes.add_argument("-l", "--lastrectarea", action="store_const", const="last_rect", dest="capture_mode", help="Capture the last rectangular area")
    capture_modes.add_argument("-f", "--fullscreen", action="store_const", const="full", dest="capture_mode", help="Capture all screens")
    capture_modes.add_argument("-m", "--current", action="store_const", const="current", dest="capture_mode", help="Capture the current screen")
    capture_modes.add_argument("-a", "--active", action="store_const", const="active", dest="capture_mode", help="Capture the active window")
    capture_modes.add_argument("-u", "--windowundercursor", action="store_const", const="under_cursor", dest="capture_mode", help="Capture the window under the cursor")
    capture_modes.add_argument("-t", "--portal", action="store_const", const="portal", dest="capture_mode", help="Capture using xdg-desktop-portal")
    parser.add_argument("-d", "--delay", type=_non_negative_int, default=None, metavar="SECONDS")
    parser.add_argument("-c", "--cursor", action="store_true", help="Include the mouse cursor in the screenshot")
    parser.add_argument("-s", "--save", action="store_true", help="Save a screenshot to the configured default location without opening the editor")
    parser.add_argument("-p", "--saveto", metavar="PATH", help="Save a screenshot to PATH without opening the editor")
    parser.add_argument("-o", "--upload", action="store_true", help="Upload a screenshot using the configured script without opening the editor")
    parser.add_argument("-v", "--version", action="version", version="ksnip-pyqt6 0.5.0")
    parser.add_argument("--language", metavar="LOCALE", help="Override the system language, for example es or es_EC")
    parser.add_argument(
        "--ocr-self-test-language",
        default="latin",
        metavar="FAMILY",
        help="language family for --ocr-self-test (default: latin)",
    )
    parser.add_argument(
        "--ocr-self-test",
        metavar="IMAGE",
        help="OCR IMAGE with the integrated RapidOCR engine, print the text and exit",
    )
    parser.add_argument(
        "--ocr-self-test-table",
        action="store_true",
        help="with --ocr-self-test, read a table and print Markdown instead of plain text",
    )
    parser.add_argument(
        "--ocr-self-test-profile",
        choices=sorted(ocr_rapidocr.SPEED_PROFILES),
        default=ocr_rapidocr.DEFAULT_PROFILE,
        help="with --ocr-self-test, speed profile to measure",
    )
    parser.add_argument(
        "--ocr-self-test-models",
        choices=list(ocr_rapidocr.MODEL_SETS),
        default=ocr_rapidocr.DEFAULT_MODEL_SET,
        help="with --ocr-self-test, model combination to measure",
    )
    parser.add_argument(
        "--ocr-self-test-repeat",
        type=int,
        default=1,
        metavar="N",
        help=(
            "with --ocr-self-test, run the recognition N times to report the cold and "
            "warm timings (default: 1)"
        ),
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Start Qt, load the icon and translations, construct the main window, then exit",
    )
    return parser


def apply_startup_request(window: MainWindow, arguments: argparse.Namespace, stdin_image: bytes | None = None) -> bool:
    image_path = arguments.image or arguments.edit
    if image_path:
        if image_path == "-":
            image_data = stdin_image if stdin_image is not None else sys.stdin.buffer.read()
            return window._open_image_data(image_data, "stdin")
        return window._open_image_path(str(Path(image_path).expanduser()))
    if arguments.delay is not None:
        window._capture_delay_override_seconds = arguments.delay
    command_line_capture = arguments.capture_mode is not None or arguments.save or arguments.saveto or arguments.upload
    if command_line_capture:
        window._capture_cursor_override = arguments.cursor
    if arguments.save or arguments.saveto:
        window._cli_direct_save = True
        window._cli_save_path = arguments.saveto
        window._quit_after_capture = True
    if arguments.upload:
        window._cli_upload = True
        window._quit_after_capture = True
    capture_methods = {
        "rect": window.capture_rect_area,
        "last_rect": window.capture_last_rect_area,
        "full": window.capture_fullscreen,
        "current": window.capture_current_screen,
        "active": window.capture_active_window,
        "under_cursor": window.capture_window_under_cursor,
        "portal": window.capture_portal,
    }
    requested_mode = arguments.capture_mode
    if requested_mode is None and (arguments.save or arguments.saveto or arguments.upload):
        requested_mode = str(window._settings.value("capture/default_mode", "rect"))
    capture_method = capture_methods.get(requested_mode)
    if capture_method is not None:
        QTimer.singleShot(0, capture_method)
    elif window._setting_bool("application/capture_on_startup", False):
        default_mode = str(window._settings.value("capture/default_mode", "rect"))
        QTimer.singleShot(0, capture_methods.get(default_mode, window.capture_rect_area))
    return True


def should_show_for_remote_request(arguments: argparse.Namespace) -> bool:
    """Return whether an IPC request should bring the editor to the front."""

    direct_processing = arguments.save or arguments.saveto or arguments.upload
    return arguments.capture_mode is None and not direct_processing


def _preload_native_ocr_modules() -> None:
    """Load onnxruntime before Qt (see the comment in main())."""

    try:
        import onnxruntime  # noqa: F401
    except Exception:  # noqa: BLE001 - the OCR engine is optional
        return
    try:
        import rapidocr  # noqa: F401
    except Exception:  # noqa: BLE001
        pass
    try:
        import rapid_table  # noqa: F401
    except Exception:  # noqa: BLE001
        pass


def _apply_windows_ui_font(app: QApplication) -> None:
    """Use a UI font that every Windows has, preferring the prettiest one."""

    from .platform_support import windows_ui_font_family

    family = windows_ui_font_family()
    if not family:
        return
    font = app.font()
    if font.family() != family:
        font.setFamily(family)
        app.setFont(font)


def main(argv: list[str] | None = None) -> int:
    raw_arguments = sys.argv[1:] if argv is None else argv
    parser = build_argument_parser()
    arguments = parser.parse_args(raw_arguments)
    if arguments.image and arguments.edit:
        parser.error("use either IMAGE or --edit, not both")

    configure_qt_platform_theme()
    # Import onnxruntime BEFORE Qt exists. On Windows, importing it after the
    # QApplication is created crashes the process with an access violation
    # (0xC0000005) inside onnxruntime's pybind module, which looked like a hang.
    _preload_native_ocr_modules()
    app = QApplication([sys.argv[0]])
    app.setOrganizationName("ksnip")
    app.setOrganizationDomain("ksnip.ksnip.org")
    app.setApplicationName("ksnip-pyqt6")
    app.setApplicationVersion("0.5.0")
    if sys.platform == "win32":
        _apply_windows_ui_font(app)
    app.setDesktopFileName("org.ksnip.ksnip-pyqt6")
    theme = normalize_theme(QSettings().value("application/theme", THEME_SYSTEM))
    init_theme_manager(app).set_mode(theme, emit=False)
    image_argument = arguments.image or arguments.edit
    stdin_image = sys.stdin.buffer.read() if image_argument == "-" else None
    configured_language = arguments.language or str(QSettings().value("application/language", "")) or None
    load_translation(app, configured_language)
    # The bundled linguistic toolkit owns the Dictionary Download Manager UI and
    # ships its own catalogs; installing them keeps that window translated.
    install_toolkit_translations(app, configured_language)
    if arguments.ocr_self_test:
        from . import ocr_rapidocr

        image = str(Path(arguments.ocr_self_test).expanduser())
        try:
            timings = ocr_rapidocr.self_test(
                image,
                arguments.ocr_self_test_language,
                repeat=arguments.ocr_self_test_repeat,
                tables=arguments.ocr_self_test_table,
                profile=arguments.ocr_self_test_profile,
                model_set=arguments.ocr_self_test_models,
            )
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            raise SystemExit(f"OCR self test failed: {exc}") from exc
        print(timings["text"])
        mode = ", tables" if arguments.ocr_self_test_table else ""
        print(
            f"ocr self test: {timings['total']:.2f}s "
            f"({arguments.ocr_self_test_language}{mode}) "
            f"profile={timings['profile']} models={timings['model_set']} "
            f"import={timings['import']:.2f}s engine={timings['engine']:.2f}s "
            f"cold={timings['cold']:.2f}s warm={timings['warm']:.2f}s "
            f"repeat={timings['repeat']} chars={timings['characters']}",
            file=sys.stderr,
            flush=True,
        )
        stages = " ".join(
            f"{name}={value:.2f}s" for name, value in timings["stages"].items()
        )
        detector = timings.get("detector_input")
        detector_text = f"{detector[0]}x{detector[1]}" if detector else "unknown"
        print(
            f"ocr stages: {stages or 'unavailable'} lines={timings['lines']} "
            f"det_input={detector_text} cpu={timings['cpu']:.0f}%",
            file=sys.stderr,
            flush=True,
        )
        return 0
    if arguments.smoke_test:
        icon_path = Path(__file__).resolve().parent / "icons" / "ksnip.svg"
        icon = QIcon(str(icon_path))
        if icon.isNull():
            raise SystemExit(f"smoke test: could not load the application icon at {icon_path}")
        # QApplication has already loaded the platform plugin. Constructing the
        # controller catches platform-specific startup errors such as os.getuid
        # being unavailable on Windows, and MainWindow catches missing Qt
        # resources. The old --version check returned before any of this ran.
        SingleInstanceController(parent=app)
        window = MainWindow()
        # The packaged builds must ship the toolkit: without it the Dictionary
        # Download Manager is disabled. Print the state so the release job can
        # assert it instead of trusting the file list.
        toolkit_state = "available" if toolkit_available() else "unavailable"
        print(
            f"smoke test: linguistic toolkit {toolkit_state}"
            f" ({toolkit_error() or 'ok'});"
            f" dictionary manager enabled: {window.dictionaries_action.isEnabled()}",
            flush=True,
        )
        from . import ocr_rapidocr

        ocr_state = "RapidOCR" if ocr_rapidocr.available() else "none"
        ocr_size = ocr_rapidocr.model_size_bytes() / 1048576 if ocr_state != "none" else 0
        table_state = ocr_rapidocr.table_available() if ocr_state != "none" else False
        table_ready = (
            ocr_rapidocr.models_ready(tables=True) if table_state else False
        )
        print(
            f"smoke test: OCR engine {ocr_state} (models: {ocr_size:.0f} MB);"
            f" OCR available: {ocr_rapidocr.models_ready() if ocr_state != 'none' else False};"
            f" tables: {table_state and table_ready}",
            flush=True,
        )
        window.close()
        return 0
    single_instance_enabled = str(QSettings().value("application/single_instance", "true")).lower() not in {"false", "0", "no"}
    instance_controller = SingleInstanceController(parent=app)
    if single_instance_enabled and instance_controller.forward_to_running(raw_arguments, stdin_image):
        return 0
    app_icon_path = Path(__file__).resolve().parent / "icons" / "ksnip.svg"
    if app_icon_path.exists():
        app.setWindowIcon(QIcon(str(app_icon_path)))

    window = MainWindow()
    if single_instance_enabled:
        def handle_remote_request(remote_arguments: list[str], remote_image: bytes | None) -> None:
            if not remote_arguments:
                window.show_from_tray()
                return
            try:
                remote = parser.parse_args(remote_arguments)
            except SystemExit:
                return
            apply_startup_request(window, remote, remote_image)
            window._quit_after_capture = False
            if should_show_for_remote_request(remote):
                window.show_from_tray()

        if not instance_controller.listen(handle_remote_request):
            # Another process can win the startup race after our initial
            # forwarding attempt but before this process starts listening.
            if instance_controller.forward_to_running(raw_arguments, stdin_image):
                return 0
            return 1
    if not apply_startup_request(window, arguments, stdin_image):
        return 1
    if window._quit_after_capture:
        window.hide()
    elif window._setting_bool("tray/start_minimized", False) and window._tray_icon is not None and window._tray_icon.isVisible():
        window.hide()
    else:
        # With no image the first window is the compact toolbar-only strip.
        # Resize before showing so the window manager never maps it at the
        # default 640x480 size and leaves an empty area below the toolbar.
        canvas = window.current_canvas()
        if canvas is None or not canvas.has_image():
            window.resize(window.sizeHint())
        window.show()
        # Some Windows launch paths (the installer's finish page, a shortcut
        # created while the source window was minimized) pass SW_SHOWMINIMIZED;
        # Qt then maps the first window minimized and the user only finds a
        # taskbar button. Clear that state explicitly at startup.
        window.showNormal()
        window.raise_()
        window.activateWindow()
    return app.exec()
