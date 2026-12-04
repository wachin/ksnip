"""Optional run log for diagnosing OCR problems, hangs and crashes.

The log is off by default. **Options → Diagnostics → Start logging to file…** opens a
file; from then on the application records what it does: the open image, which OCR
entry was used, the engine and models, how long the recognition took, how many
characters came back, errors, window/tray events and uncaught exceptions.

Each session starts with a header (version, OS, Python, engines, OCR settings) and
ends with ``session-stop``; a file that ends without that line means the process was
killed or hung. Starting a new session on an existing file renames the old one to
``name.previous-<timestamp>.log`` next to it, so every test keeps its own log.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

LOGGER_NAME = "ksnip_py.diagnostics"

_lock = threading.Lock()
_logger: logging.Logger | None = None
_handler: logging.FileHandler | None = None
_path: Path | None = None
_started_at: float = 0.0


def log_directory(app_name: str = "ksnip-pyqt6") -> Path:
    """Return the folder used by default for the logs."""

    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / app_name / "logs"


def log_path() -> Path | None:
    """Return the active log file, or None when logging is off."""

    return _path


def is_active() -> bool:
    return _path is not None


def _environment() -> dict[str, str]:
    from . import platform_support

    fields: dict[str, str] = {
        "os": f"{sys.platform} {os.name}",
        "python": sys.version.split()[0],
        "frozen": str(platform_support.running_packaged_build()),
        "windows_packaged": str(platform_support.windows_packaged_build()),
        "cwd": os.getcwd(),
    }
    try:
        from . import ocr_rapidocr

        fields.update(
            {
                "rapidocr": str(ocr_rapidocr.available()),
                "rapidocr_models": str(ocr_rapidocr.models_directory()),
                "rapidocr_models_ready": str(ocr_rapidocr.models_ready()),
                "rapidocr_tables": str(ocr_rapidocr.table_available()),
            }
        )
    except Exception as error:  # noqa: BLE001 - the header must never fail
        fields["rapidocr_error"] = f"{type(error).__name__}: {error}"
    fields["paddleocr_importable"] = str(platform_support.paddleocr_importable())
    return fields


def _format_fields(fields: dict) -> str:
    parts: list[str] = []
    for key, value in fields.items():
        text = str(value).replace("\r", " ").replace("\n", "\\n")
        if len(text) > 300:
            text = text[:297] + "..."
        parts.append(f"{key}={text}")
    return " ".join(parts)


def start(
    path: str | Path | None = None,
    *,
    version: str = "unknown",
    archive: bool = True,
    extra: dict | None = None,
) -> Path:
    """Start a log session and return the file used.

    ``archive=True`` moves an existing file at that path to ``previous/`` so the new
    session only contains the current run. ``archive=False`` resumes an existing
    file (used when the application reopens a log that was left active).
    """

    global _logger, _handler, _path, _started_at

    target = Path(path) if path else log_directory() / time.strftime(
        "ksnip-pyqt6-%Y%m%d-%H%M%S.log"
    )
    target.parent.mkdir(parents=True, exist_ok=True)

    with _lock:
        if archive and target.exists():
            previous = target.with_name(f"{target.stem}.previous-{time.strftime('%Y%m%d-%H%M%S')}{target.suffix}")
            previous.parent.mkdir(parents=True, exist_ok=True)
            try:
                target.replace(previous)
            except OSError:
                pass
        if _handler is not None:
            _close_locked()

        handler = logging.FileHandler(target, mode="a", encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
        )
        logger = logging.getLogger(LOGGER_NAME)
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
        logger.addHandler(handler)
        _logger = logger
        _handler = handler
        _path = target
        _started_at = time.perf_counter()

    header = {
        "version": version,
        "session": datetime.now().isoformat(timespec="milliseconds"),
        **_environment(),
    }
    if extra:
        header.update(extra)
    event("session-start", **header)
    return target


def _close_locked() -> None:
    global _logger, _handler, _path

    logger = _logger
    handler = _handler
    logger_ref = logger
    if handler is not None and logger_ref is not None:
        logger_ref.removeHandler(handler)
        try:
            handler.flush()
            handler.close()
        except OSError:
            pass
    _logger = None
    _handler = None
    _path = None


def stop() -> None:
    """Write the closing marker and close the log file."""

    global _started_at

    with _lock:
        if _path is None:
            return
        event("session-stop", duration_s=f"{time.perf_counter() - _started_at:.2f}")
        _close_locked()
        _started_at = 0.0


def event(name: str, **fields) -> None:
    """Write one event line when logging is active."""

    logger = _logger
    if logger is None:
        return
    suffix = (" " + _format_fields(fields)) if fields else ""
    logger.info("%s%s", name, suffix)


def warning(name: str, **fields) -> None:
    logger = _logger
    if logger is None:
        return
    suffix = (" " + _format_fields(fields)) if fields else ""
    logger.warning("%s%s", name, suffix)


def error(name: str, **fields) -> None:
    logger = _logger
    if logger is None:
        return
    suffix = (" " + _format_fields(fields)) if fields else ""
    logger.error("%s%s", name, suffix)


def install_exception_hook() -> None:
    """Record uncaught exceptions before the usual hook runs."""

    global _exception_hook

    if getattr(sys, "excepthook", None) is _exception_hook:
        return
    previous = sys.excepthook

    def hook(exc_type, exc, tb) -> None:
        try:
            if is_active():
                error(
                    "uncaught-exception",
                    type=getattr(exc_type, "__name__", str(exc_type)),
                    message=str(exc),
                    traceback="".join(traceback.format_exception(exc_type, exc, tb))[-1500:],
                )
        finally:
            previous(exc_type, exc, tb)

    _exception_hook = hook
    sys.excepthook = hook


_exception_hook = None


def install_qt_message_handler() -> None:
    """Record Qt's own messages (they were lost when the app has no console)."""

    try:
        from PyQt6.QtCore import QtMsgType, qInstallMessageHandler
    except Exception:  # noqa: BLE001 - optional outside a Qt application
        return
    if getattr(install_qt_message_handler, "_installed", False):
        return

    def handler(mode, context, message) -> None:
        if not is_active():
            return
        names = {
            QtMsgType.QtDebugMsg: "debug",
            QtMsgType.QtInfoMsg: "info",
            QtMsgType.QtWarningMsg: "warning",
            QtMsgType.QtCriticalMsg: "critical",
            QtMsgType.QtFatalMsg: "fatal",
        }
        level = names.get(mode, "message")
        fields = {"level": level, "message": message}
        if context is not None and context.file:
            fields["file"] = context.file
            fields["line"] = context.line
        if level in ("critical", "fatal"):
            error("qt-message", **fields)
        elif level == "warning":
            warning("qt-message", **fields)
        else:
            event("qt-message", **fields)

    qInstallMessageHandler(handler)
    install_qt_message_handler._installed = True


def record_environment() -> dict:
    """Expose the environment header for callers that want to log it themselves."""

    return _environment()
