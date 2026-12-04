"""Measure the OCR speed of the integrated RapidOCR engine.

It times the engine import, the engine construction, the first (cold) inference and
the following (warm) ones, and prints a Markdown table with the environment and,
when a ground-truth file exists next to the sample, a rough accuracy score.

Run it with an environment that has the OCR engine and its models, for example the
OCR build extracted from the release or a virtual environment with
``rapidocr``/``onnxruntime``/``rapid-table`` installed::

    python packaging/scripts/measure_ocr.py --repeat 2 --markdown

Nothing here imports Qt, so it also runs in a small headless environment.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ksnip_py import ocr_rapidocr  # noqa: E402

DEFAULT_SAMPLES = (
    ("normal text (es)", REPO_ROOT / "samples/ocr-text/texto_normal.png", False),
    ("difficult text (es)", REPO_ROOT / "samples/ocr-text/texto_dificil.png", False),
    ("difficult text (en)", REPO_ROOT / "samples/ocr-text/difficult_text_en.png", False),
    ("english text", REPO_ROOT / "samples/ocr-text/english_text.png", False),
    ("clean table (es)", REPO_ROOT / "samples/ocr-tables/tabla_ejemplo.png", True),
    ("clean table (en)", REPO_ROOT / "samples/ocr-tables/example_table_en.png", True),
    ("symbols table (es)", REPO_ROOT / "samples/ocr-tables/tabla_caracteres.png", True),
    ("symbols table (en)", REPO_ROOT / "samples/ocr-tables/characters_table_en.png", True),
)


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[`*_#>|]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _ground_truth(image: Path) -> Path | None:
    for candidate in (image.with_suffix(".txt"), image.with_suffix(".md")):
        if candidate.is_file():
            return candidate
    return None


def _accuracy(image: Path, text: str) -> float | None:
    expected = _ground_truth(image)
    if expected is None:
        return None
    reference = _normalize(expected.read_text(encoding="utf-8"))
    if not reference:
        return None
    return round(SequenceMatcher(None, reference, _normalize(text)).ratio(), 3)


def _environment() -> dict[str, str]:
    cores = os.cpu_count() or 0
    try:
        import onnxruntime

        ort_version = onnxruntime.__version__
    except Exception:  # noqa: BLE001 - only for the report
        ort_version = "not importable"
    try:
        from importlib.metadata import version

        rapidocr_version = version("rapidocr")
    except Exception:  # noqa: BLE001
        rapidocr_version = "unknown"
    return {
        "date": time.strftime("%Y-%m-%d"),
        "os": platform.platform(),
        "windows": platform.version(),
        "processor": platform.processor() or "unknown",
        "cores": str(cores),
        "python": platform.python_version(),
        "rapidocr": rapidocr_version,
        "onnxruntime": ort_version,
        "models": str(ocr_rapidocr.models_directory()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=1, help="recognitions per image")
    parser.add_argument("--language", default=ocr_rapidocr.DEFAULT_FAMILY)
    parser.add_argument(
        "--profile",
        default=ocr_rapidocr.DEFAULT_PROFILE,
        choices=sorted(ocr_rapidocr.SPEED_PROFILES),
        help="RapidOCR speed profile",
    )
    parser.add_argument(
        "--models",
        default=ocr_rapidocr.DEFAULT_MODEL_SET,
        choices=list(ocr_rapidocr.MODEL_SETS),
        help="model combination to measure",
    )
    parser.add_argument("--threads", type=int, help="EngineConfig.onnxruntime.intra_op_num_threads")
    parser.add_argument(
        "--inter-threads", type=int, help="EngineConfig.onnxruntime.inter_op_num_threads"
    )
    parser.add_argument("--rec-batch", type=int, help="Rec.rec_batch_num")
    parser.add_argument("--json", type=Path, help="write the measurements as JSON")
    parser.add_argument("--markdown", action="store_true", help="print a Markdown table")
    parser.add_argument(
        "--compare",
        action="store_true",
        help="run the accurate and balanced profiles back to back (fair comparison)",
    )
    parser.add_argument(
        "--only",
        default="",
        help="comma separated substrings to filter the sample names",
    )
    arguments = parser.parse_args(argv)

    if arguments.threads:
        os.environ["KSNIP_OCR_INTRA_THREADS"] = str(arguments.threads)
    if arguments.inter_threads:
        os.environ["KSNIP_OCR_INTER_THREADS"] = str(arguments.inter_threads)
    if arguments.rec_batch:
        os.environ["KSNIP_OCR_REC_BATCH"] = str(arguments.rec_batch)

    environment = _environment()
    environment["profile"] = arguments.profile
    environment["models"] = arguments.models
    environment["threads"] = str(arguments.threads or "default")
    environment["inter_threads"] = str(arguments.inter_threads or "default")
    environment["rec_batch"] = str(arguments.rec_batch or "default")
    filters = [part.strip().lower() for part in arguments.only.split(",") if part.strip()]
    samples = []
    for sample in DEFAULT_SAMPLES:
        label = sample[0].lower()
        slug = re.sub(r"[^a-z0-9]+", "-", label).strip("-")
        if not filters or any(
            fragment in label or fragment in slug for fragment in filters
        ):
            samples.append(sample)

    profiles = ["accurate", "balanced"] if arguments.compare else [arguments.profile]
    results = []
    for label, image, tables in samples:
        if not image.is_file():
            print(f"missing sample: {image}", file=sys.stderr)
            continue
        for profile in profiles:
            started = time.perf_counter()
            timings = ocr_rapidocr.self_test(
                str(image),
                arguments.language,
                repeat=arguments.repeat,
                tables=tables,
                profile=profile,
                model_set=arguments.models,
            )
            wall = time.perf_counter() - started
            results.append(
                {
                    "sample": label,
                    "path": str(image.relative_to(REPO_ROOT)),
                    "kind": "table" if tables else "text",
                    "profile": profile,
                    "cold": round(timings["cold"], 2),
                    "warm": round(timings["warm"], 2),
                    "total": round(timings["total"], 2),
                    "import": round(timings["import"], 2),
                    "engine": round(timings["engine"], 2),
                    "wall": round(wall, 2),
                    "characters": timings["characters"],
                    "accuracy": _accuracy(image, timings["text"]),
                    "lines": timings["lines"],
                    "stages": {k: round(v, 2) for k, v in timings["stages"].items()},
                    "detector_input": timings["detector_input"],
                    "cpu": round(timings["cpu"], 1),
                }
            )
            stages = " ".join(
                f"{name}={value:.2f}s" for name, value in timings["stages"].items()
            )
            print(
                f"{label:<22} {profile:<9} cold={timings['cold']:7.2f}s "
                f"warm={timings['warm']:7.2f}s lines={timings['lines']} "
                f"cpu={timings['cpu']:.0f}% {stages}",
                file=sys.stderr,
                flush=True,
            )

    if arguments.markdown:
        print()
        print(
            "| Sample | Profile | Kind | Cold | Warm | Import | Engine | Characters | Accuracy |"
        )
        print("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for row in results:
            print(
                f"| `{row['path']}` | {row['profile']} | {row['kind']} | "
                f"{row['cold']:.2f} s | {row['warm']:.2f} s | {row['import']:.2f} s | "
                f"{row['engine']:.2f} s | {row['characters']} | "
                f"{row['accuracy'] if row['accuracy'] is not None else '—'} |"
            )
        print()
        print("Environment:")
        for key, value in environment.items():
            print(f"- {key}: {value}")

    if arguments.json:
        arguments.json.parent.mkdir(parents=True, exist_ok=True)
        arguments.json.write_text(
            json.dumps(
                {"environment": environment, "results": results},
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"wrote {arguments.json}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
