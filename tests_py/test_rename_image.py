"""Renaming a saved image updates the file, the canvas path and the tab."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6.QtWidgets")

from PyQt6.QtGui import QColor, QImage  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from ksnip_py.main_window import MainWindow  # noqa: E402


@pytest.fixture()
def window(tmp_path, monkeypatch):
    application = QApplication.instance() or QApplication([])
    image = tmp_path / "original.png"
    picture = QImage(40, 30, QImage.Format.Format_RGB32)
    picture.fill(QColor("white"))
    assert picture.save(str(image))

    main = MainWindow()
    assert main._open_image_path(str(image))
    errors: list[str] = []
    monkeypatch.setattr(main, "_show_error", lambda message: errors.append(message))
    main.errors = errors
    yield main
    main.deleteLater()


def test_renaming_a_saved_image_moves_the_file_and_the_tab(window, tmp_path) -> None:
    assert window._rename_current_image_to("nuevo nombre") is True

    assert sorted(path.name for path in tmp_path.iterdir()) == ["nuevo nombre.png"]
    assert Path(window.current_canvas().state.path).name == "nuevo nombre.png"
    assert window.tabs.tabText(window.tabs.currentIndex()) == "nuevo nombre.png"
    assert window.errors == []


def test_renaming_keeps_the_original_extension(window, tmp_path) -> None:
    assert window._rename_current_image_to("otra") is True

    assert (tmp_path / "otra.png").is_file()


def test_renaming_refuses_an_existing_target(window, tmp_path) -> None:
    (tmp_path / "ocupado.png").write_bytes(b"x")

    assert window._rename_current_image_to("ocupado.png") is False

    assert (tmp_path / "original.png").is_file()
    assert window.errors and "ocupado.png" in window.errors[0]


def test_renaming_reports_an_invalid_name(window) -> None:
    assert window._rename_current_image_to("../fuera.png") is False
    assert window.errors and "directory separators" in window.errors[0]


def test_a_case_only_rename_works_on_case_insensitive_systems(
    window, tmp_path, monkeypatch
) -> None:
    """Windows points both names at the same file; the rename must still happen."""

    original_exists = Path.exists

    def windows_exists(self: Path) -> bool:
        if self.name == "Original.png":
            return True
        return original_exists(self)

    monkeypatch.setattr(Path, "exists", windows_exists)

    assert window._rename_current_image_to("Original.png") is True
    assert (tmp_path / "Original.png").is_file()
    assert not (tmp_path / "original.png").exists() or (tmp_path / "Original.png").is_file()
    assert window.errors == []
