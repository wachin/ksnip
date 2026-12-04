"""The diagnostics log records what the application did, one session per test."""

from __future__ import annotations

from pathlib import Path

from ksnip_py import diagnostics


def test_a_session_writes_a_header_the_events_and_the_stop_marker(tmp_path: Path) -> None:
    log = tmp_path / "test.log"

    diagnostics.start(log, version="0.4.1", extra={"ocr_backend": "rapidocr"})
    diagnostics.event("image-open", path=r"C:\shots\a.png", size="1200x900")
    diagnostics.event("ocr-start", option="tables/small_both", profile="balanced")
    diagnostics.event("ocr-finish", elapsed_s="3.15", characters=481)
    diagnostics.stop()

    text = log.read_text(encoding="utf-8")
    assert "session-start" in text
    assert "version=0.4.1" in text
    assert "ocr_backend=rapidocr" in text
    assert "image-open path=C:\\shots\\a.png size=1200x900" in text
    assert "ocr-start option=tables/small_both profile=balanced" in text
    assert "ocr-finish elapsed_s=3.15 characters=481" in text
    assert "session-stop" in text
    assert not diagnostics.is_active()


def test_starting_a_new_session_keeps_the_previous_file(tmp_path: Path) -> None:
    log = tmp_path / "test.log"

    diagnostics.start(log, version="0.4.1")
    diagnostics.event("first-run")
    diagnostics.stop()

    diagnostics.start(log, version="0.4.1")
    diagnostics.event("second-run")
    diagnostics.stop()

    current = log.read_text(encoding="utf-8")
    assert "second-run" in current
    assert "first-run" not in current

    previous = list(tmp_path.glob("test.previous-*.log"))
    assert len(previous) == 1
    assert "first-run" in previous[0].read_text(encoding="utf-8")


def test_resuming_appends_to_the_same_file(tmp_path: Path) -> None:
    log = tmp_path / "test.log"

    diagnostics.start(log, version="0.4.1")
    diagnostics.event("before-restart")
    diagnostics.stop()

    diagnostics.start(log, version="0.4.1", archive=False, extra={"resumed": "true"})
    diagnostics.event("after-restart")
    diagnostics.stop()

    text = log.read_text(encoding="utf-8")
    assert "before-restart" in text
    assert "after-restart" in text
    assert "resumed=true" in text
    assert list(tmp_path.glob("test.previous-*.log")) == []


def test_events_are_ignored_when_logging_is_off(tmp_path: Path) -> None:
    diagnostics.stop()

    assert diagnostics.is_active() is False
    diagnostics.event("should-not-appear")
    diagnostics.error("neither-this")

    assert diagnostics.log_path() is None


def test_the_default_folder_is_under_the_user_state_directory() -> None:
    folder = diagnostics.log_directory()

    assert folder.name == "logs"
    assert "ksnip-pyqt6" in str(folder)
