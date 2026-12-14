# Shipping a PyQt6 application as a .deb when it needs a Python package that only lives on PyPI

> A practical guide for developers: what "externally-managed-environment" means,
> why `pip install -e` does not help, how `pip install --target` lets a
> Debian-installed program use a PyPI package without touching the system Python,
> how to offer that from a menu window, and why a package meant for
> packages.debian.org must split the installer into a separate package.

## The situation

You have written a Python + PyQt6 application, you package it as a `.deb`, and
users install it with `apt` or `dpkg`. Then you need something that Debian does
not package — or that cannot reasonably be packaged, such as:

- a fast-moving AI/OCR library only published on PyPI;
- ONNX Runtime and a set of OCR engines;
- large model weights (several hundred MB) with their own licences;
- a component that changes release every few weeks.

You cannot put that code inside your `.deb` without breaking Debian's rules
(bundled copies of libraries are not allowed, dependencies must come from the
archive, and a package in `main` must be self-contained). So you want the
application to install it **after** installation, from a menu, on demand.

The naive approach is to run `pip install` from the application. On a modern
Debian system that fails immediately:

```console
$ /usr/bin/python3 -m pip install rapidocr
error: externally-managed-environment

× This environment is externally managed
╰─> To install Python packages system-wide, try apt install python3-xyz, ...
    you may be able to use pipx ...
```

This is **PEP 668**. Debian marks its system Python with an
`EXTERNALLY-MANAGED` file so that `pip` never overwrites files that `apt` owns.
The error is intentional and protects the system from being broken by a second
package manager.

## Three things that do NOT work

### 1. `pip install -e` does not bypass the restriction

`-e` (editable install) is often mentioned as a workaround because "after
installing with `-e` you no longer need to activate a virtual environment". Both
halves of that statement are misleading:

- `pip install -e` into the system Python is **also blocked** by PEP 668. `-e`
  is just a mode that installs a project from a source directory; it is not a
  permission to modify the managed interpreter.
- The "no activation needed" behaviour only appears **inside a virtual
  environment**. `pip install -e .` in a venv creates a console script in
  `venv/bin/` whose shebang points to the venv's Python. Running that script
  uses the venv without activation — but the `/usr/bin/your-app` installed by
  the `.deb` still runs `/usr/bin/python3` and cannot see anything inside the
  venv.

Activation is only a `PATH` convenience. What matters is **which interpreter
runs the program**. A `.deb` application runs the system interpreter, so a
virtual environment is invisible to it unless the program is launched with the
venv's Python or adds that folder to `sys.path`.

### 2. `pip install --user` is blocked too

PEP 668 also refuses `--user` installs into the system Python unless you pass
`--break-system-packages`. Debian's advice is to use `apt`, `pipx` or a venv —
not to modify the system interpreter.

### 3. `--break-system-packages` is not an option for a package

It exists as an escape hatch for stubborn users. It can overwrite
`apt`-managed files (for example a system NumPy), and no Debian reviewer will
accept a package that asks for it. Never use it from your application and do
not tell users to run it.

## What pip itself says: the skippable cases

In pip's own source (`pip/_internal/commands/install.py`) the PEP 668 check is
skipped only when the destination is not "the current environment", i.e. when
`--root`, `--target` or `--prefix` is given:

```python
installing_into_current_environment = (
    not (options.dry_run and options.json_report_file)
    and options.root_path is None
    and options.target_dir is None
    and options.prefix_path is None
)
if installing_into_current_environment and not options.override_externally_managed:
    check_externally_managed()
```

`--target` is the useful one here.

## The clean way: `pip install --target`

```bash
/usr/bin/python3 -m pip install \
    --target "$HOME/.local/share/myapp/ocr-deps" \
    rapidocr onnxruntime
```

What this does:

- writes the wheels and their dependencies into a **plain directory** you own;
- does **not** touch `/usr/lib/python3/dist-packages`;
- does **not** need root, a virtual environment, or activation;
- **does not trigger the PEP 668 error**: the target directory is not the system
  environment, so pip does not consider itself to be modifying the managed
  interpreter;
- is easy to remove or update: delete the directory, or rerun with `--upgrade`.

The catch: the system interpreter does not know about that directory. The
program must put it on the import path. There are two common ways:

**A. A launcher that sets `PYTHONPATH` (recommended for a Debian package).**
The application executes the launcher; the launcher runs the system Python with
the folder on `PYTHONPATH`:

```sh
#!/bin/sh
export PYTHONPATH="$HOME/.local/share/myapp/ocr-deps${PYTHONPATH:+:$PYTHONPATH}"
export MYAPP_MODELS="$HOME/.local/share/myapp/models"
exec /usr/bin/python3 "$HOME/.local/share/myapp/rapidocr_runner.py" "$@"
```

The runner prints the recognized text (or Markdown) to stdout. The main
application only needs a generic **execute a script and read its stdout**
feature, which it can provide without importing anything from PyPI. This is how
an application that runs under the system interpreter can use a PyPI engine
without creating a virtual environment and without modifying Debian's Python.

**B. Adding the folder to `sys.path` in-process.**
The application prepends the folder to `sys.path` and imports the package
directly. It is faster (the engine stays loaded in the process) but the main
package now loads modules installed outside `apt`. Some reviewers are fine with
that when it is opt-in; the Script/launcher route is easier to defend.

## The installation window

The installation must be an **explicit action by the user**, not something that
happens silently at startup:

1. Add a menu entry, for example **Options → Model Manager…**.
2. In that window show the destination folders and their sizes, and a button
   such as **Install OCR engine**.
3. When the user presses it, run `pip install --target <user folder>` from a
   worker thread and stream the output into the window.
4. Keep the packages in a user directory (for example
   `${XDG_DATA_HOME:-$HOME/.local/share}/myapp/...`), never in `/usr`.
5. Provide a button to remove or update them and to delete the folder.
6. Do not fetch anything at package build time or during installation: the
   Debian archive builds offline and users expect `apt install` not to download
   code from PyPI.

A small, honest implementation uses the same `sys.executable -m pip` for the
target install, and writes a launcher for the application:

```python
import subprocess, sys
from pathlib import Path

deps = Path.home() / ".local/share/myapp/ocr-deps"
subprocess.run(
    [sys.executable, "-m", "pip", "install",
     "--disable-pip-version-check", "--no-input", "--upgrade",
     "--target", str(deps), "rapidocr", "onnxruntime"],
    check=True,
)
```

`sys.executable` is the same interpreter that runs the application (usually
`/usr/bin/python3`); `--target` keeps its site-packages untouched.

## Large AI models are a separate download

Model weights are data, not Python packages. They usually:

- are hundreds of megabytes (too large for a `.deb` and for mirrors);
- carry their own licence and provenance, which must be reviewed;
- are downloaded from an upstream hub that needs network access;
- change independently of the application.

Download them from the same window, only when the user asks for it, into the
user's data directory, and verify each file with a pinned SHA-256. That makes
the initial installation small, keeps the licence decision explicit, and lets
the user delete the models to reclaim space.

```
~/.local/share/myapp/ocr-models/
    PP-OCRv6_det_medium.onnx
    PP-OCRv6_rec_medium.onnx
    RapidTable_slanet_plus.onnx
```

Pinning the URL and the checksum also makes the download reproducible: you
always get the model version your code was tested with.

## If you want your package accepted into Debian (packages.debian.org)

Then you must separate the two things:

1. **The core package (`main`)** contains the application, the menu, the generic
   script runner and the plugin discovery. It contains **no** `pip` calls, **no**
   virtual-environment creation, **no** model downloads, and no dependency on
   the pip-only packages. It stays self-contained, builds offline, and its
   dependencies are all Debian packages.
2. **A second package, distributed outside Debian's archive** (GitHub releases,
   your own repository, a PPA, etc.) provides the Model Manager window with the
   `pip install --target` and model-download actions, and configures the core to
   use its launcher.

Why can't the second package be part of the Debian archive? Debian Policy
section 2.2.1 requires packages in `main` to not require software outside
`main`, and the Debian Python Policy expects applications to use the system
Python and Debian-packaged modules. A package that at runtime downloads and
installs executable code from PyPI bypasses `apt`/`dpkg`; it does not meet the
main-area self-containment requirements. (This is also why `pipx` and the venv
advice are directed at users installing applications, not at packages that
install their own dependencies at runtime.)

The separation keeps the core fit for `main` while still offering the
convenient "install OCR from the menu" workflow to users who install the
upstream package. The two packages are independent: the core remains fully
usable without the add-on.

If the package is for `contrib` or a private archive, the same split still
helps: the main package does not carry the installer, and the add-on can be
released independently.

### How the core finds the add-on

A small plugin contract is enough. The add-on exposes an entry point and the
core discovers it:

```toml
# in the add-on's pyproject.toml
[project.entry-points."myapp.plugins"]
ocr = "myapp_ocr.plugin:OcrPlugin"
```

The core imports the plugin lazily, and the plugin configures a generic setting
(for example `ocr/backend = script`, `ocr/script_path = <launcher>`) when the
user installs or selects an engine. If the add-on is missing, the core still
starts and the generic script backend remains available.

## The pattern in one picture

```text
+---------------------------+        menu action        +------------------------------+
|  myapp (Debian main .deb) | ------------------------> |  myapp-ocr (separate .deb)   |
|  no pip, no venv          |                           |  Model Manager window        |
|  generic Script backend   | <------------------------ |  pip install --target        |
+---------------------------+   configures script path  |  downloads models (SHA-256)  |
          |                                             +------------------------------+
          | runs launcher (subprocess)
          v
  /usr/bin/python3  +  PYTHONPATH=~/.local/share/myapp/ocr-deps
  runner reads KSNIP_OCR_MODELS=~/.local/share/myapp/ocr-models
```

## Worked example: ksnip-pyqt6

The ksnip-pyqt6 screenshot tool follows exactly this design:

- `ksnip-pyqt6` is the self-contained package for Debian `main`. Its Model
  Manager (when no plugin is installed) only reports which OCR engines are
  present or how to configure an external script.
- `ksnip-pyqt6-ocr` is a separate package (GitHub releases). Its Model Manager
  offers **RapidOCR** (installed with
  `pip install --target ~/.local/share/ksnip-pyqt6/ocr-deps`) and **PaddleOCR**
  (a private virtual environment).
- The models (PP-OCRv6 detectors/recognisers, the SLANet+ table model) are
  downloaded to `~/.local/share/ksnip-pyqt6/ocr-models` only when the user
  presses **Download OCR models**, with SHA-256 verification.
- The add-on writes a launcher that exports
  `PYTHONPATH` and `KSNIP_OCR_MODELS`, and it points the core's Script backend
  at that launcher. The core package never runs `pip`, never imports the engine
  directly, and never touches the system Python.

## Checklist for developers

- [ ] The main `.deb` has no `pip` calls, no venv creation and no downloads.
- [ ] The main `.deb` works without the add-on.
- [ ] The installation is triggered only from a menu/window action.
- [ ] `pip install --target` writes to a user directory, not to `/usr`.
- [ ] Models are separate, pinned by URL + SHA-256, and downloaded on demand.
- [ ] The application's launcher puts the dependency folder on `PYTHONPATH` (or
      adds it to `sys.path`) and the model folder in an environment variable.
- [ ] Removing the add-on (or deleting its folders) does not break the main
      application.
- [ ] Documentation explains that `sudo pip`, `--break-system-packages`,
      `pip install -e` into the system Python and `--user` are not supported.
- [ ] Tests cover the missing-plugin path and the missing-models path.

## FAQ

**Can I just use a virtual environment inside the add-on?**
Yes. A private venv plus a launcher is equally clean and is what the PaddleOCR
engine does. `--target` is simpler when you only need a directory of packages
and a `PYTHONPATH`: no interpreter copy, no activation, no `pyvenv.cfg`.

**Does `pip install --target` conflict with Debian's Python age?**
It installs wheels resolved for the system Python (for example CPython 3.13 on
Debian 13). The wheels must have a compatible build; pip picks the right ones
from the interpreter it runs under.

**Why not put the wheels in the `.deb`?**
That would bundle copies of libraries managed by Debian, violate the archive
rules and multiply the package size. The user directory also makes updates and
removal independent from `dpkg`.

**What about frozen builds (PyInstaller/Nuitka)?**
There is no system Python to install into. Frozen builds either ship the engine
and models (the Windows OCR build does this) or use an external script. The
menu window is only useful when the application runs on the system Python.

**The add-on is not in Debian: is that a problem?**
For your core package, no: `main` must not depend on it, and it does not. Users
who want the convenience install the add-on from its own release page; users who
do not stay with the core package and an external script.
