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
    monkeypatch.setattr(
        ocr_rapidocr,
        "_engine",
        lambda family, profile="balanced", model_set="medium": engine,
    )

    text = ocr_rapidocr.recognize("page.png", "latin")

    assert text == "Hola mundo\nsegunda línea"
    assert engine.paths == ["page.png"]


def test_the_engine_parameters_are_centralised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ocr_rapidocr.required_models("latin"):
        (tmp_path / name).write_bytes(b"fake")
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))

    params = ocr_rapidocr._engine_params("multi_PP-OCRv6_rec_medium")

    assert params["Global.use_cls"] is False
    assert params["Global.log_level"] == "error"
    assert params["Det.limit_type"] == "max"
    assert params["Det.limit_side_len"] == 1280
    assert params["EngineConfig.onnxruntime.enable_cpu_mem_arena"] is True
    assert params["Det.model_path"].endswith(ocr_rapidocr.DETECTOR[0])
    assert params["Rec.model_path"].endswith("PP-OCRv6_rec_medium.onnx")


def test_the_speed_profiles_have_the_expected_limits() -> None:
    assert ocr_rapidocr.SPEED_PROFILES["fast"] == ("max", 960)
    assert ocr_rapidocr.SPEED_PROFILES["balanced"] == ("max", 1280)
    assert ocr_rapidocr.SPEED_PROFILES["accurate"] == ("min", 736)
    assert ocr_rapidocr.normalize_profile("unknown") == ocr_rapidocr.DEFAULT_PROFILE


def _fake_ocr_stack(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Install fake rapidocr/rapid_table modules and return what they receive."""

    import sys
    import types

    captured: dict = {"ocr_params": [], "table_params": []}

    class FakeRapidOCR:
        def __init__(self, params=None) -> None:
            captured["ocr_params"].append(params or {})

        def __call__(self, image):
            return types.SimpleNamespace(txts=["warm up"], boxes=None, scores=None)

    class FakeRapidTableInput:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

    class FakeRapidTable:
        def __init__(self, cfg) -> None:
            self.cfg = cfg
            captured["table_params"].append(cfg.kwargs)

        def __call__(self, image, ocr_results=None):
            captured.setdefault("ocr_results", []).append(ocr_results)
            return types.SimpleNamespace(
                pred_htmls=["<table><tr><td>A</td></tr></table>"]
            )

    rapidocr_module = types.ModuleType("rapidocr")
    rapidocr_module.RapidOCR = FakeRapidOCR
    rapid_table_module = types.ModuleType("rapid_table")
    rapid_table_module.RapidTable = FakeRapidTable
    rapid_table_module.RapidTableInput = FakeRapidTableInput
    monkeypatch.setitem(sys.modules, "rapidocr", rapidocr_module)
    monkeypatch.setitem(sys.modules, "rapid_table", rapid_table_module)
    return captured


def test_the_table_engine_does_not_build_its_own_ocr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ocr_rapidocr.required_models("latin", tables=True):
        (tmp_path / name).write_bytes(b"fake")
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    ocr_rapidocr.reset_engine_cache()
    captured = _fake_ocr_stack(monkeypatch)

    ocr_rapidocr._table_engine("latin")

    kwargs = captured["table_params"][0]
    assert kwargs["use_ocr"] is False
    assert kwargs["model_dir_or_path"].endswith(ocr_rapidocr.TABLE_MODEL[0])


def test_each_speed_profile_gets_its_own_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ocr_rapidocr.required_models("latin"):
        (tmp_path / name).write_bytes(b"fake")
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    ocr_rapidocr.reset_engine_cache()
    captured = _fake_ocr_stack(monkeypatch)

    ocr_rapidocr._engine("latin", "fast")
    ocr_rapidocr._engine("latin", "balanced")
    ocr_rapidocr._engine("latin", "fast")

    assert len(captured["ocr_params"]) == 2
    assert captured["ocr_params"][0]["Det.limit_side_len"] == 960
    assert captured["ocr_params"][1]["Det.limit_side_len"] == 1280


def test_the_table_path_reuses_the_shared_ocr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys
    import types

    for name in ocr_rapidocr.required_models("latin", tables=True):
        (tmp_path / name).write_bytes(b"fake")
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    ocr_rapidocr.reset_engine_cache()

    captured: dict = {"ocr_constructions": 0, "table_kwargs": None, "ocr_results": None}

    class FakeResult:
        boxes = [[[0, 0], [10, 0], [10, 10], [0, 10]]]
        txts = ["A"]
        scores = [0.99]

    class FakeRapidOCR:
        def __init__(self, params=None) -> None:
            captured["ocr_constructions"] += 1

        def __call__(self, image):
            return FakeResult()

    class FakeRapidTableInput:
        def __init__(self, **kwargs) -> None:
            captured["table_kwargs"] = kwargs

    class FakeRapidTable:
        def __init__(self, cfg) -> None:
            self.cfg = cfg

        def __call__(self, image, ocr_results=None):
            captured["ocr_results"] = ocr_results
            return types.SimpleNamespace(
                pred_htmls=["<table><tr><td>A</td></tr></table>"]
            )

    rapidocr_module = types.ModuleType("rapidocr")
    rapidocr_module.RapidOCR = FakeRapidOCR
    rapid_table_module = types.ModuleType("rapid_table")
    rapid_table_module.RapidTable = FakeRapidTable
    rapid_table_module.RapidTableInput = FakeRapidTableInput
    monkeypatch.setitem(sys.modules, "rapidocr", rapidocr_module)
    monkeypatch.setitem(sys.modules, "rapid_table", rapid_table_module)

    markdown = ocr_rapidocr.recognize_table("table.png", "latin", "markdown")

    # One shared OCR engine, no second one created by RapidTable.
    assert captured["ocr_constructions"] == 1
    assert captured["table_kwargs"]["use_ocr"] is False
    payload = captured["ocr_results"][0]
    assert payload[1] == ["A"]
    assert "| A |" in markdown


def test_the_fast_and_balanced_profiles_use_the_small_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "PP-OCRv6_det_medium.onnx",
        "PP-OCRv6_rec_medium.onnx",
        "PP-OCRv6_det_small.onnx",
        "PP-OCRv6_rec_small.onnx",
    ):
        (tmp_path / name).write_bytes(b"fake")
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    ocr_rapidocr.reset_engine_cache()
    captured = _fake_ocr_stack(monkeypatch)

    ocr_rapidocr.recognize("page.png", "latin", "fast")
    ocr_rapidocr.recognize("page.png", "latin", "balanced")
    ocr_rapidocr.recognize("page.png", "latin", "accurate")

    fast_params = captured["ocr_params"][0]
    balanced_params = captured["ocr_params"][1]
    accurate_params = captured["ocr_params"][2]
    assert fast_params["Det.model_path"].endswith("PP-OCRv6_det_small.onnx")
    assert fast_params["Rec.model_path"].endswith("PP-OCRv6_rec_small.onnx")
    assert balanced_params["Det.model_path"].endswith("PP-OCRv6_det_small.onnx")
    assert balanced_params["Rec.model_path"].endswith("PP-OCRv6_rec_small.onnx")
    assert accurate_params["Det.model_path"].endswith("PP-OCRv6_det_medium.onnx")
    assert accurate_params["Rec.model_path"].endswith("PP-OCRv6_rec_medium.onnx")


def test_the_fast_profile_falls_back_to_medium_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("PP-OCRv6_det_medium.onnx", "PP-OCRv6_rec_medium.onnx"):
        (tmp_path / name).write_bytes(b"fake")
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    ocr_rapidocr.reset_engine_cache()
    captured = _fake_ocr_stack(monkeypatch)

    ocr_rapidocr.recognize("page.png", "latin", "fast")

    params = captured["ocr_params"][0]
    assert params["Det.model_path"].endswith("PP-OCRv6_det_medium.onnx")
    assert params["Rec.model_path"].endswith("PP-OCRv6_rec_medium.onnx")


def test_the_profile_model_sets_are_mapped() -> None:
    assert ocr_rapidocr.model_set_for_profile("fast") == "small_both"
    assert ocr_rapidocr.model_set_for_profile("balanced") == "small_both"
    assert ocr_rapidocr.model_set_for_profile("accurate") == "medium"


def test_prewarm_is_skipped_without_the_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr_rapidocr, "available", lambda: False)
    monkeypatch.setattr(ocr_rapidocr, "_prewarm_state", "idle")

    assert ocr_rapidocr.prewarm("latin") is False
    assert ocr_rapidocr.prewarm_state()[0] == "unavailable"


def test_prewarm_builds_one_engine_and_reports_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ocr_rapidocr.required_models("latin"):
        (tmp_path / name).write_bytes(b"fake")
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))
    monkeypatch.setattr(ocr_rapidocr, "_prewarm_state", "idle")
    monkeypatch.setattr(ocr_rapidocr, "_prewarm_error", "")
    warm_image = tmp_path / "warm.png"
    warm_image.write_bytes(b"fake")
    monkeypatch.setattr(ocr_rapidocr, "_warmup_image", lambda: warm_image)
    ocr_rapidocr.reset_engine_cache()
    captured = _fake_ocr_stack(monkeypatch)

    assert ocr_rapidocr.prewarm("latin", tables=False) is True
    ocr_rapidocr._prewarm_thread.join(10)

    assert ocr_rapidocr.prewarm_state()[0] == "done"
    assert len(captured["ocr_params"]) == 1


def test_the_models_folder_is_configurable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KSNIP_OCR_MODELS", str(tmp_path))

    assert ocr_rapidocr.models_directory() == tmp_path
    assert ocr_rapidocr.model_size_bytes() == 0

    (tmp_path / "a.onnx").write_bytes(b"x" * 2048)
    assert ocr_rapidocr.model_size_bytes() == 2048


def test_the_backend_dispatches_to_rapidocr(monkeypatch: pytest.MonkeyPatch) -> None:
    from ksnip_py import ocr_backend

    calls: list[tuple[str, str]] = []

    def fake_recognize(
        image_path: str, family: str, speed: str = "balanced", model_set: str = "medium"
    ) -> str:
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

    def fake_table(
        image_path: str,
        family: str,
        output: str,
        speed: str = "balanced",
        model_set: str = "medium",
    ) -> str:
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
