"""On Windows the OCR is always RapidOCR: PaddleOCR is never used there."""

from __future__ import annotations

from ksnip_py import platform_support


def test_windows_maps_the_paddle_backends_to_rapidocr(monkeypatch) -> None:
    monkeypatch.setattr(platform_support, "running_on_windows", lambda: True)

    assert platform_support.forced_rapidocr_backend("paddleocr") == "rapidocr"
    assert (
        platform_support.forced_rapidocr_backend("paddleocr_structure")
        == "rapidocr_structure"
    )
    assert (
        platform_support.forced_rapidocr_backend("paddleocr_structure_html")
        == "rapidocr_structure_html"
    )
    assert platform_support.forced_rapidocr_backend("script") == "script"
    assert platform_support.forced_rapidocr_backend("rapidocr") == "rapidocr"


def test_linux_keeps_the_paddle_backends(monkeypatch) -> None:
    monkeypatch.setattr(platform_support, "running_on_windows", lambda: False)

    assert platform_support.forced_rapidocr_backend("paddleocr") == "paddleocr"
    assert (
        platform_support.forced_rapidocr_backend("paddleocr_structure")
        == "paddleocr_structure"
    )
