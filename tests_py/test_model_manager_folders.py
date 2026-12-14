"""The model manager only reports what the core can use; installation belongs to the plugin.

Run with:  QT_QPA_PLATFORM=offscreen python -m pytest tests_py/test_model_manager_folders.py
"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6", reason="PyQt6 is a required dependency")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from ksnip_py import download_manager as dm  # noqa: E402


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


def _dialog_with_checks_done() -> dm.DownloadManagerDialog:
    dialog = dm.DownloadManagerDialog()
    assert dialog._checker_worker is not None
    dialog._checker_worker.wait(5000)
    QApplication.processEvents()
    return dialog


def _capture_opened(monkeypatch) -> list[str]:
    opened: list[str] = []
    monkeypatch.setattr(
        dm.QDesktopServices,
        "openUrl",
        staticmethod(lambda url: opened.append(url.toLocalFile()) or True),
    )
    return opened


def test_the_core_never_offers_pip_installations(application):
    """The Debian main package must not run pip or download packages at runtime."""

    dialog = _dialog_with_checks_done()
    ids = {model.id for model in dialog._models}
    assert "paddleocr-line" not in ids
    assert "paddleocr-structure" not in ids
    assert "paddleocr-formula" not in ids
    assert "external-ocr-script" in ids
    dialog.deleteLater()


def test_model_manager_has_no_pip_code_left():
    source = Path(dm.__file__).read_text(encoding="utf-8")
    assert "pip install" not in source
    assert "subprocess" not in source
    assert "requirements-ocr" not in source


def test_missing_script_has_no_folder(application, tmp_path, monkeypatch):
    monkeypatch.setattr(dm.Path, "home", staticmethod(lambda: tmp_path))

    assert dm.DownloadManagerDialog._external_script_directory() is None


def test_open_in_file_manager_asks_the_desktop(application, tmp_path, monkeypatch):
    opened = _capture_opened(monkeypatch)
    folder = tmp_path / "models"
    folder.mkdir()

    assert dm.open_in_file_manager(folder) is True
    assert [Path(item) for item in opened] == [folder]
    assert dm.open_in_file_manager(None) is False
    assert dm.open_in_file_manager(tmp_path / "missing") is False
    assert [Path(item) for item in opened] == [folder]


def test_card_without_a_folder_never_shows_the_button(application, tmp_path, monkeypatch):
    monkeypatch.setattr(dm.Path, "home", staticmethod(lambda: tmp_path))

    dialog = _dialog_with_checks_done()
    card = dialog._cards["external-ocr-script"]

    card.set_installed_status(True)
    assert card.folder_btn.isHidden()
    dialog.deleteLater()
