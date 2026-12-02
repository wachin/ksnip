"""Download and verify the RapidOCR models used by the bundled OCR build.

The models are pinned in :mod:`ksnip_py.ocr_rapidocr` by URL and SHA-256, so a
build is reproducible and the installer never depends on what the model hub serves
that day. Run from the repository root::

    python packaging/scripts/fetch_ocr_models.py --dest ksnip_py/ocr_models

Only the models listed in the manifest are ever written; nothing is installed.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ksnip_py.ocr_rapidocr import (  # noqa: E402
    DETECTOR,
    FAMILIES,
    MODELS,
    RAPIDOCR_VERSION,
    TABLE_MODEL,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, target: Path, expected_sha: str, attempts: int = 3) -> None:
    partial = target.with_suffix(target.suffix + ".part")
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            print(f"  downloading {url} (attempt {attempt}/{attempts})", flush=True)
            request = urllib.request.Request(
                url, headers={"User-Agent": f"ksnip-pyqt6/{RAPIDOCR_VERSION}"}
            )
            with urllib.request.urlopen(request, timeout=120) as response, partial.open(
                "wb"
            ) as handle:
                shutil.copyfileobj(response, handle, length=1024 * 1024)
            actual = _sha256(partial)
            if actual != expected_sha:
                raise RuntimeError(
                    f"checksum mismatch for {target.name}: {actual} != {expected_sha}"
                )
            partial.replace(target)
            return
        except Exception as exc:  # noqa: BLE001 - retried below
            last_error = exc
            partial.unlink(missing_ok=True)
            if attempt < attempts:
                time.sleep(3 * attempt)
    raise SystemExit(f"could not download {url}: {last_error}")


def _ensure(target: Path, url: str, expected_sha: str, force: bool) -> bool:
    if target.is_file() and not force:
        if _sha256(target) == expected_sha:
            print(f"  ok {target.name} ({target.stat().st_size / 1048576:.1f} MB)")
            return False
        print(f"  replacing {target.name}: wrong checksum")
        target.unlink()
    _download(url, target, expected_sha)
    print(f"  ok {target.name} ({target.stat().st_size / 1048576:.1f} MB)")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dest",
        type=Path,
        default=REPO_ROOT / "ksnip_py" / "ocr_models",
        help="folder that receives the .onnx files (default: ksnip_py/ocr_models)",
    )
    parser.add_argument(
        "--families",
        default="all",
        help="comma separated families to ship, or 'all' (default)",
    )
    parser.add_argument("--force", action="store_true", help="re-download every model")
    arguments = parser.parse_args(argv)

    if arguments.families.strip().lower() in {"all", ""}:
        families = list(FAMILIES)
    else:
        families = [name.strip() for name in arguments.families.split(",") if name.strip()]
        unknown = [name for name in families if name not in FAMILIES]
        if unknown:
            parser.error(f"unknown families: {', '.join(unknown)}")

    model_keys = {FAMILIES[family][1] for family in families}
    destination = arguments.dest
    destination.mkdir(parents=True, exist_ok=True)

    print(f"RapidOCR {RAPIDOCR_VERSION} models -> {destination}")
    print(f"families: {', '.join(families)}")
    total = 0
    total += _ensure(destination / DETECTOR[0], DETECTOR[1], DETECTOR[2], arguments.force)
    total += _ensure(
        destination / TABLE_MODEL[0], TABLE_MODEL[1], TABLE_MODEL[2], arguments.force
    )
    for key in sorted(model_keys):
        name, url, sha = MODELS[key]
        _ensure(destination / name, url, sha, arguments.force)
        total += 1
    print(f"done: {len(model_keys) + 2} model files in {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
