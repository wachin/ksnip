# Build the Windows portable ZIP with Nuitka --standalone.
#
# Nuitka (not PyInstaller, not onefile) is used because the research measured
# a lower VirusTotal false-positive rate for standalone Nuitka builds. Do not
# add UPX or any other packer: packing is what turns heuristic detections into
# reports.
#
# Nuitka 4.1.3 is pinned on purpose. Nuitka 2.x attaches the constants blob to
# the resulting .exe as a 6 MB RT_RCDATA resource; 4.x with MSVC links it into
# .rdata instead. The clean Lucio reference build uses 4.1.3 and has no RCDATA.
#
# -Ocr builds the optional variant that ships the RapidOCR engine and its models
# (ONNX Runtime), so OCR works on a machine without Python. The plain variant
# stays small and hides the model manager, which can do nothing there.
#
# The PP-OCRv6 small detector and recogniser that the rapidocr wheel bundles
# (~25 MB compressed) power the default speed profile and are 93-96 % faster than
# the Medium models, so they are kept: the OCR artifact grows from ~296 MB to
# ~321 MB, within the 350 MB size target. -NoSmallModels drops them to build a
# smaller artifact.
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$Arch = "x64",
    [switch]$Ocr,
    [switch]$NoSmallModels
)

$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "UTF-8"

# Forward slashes are used throughout: PowerShell and Python accept them on
# Windows, and they survive the YAML/JSON layers that carry this file.
$Root = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$Build = Join-Path $Root "build"
$NuitkaOutput = Join-Path $Build "nuitka"
$Suffix = if ($Ocr) { "OCR-" } else { "" }
$PortableName = "ksnip-pyqt6-$Version-Windows-$Arch-${Suffix}portable"
$Staging = Join-Path $Build $PortableName
$Zip = Join-Path $Build "$PortableName.zip"

$parts = $Version.Split(".")
while ($parts.Count -lt 4) { $parts += "0" }
$WindowsVersion = ($parts[0..3] -join ".")

New-Item -ItemType Directory -Force -Path $NuitkaOutput | Out-Null
Remove-Item (Join-Path $NuitkaOutput "*") -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $Staging -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $Zip -Force -ErrorAction SilentlyContinue

Write-Output "Building ksnip-pyqt6 $Version for Windows $Arch (OCR: $([bool]$Ocr))"

# The linguistic toolkit (spell checking, thesaurus and the Dictionary Download
# Manager) is a git submodule that is installed as a regular package: Nuitka then
# compiles it with the application instead of shipping a copy of its sources, and
# the packaged build resolves it with a plain import.
$ToolkitSource = Join-Path $Root "libs/pyqt6-linguistic-tools"
if (-not (Test-Path (Join-Path $ToolkitSource "pyproject.toml"))) {
    throw "the linguistic toolkit submodule is missing under libs/pyqt6-linguistic-tools; check out the repository with --recursive"
}
python -m pip install --no-deps --force-reinstall $ToolkitSource
if ($LASTEXITCODE -ne 0) { throw "installing the linguistic toolkit failed with exit code $LASTEXITCODE" }
python -c "import pyqt6_linguistic_tools, spylls, pythes"
if ($LASTEXITCODE -ne 0) { throw "the linguistic toolkit is not importable after installing it" }
Write-Output "Installed the linguistic toolkit from $ToolkitSource"

# Optional OCR engine. The models are pinned by URL and SHA-256 in
# ksnip_py/ocr_rapidocr.py and downloaded here, so the installer ships them and
# the user needs neither Python nor an internet connection for OCR.
$OcrArgs = @()
if ($Ocr) {
    python -m pip install "rapidocr==3.10.0" "rapid-table==3.0.2" "onnxruntime==1.32.0"
    if ($LASTEXITCODE -ne 0) { throw "installing RapidOCR failed with exit code $LASTEXITCODE" }
    python (Join-Path $Root "packaging/scripts/fetch_ocr_models.py") --dest (Join-Path $Root "ksnip_py/ocr_models")
    if ($LASTEXITCODE -ne 0) { throw "fetching the OCR models failed with exit code $LASTEXITCODE" }
    $OcrArgs = @(
        "--include-package=rapidocr",
        "--include-package-data=rapidocr",
        "--include-package=onnxruntime",
        "--include-package=rapid_table",
        "--include-package-data=rapid_table",
        "--include-data-dir=$Root/ksnip_py/ocr_models=ksnip_py/ocr_models"
    )
    Write-Output "Installed RapidOCR and its models"
}

$NuitkaArgs = @(
    "--standalone",
    "--assume-yes-for-downloads",
    "--remove-output",
    "--msvc=latest",
    "--enable-plugin=pyqt6",
    "--windows-console-mode=disable",
    "--windows-icon-from-ico=$Root/packaging/windows/ksnip.ico",
    "--company-name=ksnip",
    "--product-name=ksnip-pyqt6",
    "--file-description=ksnip-pyqt6 screenshot and annotation tool",
    "--file-version=$WindowsVersion",
    "--product-version=$WindowsVersion",
    "--copyright=Copyright (c) 2026 ksnip contributors",
    "--include-package=ksnip_py",
    "--include-data-dir=$Root/ksnip_py/icons=ksnip_py/icons",
    "--include-data-dir=$Root/ksnip_py/stickers=ksnip_py/stickers",
    "--include-data-dir=$Root/ksnip_py/translations=ksnip_py/translations",
    "--include-data-dir=$Root/ksnip_py/licenses=ksnip_py/licenses",
    "--include-package=pyqt6_linguistic_tools",
    "--include-package=spylls",
    "--include-package=pythes",
    "--include-package-data=pyqt6_linguistic_tools",
    "--nofollow-import-to=PyQt6.QtDBus",
    "--nofollow-import-to=paddleocr",
    "--nofollow-import-to=paddlepaddle",
    "--nofollow-import-to=paddlex",
    "--nofollow-import-to=modelscope",
    "--nofollow-import-to=markdownify",
    "--output-filename=ksnip-pyqt6.exe",
    "--output-dir=$NuitkaOutput"
) + $OcrArgs + @((Join-Path $Root "run_ksnip.py"))

python -m nuitka @NuitkaArgs
if ($LASTEXITCODE -ne 0) { throw "Nuitka failed with exit code $LASTEXITCODE" }

$builtExe = Get-ChildItem -Path $NuitkaOutput -Recurse -Filter "ksnip-pyqt6.exe" |
    Select-Object -First 1
if (-not $builtExe) { throw "Nuitka output executable was not found under $NuitkaOutput" }

# The rapidocr wheel bundles its own PP-OCRv6 small models (about 30 MB, ~25 MB
# compressed). The fast and balanced speed profiles use them (93-96 % faster than
# Medium, within one accuracy point on the samples), so they are kept by default.
# -NoSmallModels removes them, which lowers the artifact by ~25 MB but makes the
# profiles fall back to the Medium models.
$bundledModels = Join-Path $builtExe.Directory.FullName "rapidocr/models"
if ($NoSmallModels) {
    Write-Output "dropping the bundled PP-OCRv6 small models (-NoSmallModels)"
    if (Test-Path $bundledModels) {
        Get-ChildItem $bundledModels -Filter "PP-OCRv6_*_small.onnx" -ErrorAction SilentlyContinue |
            ForEach-Object {
                Write-Output "removing model $($_.Name)"
                Remove-Item $_.FullName -Force
            }
    }
} else {
    Write-Output "keeping the bundled PP-OCRv6 small models (fast/balanced profiles)"
}

# --version exits inside argparse, before QApplication exists, so it cannot
# catch a missing Qt platform plugin or a Windows-only startup error. This runs
# after QApplication and constructs the main window.
try {
    $env:QT_QPA_PLATFORM = "offscreen"
    $smokeOutput = (& $builtExe.FullName --smoke-test 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0) {
        throw "the built executable failed --smoke-test with exit code $LASTEXITCODE`n$smokeOutput"
    }
    Write-Output $smokeOutput.Trim()
    # A missing toolkit does not crash the application: it only disables the
    # Dictionary Download Manager, so assert the diagnostic instead of the exit code.
    if ($smokeOutput -notmatch "linguistic toolkit available") {
        throw "the packaged build cannot import the linguistic toolkit, so the Dictionary Download Manager stays disabled.`n$smokeOutput"
    }
    if ($Ocr) {
        if ($smokeOutput -notmatch "OCR engine RapidOCR") {
            throw "the OCR variant cannot import RapidOCR.`n$smokeOutput"
        }
        if ($smokeOutput -notmatch "OCR available: True") {
            throw "the OCR variant cannot find its models.`n$smokeOutput"
        }
        if ($smokeOutput -notmatch "tables: True") {
            throw "the OCR variant cannot recognise tables.`n$smokeOutput"
        }
    } elseif ($smokeOutput -match "OCR engine RapidOCR") {
        throw "the plain variant must not ship the OCR engine.`n$smokeOutput"
    }
} finally {
    Remove-Item Env:\QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}

# Copy the CONTENTS of the .dist directory. Copying the directory itself
# would nest it inside the staging folder.
New-Item -ItemType Directory -Force -Path $Staging | Out-Null
Copy-Item (Join-Path $builtExe.Directory.FullName "*") $Staging -Recurse -Force
# The licence was renamed from LICENSE.txt to LICENSE: accept either name instead
# of hard-coding one, so a future rename cannot break the release build.
$License = Get-ChildItem -Path $Root -File |
    Where-Object { $_.Name -in @("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING") } |
    Select-Object -First 1
if (-not $License) { throw "no licence file found in $Root" }
Copy-Item $License.FullName (Join-Path $Staging "COPYING") -Force
Copy-Item (Join-Path $Root "README.md") (Join-Path $Staging "README.md") -Force

# Build the ZIP with Python: PowerShell 5.1 writes backslash entry names.
python (Join-Path $Root "packaging/scripts/make_portable_zip.py") `
  $Staging $Zip --prefix $PortableName `
  --require "ksnip-pyqt6.exe" --require "COPYING"
if ($LASTEXITCODE -ne 0) { throw "Portable ZIP creation failed with exit code $LASTEXITCODE" }

Write-Output "Created $Zip"
