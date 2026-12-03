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


def windows_packaged_build() -> bool:
    """Return True for the shipped Windows executables."""

    return sys.platform == "win32" and running_packaged_build()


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
