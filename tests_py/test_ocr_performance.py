"""Timing tests for the OCR pipeline (opt-in).

The three sample images in ``samples/`` are recognised and the elapsed time and a
crude accuracy score are printed and written to ``build/ocr-performance.json``. Use
it to compare machines (the Windows builds are much slower than a Linux source
checkout with PaddleOCR) and to see whether a change made recognition faster or
slower.

They are skipped by default because one run takes minutes. Enable them with::

    KSNIP_OCR_PERF=1 python -m pytest tests_py/test_ocr_performance.py -s -q

Optional environment variables:

``KSNIP_OCR_PERF_MODELS``
    Folder with the models (defaults to the normal lookup, ``KSNIP_OCR_MODELS``
    works too).
``KSNIP_OCR_PERF_REPORT``
    Path of the JSON report (default: ``build/ocr-performance.json``).
``KSNIP_OCR_PERF_BUDGET``
    Seconds allowed per image (default: 600). Raise it on a slow machine; it only
    catches gross regressions, not small differences.
"""

from __future__ import annotations

import json
import os
import platform
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

import pytest

PERF_ENABLED = os.environ.get("KSNIP_OCR_PERF") == "1"
BUDGET_SECONDS = float(os.environ.get("KSNIP_OCR_PERF_BUDGET", "600"))

REPO_ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = Path(
    os.environ.get("KSNIP_OCR_PERF_REPORT", str(REPO_ROOT / "build" / "ocr-performance.json"))
)

SAMPLES = (
    {
        "name": "texto_normal",
        "kind": "text",
        "image": REPO_ROOT / "samples" / "ocr-text" / "texto_normal.png",
        "ground_truth": REPO_ROOT / "samples" / "ocr-text" / "texto_normal.txt",
    },
    {
        "name": "texto_dificil",
        "kind": "text",
        "image": REPO_ROOT / "samples" / "ocr-text" / "texto_dificil.png",
        "ground_truth": REPO_ROOT / "samples" / "ocr-text" / "texto_dificil.txt",
    },
    {
        "name": "tabla_ejemplo",
        "kind": "table",
        "image": REPO_ROOT / "samples" / "ocr-tables" / "tabla_ejemplo.png",
        "ground_truth": REPO_ROOT / "samples" / "ocr-tables" / "tabla_ejemplo.md",
    },
    {
        "name": "tabla_caracteres",
        "kind": "table",
        "image": REPO_ROOT / "samples" / "ocr-tables" / "tabla_caracteres.png",
        "ground_truth": None,
    },
)

_results: list[dict] = []


pytestmark = pytest.mark.skipif(
    not PERF_ENABLED,
    reason="set KSNIP_OCR_PERF=1 to run the OCR timing tests (each one takes minutes)",
)


@pytest.fixture(scope="module")
def ocr_engine():
    pytest.importorskip("rapidocr", reason="the integrated OCR engine is not installed")
    from ksnip_py import ocr_rapidocr

    if not ocr_rapidocr.available():
        pytest.skip("RapidOCR cannot be imported in this environment")
    if not ocr_rapidocr.models_ready("latin", tables=True):
        pytest.skip(
            "the OCR models are missing; run packaging/scripts/fetch_ocr_models.py"
        )
    return ocr_rapidocr


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[`*_#>|]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _path_summary() -> dict:
    """Group the measured samples by OCR path (plain text vs tables)."""

    summary = {}
    for kind in ("text", "table"):
        entries = [entry for entry in _results if entry["kind"] == kind]
        if not entries:
            continue
        accuracies = [entry["accuracy"] for entry in entries if entry["accuracy"] is not None]
        summary[kind] = {
            "samples": len(entries),
            "total_seconds": round(sum(entry["seconds"] for entry in entries), 2),
            "average_seconds": round(
                sum(entry["seconds"] for entry in entries) / len(entries), 2
            ),
            "average_accuracy": round(sum(accuracies) / len(accuracies), 3)
            if accuracies
            else None,
        }
    return summary


def _accuracy(actual: str, expected: str | None) -> float | None:
    if not expected or not expected.exists():
        return None
    reference = _normalize(expected.read_text(encoding="utf-8"))
    candidate = _normalize(actual)
    if not reference:
        return None
    return round(SequenceMatcher(None, reference, candidate).ratio(), 3)


@pytest.fixture(scope="module", autouse=True)
def write_report():
    yield
    if not _results:
        return
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "processor": platform.processor(),
        "paths": _path_summary(),
        "results": _results,
    }
    REPORT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nOCR performance report written to {REPORT_PATH}")


@pytest.mark.parametrize("sample", SAMPLES, ids=[sample["name"] for sample in SAMPLES])
def test_ocr_sample_timing(ocr_engine, sample) -> None:
    image = sample["image"]
    assert image.is_file(), f"missing sample image: {image}"

    started = time.perf_counter()
    if sample["kind"] == "table":
        text = ocr_engine.recognize_table(str(image), "latin", "markdown")
    else:
        text = ocr_engine.recognize(str(image), "latin")
    elapsed = time.perf_counter() - started

    accuracy = _accuracy(text, sample["ground_truth"])
    entry = {
        "sample": sample["name"],
        "kind": sample["kind"],
        "seconds": round(elapsed, 2),
        "characters": len(text),
        "accuracy": accuracy,
    }
    _results.append(entry)

    print(
        f"\n{sample['name']:<18} {sample['kind']:<6} {elapsed:7.2f}s "
        f"{len(text):5d} chars accuracy={accuracy}"
    )
    assert text.strip(), f"{sample['name']} produced no text"
    assert elapsed < BUDGET_SECONDS, (
        f"{sample['name']} took {elapsed:.1f}s, over the {BUDGET_SECONDS:.0f}s budget; "
        "raise KSNIP_OCR_PERF_BUDGET if this machine is simply slow"
    )


def test_the_two_ocr_paths_are_compared(ocr_engine) -> None:
    """Summarise the plain-text path against the tables path (runs last)."""

    summary = _path_summary()
    assert "text" in summary, "the text samples did not run"
    assert "table" in summary, "the table samples did not run"

    for kind, label in (("text", "plain text"), ("table", "tables")):
        data = summary[kind]
        print(
            f"\n{label:<12} {data['samples']} samples, "
            f"average {data['average_seconds']:6.2f}s, "
            f"total {data['total_seconds']:7.2f}s, "
            f"accuracy {data['average_accuracy']}"
        )
