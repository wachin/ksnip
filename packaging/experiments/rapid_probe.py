"""OCR a PNG with RapidOCR and print the recognised lines.

Used by the ``experiment-rapidocr-nuitka`` workflow to prove that RapidOCR and
ONNX Runtime survive a Nuitka standalone build on Windows.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from rapidocr import RapidOCR


def main() -> int:
    image_path = Path(sys.argv[1] if len(sys.argv) > 1 else "test_es.png")
    if not image_path.is_file():
        raise SystemExit(f"test image not found: {image_path}")

    started = time.perf_counter()
    engine = RapidOCR()
    built = time.perf_counter()
    result = engine(str(image_path))
    finished = time.perf_counter()

    texts = list(getattr(result, "txts", ()) or ())
    scores = list(getattr(result, "scores", ()) or ())
    print(f"engine build: {built - started:.2f}s, inference: {finished - built:.2f}s")
    print(f"lines: {len(texts)}")
    for text, score in zip(texts, scores):
        print(f"  [{float(score):.3f}] {text}")
    joined = " ".join(texts)
    print(f"JOINED: {joined}")

    expected = (
        "Hola, esto es una prueba de OCR en español.",
        "Ñandú",
        "camión",
    )
    missing = [fragment for fragment in expected if fragment not in joined]
    if missing:
        print(f"MISSING: {missing}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
