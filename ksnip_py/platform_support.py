"""What this build can actually do.

A source checkout has a Python interpreter with pip, but the shipped executables
(Nuitka on Windows, PyInstaller on Linux/macOS) do not: they cannot install
PaddleOCR or any other Python package. The OCR engine choice and the visibility of
the Model Manager depend on this, so the checks live here instead of being repeated
in every window.
"""

from __future__ import annotations

import importlib.util
import sys


def running_packaged_build() -> bool:
    """Return True when the code runs from a frozen application."""

    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def running_on_windows() -> bool:
    """Return True when the application runs on Windows."""

    return sys.platform == "win32"


def windows_packaged_build() -> bool:
    """Return True for the shipped Windows executables."""

    return running_on_windows() and running_packaged_build()


#: On Windows PaddleOCR is never used: the integrated RapidOCR engine is the only
#: OCR implementation there, so its backends are mapped to the RapidOCR ones.
WINDOWS_RAPIDOCR_BACKENDS = {
    "paddleocr": "rapidocr",
    "paddleocr_structure": "rapidocr_structure",
    "paddleocr_structure_html": "rapidocr_structure_html",
}


def forced_rapidocr_backend(backend: str) -> str:
    """Map a PaddleOCR backend to its RapidOCR equivalent on Windows."""

    if running_on_windows():
        return WINDOWS_RAPIDOCR_BACKENDS.get(backend, backend)
    return backend


#: Preferred UI font families, in order. Segoe UI ships with Windows Vista and later
#: (so every supported Windows has it); Calibri, Tahoma and Arial cover older or
#: stripped-down installations, and Arial has shipped with every Windows version.
UI_FONT_CANDIDATES = ("Segoe UI", "Calibri", "Tahoma", "Arial")


def installed_font_families() -> set[str]:
    """Return the font families Qt can see, or an empty set outside a QApplication."""

    try:
        from PyQt6.QtGui import QFontDatabase
    except Exception:  # noqa: BLE001 - only used on Windows
        return set()
    return set(QFontDatabase.families())


def windows_ui_font_family(available: set[str] | None = None) -> str | None:
    """Pick the prettiest UI font that is actually installed.

    Returns ``None`` when none of the candidates is known, so the caller keeps the
    font Qt already chose instead of forcing a family that may not exist (some
    headless sessions enumerate no fonts at all).

    ``available`` exists for the tests; in the application it is read from Qt.
    """

    families = installed_font_families() if available is None else set(available)
    lowered = {family.lower() for family in families}
    for family in UI_FONT_CANDIDATES:
        if family.lower() in lowered:
            return family
    return None


def paddleocr_importable() -> bool:
    """Return whether PaddleOCR can be imported in this process."""

    return importlib.util.find_spec("paddleocr") is not None


def rapidocr_available() -> bool:
    """Return whether the integrated RapidOCR engine can be imported."""

    from . import ocr_rapidocr

    return ocr_rapidocr.available()


def packaging_hint() -> str:
    """Return a short sentence explaining where OCR comes from in this build."""

    if rapidocr_available():
        return "integrated RapidOCR engine"
    if paddleocr_importable():
        return "PaddleOCR installed in this environment"
    return "no OCR engine; use the OCR build of ksnip-pyqt6 or an external script"
