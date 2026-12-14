"""RapidOCR (ONNX Runtime) backend: OCR without installing Python packages.

The Windows OCR builds ship this engine and its models with the application, so a
user only needs to install `ksnip-pyqt6-...-OCR-setup.exe`: nothing is downloaded
and no Python installation is required. On Linux the optional `ksnip-pyqt6-ocr`
plugin installs the engine with `pip install --target` into a user folder and
downloads the same pinned models from its Model Manager; a source checkout can
fetch the models with ``python packaging/scripts/fetch_ocr_models.py``.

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

#: Table structure model (SLANet+) used for the tables backends.
TABLE_MODEL = (
    "RapidTable_slanet_plus.onnx",
    "https://www.modelscope.cn/models/RapidAI/RapidTable/resolve/v2.0.0/slanet-plus.onnx",
    "d57a942af6a2f57d6a4a0372573c696a2379bf5857c45e2ac69993f3b334514b",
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

#: Speed profiles: ``(Det.limit_type, Det.limit_side_len)``.
#:
#: ``balanced`` and ``fast`` use ``limit_type="max"``, which only downscales large
#: images: small screenshots are no longer upscaled to 1280 px (the previous
#: ``limit_type="min"`` upscaled a 900x420 image to about 1579x736). ``accurate``
#: keeps the exact previous behaviour.
SPEED_PROFILES: dict[str, tuple[str, int]] = {
    "fast": ("max", 960),
    "balanced": ("max", 1280),
    "accurate": ("min", 736),
}
DEFAULT_PROFILE = "balanced"

#: Detector/recogniser combinations. ``small_rec`` and ``small_both`` use the
#: PP-OCRv6 small models that ship with the rapidocr wheel; they are only used when
#: the caller asks for them (they are not the defaults).
MODEL_SETS = ("medium", "small_rec", "small_both")
DEFAULT_MODEL_SET = "medium"

#: Model combination each speed profile uses. ``fast`` needs the PP-OCRv6 small
#: models; when they are not installed, :func:`model_paths` falls back to Medium.
PROFILE_MODEL_SETS: dict[str, str] = {
    "fast": "small_both",
    "balanced": "small_both",
    "accurate": "medium",
}

_engines: dict[str, Any] = {}
_engine_lock = threading.Lock()
# Serialises the inferences: the pre-warm and a real OCR must never run on the same
# ONNX session at once, and the OCR runs in a worker thread, so waiting here does
# not block the interface.
_inference_lock = threading.RLock()
_prewarm_thread: threading.Thread | None = None
_prewarm_state = "idle"  # idle | running | done | failed | unavailable
_prewarm_error = ""
_warmup_image_path: Path | None = None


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


def preload() -> None:
    """Import the native OCR modules on the calling thread.

    Importing onnxruntime for the first time inside the OCR worker thread crashed
    the application with an access violation on Windows (exit code 0xC0000005, the
    process vanished right after '[RapidTable] Using engine_name: onnxruntime').
    Importing them in the UI thread before the worker starts avoids it; the modules
    stay cached for the rest of the session.
    """

    for name in ("onnxruntime", "rapidocr", "rapid_table"):
        try:
            __import__(name)
        except Exception:  # noqa: BLE001 - absence is handled by available()
            continue


def engine_error() -> str:
    """Return why the engine is unavailable, or an empty string."""

    try:
        import rapidocr  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"
    return ""


def table_available() -> bool:
    """Return whether the table structure engine can be imported."""

    try:
        import rapid_table  # noqa: F401
    except Exception:  # noqa: BLE001 - any import problem means "absent"
        return False
    return True


def family_labels() -> dict[str, str]:
    """Return the selectable language families in display order."""

    return {key: label for key, (label, _model) in FAMILIES.items()}


def normalize_family(family: str) -> str:
    return family if family in FAMILIES else DEFAULT_FAMILY


def required_models(family: str, tables: bool = False) -> list[str]:
    """Return the model file names needed to OCR *family* (and tables)."""

    family = normalize_family(family)
    model_key = FAMILIES[family][1]
    names = [DETECTOR[0], MODELS[model_key][0]]
    if tables:
        names.append(TABLE_MODEL[0])
    return names


def models_ready(family: str = DEFAULT_FAMILY, tables: bool = False) -> bool:
    directory = models_directory()
    return all(
        (directory / name).is_file() for name in required_models(family, tables=tables)
    )


def model_size_bytes() -> int:
    """Return the size of every model file present in the models folder."""

    directory = models_directory()
    if not directory.is_dir():
        return 0
    return sum(path.stat().st_size for path in directory.glob("*.onnx"))


def normalize_profile(profile: str) -> str:
    return profile if profile in SPEED_PROFILES else DEFAULT_PROFILE


def _package_models_directory() -> Path:
    """Folder where the rapidocr wheel ships its own small models."""

    try:
        import rapidocr
    except Exception:  # noqa: BLE001 - only used for the optional small models
        return models_directory()
    location = getattr(rapidocr, "__file__", None)
    if not location:
        return models_directory()
    return Path(location).resolve().parent / "models"


def _first_existing(*names: str) -> Path | None:
    for base in (models_directory(), _package_models_directory()):
        for name in names:
            candidate = base / name
            if candidate.is_file():
                return candidate
    return None


def model_paths(model_key: str, model_set: str = DEFAULT_MODEL_SET) -> tuple:
    """Return ``(detector, recogniser)`` paths for the requested model set."""

    model_set = model_set if model_set in MODEL_SETS else DEFAULT_MODEL_SET
    detector_medium = _first_existing(DETECTOR[0])
    detector_small = _first_existing("PP-OCRv6_det_small.onnx")
    recogniser_medium = _first_existing(MODELS[model_key][0])
    recogniser_small = _first_existing("PP-OCRv6_rec_small.onnx")
    if model_set == "small_both":
        return (
            detector_small or detector_medium,
            recogniser_small or recogniser_medium,
        )
    if model_set == "small_rec":
        return detector_medium, recogniser_small or recogniser_medium
    return detector_medium, recogniser_medium


def normalize_model_set(model_set: str) -> str:
    return model_set if model_set in MODEL_SETS else DEFAULT_MODEL_SET


def model_set_for_profile(profile: str) -> str:
    """Return the model combination a speed profile should use."""

    return PROFILE_MODEL_SETS[normalize_profile(profile)]


def _engine_params(
    model_key: str,
    profile: str = DEFAULT_PROFILE,
    model_set: str = DEFAULT_MODEL_SET,
) -> dict[str, Any]:
    """Return the RapidOCR parameters shared by the text and the table engines.

    Every key is a dotted path into rapidocr 3.10.0's ``config.yaml``:
    ``Global.use_cls``, ``Global.log_level``, ``Det.limit_type``,
    ``Det.limit_side_len``, ``Det.model_path``, ``Rec.model_path`` and
    ``EngineConfig.onnxruntime.enable_cpu_mem_arena``.
    """

    limit_type, limit_side_len = SPEED_PROFILES[normalize_profile(profile)]
    detector, recognizer = model_paths(model_key, model_set)
    params: dict[str, Any] = {
        # Screenshots are not rotated: the orientation classifier only costs time.
        "Global.use_cls": False,
        # Keep the app's stderr clean; the engine logged every model path at INFO.
        "Global.log_level": "error",
        "Det.limit_type": limit_type,
        "Det.limit_side_len": limit_side_len,
        # Reuse the CPU arena between inferences instead of allocating per session.
        "EngineConfig.onnxruntime.enable_cpu_mem_arena": True,
    }
    if detector is not None:
        params["Det.model_path"] = str(detector)
    if recognizer is not None:
        params["Rec.model_path"] = str(recognizer)
    # Measurement hooks (see packaging/scripts/measure_ocr.py); they are unset in
    # the application, so ONNX Runtime keeps its own defaults.
    for env_name, key in (
        ("KSNIP_OCR_INTRA_THREADS", "EngineConfig.onnxruntime.intra_op_num_threads"),
        ("KSNIP_OCR_INTER_THREADS", "EngineConfig.onnxruntime.inter_op_num_threads"),
        ("KSNIP_OCR_REC_BATCH", "Rec.rec_batch_num"),
    ):
        value = os.environ.get(env_name)
        if value:
            params[key] = int(value)
    return params


def _engine(
    family: str,
    profile: str = DEFAULT_PROFILE,
    model_set: str = DEFAULT_MODEL_SET,
):
    family = normalize_family(family)
    model_key = FAMILIES[family][1]
    profile = normalize_profile(profile)
    model_set = normalize_model_set(model_set)
    cache_key = f"{model_set}:{profile}:{model_key}"
    with _engine_lock:
        cached = _engines.get(cache_key)
        if cached is not None:
            return cached
        try:
            from rapidocr import RapidOCR
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "RapidOCR is not available in this build. Use the OCR variant of "
                f"ksnip-pyqt6 or a source checkout ({exc})."
            ) from exc

        # Creating two ONNX sessions while another thread is inferring can stall
        # the process on some Windows machines; construction and inference share
        # the same lock (always acquired in this order: engine, then inference).
        with _inference_lock:
            engine = RapidOCR(params=_engine_params(model_key, profile, model_set))
        _engines[cache_key] = engine
        return engine


def recognize(
    image_path: str,
    family: str = DEFAULT_FAMILY,
    profile: str = DEFAULT_PROFILE,
    model_set: str | None = None,
) -> str:
    """OCR *image_path* and return the recognised lines joined by newlines."""

    family = normalize_family(family)
    model_set = model_set or model_set_for_profile(profile)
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
    return _text_result(_engine(family, profile, model_set), image_path)


def _table_engine(family: str, profile: str = DEFAULT_PROFILE):
    family = normalize_family(family)
    model_key = FAMILIES[family][1]
    profile = normalize_profile(profile)
    cache_key = f"table:{profile}:{model_key}"
    with _engine_lock:
        cached = _engines.get(cache_key)
        if cached is not None:
            return cached
        try:
            from rapid_table import RapidTable, RapidTableInput
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "The table engine (rapid-table) is not available in this build. "
                f"Use the OCR variant of ksnip-pyqt6 ({exc})."
            ) from exc

        directory = models_directory()
        table_model = directory / TABLE_MODEL[0]
        if not table_model.is_file():
            raise RuntimeError(
                "The table model is missing from this installation "
                f"({table_model.name}); install the OCR build of ksnip-pyqt6."
            )
        # use_ocr=False keeps RapidTable from building a second RapidOCR instance
        # with its own ONNX sessions: the OCR is done once by _engine() and passed
        # as ocr_results. use_ocr is set back to True because __call__ only runs the
        # table matcher when it is on (the internal engine stays None).
        config = RapidTableInput(
            model_dir_or_path=str(table_model),
            use_ocr=False,
        )
        with _inference_lock:
            engine = RapidTable(config)
        engine.cfg.use_ocr = True
        _silence_table_progress()
        _engines[cache_key] = engine
        return engine


def recognize_table(
    image_path: str,
    family: str = DEFAULT_FAMILY,
    output: str = "markdown",
    profile: str = DEFAULT_PROFILE,
    model_set: str | None = None,
) -> str:
    """Detect a table, read its cells and return Markdown (or the raw HTML)."""

    family = normalize_family(family)
    model_set = model_set or model_set_for_profile(profile)
    if not models_ready(family, tables=True):
        missing = [
            name
            for name in required_models(family, tables=True)
            if not (models_directory() / name).is_file()
        ]
        raise RuntimeError(
            "The OCR models are missing from this installation "
            f"({', '.join(missing) or 'unknown'}); install the OCR build of ksnip-pyqt6."
        )
    html = _table_html(family, profile, image_path, model_set)
    if output == "html":
        return html
    from .table_markdown import html_tables_to_markdown

    markdown = html_tables_to_markdown(html)
    if not markdown.strip():
        raise RuntimeError("No table was recognised in the image.")
    return markdown


def _sequence(value) -> list:
    """Convert an engine field (list, tuple or ndarray) to a plain list."""

    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    try:
        return list(value)
    except TypeError:
        return []


def _text_payload(engine, image_path: str) -> tuple:
    """Run the OCR and return ``(text, engine_result)``."""

    with _inference_lock:
        result = engine(str(image_path))
    texts = _sequence(getattr(result, "txts", None))
    return "\n".join(text for text in texts if text), result


def _text_result(engine, image_path: str) -> str:
    return _text_payload(engine, image_path)[0]


def _ocr_payload(engine, image_path: str) -> tuple:
    """Return ``([boxes, texts, scores], engine_result)`` for RapidTable."""

    with _inference_lock:
        result = engine(str(image_path))
    payload = [
        _sequence(getattr(result, "boxes", None)),
        _sequence(getattr(result, "txts", None)),
        _sequence(getattr(result, "scores", None)),
    ]
    return payload, result


def _silence_table_progress() -> None:
    """Disable rapid-table's tqdm bar (it can fail when stderr is None)."""

    try:
        import rapid_table.main as table_main
    except Exception:  # noqa: BLE001 - the package is optional
        return
    if getattr(table_main, "_ksnip_quiet", False):
        return

    def _passthrough(iterable, *args, **kwargs):
        return iterable

    table_main.tqdm = _passthrough
    table_main._ksnip_quiet = True


def _table_timed(
    family: str,
    profile: str,
    image_path: str,
    model_set: str = DEFAULT_MODEL_SET,
) -> tuple:
    """Return ``(html, ocr_seconds, structure_seconds, ocr_result)``."""

    import time

    table_engine = _table_engine(family, profile)
    started = time.perf_counter()
    payload, ocr_result = _ocr_payload(_engine(family, profile, model_set), image_path)
    ocr_seconds = time.perf_counter() - started
    started = time.perf_counter()
    with _inference_lock:
        result = table_engine(str(image_path), ocr_results=[payload])
    structure_seconds = time.perf_counter() - started
    html = "\n".join(_sequence(getattr(result, "pred_htmls", None)))
    return html, ocr_seconds, structure_seconds, ocr_result


def _table_html(
    family: str, profile: str, image_path: str, model_set: str = DEFAULT_MODEL_SET
) -> str:
    """Recognise a table with the shared OCR engine instead of a second one."""

    return _table_timed(family, profile, image_path, model_set)[0]


def _table_result(family: str, profile: str, image_path: str) -> str:
    from .table_markdown import html_tables_to_markdown

    return html_tables_to_markdown(_table_html(family, profile, image_path))


def _warmup_image() -> Path:
    """Create (once) a tiny image with text for the pre-warm inference."""

    global _warmup_image_path
    if _warmup_image_path is not None and _warmup_image_path.is_file():
        return _warmup_image_path
    import tempfile

    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (420, 120), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 28)
    except OSError:
        font = ImageFont.load_default()
    draw.text((16, 40), "Warm up 123", fill="black", font=font)
    path = Path(tempfile.gettempdir()) / "ksnip-ocr-warmup.png"
    image.save(path)
    _warmup_image_path = path
    return path


def prewarm_state() -> tuple[str, str]:
    """Return ``(state, error)`` for the pre-warm, for diagnostics and tests."""

    return _prewarm_state, _prewarm_error


def prewarm(family: str = DEFAULT_FAMILY, tables: bool = True) -> bool:
    """Build the engine and run one inference in a daemon thread.

    Returns False when the engine or the models are unavailable, or when a pre-warm
    is already running. The first real OCR waits on ``_inference_lock`` instead of
    creating a second engine.
    """

    global _prewarm_thread, _prewarm_state, _prewarm_error

    family = normalize_family(family)
    if _prewarm_state == "running":
        return False
    if not available() or not models_ready(family):
        _prewarm_state = "unavailable"
        return False

    _prewarm_state = "running"
    _prewarm_error = ""

    def run() -> None:
        global _prewarm_state, _prewarm_error
        try:
            image = str(_warmup_image())
            _text_result(_engine(family), image)
            if tables and table_available() and models_ready(family, tables=True):
                try:
                    _table_result(family, DEFAULT_PROFILE, image)
                except Exception:  # noqa: BLE001 - the table warm-up is optional
                    pass
        except Exception as exc:  # noqa: BLE001 - reported through prewarm_state()
            _prewarm_error = f"{type(exc).__name__}: {exc}"
            _prewarm_state = "failed"
        else:
            _prewarm_state = "done"

    # The worker thread must not import onnxruntime for the first time.
    preload()
    _prewarm_thread = threading.Thread(target=run, name="ksnip-ocr-prewarm", daemon=True)
    _prewarm_thread.start()
    return True


def _detector_input_size(width: int, height: int, profile: str = DEFAULT_PROFILE) -> tuple:
    """Size the detector runs on, using rapidocr's own resize rule."""

    limit_type, limit_side_len = SPEED_PROFILES[normalize_profile(profile)]
    if limit_type == "max":
        longest = max(width, height)
        ratio = limit_side_len / longest if longest > limit_side_len else 1.0
    else:
        shortest = min(width, height)
        ratio = limit_side_len / shortest if shortest < limit_side_len else 1.0
    return (
        max(1, int(round(width * ratio / 32) * 32)),
        max(1, int(round(height * ratio / 32) * 32)),
    )


def self_test(
    image_path: str,
    family: str = DEFAULT_FAMILY,
    *,
    repeat: int = 1,
    tables: bool = False,
    profile: str = DEFAULT_PROFILE,
    model_set: str | None = None,
) -> dict:
    """Run the engine and return the detailed timings used by --ocr-self-test.

    The first inference pays for loading the ONNX sessions, so it is reported as
    ``cold``; the following ones are averaged as ``warm``.
    """

    import time

    family = normalize_family(family)
    profile = normalize_profile(profile)
    model_set = normalize_model_set(model_set or model_set_for_profile(profile))
    repeat = max(1, int(repeat))

    started = time.perf_counter()
    if not available():
        raise RuntimeError(engine_error() or "RapidOCR is not available in this build.")
    import_seconds = time.perf_counter() - started

    if not models_ready(family, tables=tables):
        raise RuntimeError(
            "The OCR models are missing from this installation; install the OCR "
            "build of ksnip-pyqt6."
        )

    started = time.perf_counter()
    engine = _table_engine(family, profile) if tables else _engine(family, profile, model_set)
    engine_seconds = time.perf_counter() - started

    cold = 0.0
    warm: list[float] = []
    text = ""
    stages: dict[str, float] = {}
    lines = 0
    width = height = 0
    try:
        from PIL import Image

        with Image.open(image_path) as image:
            width, height = image.size
    except Exception:  # noqa: BLE001 - the size is only informative
        pass

    cpu_started = time.process_time()
    for index in range(repeat):
        started = time.perf_counter()
        if tables:
            html, ocr_seconds, structure_seconds, ocr_result = _table_timed(
                family, profile, image_path, model_set
            )
            from .table_markdown import html_tables_to_markdown

            text = html_tables_to_markdown(html)
            stages = {
                "ocr": ocr_seconds,
                "structure": structure_seconds,
                **{
                    name: value
                    for name, value in zip(
                        ("det", "cls", "rec"),
                        _sequence(getattr(ocr_result, "elapse_list", None)),
                    )
                    if isinstance(value, float)
                },
            }
            lines = len(_sequence(getattr(ocr_result, "txts", None)))
        else:
            text, result = _text_payload(engine, image_path)
            stages = {
                name: value
                for name, value in zip(
                    ("det", "cls", "rec"),
                    _sequence(getattr(result, "elapse_list", None)),
                )
                if isinstance(value, float)
            }
            lines = len(_sequence(getattr(result, "txts", None)))
        elapsed = time.perf_counter() - started
        if index == 0:
            cold = elapsed
        else:
            warm.append(elapsed)
    cpu_seconds = time.process_time() - cpu_started

    wall = cold + sum(warm)
    cores = os.cpu_count() or 1
    detector_input = _detector_input_size(width, height, profile) if width else None
    return {
        "import": import_seconds,
        "engine": engine_seconds,
        "cold": cold,
        "warm": (sum(warm) / len(warm)) if warm else cold,
        "total": wall,
        "repeat": repeat,
        "characters": len(text),
        "lines": lines,
        "stages": stages,
        "detector_input": detector_input,
        "cpu": (100.0 * cpu_seconds / wall / cores) if wall else 0.0,
        "profile": profile,
        "model_set": model_set,
        "text": text,
    }


def reset_engine_cache() -> None:
    """Forget the cached engines (used by tests)."""

    with _engine_lock:
        _engines.clear()
