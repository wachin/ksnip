"""The RapidOCR speed profiles reach the engine through OcrOptions."""

from __future__ import annotations

import pytest

from ksnip_py import ocr_backend, ocr_rapidocr


def test_the_default_speed_profile_is_balanced() -> None:
    options = ocr_backend.OcrOptions(backend="rapidocr", language="english")

    assert options.rapidocr_speed == ocr_rapidocr.DEFAULT_PROFILE == "balanced"


def test_the_plain_text_backend_forwards_the_speed_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, str] = {}

    def fake_recognize(image_path, language, speed="balanced", model_set="medium"):
        captured.update(image=image_path, language=language, speed=speed)
        return "recognised"

    monkeypatch.setattr(ocr_rapidocr, "recognize", fake_recognize)
    options = ocr_backend.OcrOptions(
        backend="rapidocr", language="english", rapidocr_speed="fast"
    )

    result = ocr_backend.OcrBackend().recognize_file("page.png", options)

    assert result == "recognised"
    assert captured["speed"] == "fast"


def test_the_table_backend_forwards_the_speed_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, str] = {}

    def fake_recognize_table(
        image_path, language, output, speed="balanced", model_set="medium"
    ):
        captured.update(output=output, speed=speed)
        return "| a | b |\n| --- | --- |\n| 1 | 2 |"

    monkeypatch.setattr(ocr_rapidocr, "recognize_table", fake_recognize_table)
    options = ocr_backend.OcrOptions(
        backend="rapidocr_structure",
        language="english",
        rapidocr_speed="accurate",
    )

    result = ocr_backend.OcrBackend().recognize_file("table.png", options)

    assert "| a | b |" in result
    assert captured == {"output": "markdown", "speed": "accurate"}
