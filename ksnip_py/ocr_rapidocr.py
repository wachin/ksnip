"""RapidOCR (ONNX Runtime) backend: OCR without installing Python packages.

The Windows OCR builds ship this engine and its models with the application, so a
user only needs to install `ksnip-pyqt6-...-OCR-setup.exe`: nothing is downloaded
and no Python installation is required. A source checkout can install the engine
with ``pip install rapidocr onnxruntime`` and fetch the same models with
``python packaging/scripts/fetch_ocr_models.py``.

The models are pinned by URL and SHA-256 so a build is reproducible; see
``MODELS`` and ``packaging/scripts/fetch_ocr_models.py``.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

BACKEND_ID = "rapidocr"

#: Engine version the pinned models come from.
RAPIDOCR_VERSION = "3.10.0"

_MODEL_BASE = (
    "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx"
)

#: Detector shared by every language family (multilingual, medium size).
DETECTOR = (
    "PP-OCRv6_det_medium.onnx",
    f"{_MODEL_BASE}/PP-OCRv6/det/PP-OCRv6_det_medium.onnx",
    "92078b7355007ccfffcd4c8cd441a3afd4538904d06881b29a155e1e679907c2",
)

#: Recognisers: file name, URL and SHA-256, keyed by the model name.
MODELS: dict[str, tuple[str, str, str]] = {
    "multi_PP-OCRv6_rec_medium": (
        "PP-OCRv6_rec_medium.onnx",
        f"{_MODEL_BASE}/PP-OCRv6/rec/PP-OCRv6_rec_medium.onnx",
        "eef444829dbbe18d7fea59a3f6eb75647518d2b3a9568d27c92e42940204894b",
    ),
    "korean_PP-OCRv5_rec_mobile": (
        "PP-OCRv5_rec_korean.onnx",
        f"{_MODEL_BASE}/PP-OCRv5/rec/korean_PP-OCRv5_rec_mobile.onnx",
        "cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b",
    ),
    "cyrillic_PP-OCRv5_rec_mobile": (
        "PP-OCRv5_rec_cyrillic.onnx",
        f"{_MODEL_BASE}/PP-OCRv5/rec/cyrillic_PP-OCRv5_rec_mobile.onnx",
        "90f761b4bfcce0c8c561c0cb5c887b0971d3ec01c32164bdf7374a35b0982711",
    ),
    "arabic_PP-OCRv5_rec_mobile": (
        "PP-OCRv5_rec_arabic.onnx",
        f"{_MODEL_BASE}/PP-OCRv5/rec/arabic_PP-OCRv5_rec_mobile.onnx",
        "c1192e632d0baa9146ae5b756a0e635e3dc63c1733737ebfd1629e87144e9295",
    ),
    "devanagari_PP-OCRv5_rec_mobile": (
        "PP-OCRv5_rec_devanagari.onnx",
        f"{_MODEL_BASE}/PP-OCRv5/rec/devanagari_PP-OCRv5_rec_mobile.onnx",
        "d6f0a906580e3fa6b324a318718f1f31f268b6ea8ef985f91c2012a37f52c91e",
    ),
    "el_PP-OCRv5_rec_mobile": (
        "PP-OCRv5_rec_greek.onnx",
        f"{_MODEL_BASE}/PP-OCRv5/rec/el_PP-OCRv5_rec_mobile.onnx",
        "b4368bccd557123c702b7549fee6cd1e94b581337d1c9b65310f109131542b7f",
    ),
    "th_PP-OCRv5_rec_mobile": (
        "PP-OCRv5_rec_thai.onnx",
        f"{_MODEL_BASE}/PP-OCRv5/rec/th_PP-OCRv5_rec_mobile.onnx",
        "de541dd83161c241ff426f7ecfd602a0ba77d686cf3ab9a6c255ea82fd08006e",
    ),
    "eslav_PP-OCRv5_rec_mobile": (
        "PP-OCRv5_rec_slavic.onnx",
        f"{_MODEL_BASE}/PP-OCRv5/rec/eslav_PP-OCRv5_rec_mobile.onnx",
        "08705d6721849b1347d26187f15a5e362c431963a2a62bfff4feac578c489aab",
    ),
}

#: Family key -> (translated-ish English label, recognition model).
FAMILIES: dict[str, tuple[str, str]] = {
    "latin": (
        "Latin script (Spanish, English, French, German, Italian, Portuguese…)",
        "multi_PP-OCRv6_rec_medium",
    ),
    "chinese": ("Chinese and English", "multi_PP-OCRv6_rec_medium"),
    "japanese": ("Japanese", "multi_PP-OCRv6_rec_medium"),
    "korean": ("Korean", "korean_PP-OCRv5_rec_mobile"),
    "cyrillic": ("Cyrillic (Russian, Ukrainian, Bulgarian…)", "cyrillic_PP-OCRv5_rec_mobile"),
    "arabic": ("Arabic and Persian", "arabic_PP-OCRv5_rec_mobile"),
    "devanagari": ("Devanagari (Hindi, Marathi…)", "devanagari_PP-OCRv5_rec_mobile"),
    "greek": ("Greek", "el_PP-OCRv5_rec_mobile"),
    "thai": ("Thai", "th_PP-OCRv5_rec_mobile"),
    "slavic": ("Slavic (Cyrillic and Latin)", "eslav_PP-OCRv5_rec_mobile"),
}

DEFAULT_FAMILY = "latin"

_engines: dict[str, Any] = {}
_engine_lock = threading.Lock()


def models_directory() -> Path:
    """Return the folder with the bundled models (override with KSNIP_OCR_MODELS)."""

    override = str(os.environ.get("KSNIP_OCR_MODELS", "") or "").strip()
    if override:
        return Path(override).expanduser()
    return Path(__file__).resolve().parent / "ocr_models"


def available() -> bool:
    """Return whether the RapidOCR engine can be imported."""

    try:
        import rapidocr  # noqa: F401
    except Exception:  # noqa: BLE001 - any import problem means "absent"
        return False
    return True


def engine_error() -> str:
    """Return why the engine is unavailable, or an empty string."""

    try:
        import rapidocr  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"
    return ""


def family_labels() -> dict[str, str]:
    """Return the selectable language families in display order."""

    return {key: label for key, (label, _model) in FAMILIES.items()}


def normalize_family(family: str) -> str:
    return family if family in FAMILIES else DEFAULT_FAMILY


def required_models(family: str) -> list[str]:
    """Return the model file names needed to OCR *family*."""

    family = normalize_family(family)
    model_key = FAMILIES[family][1]
    names = [DETECTOR[0], MODELS[model_key][0]]
    return names


def models_ready(family: str = DEFAULT_FAMILY) -> bool:
    directory = models_directory()
    return all((directory / name).is_file() for name in required_models(family))


def model_size_bytes() -> int:
    """Return the size of every model file present in the models folder."""

    directory = models_directory()
    if not directory.is_dir():
        return 0
    return sum(path.stat().st_size for path in directory.glob("*.onnx"))


def _engine(family: str):
    family = normalize_family(family)
    model_key = FAMILIES[family][1]
    with _engine_lock:
        cached = _engines.get(model_key)
        if cached is not None:
            return cached
        try:
            from rapidocr import RapidOCR
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "RapidOCR is not available in this build. Use the OCR variant of "
                f"ksnip-pyqt6 or a source checkout ({exc})."
            ) from exc

        directory = models_directory()
        params: dict[str, str] = {}
        detector = directory / DETECTOR[0]
        recognizer = directory / MODELS[model_key][0]
        if detector.is_file():
            params["Det.model_path"] = str(detector)
        if recognizer.is_file():
            params["Rec.model_path"] = str(recognizer)
        engine = RapidOCR(params=params) if params else RapidOCR()
        _engines[model_key] = engine
        return engine


def recognize(image_path: str, family: str = DEFAULT_FAMILY) -> str:
    """OCR *image_path* and return the recognised lines joined by newlines."""

    family = normalize_family(family)
    if not models_ready(family):
        missing = [
            name
            for name in required_models(family)
            if not (models_directory() / name).is_file()
        ]
        raise RuntimeError(
            "The OCR models are missing from this installation "
            f"({', '.join(missing) or 'unknown'}); install the OCR build of ksnip-pyqt6."
        )
    engine = _engine(family)
    result = engine(image_path)
    texts = list(getattr(result, "txts", ()) or ())
    return "\n".join(text for text in texts if text)


def reset_engine_cache() -> None:
    """Forget the cached engines (used by tests)."""

    with _engine_lock:
        _engines.clear()
