"""The Windows build installs the linguistic toolkit so the dictionary manager works.

``libs/pyqt6-linguistic-tools`` is its own project (spell checking, thesaurus and
the Dictionary Download Manager). The packaged Windows build installs it with pip
and Nuitka compiles it with the application; a development checkout keeps using the
submodule through its bootstrap. Without either of them the Options entry is
disabled, which is what the first 0.3.0 installer showed.

Run with:  QT_QPA_PLATFORM=offscreen python -m pytest tests_py/test_packaging_toolkit.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

yaml = pytest.importorskip("yaml", reason="PyYAML is needed to read the workflow")

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "packaging" / "scripts" / "build-windows-portable.ps1"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "build.yml"
TOOLKIT = REPO_ROOT / "libs" / "pyqt6-linguistic-tools"


def test_the_windows_job_checks_out_the_submodules() -> None:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    checkout = data["jobs"]["build-windows-portable"]["steps"][0]

    assert checkout["uses"] == "actions/checkout@v4"
    assert checkout["with"]["submodules"] == "recursive"


def test_the_windows_build_installs_the_toolkit_with_pip() -> None:
    text = SCRIPT.read_text(encoding="utf-8")

    assert "libs/pyqt6-linguistic-tools" in text
    assert "python -m pip install --no-deps --force-reinstall $ToolkitSource" in text
    assert "import pyqt6_linguistic_tools, spylls, pythes" in text
    # The build stops with a clear message when the submodule is not checked out.
    assert "check out the repository with --recursive" in text


def test_nuitka_compiles_the_toolkit_and_its_data() -> None:
    text = SCRIPT.read_text(encoding="utf-8")

    assert "--include-package=pyqt6_linguistic_tools" in text
    assert "--include-package=spylls" in text
    assert "--include-package=pythes" in text
    # data/dictionaries.json, icons/ and translations/*.qm are read at runtime.
    assert "--include-package-data=pyqt6_linguistic_tools" in text


def test_the_build_asserts_the_toolkit_in_the_packaged_executable() -> None:
    text = SCRIPT.read_text(encoding="utf-8")

    assert "$smokeOutput = (& $builtExe.FullName --smoke-test" in text
    assert 'if ($smokeOutput -notmatch "linguistic toolkit available")' in text


def test_the_smoke_test_reports_the_toolkit_state() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "ksnip_py", "--smoke-test"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=180,
    )

    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "linguistic toolkit" in output
    assert "dictionary manager enabled" in output


@pytest.fixture
def toolkit_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Pretend this is a packaged build: no submodule checkout."""

    from ksnip_py import linguistics

    linguistics.reset_toolkit_cache()
    monkeypatch.setattr(linguistics, "toolkit_supported_platform", lambda: True)
    monkeypatch.setattr(linguistics, "toolkit_directory", lambda: tmp_path / "missing")
    monkeypatch.delitem(sys.modules, "pyqt6_linguistic_tools", raising=False)
    yield linguistics
    sys.modules.pop("pyqt6_linguistic_tools", None)
    linguistics.reset_toolkit_cache()


def test_an_installed_package_is_enough(
    toolkit_env: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No submodule checkout: the packaged build imports the installed toolkit."""

    linguistics = toolkit_env
    package = tmp_path / "pyqt6_linguistic_tools"
    package.mkdir()
    (package / "__init__.py").write_text("__version__ = 'stub'\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))

    assert linguistics.ensure_toolkit_importable() is True
    assert linguistics.toolkit_error() is None


def test_a_missing_toolkit_explains_what_is_wrong(
    toolkit_env: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    linguistics = toolkit_env

    def failing_import(name: str):
        raise ModuleNotFoundError(name)

    monkeypatch.setattr(
        linguistics, "importlib", types.SimpleNamespace(import_module=failing_import)
    )

    assert linguistics.ensure_toolkit_importable() is False
    error = linguistics.toolkit_error() or ""
    assert "does not exist" in error
    assert "missing" in error


def test_the_toolkit_sources_are_a_real_package() -> None:
    """Guards the pip install: the submodule must look like an installable project."""

    if not TOOLKIT.is_dir():
        pytest.skip("the linguistic toolkit submodule is not checked out")

    assert (TOOLKIT / "pyproject.toml").is_file()
    assert (TOOLKIT / "src" / "pyqt6_linguistic_tools" / "__init__.py").is_file()
    data = (TOOLKIT / "src" / "pyqt6_linguistic_tools" / "data" / "dictionaries.json")
    assert data.is_file()
