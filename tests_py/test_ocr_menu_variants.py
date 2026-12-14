"""The four OCR menu entries and their measured values."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PyQt6.QtWidgets")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from ksnip_py import main_window as mw  # noqa: E402


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    yield application


def _window() -> "mw.MainWindow":
    return mw.MainWindow()


def _labels(window) -> dict[str, str]:
    return {
        "text_small": window.ocr_action.text(),
        "text_large": window.ocr_text_large_action.text(),
        "tables_small": window.ocr_structure_action.text(),
        "tables_large": window.ocr_tables_large_action.text(),
    }


def test_the_engine_build_shows_the_four_measured_entries(app, monkeypatch) -> None:
    monkeypatch.setattr(mw.ocr_rapidocr, "available", lambda: True)
    monkeypatch.setattr(mw.ocr_rapidocr, "table_available", lambda: True)
    window = _window()
    try:
        labels = _labels(window)
        assert "small model" in labels["text_small"]
        assert "1-4 s" in labels["text_small"]
        assert labels["text_small"].endswith("⬅")
        assert "large model" in labels["text_large"]
        assert "33-105 s" in labels["text_large"]
        assert "small model" in labels["tables_small"]
        assert labels["tables_small"].endswith("⬅")
        assert "large model" in labels["tables_large"]
        for name in ("ocr_text_large_action", "ocr_tables_large_action"):
            assert getattr(window, name).isVisible()
        assert window.ocr_structure_action.isVisible()
    finally:
        window.deleteLater()


def test_the_default_entry_uses_the_small_models(app, monkeypatch) -> None:
    monkeypatch.setattr(mw.ocr_rapidocr, "available", lambda: True)
    monkeypatch.setattr(mw.ocr_rapidocr, "table_available", lambda: True)
    window = _window()
    calls: list[tuple] = []
    window.run_ocr = lambda backend=None, models=None: calls.append((backend, models))
    try:
        window.ocr_engine_available = True
        window._run_default_ocr()
        assert calls == [(mw.ocr_rapidocr.BACKEND_ID, "small_both")]
    finally:
        window.deleteLater()


def test_the_tables_entry_forces_the_integrated_engine(app, monkeypatch) -> None:
    """It must not fall into PaddleOCR when that package is installed."""

    monkeypatch.setattr(mw.ocr_rapidocr, "available", lambda: True)
    monkeypatch.setattr(mw.ocr_rapidocr, "table_available", lambda: True)
    window = _window()
    calls: list[tuple] = []
    window.run_ocr = lambda backend=None, models=None: calls.append((backend, models))
    try:
        window._run_tables_ocr("small_both")
        window._run_tables_ocr("medium")
        assert calls == [
            ("rapidocr_structure", "small_both"),
            ("rapidocr_structure", "medium"),
        ]
    finally:
        window.deleteLater()


def test_without_the_engine_the_classic_labels_stay(app, monkeypatch) -> None:
    monkeypatch.setattr(mw.ocr_rapidocr, "available", lambda: False)
    monkeypatch.setattr(mw.ocr_rapidocr, "table_available", lambda: False)
    window = _window()
    try:
        assert window.ocr_action.text() == "OCR Text Recognition"
        assert window.ocr_structure_action.text() == "OCR Text Recognition (tables + Markdown)"
        assert not window.ocr_text_large_action.isVisible()
        assert not window.ocr_tables_large_action.isVisible()
    finally:
        window.deleteLater()


def test_the_tables_entry_uses_the_plugin_script(app, monkeypatch) -> None:
    """With the OCR plugin, the Script backend runs the table engine."""

    monkeypatch.setattr(mw.ocr_rapidocr, "available", lambda: False)
    monkeypatch.setattr(mw.ocr_rapidocr, "table_available", lambda: False)
    window = _window()

    class _Settings:
        def value(self, key, default=None):
            return {
                "ocr/structure_script_path": "/home/user/.local/share/ksnip-pyqt6/ksnip-ocr-rapid",
            }.get(key, default)

    window._settings = _Settings()
    calls: list[tuple] = []
    window.run_ocr = lambda backend=None, models=None: calls.append((backend, models))
    try:
        window._refresh_ocr_table_action()
        assert window.ocr_structure_action.isVisible()
        window._run_tables_ocr("small_both")
        assert calls == [("paddleocr_structure", None)]
    finally:
        window.deleteLater()


def test_the_default_backend_uses_script_without_paddle(app, monkeypatch) -> None:
    monkeypatch.setattr(mw, "_paddleocr_importable", lambda: False)
    assert mw._default_ocr_backend() == "script"
    monkeypatch.setattr(mw, "_paddleocr_importable", lambda: True)
    assert mw._default_ocr_backend() == "paddleocr"
