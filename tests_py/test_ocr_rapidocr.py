"""The integrated RapidOCR engine: manifest, model lookup and wiring.

The engine itself is only installed in the OCR build of the Windows executables, so
these tests use a stub engine: they check the pinned model manifest, the missing
model message and the plumbing between the settings, the backend and the manager.

Run with:  QT_QPA_PLATFORM=offscreen python -m pytest tests_py/test_ocr_rapidocr.py
"""

from __future__ import annotations

import os
import re
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from ksnip_py import ocr_rapidocr

REPO_ROOT = Path(__file__).resolve().parent.parent

HTTPS = re.compile(r"^https://.+\.onnx$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def test_the_models_are_pinned_by_url_and_checksum() -> None:
    entries = [("detector", ocr_rapidocr.DETECTOR)] + list(ocr_rapidocr.MODELS.items())

    for name, entry in entries:
        filename, url, sha = entry
        assert filename.endswith(".onnx"), name
        assert HTTPS.match(url), f"{name}: {url}"
        assert SHA256.match(sha), f"{name}: {sha}"
        assert "/onnx/" in url, name


def test_the_table_model_is_pinned() -> None:
    filename, url, sha = ocr_rapidocr.TABLE_MODEL

    assert filename.endswith(".onnx")
    assert HTTPS.match(url)
    assert SHA256.match(sha)


def test_the_table_model_is_required_for_tables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    for name in ocr_rapidocr.required_models("latin"):
        (tmp_path / name).write_bytes(b"fake")

    assert ocr_rapidocr.models_ready("latin") is True
    assert ocr_rapidocr.models_ready("latin", tables=True) is False
    with pytest.raises(RuntimeError) as error:
        ocr_rapidocr.recognize_table("page.png", "latin")
    assert "table model" in str(error.value) or "missing" in str(error.value)


def test_every_family_uses_a_pinned_model() -> None:
    assert ocr_rapidocr.DEFAULT_FAMILY in ocr_rapidocr.FAMILIES

    for family, (label, model_key) in ocr_rapidocr.FAMILIES.items():
        assert label, family
        assert model_key in ocr_rapidocr.MODELS, f"{family}: {model_key}"
        names = ocr_rapidocr.required_models(family)
        assert ocr_rapidocr.DETECTOR[0] in names


def test_an_unknown_family_falls_back_to_latin() -> None:
    assert ocr_rapidocr.normalize_family("klingon") == ocr_rapidocr.DEFAULT_FAMILY
    assert ocr_rapidocr.normalize_family("arabic") == "arabic"


def test_missing_models_explain_what_is_wrong(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    ocr_rapidocr.reset_engine_cache()

    assert ocr_rapidocr.models_ready("latin") is False
    with pytest.raises(RuntimeError) as error:
        ocr_rapidocr.recognize("whatever.png", "latin")
    message = str(error.value)
    assert "missing" in message
    assert "OCR build" in message


def test_recognize_joins_the_lines_of_the_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ocr_rapidocr.required_models("latin"):
        (tmp_path / name).write_bytes(b"fake model")
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    ocr_rapidocr.reset_engine_cache()

    class FakeResult:
        txts = ("Hola mundo", "", "segunda línea")
        scores = (0.99, 0.1, 0.98)

    class FakeEngine:
        def __init__(self) -> None:
            self.paths: list[str] = []

        def __call__(self, path: str):
            self.paths.append(path)
            return FakeResult()

    engine = FakeEngine()
    monkeypatch.setattr(ocr_rapidocr, "_engine", lambda family: engine)

    text = ocr_rapidocr.recognize("page.png", "latin")

    assert text == "Hola mundo\nsegunda línea"
    assert engine.paths == ["page.png"]


def test_the_models_folder_is_configurable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))

    assert ocr_rapidocr.models_directory() == tmp_path
    assert ocr_rapidocr.model_size_bytes() == 0

    (tmp_path / "a.onnx").write_bytes(b"x" * 2048)
    assert ocr_rapidocr.model_size_bytes() == 2048


def test_the_backend_dispatches_to_rapidocr(monkeypatch: pytest.MonkeyPatch) -> None:
    from ksnip_py import ocr_backend

    calls: list[tuple[str, str]] = []

    def fake_recognize(image_path: str, family: str) -> str:
        calls.append((image_path, family))
        return "texto reconocido"

    monkeypatch.setattr(ocr_rapidocr, "recognize", fake_recognize)
    backend = ocr_backend.OcrBackend()
    options = ocr_backend.OcrOptions(
        backend=ocr_rapidocr.BACKEND_ID,
        language="english",
        rapidocr_language="arabic",
    )

    assert backend.recognize_file("image.png", options) == "texto reconocido"
    assert calls == [("image.png", "arabic")]


def test_the_table_backend_dispatches(monkeypatch: pytest.MonkeyPatch) -> None:
    from ksnip_py import ocr_backend

    calls: list[tuple[str, str, str]] = []

    def fake_table(image_path: str, family: str, output: str) -> str:
        calls.append((image_path, family, output))
        return "| a | b |"

    monkeypatch.setattr(ocr_rapidocr, "recognize_table", fake_table)
    backend = ocr_backend.OcrBackend()

    markdown = backend.recognize_file(
        "image.png",
        ocr_backend.OcrOptions(
            backend="rapidocr_structure", language="english", rapidocr_language="cyrillic"
        ),
    )
    html = backend.recognize_file(
        "image.png",
        ocr_backend.OcrOptions(
            backend="rapidocr_structure_html", language="english", rapidocr_language="latin"
        ),
    )

    assert markdown == "| a | b |"
    assert html == "| a | b |"
    assert calls == [
        ("image.png", "cyrillic", "markdown"),
        ("image.png", "latin", "html"),
    ]


def test_the_backend_reports_an_empty_result(monkeypatch: pytest.MonkeyPatch) -> None:
    from ksnip_py import ocr_backend

    monkeypatch.setattr(ocr_rapidocr, "recognize", lambda image_path, family: "   ")
    backend = ocr_backend.OcrBackend()
    options = ocr_backend.OcrOptions(backend=ocr_rapidocr.BACKEND_ID, language="english")

    with pytest.raises(ocr_backend.OcrError):
        backend.recognize_file("image.png", options)


def test_the_model_manager_offers_the_integrated_engine_only_when_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ksnip_py import download_manager

    monkeypatch.setattr(download_manager, "windows_packaged_build", lambda: True)
    monkeypatch.setattr(ocr_rapidocr, "available", lambda: True)
    monkeypatch.setattr(ocr_rapidocr, "models_ready", lambda family="latin": True)

    dialog = download_manager.DownloadManagerDialog.__new__(download_manager.DownloadManagerDialog)
    models = download_manager.DownloadManagerDialog._get_available_models(dialog)
    ids = [model.id for model in models]

    assert ids == ["rapidocr-integrated"]
    assert models[0].check_installed() is True


def test_a_source_checkout_still_offers_the_paddle_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ksnip_py import download_manager

    monkeypatch.setattr(download_manager, "windows_packaged_build", lambda: False)
    monkeypatch.setattr(ocr_rapidocr, "available", lambda: False)

    dialog = download_manager.DownloadManagerDialog.__new__(download_manager.DownloadManagerDialog)
    ids = [model.id for model in download_manager.DownloadManagerDialog._get_available_models(dialog)]

    assert "paddleocr-line" in ids
    assert "external-ocr-script" in ids
    assert "rapidocr-integrated" not in ids
