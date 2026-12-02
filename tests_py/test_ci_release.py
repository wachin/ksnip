"""The release job publishes every executable with a single flat SHA256SUMS.txt.

The pattern comes from the VectorCraft / repo2txt article in
``8vo/checksums-github-actions/entrada.md``: build jobs upload only their own
executable, the release job flattens all the artifacts into one directory, writes
one checksum file with bare names and publishes that directory.

Run with:  QT_QPA_PLATFORM=offscreen python -m pytest tests_py/test_ci_release.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

yaml = pytest.importorskip("yaml", reason="PyYAML is needed to read the workflow")

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "build.yml"


def workflow_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def workflow_data() -> dict:
    return yaml.safe_load(workflow_text())


class ReleaseWorkflowTest:
    """Assertions shared by the two test styles below (plain functions)."""


def test_the_workflow_publishes_one_flat_checksum_file() -> None:
    text = workflow_text()

    assert "merge-multiple: true" in text
    assert "working-directory: artifacts" in text
    assert "sha256sum -- * | tee SHA256SUMS.txt" in text
    assert "files: artifacts/*" in text
    # A checksum written inside a build job would overwrite the others when the
    # artifacts are flattened, so it must not exist anywhere.
    assert "dist/SHA256SUMS.txt" not in text
    assert "build/SHA256SUMS.txt" not in text


def test_no_build_job_uploads_or_writes_a_checksum() -> None:
    data = workflow_data()

    for job_name, job in data["jobs"].items():
        if job_name == "release":
            continue
        job_text = yaml.safe_dump(job)
        assert "SHA256SUMS" not in job_text, f"{job_name} handles a SHA256SUMS.txt"
        assert "sha256sum" not in job_text, f"{job_name} computes its own checksum"


def test_the_release_waits_for_every_build_job() -> None:
    data = workflow_data()
    build_jobs = [name for name in data["jobs"] if name != "release"]

    assert sorted(data["jobs"]["release"]["needs"]) == sorted(build_jobs)


def test_the_release_only_runs_for_a_tag() -> None:
    release = workflow_data()["jobs"]["release"]

    assert "refs/tags/v" in release["if"]
    assert "github.event.inputs.tag" in release["if"]
    assert release["permissions"] == {"contents": "write"}


def test_the_release_downloads_the_artifacts_flat() -> None:
    steps = workflow_data()["jobs"]["release"]["steps"]
    download = next(step for step in steps if "download-artifact" in str(step.get("uses", "")))

    assert download["with"]["path"] == "artifacts"
    assert download["with"]["merge-multiple"] is True


def test_the_manual_run_can_name_the_tag_to_publish() -> None:
    triggers = workflow_data().get(True, workflow_data().get("on"))
    tag_input = triggers["workflow_dispatch"]["inputs"]["tag"]

    assert tag_input["required"] is False
    assert tag_input["default"] == ""


def test_every_executable_has_a_distinct_file_name() -> None:
    """Flattening overwrites equal names, so each platform keeps its own."""

    macos = (REPO_ROOT / "packaging/scripts/build-macos-app.sh").read_text(encoding="utf-8")
    windows = (REPO_ROOT / "packaging/scripts/build-windows-portable.ps1").read_text(
        encoding="utf-8"
    )
    appimage = (REPO_ROOT / "packaging/scripts/build-appimage.sh").read_text(encoding="utf-8")
    installer = (REPO_ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")

    assert 'ZIP="$DIST/ksnip-pyqt6-${VERSION}-macOS-${MACOS_ARCH}.zip"' in macos
    assert 'ksnip-pyqt6-$Version-Windows-$Arch-${Suffix}portable' in windows
    assert 'OCR-' in windows
    assert 'APPIMAGE="$OUT/ksnip-pyqt6-${VERSION}-${ARCH}.AppImage"' in appimage
    assert "-Windows-x64-setup.exe" in installer
    assert "../ksnip-pyqt6_*.deb" in installer


def _find_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found is not None:
        return found
    if os.name == "nt":
        # Git for Windows keeps coreutils in usr/bin, outside the default PATH.
        for base in (r"C:\Program Files\Git", r"C:\Program Files (x86)\Git"):
            candidate = Path(base) / ("usr/bin" if name == "sha256sum" else "bin") / f"{name}.exe"
            if candidate.exists():
                return str(candidate)
    return None


def test_the_packaging_scripts_do_not_reference_missing_repo_files() -> None:
    """A renamed file must not break a release build (LICENSE.txt -> LICENSE)."""

    import re

    scripts = sorted((REPO_ROOT / "packaging").rglob("*.ps1")) + sorted(
        (REPO_ROOT / "packaging").rglob("*.sh")
    )
    # Written by the build itself, not read from the checkout.
    generated = {"build", "dist"}
    missing = []
    for script in scripts:
        text = script.read_text(encoding="utf-8")
        for match in re.finditer(r'Join-Path \$Root "([^"/]+)"', text):
            name = match.group(1)
            if name not in generated and not (REPO_ROOT / name).exists():
                missing.append(f"{script.name}: {name}")
        for match in re.finditer(r"\$Root/([A-Za-z0-9_.-]+)", text):
            name = match.group(1)
            if name not in generated and not (REPO_ROOT / name).exists():
                missing.append(f"{script.name}: {name}")

    assert not missing, missing


def test_the_release_workflow_copies_the_licence_that_exists() -> None:
    assert (REPO_ROOT / "LICENSE").exists()
    assert 'Copy-Item "LICENSE"' in workflow_text()


def test_the_flat_checksum_verifies_with_bare_names(tmp_path: Path) -> None:
    sha256sum = _find_tool("sha256sum")
    bash = _find_tool("bash")
    if sha256sum is None or bash is None:
        pytest.skip("sha256sum and bash are needed for this check")

    (tmp_path / "ksnip-pyqt6-0.4.0-x86_64.AppImage").write_bytes(b"appimage")
    (tmp_path / "ksnip-pyqt6-0.4.0-Windows-x64-portable.zip").write_bytes(b"zip")

    subprocess.run(
        [bash, "-c", "sha256sum -- * | tee SHA256SUMS.txt"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )

    lines = (tmp_path / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    names = [line.split(maxsplit=1)[1].lstrip("*") for line in lines]
    assert sorted(names) == [
        "ksnip-pyqt6-0.4.0-Windows-x64-portable.zip",
        "ksnip-pyqt6-0.4.0-x86_64.AppImage",
    ]
    # Bare names, no "./" prefixes and the checksum file is not part of itself.
    assert all("/" not in name for name in names)
    assert all("SHA256SUMS" not in name for name in names)

    verify = subprocess.run(
        [sha256sum, "-c", "SHA256SUMS.txt"], cwd=tmp_path, capture_output=True, text=True
    )
    assert verify.returncode == 0, verify.stdout + verify.stderr
