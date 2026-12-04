"""The optional Windows OCR variant: build script, workflow and installer.

The OCR engine must never leak into the plain build (it would add ~130 MB for a
feature that only the OCR variant offers), and the workflow must publish both
installers with distinct names.

Run with:  QT_QPA_PLATFORM=offscreen python -m pytest tests_py/test_packaging_ocr.py
"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

yaml = pytest.importorskip("yaml", reason="PyYAML is needed to read the workflow")

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "packaging" / "scripts" / "build-windows-portable.ps1"
FETCH = REPO_ROOT / "packaging" / "scripts" / "fetch_ocr_models.py"
NSI = REPO_ROOT / "packaging" / "windows" / "ksnip.nsi"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "build.yml"


def test_the_build_has_an_ocr_switch() -> None:
    text = SCRIPT.read_text(encoding="utf-8")

    assert "[switch]$Ocr" in text
    assert 'if ($Ocr) {' in text
    assert "fetch_ocr_models.py" in text
    assert '"rapidocr==3.10.0" "rapid-table==3.0.2" "onnxruntime==1.32.0"' in text
    assert "--include-package=rapid_table" in text
    assert "--include-package-data=rapid_table" in text


def test_the_ocr_engine_only_goes_into_the_ocr_variant() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    ocr_block = text.index("$OcrArgs = @()")
    plain_block = text.index("$NuitkaArgs = @(")

    assert ocr_block < plain_block
    ocr_section = text[ocr_block:plain_block]
    assert "--include-package=rapidocr" in ocr_section
    assert "--include-package-data=rapidocr" in ocr_section
    assert "--include-package=onnxruntime" in ocr_section
    assert "--include-data-dir=$Root/ksnip_py/ocr_models=ksnip_py/ocr_models" in ocr_section
    # The plain arguments must not carry the engine.
    plain_section = text[plain_block:]
    assert "--include-package=rapidocr" not in plain_section.split("@((Join-Path")[0]


def test_the_bundled_small_models_are_shipped_by_default() -> None:
    text = SCRIPT.read_text(encoding="utf-8")

    # The fast/balanced profiles use them, so the build keeps them unless asked not
    # to; -NoSmallModels removes them for a smaller artifact.
    assert "rapidocr/models" in text
    assert "PP-OCRv6_*_small.onnx" in text
    assert "[switch]$NoSmallModels" in text
    assert "keeping the bundled PP-OCRv6 small models" in text
    assert "removing model" in text


def test_the_workflow_reports_the_ocr_sizes() -> None:
    text = (REPO_ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")

    assert "portable ZIP: {0:N1} MB" in text
    assert "OCR installer: {0:N1} MB" in text


def test_the_ocr_archive_has_its_own_name() -> None:
    text = SCRIPT.read_text(encoding="utf-8")

    assert '$Suffix = if ($Ocr) { "OCR-" } else { "" }' in text
    assert 'ksnip-pyqt6-$Version-Windows-$Arch-${Suffix}portable' in text


def test_the_build_asserts_the_engine_in_the_ocr_variant() -> None:
    text = SCRIPT.read_text(encoding="utf-8")

    assert "OCR engine RapidOCR" in text
    assert "OCR available: True" in text
    assert "tables: True" in text
    assert "the plain variant must not ship the OCR engine" in text


def test_the_installer_can_install_beside_the_plain_build() -> None:
    text = NSI.read_text(encoding="utf-8")

    assert "!ifndef APP_SUFFIX" in text
    assert '!define APP_NAME "ksnip-pyqt6${APP_SUFFIX}"' in text
    assert '!define APP_DIR "ksnip-pyqt6${APP_SUFFIX}"' in text


def test_the_workflow_builds_both_ocr_artifacts() -> None:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    jobs = data["jobs"]

    assert "build-windows-portable-ocr" in jobs
    assert "build-windows-installer-ocr" in jobs
    assert jobs["build-windows-installer-ocr"]["needs"] == "build-windows-portable-ocr"

    portable = jobs["build-windows-portable-ocr"]["steps"]
    build_step = next(step for step in portable if "build-windows-portable.ps1" in str(step.get("run", "")))
    assert "-Ocr" in build_step["run"]

    upload = next(step for step in portable if str(step.get("uses", "")).startswith("actions/upload-artifact"))
    assert upload["with"]["name"] == "windows-portable-ocr"
    assert "OCR-portable.zip" in upload["with"]["path"]

    installer = jobs["build-windows-installer-ocr"]["steps"]
    makensis = next(step for step in installer if "makensis" in str(step.get("run", "")))
    assert "/DAPP_SUFFIX=-OCR" in makensis["run"]
    assert "-OCR-setup.exe" in makensis["run"]
    assert "ksnip-pyqt6-OCR" in str(installer)


def test_the_release_publishes_the_ocr_artifacts() -> None:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    release = data["jobs"]["release"]

    assert "build-windows-portable-ocr" in release["needs"]
    assert "build-windows-installer-ocr" in release["needs"]
    body = next(step for step in release["steps"] if step.get("name") == "Publish the release")
    assert "OCR-portable.zip" in body["with"]["body"]
    assert "OCR-setup.exe" in body["with"]["body"]


def test_the_fetch_script_is_pinned_and_verifies_checksums() -> None:
    text = FETCH.read_text(encoding="utf-8")

    assert "from ksnip_py.ocr_rapidocr import" in text
    assert "TABLE_MODEL" in text
    assert "sha256" in text.lower()
    assert "checksum mismatch" in text
    assert "--families" in text
