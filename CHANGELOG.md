# Change log

## Unreleased

### Debian packaging: the core no longer installs OCR packages

* The core Model Manager no longer offers PaddleOCR cards, runs `pip` or
  downloads models. On a Debian installation that violated the main-area
  self-containment rules, and PEP 668 blocks `pip` on the system Python anyway.
  The dialog now only reports the OCR engines present in the installation and
  how to configure an external script. Engines and models are installed by the
  optional `ksnip-pyqt6-ocr` plugin package (RapidOCR with `pip install
  --target`, PaddleOCR in a private virtual environment), each with its own
  Model Manager window.
* The default OCR backend is `script` when PaddleOCR is not importable, and the
  PaddleOCR backend entries only appear in Settings when PaddleOCR is already
  importable. Error messages no longer tell users to run `pip`.
* The **OCR Text Recognition (tables + Markdown)** action is available when the
  optional OCR plugin configured a structure script, and the core delegates the
  table mode to it (Markdown or HTML); the Script backend keeps its mode.
* New guides `docs/PYPI_PACKAGES_IN_DEBIAN.md` (English) and
  `docs/PYPI_PACKAGES_IN_DEBIAN_ES.md` (Spanish) explain PEP 668, `pip install
  --target`, the installation window and the separate add-on package.

## ksnip_py 0.5.0 - 2026-12-05

### Translations for the new OCR and diagnostics entries

* The four OCR menu entries, the *Diagnostics* submenu (start/stop logging, open log
  folder), the pre-load checkbox and the speed-profile combo are now translated into
  all 41 languages shipped in `ksnip_py/translations`. The strings were added with
  `packaging/scripts/translate_new_ocr_strings.py` (machine-assisted for the first
  languages, hand-written for the rest after the free service hit its rate limit) and
  the `.qm` catalogs were recompiled; a review by native speakers is welcome.
* New `docs/I18N_TRANSLATIONS_ES.md` explains how to keep translating the remaining
  strings a few languages per day with the free MyMemory quota, with a six-day plan,
  the quota limits and how to check the result. The script gained `--report` (state
  per language) and now also fills messages that exist but are still unfinished.

### OCR crash on Windows fixed and a diagnostic log added

* Fixed the crash that looked like a freeze: **onnxruntime must be imported before
  PyQt6 on Windows**. Importing it afterwards (the OCR worker did it on first use)
  killed the process with an access violation (0xC0000005) right after
  `[RapidTable] Using engine_name: onnxruntime`, with no traceback. `app.py` now
  imports it before PyQt6 and the OCR worker reuses the loaded module; a table with
  the small models takes ~5 s again.
* New **Options → Diagnostics**: *Start logging to file…*, *Stop logging* and *Open
  log folder*. The log records the open image (full path and size), the chosen OCR
  entry with its engine and models, the click time, the elapsed time, the number of
  characters and the end time, plus OCR heartbeats every 10 s (so a stuck OCR is
  visible), tray/window events, Qt warnings and uncaught exceptions. Starting a new
  session renames the previous file to `name.previous-<timestamp>.log`, and the log
  resumes automatically after a restart. Each file ends with `session-stop`; if it is
  missing, the process was killed or hung.
* The start-up OCR pre-warm is off by default on Windows (opt-in in Settings) so the
  first OCR never runs while the engine is still being built in the background.

### OCR on Windows is RapidOCR only

* On Windows the application never uses PaddleOCR: its backends are hidden from
  *Settings → OCR*, any stored one is mapped to the integrated RapidOCR engine, the
  Model Manager no longer offers PaddleOCR cards and the progress dialog is the
  RapidOCR one (title *RapidOCR*, "a few seconds" wording) instead of Paddle's
  "1-3 minutes" layout dialog.
* The RapidOCR engine and the SLANet+ table model are also created under the same
  lock as the inference, because creating an ONNX session while another thread was
  inferring could stall the application on Windows; the start-up pre-warm no longer
  builds the table model either.

### OCR menu entries always use the integrated engine

* The two *Tables + Markdown* entries called the PaddleOCR structure backend when
  PaddleOCR happened to be installed (a source checkout), so they ignored the
  small/large selection, showed Paddle's "1-3 minutes" progress message and took
  minutes instead of seconds. They now force the integrated table engine
  (`rapidocr_structure`); on this machine a small-model table takes ~3 s and a
  large-model one ~74 s, against ~2.5 min with the wrong backend.
* Clicking an OCR entry while another OCR is still running now says so in the status
  bar instead of doing nothing silently.

### Bigger selection handles for every tool

* The corner and edge handles of every annotation, the callout tail and the group
  resize handles are now 10 px squares with a 10 px grab radius (they were 6-7 px),
  and the rotation handle grew to 16 px. Selecting, resizing and reshaping no longer
  requires pixel-perfect aim.

### Callout text no longer grows with the stroke width, and a Windows UI font

* The callout text used to take its size from the outline width (`pen_width * 4`)
  when the item had no font size of its own, so a thick stroke made the text and the
  whole bubble grow (the report from Windows 11: a 30x thicker outline and a much
  bigger bubble). New callouts store the text size explicitly; older ones are capped
  at 24 pt, so their appearance is unchanged for normal widths (3 -> 12 pt) and no
  longer explodes.
* On Windows the UI font is now resolved at run time among *Segoe UI* (Windows
  Vista+), *Calibri*, *Tahoma* and *Arial* (present in every Windows). If none is
  found, Qt keeps the font it already chose; nothing changes on Linux.

### Renaming a tab works with case-only names on Windows

* *Rename* in the tab context menu now renames "photo.png" to "Photo.png" on Windows
  instead of answering that the file already exists (the file system is
  case-insensitive, so the target pointed at the same file). The rename goes through
  a temporary name; failures are written to the diagnostics log and the error message
  includes the reason.
* Tests cover the normal rename, the missing extension, an existing target, an
  invalid name and the case-only rename.

### Tray icon toggles the window

* With the tray icon enabled (the default), a single click now toggles the window:
  it restores it when it is hidden or minimized and hides it to the tray when it is
  already in front, so the icon behaves like the Windows taskbar button. A double
  click always restores the window, and a configured capture default action keeps
  working unchanged.

### Faster OCR on Windows (OCR build)

* The integrated RapidOCR engine no longer upscales small screenshots: the detection
  limit is `max` (1280 px by default) instead of `min`/736 px, the orientation
  classifier is skipped and the CPU memory arena is reused. On the samples this is
  29-41 % faster than the previous behaviour with the same accuracy (measured in the
  same process; see `docs/ocr-performance-windows.md`).
* New *Settings -> OCR -> Speed profile* (`fast` 960 px, `balanced` 1280 px,
  `accurate` = the previous behaviour) and *Pre-load the OCR engine at start-up*
  (pre-warms the engine three seconds after the window opens; on by default).
* The table path (`tables + Markdown`) reuses the text engine instead of building a
  second RapidOCR with its own ONNX sessions, and rapid-table's progress bar is
  silenced. The matcher now also recovers the merged *Total* row of the English
  sample table.
* The *Options* menu offers four OCR entries in the OCR build, labelled with the
  measured time and accuracy: *Text OCR (small model, 1-4 s, accuracy 0.99)* and
  *Tables + Markdown (small model, 3-5 s, accuracy 0.99, weaker on symbols)* (both
  marked with an arrow as the recommendation) plus the *large model* variants
  (33-105 s and 66-80 s), so the user can choose between speed and precision. The
  labels warn that the small models are weaker on rare symbols: on the symbols table
  the large model produced 516 characters and the small one 481, losing the ñ, the ü,
  several diacritics and the spaces. The classic entries stay for PaddleOCR and the
  external script.
* `--ocr-self-test` now prints the stage breakdown (detection / classification /
  recognition, and the table structure apart from its OCR), the number of lines, the
  detector input size and the CPU use; `--ocr-self-test-profile` and
  `--ocr-self-test-models` select what to measure.
* Measured where the time goes: recognition is 67-78 % of the OCR, detection 18-30 %,
  the table structure 0.3-0.4 s, and the process only uses 37-48 % of the logical
  cores. More ONNX threads help at most 20 % (below the 30 % threshold), so they are
  documented but not enabled.
* The PP-OCRv6 **small** models (already in the rapidocr wheel, 29.7 MB) are 93-96 %
  faster: 1.4 s instead of 32.8 s on the hard text, 4.8 s instead of 71.5 s on the
  Spanish table, with accuracy within one point and accents, ñ, ü and ¿? intact.
  The `balanced` (default) and `fast` profiles now use them when they are installed
  (falling back to Medium otherwise); `accurate` keeps the Medium models. The OCR
  artifact ships them (~25 MB compressed, 296 -> ~321 MB) and the size target moves
  from 300 MB to 350 MB; `build-windows-portable.ps1 -NoSmallModels` builds a
  smaller artifact without them.
* `--ocr-self-test` reports the import, engine construction, cold and warm inference
  times, `--ocr-self-test-repeat N` repeats the recognition, and
  `packaging/scripts/measure_ocr.py` measures the samples and compares profiles.

## ksnip_py 0.4.0 - 2026-12-01

### Optional OCR build for Windows (RapidOCR)

* New: A second Windows installer and portable ZIP (`...-Windows-x64-OCR-setup.exe`,
  `...-Windows-x64-OCR-portable.zip`) ship the **RapidOCR** engine (ONNX Runtime)
  with pinned PP-OCRv6 Medium models and extra PP-OCRv5 recognition models for
  Korean, Cyrillic, Arabic, Devanagari, Greek, Thai and Slavic, so OCR works on a
  machine without Python and without downloads.
* New: `Configuración → OCR → Backend` offers *RapidOCR (integrated)* with a
  language-family selector, plus *RapidOCR (tables + Markdown)* and *(tables +
  HTML)*: the SLANet+ table model is bundled and the cell text is converted to
  GitHub-flavoured Markdown (merged cells are laid out as empty cells). The plain
  Windows build hides the PaddleOCR entries, which cannot work without Python.
* New: The plain Windows build hides **Options → Model Manager…** (nothing can be
  installed there); the OCR build shows the integrated engine card instead.
* New: `--ocr-self-test IMAGE` runs the integrated engine from the command line and
  `--smoke-test` reports the engine and its models, which the release build asserts.
* Packaging: `packaging/scripts/fetch_ocr_models.py` downloads the models with their
  SHA-256, and `build-windows-portable.ps1 -Ocr` adds the engine to Nuitka.
* New: OCR samples to try the feature and compare machines:
  `samples/ocr-tables/` (a clean Excel table plus one full of awkward characters,
  with the `.xlsx`, the scripts that build them and the expected Markdown) and
  `samples/ocr-text/` (a small, low-contrast, blurred and grainy text image with its
  exact text). The README points at both.
* New: `tests_py/test_ocr_performance.py` times the three sample images and writes
  `build/ocr-performance.json` with the seconds and a rough accuracy score; it is
  opt-in with `KSNIP_OCR_PERF=1`. `--ocr-self-test` prints the elapsed time and
  `--ocr-self-test-table` times the table path of a packaged build.

## ksnip_py 0.3.1 - 2026-12-01

### Windows build: dictionary download manager

* Fixed: The 0.3.0 Windows portable ZIP and installer did not include
  `pyqt6-linguistic-tools`, so **Options → Dictionary Download Manager…** stayed
  disabled. The build now installs the toolkit with
  `pip install --no-deps libs/pyqt6-linguistic-tools`, Nuitka compiles
  `pyqt6_linguistic_tools`, `spylls` and `pythes` together with the package data
  (`data/dictionaries.json`, icons and translations), and the build fails when the
  packaged executable cannot import the toolkit.
* Changed: `ksnip_py.linguistics` tries a plain `import pyqt6_linguistic_tools`
  first and only falls back to the `libs/pyqt6-linguistic-tools` submodule in a
  development checkout, so the same code works installed or vendored.
* Added: `--smoke-test` prints whether the toolkit is available and whether the
  dictionary manager is enabled, which the release build asserts.

## ksnip_py 0.3.0 - 2026-12-01

### Release build

* Fixed: The Windows portable build copies the licence by name (`LICENSE`,
  `LICENSE.txt`, `LICENSE.md` or `COPYING`) instead of a hard-coded `LICENSE.txt`.
  After the licence was renamed to `LICENSE` the hard-coded path stopped the Windows
  job, the installer and the release job.

### Spell checking, dictionary manager and menu fixes

* New: Spell checking in text annotations uses the bundled
  `pyqt6-linguistic-tools` toolkit on Windows, with verified dictionary
  downloads from **Options → Dictionary Download Manager…**.
* New: On Linux and macOS spell checking keeps using the system `hunspell`
  program, even when the toolkit submodule is present.
* New: The dictionary manager shows the toolkit About window with the project
  credits and its own window icon.
* Fixed: Menu shortcut labels were drawn twice under the "system" theme, where
  the native style draws the shortcut itself and the menu repainted it. The
  repaint now happens only when the wrapped style removed the label.
* New: Each installed model card has an **Open folder** button that shows the
  model files in the desktop file manager (Explorer on Windows). The OCR cards
  open the Paddle cache (`~/.paddlex/official_models`, or `~/.paddleocr` when
  only the legacy folder exists) and the external script card opens the folder
  of the configured script.
* Fixed: **Open** used the style's standard icon, which the light theme tinted to
  a solid dark silhouette (a black blob). It now ships its own icon in both
  themes, `icons/light/open.svg` and `icons/dark/open.svg`.
* Fixed: Menu items that carry an icon were flattened to a solid silhouette by
  the enabled-item tint, so two-colour icons such as the dictionary manager or
  the cursor lost their colours. The base style now draws enabled items that have
  an icon, and only icon-less items keep the tinted text and shortcut.
* New: **Include Mouse Cursor** (`File → New Screenshot`) has its own icon in
  both themes, `icons/*/includeCursor.svg`: a capture frame with the pointer
  inside it.
* New: **Dictionary Download Manager…** uses the toolkit's application icon,
  adapted per theme as `icons/light/pyqt6_linguistic_tools.svg` and
  `icons/dark/pyqt6_linguistic_tools.svg`.
* Fixed: Enabled icons are no longer tinted. Only the disabled state keeps the
  theme tint, so multi-colour system icons such as Print, Print Preview and Quit
  are readable instead of becoming flat silhouettes.
* Fixed: The dark Wayland icon drew a white glyph on a light disc, which read as
  a plain circle; the glyph is dark again. The dark cursor-capture icons were
  recoloured to match the rest of the set.
* New: `tools/render_icon_sheets.py` renders both icon sets at toolbar size on
  their theme backgrounds, for reviewing new or edited icons.
* Fixed: Changing **Scheme colors** did not reach a text editor that was already
  open: the underline colour was resolved once, when the editor opened. Saving the
  settings now re-resolves it with the new scheme and repaints every open editor.
* Changed: The Arrange drop-down draws its icons at 32 px with double-height
  rows, so the stacked-squares glyphs can be told apart at a glance. The icon box
  is fixed with style sheets: growing only the style metric let the native
  Windows styles stretch the glyphs to the row height.
* Added: An **Arrange** button in the main toolbar with the composite stacking
  icon; clicking it opens every order command in one menu, like LibreOffice's
  Arrange drop-down.
* Added: Stacking order for every annotation, with LibreOffice-style commands:
  **Bring to front** (`Ctrl+Shift+Up`), **Bring forward** (`Ctrl+Up`), **Send
  backward** (`Ctrl+Down`), **Send to back** (`Ctrl+Shift+Down`), **In front of
  object** and **Behind object** (click the reference object), and **Reverse
  order** (two or more items selected). They live in `Edit → Annotation Items`
  and in the right-click **Order** menu, and each one has its own icon in both
  themes.
* Fixed: Resizing a text box crashed the application with `AttributeError: type
  object 'Qt' has no attribute 'CursorStyle'` as soon as the pointer reached the
  left or right handle of a text item.
* Changed: The **Text** tool creates a **filled red box with white text** by
  default, so the letters stay readable over the screenshot. The property toolbar
  still offers the other fill modes, and a fill mode the user picked on purpose is
  kept (the one-time migration only replaces the old default).
* Fixed: Changing the colour while the Rectangle or Ellipse tool is active now
  repaints the shape that was just drawn (it stays selected, but the colour was
  only applied in Select mode, so nothing seemed to happen).
* Fixed: The palette's translucent swatches were drawn as a two-by-two patchwork
  and read as damaged colours; they use a fine checkerboard now, and the custom
  colour button shows a colour swatch instead of an ellipsis that some fonts
  rendered as an empty box.
* Added: Callout tool in the left toolbar (`Q`) with three shapes: rectangular,
  round and cloud. Drag to draw the bubble, type inside, and drag the handle at the
  tail tip to point it anywhere; the three variants are picked from the button
  drop-down and are also applied to the selected callout. Each callout keeps its
  own shape, stroke and fill, and is saved in `.ksnip` projects and SVG exports.
* Added: The `Build packages` workflow now publishes the release itself (on a `v*`
  tag, or with a manual run that names the tag): the Debian package, the AppImage,
  the macOS archive, the Windows portable ZIP and the Windows installer are
  flattened into one folder, a single `SHA256SUMS.txt` is written from that folder
  (bare file names, so `sha256sum -c` works) and everything is attached to the
  release. Build jobs no longer require hand-made releases, and a manual run with
  an empty tag only builds.
* Added: `tests_py/test_ci_release.py` guards the pattern: flat download, bare
  names, one checksum file, distinct executable names per platform and that no
  build job writes its own checksum.
* Added: Mirror horizontally / Mirror vertically buttons in the main toolbar (and in
  the Edit and right-click menus). They flip the selected annotations around the
  selection centre, or the whole screenshot when nothing is selected, and have their
  own light and dark icons, drawn by Washington (wachin).
* Changed: The Crop button in the main toolbar shows only its icon now, to make room
  for the two mirror buttons; its name appears in the tooltip.
* Added: The callout tail follows the bubble as it grows: the tip keeps its direction
  and its distance from the outline, so it moves down (or to the side) with the
  bubble instead of being swallowed by it.
* Fixed: Escape on a callout whose text was not changed closed the editor but left
  the Callout tool active, so clicking the bubble reopened it and Escape looked
  broken (it happened with all three shapes). Escape now always returns to Select.
* Fixed: Escape sometimes did nothing while editing a callout: the editor had lost
  the keyboard focus (for example after opening it from the right-click menu). The
  canvas and the main window now also handle Escape, and the editor takes the focus
  back when it opens.
* Fixed: Reopening a callout's editor (or pressing Escape) made it grow and deform
  a little each time: the growth cap was recomputed from the current size and the
  editor refitted the text on open. The width the user drew is now stored with the
  item (`callout_base_width`) and every fit is capped against it, and opening the
  editor no longer refits.
* Added: The right-click menu of a callout offers "Edit text" ("Editar texto")
  again, opening the editor with its current text. It also appears for the text
  pointer and text arrow, which are edited in the text dialog.
* Fixed: A small callout could jump to 240 px wide while typing (the width cap had
  a hard floor), which left the cloud flat and deformed. The growth is now capped at
  1.6x the width the user drew, the cloud keeps a minimum height of half its width so
  the bumps survive, and finishing the edit (Escape) no longer changes the size.
* Fixed: The first words of a callout could still vanish on certain words (for
  example typing the "n" of "están"): the editor measured the text 4 px wider than
  its real text area (the internal padding), so the box came out one line short and
  Qt scrolled the beginning out of view. The measurement now uses the real width,
  the callout editor has no inner padding, the bubble grows if the document still
  overflows and the scroll is reset after the layout pass.
* Fixed: While typing in a growing callout the first lines could disappear: the
  editor had a few pixels of vertical overflow and Qt scrolled it. The editor now
  keeps the top visible whenever the text fits, with a bit more vertical room.
* Added: Escape finishes the callout text and switches to the Select tool, so the
  bubble can be moved right away (Shift+Escape still cancels the edit).
* Added: When dragging to create a callout, the release point is the tail tip: the
  last stretch of the drag (about a quarter of it, clamped) becomes the tail, so
  releasing over the character's mouth leaves the tail pointing exactly there. The
  preview shows the same split while dragging.
* Changed: The cloud callout now looks like a comic thought bubble: rounded bumps
  around the cloud and a trail of three shrinking circles instead of the triangular
  tail. The toolbar icon was redrawn to match.
* Changed: The text area follows the shape: the cloud and the round callout inset
  the text so it stays inside the bumps and the rounded corners, and the fitting and
  the growth use that same area, so the space is used as much as the shape allows
  and the bubble still grows in height when the text does not fit.
* Added: The Callout tool shows its silhouette (bubble outline plus the two sides
  of the tail) while dragging, so the shape and where the tail will point are
  visible before releasing, like the Rectangle tool.
* Fixed: The callout tail handle can be grabbed with the Callout tool still active;
  before, clicking the tip missed the item (it is a polygon vertex) and started a
  new callout instead of moving the tail.
* Fixed: Switching tools rebuilt the properties bar with `clear()` + `addWidget()`
  on every change, which made it flicker and left ghost strips behind the menus.
  The groups are now added once and only their visibility changes.
* Fixed: The inline text editor only ignores popup menus that belong to its own
  window, so a popup left elsewhere cannot keep an editor open forever.
* Changed: The callout text editor is transparent and centred, so the bubble
  behind it stays visible while typing instead of a solid box.
* Added: The callout bubble grows while typing so the text always fits (width up to
  520 px, then it wraps and grows in height). It never shrinks below the size the
  user drew.
* Added: `ksnip_py/callout.py`, a self-contained PyQt6 module with the callout
  geometry, tail, text fitting and painting, reusable in other PyQt6 projects.
* Added: Spanish names for the callout tool and its shapes: "Globo de texto",
  "Globo rectangular", "Globo redondeado" and "Globo de nube".
* Fixed: Restyling the inline editor on every repaint re-entered the spell checker
  and could recurse; the style is now applied only when it changes.
* Fixed: The callout tail is anchored inside the bubble, so the cloud no longer
  leaves the tail floating apart from its bumpy outline.
* Changed: Callouts use the comic defaults: white bubble, black outline and black
  text. The bubble fill is its own `fill_color`, so the stroke colour only changes
  the outline.
* Changed: Rectangle, Ellipse, Number and Text Arrow now pick their fill mode
  from the same drop-down as Text (two modes for the shapes and the text arrow,
  three for the numbers) instead of the button that cycled through them.
* Changed: The Arrange drop-down uses the same tighter rows (40 px instead of
  48 px); the icons and the font stay the same.
* Changed: The Text fill mode menu uses tighter rows (40 px instead of 48 px);
  the 32 px icons and the font stay the same.
* Added: The Text tool's fill mode is a drop-down like Arrange: Border and Fill,
  Border and No Fill, No Border and No Fill, with their `fillType_*` icons. The
  button shows the active mode, the menu marks it with a check, and choosing a mode
  also applies it to the text that is selected.
* Changed: The properties bar under the main toolbar got bigger icons: 22 px
  icons and 28 px controls instead of 16 px and 22 px, so the bar is as tall as the
  main toolbar (38 px) and the glyphs read at the same size.
* Fixed: Dragging an annotation ran the whole interface refresh on **every**
  mouse move (`changed` was emitted by `_mark_dirty()`), which cost ~300 ms per
  step. The signal is now emitted once, when the drag ends: moving and resizing
  went from 303 ms to 2.5 ms per step.
* Changed: At 100% zoom the items are drawn directly instead of cloning every
  item on every frame, which cuts the repaint of a busy canvas (30 items) from
  9 ms to 5.5 ms.
* Changed: Repainting during a drag reuses the scaled screenshot instead of
  scaling it again on every mouse move (measured 4.9 ms → 1.7 ms per frame for a
  1366×705 image).
* Added: A multiple selection gets **one box with eight handles** around every
  selected item, and dragging an edge or a corner rescales the whole group
  (Inkscape-like: each item keeps its dashed frame). `Shift` while dragging a
  corner keeps the original proportions. The stroke width stays as it was, while
  text and number sizes grow with the box; one `Ctrl+Z` undoes the whole gesture.
* Fixed: `Shift`+click now also extends the selection while the Rectangle,
  Ellipse or another drawing tool is active (before, only the arrow tool did it, so
  the group box never appeared while drawing). The group handles also work with a
  drawing tool, and the status bar reports how many elements are selected.
* Changed: `Shift`+click also adds or removes an item from a multiple selection,
  as in LibreOffice; `Ctrl`+click keeps working. That makes it easy to select two
  items and use **Reverse Order**, which needs two or more.
* Changed: The main toolbar shows **Save**, **Copy**, **Undo** and **Redo** as
  icons only, which frees room for the rest of the bar; hovering still names them
  and shows their shortcut.
* Changed: The **Text** tool follows Illustrator now: **Esc finishes the edit and
  keeps the text** (`Shift+Esc` cancels), and clicking an existing text with the
  Text tool edits it instead of grabbing it.
* Fixed: Closing the application while a text was being edited lost nothing before,
  but it was never committed against the unsaved-changes check; the inline edit is
  now committed before asking.
* Fixed: Typing in the text editor was very slow on Windows because every word
  computed its suggestions with Spylls (~1.6 s per word). Suggestions are now
  computed only when the context menu asks for them, and the dictionary is loaded
  in the background shortly after the window appears. Measured: 171 ms → 0.9 ms
  per keystroke.
* Fixed: The **Text** tool looked broken on Windows: the inline editor lost the
  focus to the toolbar button right after it opened (activation change), which
  accepted an empty text and deleted the new item. The editor now ignores that
  focus change while it is empty and takes the focus back, so typing works; its
  tests cover the focus reasons.
* Fixed: Restoring the window from the system tray brought a maximized window
  back at its small normal size on Windows, because the tray restore called
  `showNormal()` unconditionally. `hide_to_tray()` now records the maximized or
  full-screen state and `show_from_tray()` reapplies it, so the window comes back
  exactly as it was.
* Fixed: Minimizing to the tray could leave the window mapped: hiding while the
  native minimize was still in flight let Windows map it again. The hide now
  waits one event-loop turn and only runs if the window is still minimized.
* Fixed: Closing or minimizing to the tray never reached `closeEvent()`, so
  **Remember capture window size and position** was not saved. The geometry is
  now persisted before the window is hidden.
* Fixed: The Model Manager reports the real pip or Paddle failure, keeps a log
  at `<appdata>/ksnip-pyqt6/logs/model-manager.log` and offers a Show log
  button instead of a generic "installation failed".
* New: The PaddleOCR Structure card announces the real download size (~1.8 GB)
  and installs exactly the models the OCR action loads.
* Docs: `docs/SPELLCHECK.md`, and `docs/ocr-samples/` with a sample workbook,
  its capture, the OCR result and measured accuracy at two resolutions.
* Docs: The README documents OCR on Windows from a source checkout (Model
  Manager, backends, cache, verified versions), spell checking with the
  Dictionary Download Manager, and the corrected sizes and Python versions
  (3.11 or 3.12, not 3.13). `docs/WINDOWS_OCR_SETUP.md` was updated to match.

## ksnip_py 0.2.2 OCR plugin and packaging update - 2026-11-25

### Core OCR fixes and plugin architecture

* Fixed: The main OCR action now honors the OCR backend selected in Settings
  instead of always invoking PaddleOCR. This makes the Script backend usable
  from packaged builds.
* Fixed: The Model Manager now reads the configured external OCR script from
  `ocr/script_path` instead of the nonexistent `ocr/external_script_path` key.
* New: Optional OCR plugins are discovered through the `ksnip_py.ocr`
  entry-point group with API version 1. Broken, incompatible, or duplicate
  plugins are isolated and do not prevent the core application from starting.
* New: `KSNIP_DISABLE_OCR_PLUGINS=1` disables OCR plugin discovery for
  troubleshooting and distribution builds.
* New: The core Model Manager entry routes to an installed OCR plugin's Model
  Manager and keeps the built-in manager as a fallback.
* Fixed: Untranslated strings returned by a plugin are kept visible instead of
  becoming empty labels or titles.
* Fixed: Non-ASCII `tr()` source strings can no longer abort Qt through a
  `UnicodeEncodeError` in the translation fallback. Translatable source
  strings should remain ASCII, while translation catalogs may contain Unicode.
* Fixed: The table/Markdown and HTML OCR actions can use an optional structure
  script from the managed PaddleOCR plugin. The core passes the mode, language,
  and formula flag to the launcher and converts HTML table output to Markdown.
* Fixed: Dark/light packaged icon variants were mixed. Upload, Hide Docks,
  Settings, Model Manager, the kImageAnnotator tools, and the other
  theme-aware actions now load light glyphs on a dark background and dark
  glyphs on a light background. System icon-theme fallbacks are used only when
  no packaged variant exists.
* Fixed: The capture-cursor checkbox in the toolbar blended into the dark
  background. It now has a bordered indicator, a dark interior on dark
  backgrounds, a light interior on light backgrounds, and a highlighted
  checked state with a check mark.
* Fixed: Disabled menu entries in the dark theme, such as Save and Save As in
  the empty mini window, used a low-contrast gray that looked blurry. Disabled
  text and icons now use a solid #5c5c5c color without opacity or blur, in
  both themes, while enabled entries keep the normal foreground color. A
  custom icon engine, an explicit QMenu disabled-color rule, and a QProxyStyle
  that renders the item silhouette in solid gray apply the same rendering in
  the installed package and under system PyQt6/Qt.
* Fixed: The light theme now uses #111214 for enabled menu text, icons and
  shortcut labels and #cccccc for disabled ones, with the themed icon engine
  and disabled-menu proxy style both receiving those colors. The main menus use
  a SolidMenu subclass to repaint shortcut labels with the enabled color,
  without clearing or drawing a rectangle over the menu background.
* Docs: Added `docs/OCR_PLUGIN_ARCHITECTURE.md`, describing the plugin
  boundary, the entry-point contract, the managed environment, the packaging
  split, and the Debian main-archive constraints. Added the document to the
  README documentation table.
* Packaging: Debian revisions 0.2.2-2 through 0.2.2-6 contain the OCR action fix,
  plugin discovery, the translation fallback fix, the consolidated
  documentation update, and the structure-script backend fix respectively.

### Optional ksnip-pyqt6-ocr plugin (separate repository)

* New: Added the optional [`ksnip-pyqt6-ocr`](https://github.com/wachin/ksnip-pyqt6-ocr)
  plugin, kept separate from the core source package.
* New: The plugin creates a private environment under
  `~/.local/share/ksnip-pyqt6/ocr-venv/`, installs pinned PaddlePaddle,
  PaddleOCR, PaddleX, and supporting dependencies after an explicit user
  action, and configures the core Script backend.
* New: The Model Manager shows the managed environment, PaddleX model cache,
  legacy PaddleOCR cache, pip download cache, and installed Python package
  directory with their sizes and buttons that open them in the system file
  manager.
* New: Directory sizes are calculated in a background thread, with a
  **Refresh sizes** action and safe worker cleanup when the dialog or
  application closes.
* New: The legacy `~/.paddleocr` cache is labeled as optional. PaddleOCR 3.x
  and PaddleX use `~/.paddlex/official_models`; absence of `~/.paddleocr` is
  normal and does not indicate a missing OCR component.
* New: The PaddleX cache description identifies which model families serve
  plain text, PP-StructureV3 Markdown/HTML tables, and PP-FormulaNet formula
  recognition, so users can audit the downloaded weights.
* New: Added an upstream-only `.deb` package for the plugin
  (`ksnip-pyqt6-ocr`). It is distributed separately from the Debian main
  package, because it downloads Python packages at runtime.
* New: The Model Manager loads its own Qt translation catalogs. It is
  translated into all 41 locales supported by ksnip_py.

The OCR plugin does not change the Debian main policy conclusion: the core
package remains self-contained, while the optional managed PaddleOCR
environment is an upstream/GitHub add-on.

## ksnip_py 0.2.2 - 2026-10-31
* New: Model Manager dialog (Options → Model Manager…) for OCR models and optional components. Packaged builds show a notice and disable pip-based installs because they do not ship a Python interpreter.
* Fixed: The Windows build crashed at startup because the single-instance controller used `os.getuid()`, which does not exist on Windows. The main window now also restores normally instead of starting minimized.
* Fixed: The no-image window stays compact (toolbar only) and collapses back to that size even after leaving a maximized editor.
* Fixed: Open and Save dialogs remember the last directory used, including the folder of the last saved or opened image.
* New: Separate "Remember the last directory of the last opened image" checkbox in Settings → Application → Saving.
* Fixed: The Number tool badge now matches the Number Pointer badge: filled circle, bordered, and more padding around the digit.
* Fixed: Switching from Number Pointer to Select now clears the previous tool’s preview/drag state, so the first Select click works.
* Fixed: Number, Number Pointer and Number Arrow share one badge font, so their badges cannot drift to different sizes.
* New: Settings → Annotator → Number badge margin makes the circle around numbers configurable (−2 to 40 px, default 2; negative values are tighter).
* New: The same Number badge margin control is available in the annotation properties toolbar when a number tool is active.
* New: Cursor-capture checkbox and state icon beside the capture delay: a red X means the cursor is excluded; checking the box removes the X, and its tooltip points to Options > Settings > Image Grabber > Capture mouse cursor on screenshot.
* New: Open and Save dialogs remember their own window size and position across sessions.
* Fixed: Restored file-dialog geometry is clamped to the visible screen immediately and again after the window manager maps it, so a mini main window at the left edge no longer opens the Open/Save dialog off-screen.
* Fixed: Live View → Theme changes now recolor icons with the newly selected palette instead of leaving them one theme step behind.
* New: View → Theme lets users choose System, Light, or Dark. Light/Dark use built-in Fusion palettes and switch immediately with matching light/dark icons; System keeps qt6ct/Kvantum or the native platform theme and follows color-scheme changes where Qt reports them.
* New: Linux dark-theme integration through qt6ct and Kvantum; the Debian package recommends qt6ct, Kvantum, Papirus and Breeze icon themes, and the README explains the Qt ABI requirement.
* New: The Options → Settings entry uses a gear icon instead of the generic action icon.
* New: Cloud-upload, folder, and panel icons for File → Upload, View → Open Directory, and View → Hide/Show Docks.
* Fixed: Crop and Cut start a selection even when the drag begins over an existing annotation, instead of moving that annotation.
* Fixed: Crop now shows a selection with four corner handles; drag them inward, then press Enter or double-click to crop (Esc cancels).
* Fixed: The cursor-delay indicator is now a yellow ring only. Its dark contrast stroke and window shadow are gone, and the window mask covers only the painted yellow stroke so X11 cannot show a black ring underneath.
* Changed: Mouse cursor capture is off by default and requires a capture delay. During the delay a yellow blinking ring surrounds the pointer; in the editor the cursor is a movable fixed-size item (no resize handles). A standard arrow is used by default, with the actual pointer shape (for example the text I-beam) available as an option. Toggle it in New Screenshot → Include Mouse Cursor.
* Fixed: Qt 6 translations from the distribution package qt6-translations-l10n are preferred on Linux, and file-dialog labels whose catalog lacks the ampersand-prefixed source string (such as "Look in:") are now translated too.
* Packaging: the Debian package depends on qt6-translations-l10n.
* Fixed: File-dialog sidebar shortcuts corrupted by repeated UTF-8/Latin-1 conversions (for example Imágenes shown as ImÃ¡…) are repaired from their ASCII skeleton when the real directory exists.
* Fixed: The full-screen selection overlay is torn down before the editor opens, preventing a leftover piece of the capture tool from staying on screen.
* New: Windows external OCR setup guide and explicit `.bat`/`.cmd` script support.
* Packaging: Windows builds use Nuitka 4.1.3, scan the packaged executable with Microsoft Defender, and run a real `--smoke-test` after Qt starts.
* Packaging: retry the NSIS installation up to five times when Chocolatey returns a transient error.
* New: Right-click tab context menu with Close, Close Other, Close All, Close All to the Left, Close All to the Right, Save, Save As, Save All, Rename, Open Directory, Copy, Copy Path and Delete.
* New: Configurable default file type for the File > Open dialog (Settings > Application > Saving).
* New: Remember Main Window position on move and load it on startup.
* New: Remember capture window size and position and reuse it for the next capture instead of maximizing (Settings > Application, opt-in).
* New: Illustrator-style interaction: with a creation tool active, clicking a placed item grabs and moves/resizes it instead of creating a new one; clicking empty space still creates a new item (Settings > Annotator, opt-in, on by default).
* New: Per-item rotation handles (Illustrator-style). Every placed annotation shows a rotate handle above its bounding box; drag it to rotate, hold Shift to snap to 15-degree increments. Rotation is saved in projects and exported to SVG.


## Release 1.11.0
* New: Allow pixel based adjustments via arrow keys when capturing an area. ([#646](https://github.com/ksnip/ksnip/issues/646), [#816](https://github.com/ksnip/ksnip/issues/816), [#887](https://github.com/ksnip/ksnip/issues/887), [#1002](https://github.com/ksnip/ksnip/issues/1002))
* New: Enabled additional capture modes (RectArea, ActiveWindow, etc.) for Wayland and KDE Wayland backends.

* Fixed: Cannot compile from source, kImageAnnotatorConfig not found despite being built and installed. ([#1027](https://github.com/ksnip/ksnip/issues/1027))
* Fixed: Impossible to use by multiple users on the same machine. ([#975](https://github.com/ksnip/ksnip/issues/975))
* New kImageAnnotator: Allow copying items between tabs. ([#318](https://github.com/ksnip/kImageAnnotator/issues/318))
* New kImageAnnotator: CTRL + A does not select all text typed. ([#198](https://github.com/ksnip/kImageAnnotator/issues/198))
* New kImageAnnotator: Open text edit mode when double-click on textbox figure in Text tool. ([#180](https://github.com/ksnip/kImageAnnotator/issues/180))
* New kImageAnnotator: Add reflowing capability to the text tool. ([#129](https://github.com/ksnip/kImageAnnotator/issues/129))
* New kImageAnnotator: Editing text, no mouse cursor edit functions. ([#297](https://github.com/ksnip/kImageAnnotator/issues/297))
* New kImageAnnotator: Mouse click within a text box for setting specific editing position and selecting text. ([#273](https://github.com/ksnip/kImageAnnotator/issues/273))
* Fixed kImageAnnotator: Text isn't reflowed the next line within the box and text overlaps when resizing box. ([#271](https://github.com/ksnip/kImageAnnotator/issues/271))
* Fixed kImageAnnotator: Can't wrap long text line when resizing text box. ([#211](https://github.com/ksnip/kImageAnnotator/issues/211))
* Fixed kImageAnnotator: Key press operations affect items across different tabs. ([#319](https://github.com/ksnip/kImageAnnotator/issues/319))
* Fixed kImageAnnotator: Clipboard cleared when new tab added. ([#321](https://github.com/ksnip/kImageAnnotator/issues/321))
* Fixed kImageAnnotator: Crash after pressing key when no tab exists or closing last tab. ([#334](https://github.com/ksnip/kImageAnnotator/issues/334))
* Fixed kImageAnnotator: KeyInputHelperTest failed with QT_QPA_PLATFORM=offscreen. ([#335](https://github.com/ksnip/kImageAnnotator/issues/335))

## Release 1.10.1
* Fixed: DragAndDrop not working with snaps. ([#898](https://github.com/ksnip/ksnip/issues/898))
* Fixed: Loading image from stdin single instance client runner side doesn't work. ([#741](https://github.com/ksnip/ksnip/issues/741))
* Fixed kImageAnnotator: Fix for unnecessary scrollbars when a screenshot has a smaller size than the previous one. ([#303](https://github.com/ksnip/kImageAnnotator/issues/303))
* Fixed kImageAnnotator: Add KDE support for scale factor. ([#302](https://github.com/ksnip/kImageAnnotator/issues/302))
* Fixed kImageAnnotator: Show tab tooltips on initial tabs.
* Fixed kImageAnnotator: Sticker resizing is broken when bounding rect flipped. ([#306](https://github.com/ksnip/kImageAnnotator/issues/306))

## Release 1.10.0
* New: Set image save location on command line. ([#666](https://github.com/ksnip/ksnip/issues/666))
* New: Add debug logging. ([#711](https://github.com/ksnip/ksnip/issues/711))
* New: Add FTP upload. ([#104](https://github.com/ksnip/ksnip/issues/104))
* New: Upload image via command line without opening editor. ([#217](https://github.com/ksnip/ksnip/issues/217))
* New: Add multi-language comment option to desktop file. ([#726](https://github.com/ksnip/ksnip/issues/726))
* New: Add MimeType of Images to desktop file. ([#725](https://github.com/ksnip/ksnip/issues/725))
* New: Add .jpeg to open file dialog filter (File > Open). ([#749](https://github.com/ksnip/ksnip/issues/749))
* New: Escape closes window (and exits when not using tray). ([#770](https://github.com/ksnip/ksnip/issues/770))
* New: Double-click mouse to confirm rect selection. ([#771](https://github.com/ksnip/ksnip/issues/771))
* New: Activate tab that is prompting for save. ([#750](https://github.com/ksnip/ksnip/issues/750))
* New: Add Save all options menu. ([#754](https://github.com/ksnip/ksnip/issues/754))
* New: Allow overwriting existing files. ([#661](https://github.com/ksnip/ksnip/issues/661))
* New: Allow setting Imgur upload title/description. ([#679](https://github.com/ksnip/ksnip/issues/679))
* New: Search bar in the settings dialog. ([#619](https://github.com/ksnip/ksnip/issues/619))
* New: Make implicit capture delay configurable. ([#820](https://github.com/ksnip/ksnip/issues/820))
* New: Shortcuts for Actions can be made global and non-global per config. ([#823](https://github.com/ksnip/ksnip/issues/823))
* New: OCR scan of screenshots (via plugin). ([#603](https://github.com/ksnip/ksnip/issues/603))
* New kImageAnnotator: Add optional undo, redo, crop, scale and modify canvas buttons to dock widgets. ([#263](https://github.com/ksnip/kImageAnnotator/issues/263))
* New kImageAnnotator: Cut out vertical or horizontal slice of an image. ([#236](https://github.com/ksnip/kImageAnnotator/issues/236))
* New kImageAnnotator: Middle-click on tab header closes tab. ([#280](https://github.com/ksnip/kImageAnnotator/issues/280))
* New kImageAnnotator: Add button to fit image into current view. ([#281](https://github.com/ksnip/kImageAnnotator/issues/281))
* New kImageAnnotator: Allow changing item opacity. ([#110](https://github.com/ksnip/kImageAnnotator/issues/110))
* New kImageAnnotator: Add support for RGBA colors with transparency. ([#119](https://github.com/ksnip/kImageAnnotator/issues/119))
* New kImageAnnotator: Add mouse cursor sticker. ([#290](https://github.com/ksnip/kImageAnnotator/issues/290))
* New kImageAnnotator: Allow scaling stickers per setting. ([#285](https://github.com/ksnip/kImageAnnotator/issues/285))
* New kImageAnnotator: Respect original aspect ratio of stickers. ([#291](https://github.com/ksnip/kImageAnnotator/issues/291))
* New kImageAnnotator: Respect original size of stickers. ([#295](https://github.com/ksnip/kImageAnnotator/issues/295))
* Fixed: Opens a new window for each capture. ([#728](https://github.com/ksnip/ksnip/issues/728))
* Fixed: First cli invocation won't copy image to clipboard. ([#764](https://github.com/ksnip/ksnip/issues/764))
* Fixed: Snipping area incorrectly positioned with screen scaling. ([#276](https://github.com/ksnip/ksnip/issues/276))
* Fixed: MainWindow position not restored when outside primary screen. ([#789](https://github.com/ksnip/ksnip/issues/789))
* Fixed: Interface window isn't restored to the default after tab is closed in maximized state. ([#757](https://github.com/ksnip/ksnip/issues/757))
* Fixed: Failed Imgur uploads show up titled as 'Upload Successful'. ([#802](https://github.com/ksnip/ksnip/issues/802))
* Fixed: Preview of screenshot is scaled after changing desktop size. ([#844](https://github.com/ksnip/ksnip/issues/844))
* Fixed: After an auto start followed by reboot/turn on the window section is stretched. ([#842](https://github.com/ksnip/ksnip/issues/842))
* Fixed kImageAnnotator: Adding image effect does not send image change notification. ([#283](https://github.com/ksnip/kImageAnnotator/issues/283))
* Fixed kImageAnnotator: Blur / Pixelate break when going past image edge once. ([#267](https://github.com/ksnip/kImageAnnotator/issues/267))
* Fixed kImageAnnotator: Item opacity not applied when item shadow disabled. ([#284](https://github.com/ksnip/kImageAnnotator/issues/284))
* Changed: Improve translation experience by using full sentences. ([#759](https://github.com/ksnip/ksnip/issues/759))
* Changed: Make switch 'to select tool after drawing item' by default disabled.
* Changed kImageAnnotator: Max font size changed to 100pt.

## Release 1.9.2
* Fixed: Version `Qt_5.15' not found (required by /usr/bin/ksnip). ([#712](https://github.com/ksnip/ksnip/issues/712))
* Fixed: CI packages show continuous suffix for tagged build. ([#710](https://github.com/ksnip/ksnip/issues/710))
* Fixed: kImageAnnotator not translated with deb package. ([#359](https://github.com/ksnip/ksnip/issues/359))
* Fixed: Windows packages increased in size. ([#713](https://github.com/ksnip/ksnip/issues/713))
* Fixed: The string 'Actions' is not available for translation. ([#729](https://github.com/ksnip/ksnip/issues/729))
* Fixed: HiDPI issue with multiple screen on Windows. ([#668](https://github.com/ksnip/ksnip/issues/668))
* Fixed: Snipping Area not closing when pressing ESC. ([#735](https://github.com/ksnip/ksnip/issues/735))
* Fixed: Sometimes "Snipping Area Rulers" not shown after starting rectangular selection. ([#684](https://github.com/ksnip/ksnip/issues/684))
* Fixed: Cursor not positioned correctly when snipping area opens. ([#736](https://github.com/ksnip/ksnip/issues/736))
* Fixed: Mouse cursor not captured when triggered via global shortcut. ([#737](https://github.com/ksnip/ksnip/issues/737))
* Fixed: Dual 4K screens get scrambled on X11. ([#734](https://github.com/ksnip/ksnip/issues/734))
* Fixed: VCRUNTIME140_1.dll was not found. ([#743](https://github.com/ksnip/ksnip/issues/743))
* Fixed: Screenshot area issue when monitor count changes on Windows. ([#722](https://github.com/ksnip/ksnip/issues/722))
* Fixed: Wayland does not support QWindow::requestActivate(). ([#656](https://github.com/ksnip/ksnip/issues/656))
* Fixed: Wrong area is captured on a Wayland screen scaling. ([#691](https://github.com/ksnip/ksnip/issues/691))
* Changed: Enforce xdg-desktop-portal screenshots for Gnome >= 41. ([#727](https://github.com/ksnip/ksnip/issues/727))
* Fixed kImageAnnotator: Crash while typing text on wayland. ([#256](https://github.com/ksnip/kImageAnnotator/issues/256))
* Changed kImageAnnotator: Show scrollbar when not all tools visible. ([#258](https://github.com/ksnip/kImageAnnotator/issues/258))

## Release 1.9.1
* Fixed: MacOS package damaged and not starting. ([#653](https://github.com/ksnip/ksnip/issues/653))
* Fixed: Deb CI build is frequently failing due to docker image pull limit. ([#655](https://github.com/ksnip/ksnip/issues/655))
* Fixed: Dropped temporary images appear in the open recent menu. ([#613](https://github.com/ksnip/ksnip/issues/613))
* Fixed: Resizing window to match content doesn't work on opening first image/screenshot. ([#664](https://github.com/ksnip/ksnip/issues/664))
* Fixed: HiDPI issue with multiple screen on Windows. ([#668](https://github.com/ksnip/ksnip/issues/668))
* Fixed: Cursor not captured in rectangle capture. ([#670](https://github.com/ksnip/ksnip/issues/670))
* Changed: Migrate CI from Travic-CI to GitHub Action. ([#676](https://github.com/ksnip/ksnip/issues/676))
* Fixed kImageAnnotator: Crashes on destruction. ([#242](https://github.com/ksnip/kImageAnnotator/issues/242))
* Fixed kImageAnnotator: Memory leaks caught by ASAN. ([#243](https://github.com/ksnip/kImageAnnotator/issues/243))
* Changed kImageAnnotator: Use system font provided by QGuiApplication as default for text tool. ([#247](https://github.com/ksnip/kImageAnnotator/issues/247))

## Release 1.9.0
* New: Add option to select the default action for tray icon left click. ([#502](https://github.com/ksnip/ksnip/issues/502))
* New: Open/Paste from clipboard via tray icon. ([#520](https://github.com/ksnip/ksnip/issues/520))
* New: Show/hide toolbar and annotation settings with TAB. ([#476](https://github.com/ksnip/ksnip/issues/476))
* New: Add setting for auto hiding toolbar and annotator settings. ([#527](https://github.com/ksnip/ksnip/issues/527))
* New: Allow setting transparency of not selected snipping area region. ([#517](https://github.com/ksnip/ksnip/issues/517))
* New: Resize selected rect area with arrow keys. ([#515](https://github.com/ksnip/ksnip/issues/515))
* New: Copy a screenshot to clipboard as data URI. ([#474](https://github.com/ksnip/ksnip/issues/474))
* New: Allow disabling tray icon notifications. ([#561](https://github.com/ksnip/ksnip/issues/561))
* New: Provide option to open recent files. ([#272](https://github.com/ksnip/ksnip/issues/272))
* New: Allow disabling auto resizing after first capture. ([#551](https://github.com/ksnip/ksnip/issues/551))
* New: Drag and Drop from ksnip to other applications. ([#377](https://github.com/ksnip/ksnip/issues/377))
* New: Add support for KDE Plasma notification service. ([#592](https://github.com/ksnip/ksnip/issues/592))
* New: ksnip as MSI Package for window. ([#546](https://github.com/ksnip/ksnip/issues/546))
* New: User-defined actions for taking screenshot and post-processing. ([#369](https://github.com/ksnip/ksnip/issues/369))
* New: Add 'hide main window' option to actions. ([#636](https://github.com/ksnip/ksnip/issues/636))
* New: Discord Invite in application. ([#638](https://github.com/ksnip/ksnip/issues/638))
* New kImageAnnotator: Add function for loading translations. ([#173](https://github.com/ksnip/kImageAnnotator/issues/173))
* New kImageAnnotator: Add a new tool for creating resizable movable duplicates of regions. ([#131](https://github.com/ksnip/kImageAnnotator/issues/131))
* New kImageAnnotator: Add support for hiding annotation settings panel. ([#182](https://github.com/ksnip/kImageAnnotator/issues/182))
* New kImageAnnotator: Add config option for numbering tool to only set next number. ([#42](https://github.com/ksnip/kImageAnnotator/issues/42))
* New kImageAnnotator: Allow manually changing canvas size. ([#92](https://github.com/ksnip/kImageAnnotator/issues/92))
* New kImageAnnotator: Canvas background color configurable. ([#91](https://github.com/ksnip/kImageAnnotator/issues/91))
* New kImageAnnotator: Zoom in and out with keyboard shortcuts. ([#192](https://github.com/ksnip/kImageAnnotator/issues/192))
* New kImageAnnotator: Zoom in and out via buttons from UI. ([#197](https://github.com/ksnip/kImageAnnotator/issues/197))
* New kImageAnnotator: Add reset zoom keyboard shortcut with tooltip. ([#209](https://github.com/ksnip/kImageAnnotator/issues/209))
* New kImageAnnotator: Add keyboard shortcut support for text tool. ([#183](https://github.com/ksnip/kImageAnnotator/issues/183))
* New kImageAnnotator: Allow rotating background image. ([#199](https://github.com/ksnip/kImageAnnotator/issues/199))
* New kImageAnnotator: Allow flipping background image horizontally and vertically. ([#221](https://github.com/ksnip/kImageAnnotator/issues/221))
* New kImageAnnotator: Configurable UI with dockable settings widgets. ([#102](https://github.com/ksnip/kImageAnnotator/issues/102))
* New kImageAnnotator: Add invert color image effect. ([#228](https://github.com/ksnip/kImageAnnotator/issues/228))
* New kImageAnnotator: Allow disabling item shadow per item from UI. ([#223](https://github.com/ksnip/kImageAnnotator/issues/223))
* New kImageAnnotator: Add a font selection to UI. ([#130](https://github.com/ksnip/kImageAnnotator/issues/130))
* New kImageAnnotator: Add zoom in/out capability to crop view. ([#212](https://github.com/ksnip/kImageAnnotator/issues/212))
* New kImageAnnotator: Allow to zoom in modify canvas view. ([#229](https://github.com/ksnip/kImageAnnotator/issues/229))
* New kImageAnnotator: Select item after drawing it and allow changing settings. ([#230](https://github.com/ksnip/kImageAnnotator/issues/230))
* Changed kImageAnnotator: Change drop shadow to cover all sites. ([#202](https://github.com/ksnip/kImageAnnotator/issues/202))
* Fixed: Not possible to change adorner color. ([#601](https://github.com/ksnip/ksnip/issues/601))
* Fixed: ksnip --version output printed to stderr. ([#617](https://github.com/ksnip/ksnip/issues/617))
* Fixed kImageAnnotator: Deleting item outside image doesn't decrease canvas size. ([#164](https://github.com/ksnip/kImageAnnotator/issues/164))
* Fixed kImageAnnotator: Duplicate region of grayscale image has color. ([#214](https://github.com/ksnip/kImageAnnotator/issues/214))
* Fixed kImageAnnotator: Marker shows fill and width config when modifying existing item. ([#225](https://github.com/ksnip/kImageAnnotator/issues/225))
* Fixed kImageAnnotator: Highlighter/Marker washed out color and overlapping. ([#227](https://github.com/ksnip/kImageAnnotator/issues/227))
* Fixed kImageAnnotator: Popup menus shown outside screen. ([#226](https://github.com/ksnip/kImageAnnotator/issues/226))
* Fixed kImageAnnotator: Not possible to enter value in the width tool. ([#233](https://github.com/ksnip/kImageAnnotator/issues/233))
* Fixed kImageAnnotator: Obfuscation tool shows fonts settings when switching from tool with font. ([#231](https://github.com/ksnip/kImageAnnotator/issues/231))
* Fixed kImageAnnotator: Annotation tools are not displayed if application starts with docks hidden. ([#237](https://github.com/ksnip/kImageAnnotator/issues/237))
* Fixed kImageAnnotator: Vertical scrollbar missing after using Paste embedded and moving the image. ([#232](https://github.com/ksnip/kImageAnnotator/issues/232))
* Fixed kImageAnnotator: Not possible to disable tool automatically deselected after drawn. ([#238](https://github.com/ksnip/kImageAnnotator/issues/238))
* Fixed kImageAnnotator: Annotation tool shortcuts do not work if the panel is hidden. ([#239](https://github.com/ksnip/kImageAnnotator/issues/239))

## Release 1.8.2
* Fixed: Add missing includes to build on UNIX. ([#581](https://github.com/ksnip/ksnip/issues/581))
* Fixed: Ksnip starts minimized. ([#593](https://github.com/ksnip/ksnip/issues/593))
* Fixed: Main window still show after screenshot when corresponding option disabled. ([#596](https://github.com/ksnip/ksnip/issues/596))
* Fixed: Cancel screenshot shows main window when window was hidden. ([#607](https://github.com/ksnip/ksnip/issues/607))
* Fixed: HiDPI scaling not handled correctly under windows. ([#590](https://github.com/ksnip/ksnip/issues/590))
* Fixed: Close button hidden after taking screenshot under kwin. ([#588](https://github.com/ksnip/ksnip/issues/588))
* Fixed kImageAnnotator: Fetching image from annotator with HiDPI enabled pixelates image. ([#218](https://github.com/ksnip/kImageAnnotator/issues/218))
* Fixed kImageAnnotator: Keep aspect ratio only work when pressing CTRL before moving resize handle. ([#219](https://github.com/ksnip/kImageAnnotator/issues/219))

## Release 1.8.1
* Changed: Allow changing adorner color for rect area selection. ([#519](https://github.com/ksnip/ksnip/issues/519))
* Changed: Notarize ksnip for macOS. ([#402](https://github.com/ksnip/ksnip/issues/402))
* Changed: Default font for numbering tool change to Arial. ([#200](https://github.com/ksnip/kImageAnnotator/issues/200))
* Changed kImageAnnotator: Horizontally align text inside spin box. ([#203](https://github.com/ksnip/kImageAnnotator/issues/203))
* Changed kImageAnnotator: Change zoom with mouse wheel to CTRL+Wheel. ([#210](https://github.com/ksnip/kImageAnnotator/issues/210))
* Fixed: If file selection is cancelled during ksnip's file open dialog via tray icon, ksnip closes. ([#503](https://github.com/ksnip/ksnip/issues/503))
* Fixed: Cancel on Quit not work when editor is hidden. ([#342](https://github.com/ksnip/ksnip/issues/342))
* Fixed: Canceling rect area selection activates main window. ([#521](https://github.com/ksnip/ksnip/issues/521))
* Fixed: Enter key doesn't finishes resizing. ([#523](https://github.com/ksnip/ksnip/issues/523))
* Fixed: Missing version number in mac binaries. ([#401](https://github.com/ksnip/ksnip/issues/401))
* Fixed: Canceling save dialog show the option save path in the header. ([#545](https://github.com/ksnip/ksnip/issues/545))
* Fixed: Save-as Window does not get focus when using snap. ([#543](https://github.com/ksnip/ksnip/issues/543))
* Fixed: Editor can not be shown again after click close icon. ([#400](https://github.com/ksnip/ksnip/issues/400))
* Fixed: Icons and text boxes not correctly scaled under gnome with hdpi. ([#549](https://github.com/ksnip/ksnip/issues/549))
* Fixed: Window captures include non-transparent border of background on Gnome. ([#460](https://github.com/ksnip/ksnip/issues/460))
* Fixed: Annotating hidpi image downscales the result after being saved. ([#172](https://github.com/ksnip/kImageAnnotator/issues/172))
* Fixed kImageAnnotator: Brazilian Portuguese translation not loaded. ([#176](https://github.com/ksnip/kImageAnnotator/issues/176))
* Fixed kImageAnnotator: error: control reaches end of non-void function. ([#177](https://github.com/ksnip/kImageAnnotator/issues/177))
* Fixed kImageAnnotator: Cursor in Text tool have too bad visibility. ([#184](https://github.com/ksnip/kImageAnnotator/issues/184))
* Fixed kImageAnnotator: bumped SONAME without name change. ([#185](https://github.com/ksnip/kImageAnnotator/issues/185))
* Fixed kImageAnnotator: Entering multiple characters at once moves the text cursor only for one character. ([#186](https://github.com/ksnip/kImageAnnotator/issues/186))
* Fixed kImageAnnotator: Activating context menu while drawing item leaves item in error state. ([#196](https://github.com/ksnip/kImageAnnotator/issues/196))
* Fixed kImageAnnotator: Icons not scaled on gnome with hdpi enabled. ([#201](https://github.com/ksnip/kImageAnnotator/issues/201))
* Fixed kImageAnnotator: Text/Number Pointer and Text/Number Arrow don't inherit Text/Number Font in Settings. ([#208](https://github.com/ksnip/kImageAnnotator/issues/208))

## Release 1.8.0
* New: Pin screenshots in frameless windows that stay in foreground. ([#365](https://github.com/ksnip/ksnip/issues/365))
* New: Support for unit tests. ([#80](https://github.com/ksnip/ksnip/issues/80))
* New: Add brew cask package for ksnip. ([#394](https://github.com/ksnip/ksnip/issues/394))
* New: Allow setting image quality when saving images. ([#382](https://github.com/ksnip/ksnip/issues/382))
* New: Add support for cross-platform wayland screenshots using xdg-desktop-portal. ([#243](https://github.com/ksnip/ksnip/issues/243))
* New: Add save and save as tab contextMenu items. ([#332](https://github.com/ksnip/ksnip/issues/332))
* New: Add open directory context menu item on capture tabs. ([#339](https://github.com/ksnip/ksnip/issues/339))
* New: Add copy path to clipboard context menu item on capture tabs. ([#331](https://github.com/ksnip/ksnip/issues/331))
* New: Add option to delete saved images. ([#378](https://github.com/ksnip/ksnip/issues/378))
* New: Add support for loading image from stdin. ([#414](https://github.com/ksnip/ksnip/issues/414))
* New: Add screenshot options as application actions to desktop file. ([#450](https://github.com/ksnip/ksnip/issues/450))
* New: Allow renaming existing images. ([#438](https://github.com/ksnip/ksnip/issues/438))
* New: Make hiding main window during screenshot optional. ([#386](https://github.com/ksnip/ksnip/issues/386))
* New: Open several files at once in tabs. ([#355](https://github.com/ksnip/ksnip/issues/355))
* New: Allow modifying selected rectangle before making screenshot. ([#197](https://github.com/ksnip/ksnip/issues/197))
* New: Option to keep main window hidden after a taking screenshot. ([#409](https://github.com/ksnip/ksnip/issues/409))
* New kImageAnnotator: Add Pixelate image area tool. ([#140](https://github.com/ksnip/kImageAnnotator/issues/140))
* New kImageAnnotator: Zoom in and out. ([#123](https://github.com/ksnip/kImageAnnotator/issues/123))
* New kImageAnnotator: Add interface for adding custom tab context menu actions. ([#96](https://github.com/ksnip/kImageAnnotator/issues/96))
* New kImageAnnotator: Add drop shadow to captured images. ([#133](https://github.com/ksnip/kImageAnnotator/issues/133))
* New kImageAnnotator: Add grayscale image effect. ([#151](https://github.com/ksnip/kImageAnnotator/issues/151))
* New kImageAnnotator: Add numeric pointer with arrow annotation item. ([#152](https://github.com/ksnip/kImageAnnotator/issues/152))
* New kImageAnnotator: Add text pointer annotation item. ([#154](https://github.com/ksnip/kImageAnnotator/issues/154))
* New kImageAnnotator: Add text pointer with arrow annotation item. ([#153](https://github.com/ksnip/kImageAnnotator/issues/153))
* New kImageAnnotator: Add option to automatically switching to select tool after drawing item. ([#161](https://github.com/ksnip/kImageAnnotator/issues/161))
* New kImageAnnotator: Edit Text box with double click. ([#60](https://github.com/ksnip/kImageAnnotator/issues/60))
* New kImageAnnotator: Resize elements while keeping aspect ratio. ([#170](https://github.com/ksnip/kImageAnnotator/issues/170))
* Changed: Show all Screenshot options in System Tray. ([#404](https://github.com/ksnip/ksnip/issues/404))
* Changed: Upload multiple stickers at once. ([#427](https://github.com/ksnip/ksnip/issues/427))
* Changed: Follow pattern for monochromatic systray icon. ([#352](https://github.com/ksnip/ksnip/issues/352))
* Changed: Pin window shows default cursor when mouse over it. ([#465](https://github.com/ksnip/ksnip/issues/465))
* Changed: Cancel snipping area if no selection made after 60 sec. ([#475](https://github.com/ksnip/ksnip/issues/475))
* Changed: Allow removing imgur account. ([#366](https://github.com/ksnip/ksnip/issues/366))
* Changed kImageAnnotator: Draw point when clicking and releasing without moving cursor. ([#136](https://github.com/ksnip/kImageAnnotator/issues/136))
* Changed kImageAnnotator: Zoom out less than 100%. ([#150](https://github.com/ksnip/kImageAnnotator/issues/150))
* Changed kImageAnnotator: Change to select tool after adding new annotation item. ([#155](https://github.com/ksnip/kImageAnnotator/issues/155))
* Changed kImageAnnotator: Move current zoom text to left side config panel. ([#157](https://github.com/ksnip/kImageAnnotator/issues/157))
* Fixed: Snap crashing when trying to take screenshot under Wayland. ([#389](https://github.com/ksnip/ksnip/issues/389))
* Fixed: zh_Hans translation won't load. ([#429](https://github.com/ksnip/ksnip/issues/429))
* Fixed: Ksnip only saves the upper right part of the screenshot with HiDPI. ([#439](https://github.com/ksnip/ksnip/issues/439))
* Fixed: Main window not resized with new captures. ([#446](https://github.com/ksnip/ksnip/issues/446))
* Fixed: Brazilian Portuguese translation not loaded. ([#493](https://github.com/ksnip/ksnip/issues/493))
* Fixed kImageAnnotator: Blur radius not updated when changing current items settings. ([#142](https://github.com/ksnip/kImageAnnotator/issues/142))
* Fixed kImageAnnotator: Text tool opens many unix sockets. ([#144](https://github.com/ksnip/kImageAnnotator/issues/144))
* Fixed kImageAnnotator: Text No Border and No Fill shows shadow beneath text. ([#148](https://github.com/ksnip/kImageAnnotator/issues/148))
* Fixed kImageAnnotator: Item properties remain displayed after item is removed or deselected. ([#168](https://github.com/ksnip/kImageAnnotator/issues/168))
* Fixed kImageAnnotator: Changing text box through editing text doesn't update resize handles. ([#171](https://github.com/ksnip/kImageAnnotator/issues/171))
* Fixed kColorPicker: Border around colors is not centered. ([#6](https://github.com/ksnip/kColorPicker/issues/6))

## Release 1.7.3
* New: Provide ksnip flatpak. ([#127](https://github.com/ksnip/ksnip/issues/127))
* Changed: Install svg icon file in hicolor theme dir instead of usr/share/pixmaps/. ([#297](https://github.com/ksnip/ksnip/issues/297))

## Release 1.7.2
* Changed: Stop upload script when process writes to stderr. ([#383](https://github.com/ksnip/ksnip/issues/383))
* Changed: Upload script uses regex to select output for clipboard. ([#384](https://github.com/ksnip/ksnip/issues/384))
* Fixed: Ksnip becomes unresponsive when file dropped into it. ([#373](https://github.com/ksnip/ksnip/issues/373))
* Fixed: Ksnip window always visible on screenshots on Gnome Wayland. ([#375](https://github.com/ksnip/ksnip/issues/375))
* Fixed: Selecting path in Snap via file-chooser sets home directory to /run/user/1000. ([#388](https://github.com/ksnip/ksnip/issues/388))
* Fixed: Snap not able to run custom upload script. ([#380](https://github.com/ksnip/ksnip/issues/380))
* Fixed: kImageAnnotator: Tests fail to build with shared library. ([#128](https://github.com/ksnip/kImageAnnotator/issues/128))

## Release 1.7.1
* Fixed: User not prompted to save when taking new screenshot without tabs. ([#357](https://github.com/ksnip/ksnip/issues/357))
* Fixed: kImageAnnotator not translated with AppImage. ([#358](https://github.com/ksnip/ksnip/issues/358))
* Fixed kImageAnnotator: Crashes after undoing a number annotation. ([#106](https://github.com/ksnip/kImageAnnotator/issues/114))
* Fixed kImageAnnotator: Text overlapping when resizing text box. ([#53](https://github.com/ksnip/kImageAnnotator/issues/53))
* Fixed kImageAnnotator: Snap lines to degrees not working when CTRL pressed before clicking annotation area. ([#113](https://github.com/ksnip/kImageAnnotator/issues/113))
* Fixed kImageAnnotator: "Border and Fill" submenu cutting off text under windows.. ([#117](https://github.com/ksnip/kImageAnnotator/issues/117))
* Fixed kImageAnnotator: Undo removes several or all items. ([#121](https://github.com/ksnip/kImageAnnotator/issues/121))
* Fixed kImageAnnotator: Marker Rect and Ellipse draw only border but no fill. ([#126](https://github.com/ksnip/kImageAnnotator/issues/126))

## Release 1.7.0
* New: Provide ksnip snap. ([#147](https://github.com/ksnip/ksnip/issues/147))
* New: Pasting image or path to image from clipboard. ([#275](https://github.com/ksnip/ksnip/issues/275))
* New: Save to same file when editing existing image. ([#271](https://github.com/ksnip/ksnip/issues/271))
* New: Support for PrtScrn hotkey. ([#239](https://github.com/ksnip/ksnip/issues/239))
* New: Auto save new screenshot. ([#291](https://github.com/ksnip/ksnip/issues/291))
* New: Remember file for already saved images. ([#292](https://github.com/ksnip/ksnip/issues/292))
* New: Add support for drag and drop images into ksnip. ([#282](https://github.com/ksnip/ksnip/issues/282))
* New: Insert embedded image into an existing screenshot. ([#293](https://github.com/ksnip/ksnip/issues/293))
* New: Show screenshots in tabs. ([#298](https://github.com/ksnip/ksnip/issues/298))
* New: Add Maximize Window Button in Print Preview. ([#190](https://github.com/ksnip/ksnip/issues/190))
* New: Click on toast message opens content. ([#303](https://github.com/ksnip/ksnip/issues/303))
* New: Remember last used folder in the save file dialog. ([#264](https://github.com/ksnip/ksnip/issues/264))
* New: Custom script for upload images. ([#268](https://github.com/ksnip/ksnip/issues/268))
* New: Disable single global hotkey by clearing the shortcut. ([#316](https://github.com/ksnip/ksnip/issues/316))
* New: Run ksnip as single instance. ([#238](https://github.com/ksnip/ksnip/issues/238))
* New: Add option for disabling tabs. ([#329](https://github.com/ksnip/ksnip/issues/329))
* New: Add count wildcard format for filename. ([#318](https://github.com/ksnip/ksnip/issues/318))
* New: Allow to change upload imgur URI. ([#159](https://github.com/ksnip/ksnip/issues/159))
* New: Support for adding custom stickers. ([#246](https://github.com/ksnip/ksnip/issues/246))
* New kImageAnnotator: Add option to translate UI. ([#54](https://github.com/ksnip/kImageAnnotator/issues/54))
* New kImageAnnotator: Saved image expand to include annotations out of border. ([#90](https://github.com/ksnip/kImageAnnotator/issues/90))
* New kImageAnnotator: Add support for stickers. ([#74](https://github.com/ksnip/kImageAnnotator/issues/74))
* New kImageAnnotator: Add tab context menu for close all tabs and close other tabs. ([#93](https://github.com/ksnip/kImageAnnotator/issues/93))
* New kImageAnnotator: Add Number with Arrow/pointer tool. ([#79](https://github.com/ksnip/kImageAnnotator/issues/79))
* Changed: Save As option was added and useInstantSave config was removed. ([#285](https://github.com/ksnip/ksnip/issues/285))
* Changed: Disable scroll down with zero value in timeout widget. ([#294](https://github.com/ksnip/ksnip/issues/294))
* Changed: Disable unsupported capture modes in settings. ([#322](https://github.com/ksnip/ksnip/issues/322))
* Changed kImageAnnotator: Make dropdown buttons show popup on click. ([#89](https://github.com/ksnip/kImageAnnotator/issues/89))
* Changed kImageAnnotator: Hide unavailable setting widgets. ([#101](https://github.com/ksnip/kImageAnnotator/issues/101))
* Changed kImageAnnotator: Make arrow size decrease with stroke size. ([#84](https://github.com/ksnip/kImageAnnotator/issues/84))
* Fixed: Compilation error with Qt 5.15. ([#279](https://github.com/ksnip/ksnip/issues/279))
* Fixed: Undo and redo translation reverts back to English. ([#209](https://github.com/ksnip/ksnip/issues/209))
* Fixed: When 'Capture Save Location' is not set, ksnip fails to save. ([#263](https://github.com/ksnip/ksnip/issues/263))
* Fixed: Connections that required ssl not working on AppImages. ([#320](https://github.com/ksnip/ksnip/issues/320))
* Fixed: Main window hangs when pressing `Esc` on selecting screenshot area state. ([#330](https://github.com/ksnip/ksnip/issues/330))
* Fixed: Unable to resize ksnip window. ([#335](https://github.com/ksnip/ksnip/issues/335))
* Fixed: Rectangle picker is not closed with -r -s switches when mouse button is released. ([#338](https://github.com/ksnip/ksnip/issues/338))
* Fixed: Not able to use ksnip if multiple screens are connected under windows. ([#261](https://github.com/ksnip/ksnip/issues/261))
* Fixed kImageAnnotator: Using select tool marks image as changed. ([#97](https://github.com/ksnip/kImageAnnotator/issues/97))
* Fixed kImageAnnotator: Emoticon selector shows a half of current emoticon. ([#104](https://github.com/ksnip/kImageAnnotator/issues/104))
* Fixed kImageAnnotator: FillPicker text or icon sometimes not visible. ([#105](https://github.com/ksnip/kImageAnnotator/issues/105))
* Fixed kImageAnnotator: Wrong image scaling on hdpi screen. ([#81](https://github.com/ksnip/kImageAnnotator/issues/81))
* Fixed kImageAnnotator: Copy area size differs from last capture. ([#107](https://github.com/ksnip/kImageAnnotator/issues/107))
* Fixed kImageAnnotator: Number Tool not reset when switching between tabs. ([#106](https://github.com/ksnip/kImageAnnotator/issues/106))

## Release 1.6.2
* Changed: Add missing plugs to silence snap socket warnings. ([#313](https://github.com/ksnip/ksnip/issues/313))
* Fixed: Window decoration and alt+tab menu show Wayland generic icon on KDE Plasma. ([#269](https://github.com/ksnip/kImageAnnotator/issues/269))
* Fixed: Logout canceled by 'ksnip' under KDE. ([#281](https://github.com/ksnip/kImageAnnotator/issues/281))
* Fixed: Ksnip not displayed on the monitor (off screen). ([#307](https://github.com/ksnip/kImageAnnotator/issues/307))
* Fixed: CTRL+Q to quit Ksnip not working. ([#308](https://github.com/ksnip/kImageAnnotator/issues/308))
* Fixed: Global Hotkeys not working with activatedDefaultAction Num and Caps Lock under X11. ([#310](https://github.com/ksnip/kImageAnnotator/issues/310))
* Fixed: Meta Global Hotkey under X11 not working. ([#311](https://github.com/ksnip/kImageAnnotator/issues/311))

## Release 1.6.1
* Changed: Allow opening link directly to image without opening in browser. ([#248](https://github.com/ksnip/kImageAnnotator/issues/248))
* Changed: Always use transparent snipping area background for Wayland. ([#176](https://github.com/ksnip/kImageAnnotator/issues/176))
* Changed: Disable unavailable config options. ([#254](https://github.com/ksnip/kImageAnnotator/issues/254))
* Fixed kImageAnnotator: Edit border around text box doesn't disappear when done with editing. ([#71](https://github.com/ksnip/kImageAnnotator/issues/71))
* Fixed kImageAnnotator: Edit border not shown under Windows when NoFillNoBorder selected for Text Tool. ([#72](https://github.com/ksnip/kImageAnnotator/issues/72))
* Fixed kImageAnnotator: When adding text with background under Windows a filled rect is show in top left corner. ([#73](https://github.com/ksnip/kImageAnnotator/issues/73))
* Fixed kImageAnnotator: Drawing text tool rect from right to left and bottom top create no rect. ([#76](https://github.com/ksnip/kImageAnnotator/issues/76))
* Fixed kImageAnnotator: Text Tool FillType selection not saved. ([#75](https://github.com/ksnip/kImageAnnotator/issues/75))
* Fixed kImageAnnotator: Icons not scaled with HiDPI. ([#77](https://github.com/ksnip/kImageAnnotator/issues/77))
* Fixed kImageAnnotator: Text Cursor not show on Linux. ([#70](https://github.com/ksnip/kImageAnnotator/issues/70))

## Release 1.6.0
* New: Make captured cursor an item which can be moved and deleted. ([#86](https://github.com/ksnip/ksnip/issues/86))
* New: Add watermarks to annotated image. ([#199](https://github.com/ksnip/ksnip/issues/199))
* New: Add crop button to toolbar. ([#90](https://github.com/ksnip/ksnip/issues/90))
* New: Add undo and redo button on toolbar. ([#124](https://github.com/ksnip/ksnip/issues/124))
* New: Make if watermark is rotated a config option. ([#206](https://github.com/ksnip/ksnip/issues/206))
* New: Do not open image uploaded to imgur in browser. ([#211](https://github.com/ksnip/ksnip/issues/211))
* New: Add shortcuts for taking screenshots. ([#161](https://github.com/ksnip/ksnip/issues/161))
* New: Add Global HotKeys for Windows. ([#161](https://github.com/ksnip/ksnip/issues/161))
* New: Add Global HotKeys for X11. ([#221](https://github.com/ksnip/ksnip/issues/221))
* New: Provide option to use previous capture area. ([#150](https://github.com/ksnip/ksnip/issues/150))
* New: Add System Tray Icon. ([#163](https://github.com/ksnip/ksnip/issues/163))
* New: Show tray icon notification after image was uploaded to imgur or saved. ([#220](https://github.com/ksnip/ksnip/issues/220))
* New: Add support for Open-with. ([#195](https://github.com/ksnip/ksnip/issues/195))
* New: Open ksnip minimized to tray. ([#240](https://github.com/ksnip/ksnip/issues/240))
* New kImageAnnotator: Edit text box content. ([#51](https://github.com/ksnip/kImageAnnotator/issues/51))
* New kImageAnnotator: Panning image by holding space or mouse middle button and dragging. ([#9](https://github.com/ksnip/kImageAnnotator/issues/9))
* New kImageAnnotator: Change annotation element config after drawing. ([#44](https://github.com/ksnip/kImageAnnotator/issues/44))
* Changed: Change copy icon. ([#157](https://github.com/ksnip/ksnip/issues/157))
* Changed: Before discarding ask if user want save or not or cancel. ([#215](https://github.com/ksnip/ksnip/issues/215))
* Changed: Shortcut for imgur upload was changed to Shift + i. ([#161](https://github.com/ksnip/ksnip/issues/161))
* Changed kImageAnnotator: Increase blur level so that large text is not visible. ([#62](https://github.com/ksnip/kImageAnnotator/issues/62))
* Changed kImageAnnotator: Crop widget updates shows via cursor if something is movable. ([#64](https://github.com/ksnip/kImageAnnotator/issues/64))
* Changed kImageAnnotator: Multi-tool buttons select current (last) tool on single click. ([#66](https://github.com/ksnip/kImageAnnotator/issues/66))
* Fixed: Translations not working for Windows and MacOS. ([#164](https://github.com/ksnip/ksnip/issues/164))
* Fixed: AppImage update fails with "None of the artifacts matched the pattern in the update information". ([#166](https://github.com/ksnip/ksnip/issues/166))
* Fixed: Wildcards in path are not resolved. ([#168](https://github.com/ksnip/ksnip/issues/168))
* Fixed: CLI arg --rectarea doesn't work. ([#170](https://github.com/ksnip/ksnip/issues/170))
* Fixed: Imgur Uploader on windows issue. ([#173](https://github.com/ksnip/ksnip/issues/173))
* Fixed: Add shortcut for File Menu in Main Menu. ([#192](https://github.com/ksnip/ksnip/issues/192))
* Fixed: Prompt to save before exit enabled now by default. ([#193](https://github.com/ksnip/ksnip/issues/193))
* Fixed: Configuration Window not translated. ([#186](https://github.com/ksnip/ksnip/issues/186))
* Fixed: ksnip opens anyway with -s option specified. ([#213](https://github.com/ksnip/ksnip/issues/213))
* Fixed: Open Image with full size window doesn't resize main window. ([#194](https://github.com/ksnip/ksnip/issues/194))
* Fixed: Can't work correctly when using scaled display. ([#174](https://github.com/ksnip/ksnip/issues/174))
* Fixed: Not able to restore window from tray under Windows 10. ([#227](https://github.com/ksnip/ksnip/issues/227))
* Fixed: ksnip opens outside desktop if last saved position was on no longer available monitor. ([#236](https://github.com/ksnip/ksnip/issues/236))
* Fixed: Window demaximize when taking a new screenshot. ([#223](https://github.com/ksnip/ksnip/issues/223))
* Fixed: Add support for Chinese Text Input. ([#208](https://github.com/ksnip/ksnip/issues/208))
* Fixed kImageAnnotator: Unable to select number annotation when clicking on the number without background. ([#46](https://github.com/ksnip/kImageAnnotator/issues/46))
* Fixed kImageAnnotator: Ctrl Modifier stuck on second or third screenshot with Ctrl-N. ([#58](https://github.com/ksnip/kImageAnnotator/issues/58))
* Fixed kImageAnnotator: Undo/Redo is now disabled during crop and scale operation. ([#56](https://github.com/ksnip/kImageAnnotator/issues/56))
* Fixed kImageAnnotator: Mess with russian letters in text tool when typing in Russian. ([#59](https://github.com/ksnip/kImageAnnotator/issues/59))
* Fixed kImageAnnotator: Text tool does not allow me to type accents. ([#57](https://github.com/ksnip/ksnip/issues/57))
* Fixed kImageAnnotator: Highlighter rect and ellipse have only border but no fill. ([#65](https://github.com/ksnip/kImageAnnotator/issues/65))
* Fixed kImageAnnotator: Saved tool selection not loaded on startup. ([#67](https://github.com/ksnip/ksnip/issues/67))
* Fixed kImageAnnotator: On startup does not highlight tool, when this tool not the first item in the list. ([#63](https://github.com/ksnip/kImageAnnotator/issues/63))
* Fixed kImageAnnotator: Cursor image cannot be grabbed for moving. ([#69](https://github.com/ksnip/kImageAnnotator/issues/69))
* Fixed kImageAnnotator: Accents still not work in text tool on Linux. ([#61](https://github.com/ksnip/kImageAnnotator/issues/61))

## Release 1.5.0
* New: Added Continues Build with Travis-CI that creates AppImages for every commit. ([#63](https://github.com/ksnip/ksnip/issues/63))
* New: Added option to open image from file via GUI. ([#60](https://github.com/ksnip/ksnip/issues/60))
* New: Added option to set next number for Numbering Paint Items via popup settings. ([#59](https://github.com/ksnip/ksnip/issues/59))
* New: Added experimental Wayland support for KDE and Gnome DEs. ([#56](https://github.com/ksnip/ksnip/issues/56))
* New: Metadata info for ksnip is now installed in the /usr/share/metainfo directory. ([#66](https://github.com/ksnip/ksnip/issues/66))
* New: Added option to open image from file via CLI. ([#71](https://github.com/ksnip/ksnip/issues/71))
* New: Instant saving captures without prompting for save location. ([#61](https://github.com/ksnip/ksnip/issues/61))
* New: Scaling/resizing screenshots and items. ([#79](https://github.com/ksnip/ksnip/issues/79))
* New: Added translation support. ([#94](https://github.com/ksnip/ksnip/issues/94))
* New: Added Spanish, German, Dutch Norwegian and Polish translation. ([#94](https://github.com/ksnip/ksnip/issues/94))
* New: Option to switch between dynamic and default painter cursor size. ([#77](https://github.com/ksnip/ksnip/issues/77))
* New: Added RPM and DEB binaries to continues build.
* New: Added blur annotation tool. ([#109](https://github.com/ksnip/ksnip/issues/109))
* New: Added Windows support. ([#113](https://github.com/ksnip/ksnip/issues/113))
* New: Added Continues build for Windows binaries. ([#114](https://github.com/ksnip/ksnip/issues/114))
* New: Place time delay settings on Toolbar. ([#91](https://github.com/ksnip/ksnip/issues/91))
* New: Add qt style switcher to configuration. ([#137](https://github.com/ksnip/ksnip/issues/137))
* New: Add icons for dark theme. ([#142](https://github.com/ksnip/ksnip/issues/142))
* New: Store imgur delete links. ([#74](https://github.com/ksnip/ksnip/issues/74))
* New: Freeze image while selecting rectangular area. ([#136](https://github.com/ksnip/ksnip/issues/136))
* New: Magnifying glass for snipping area. ([#62](https://github.com/ksnip/ksnip/issues/62))
* New: Add MacOS support. ([#125](https://github.com/ksnip/ksnip/issues/125))
* New: CI support for MacOS. ([#126](https://github.com/ksnip/ksnip/issues/126))
* New kImageAnnotator: Keep number tool sequence consecutive after deleting item. ([#7](https://github.com/ksnip/kImageAnnotator/issues/7))
* New kImageAnnotator: Added control for setting first number for numbering tool. ([#7](https://github.com/ksnip/kImageAnnotator/issues/7))
* New kImageAnnotator: Text and Number tool have now noBorderAndNoFill type. ([#22](https://github.com/ksnip/kImageAnnotator/issues/22))
* New kImageAnnotator: Double Arrow annotation tool. ([#23](https://github.com/ksnip/kImageAnnotator/issues/23))
* New kImageAnnotator: Marker Rectangle and Ellipse annotation tool. ([#26](https://github.com/ksnip/kImageAnnotator/issues/26))
* New kImageAnnotator: Add config option to setup blur radius. ([#25](https://github.com/ksnip/kImageAnnotator/issues/25))
* Changed: Move and select operation are now combined under single tool. ([#72](https://github.com/ksnip/ksnip/issues/72))
* Changed: Item selection is now based on item shape and not on item bounding rect. ([#83](https://github.com/ksnip/ksnip/issues/83))
* Changed: Imgur upload now asks for confirmation before uploading. This can be disabled in setting. ([#73](https://github.com/ksnip/ksnip/issues/73))
* Changed: CLI screenshots open now in editor when triggered without -s flag. ([#103](https://github.com/ksnip/ksnip/issues/103))
* Changed: Default filename features now a more fine-grained time placeholder. ([#110](https://github.com/ksnip/ksnip/issues/110))
* Changed: Console version output doesn't show build. ([#121](https://github.com/ksnip/ksnip/issues/121))
* Changed kImageAnnotator: Blur tool is now preciser and fits the rect. ([#28](https://github.com/ksnip/kImageAnnotator/issues/28))
* Changed kImageAnnotator: Enter finishes text input and shift-enter adds new line in Text Tool. ([#30](https://github.com/ksnip/kImageAnnotator/issues/30))
* Changed kImageAnnotator: Text item draws border around the text when in text edit mode. ([#34](https://github.com/ksnip/kImageAnnotator/issues/34))
* Fixed: Crash on Ubuntu 17.10 caused by null painterPath pointer in smoothOut method. ([#67](https://github.com/ksnip/ksnip/issues/67))
* Fixed: Default filename for screenshot had one $ sign too many. ([#68](https://github.com/ksnip/ksnip/issues/68))
* Fixed: Cancel on browse to save directory in settings dialog clears save path. ([#69](https://github.com/ksnip/ksnip/issues/69))
* Fixed: About dialog not closing when close button is clicked. ([#76](https://github.com/ksnip/ksnip/issues/76))
* Fixed: Undo move operation returns item to wrong location. ([#84](https://github.com/ksnip/ksnip/issues/84))
* Fixed: Crash when adding an item after another item was moved and undone ([#85](https://github.com/ksnip/ksnip/issues/85))
* Fixed: Crop tool not marking screenshot as unsaved after cropping ([#99](https://github.com/ksnip/ksnip/issues/99))
* Fixed: Scale tool not marking screenshot as unsaved after scaling ([#100](https://github.com/ksnip/ksnip/issues/100))
* Fixed: Running ksnip with -e flag and enabled capture screenshot on startup starts new screenshot. ([#105](https://github.com/ksnip/ksnip/issues/105))
* Fixed: Triggering new capture discards unsaved changes. ([#89](https://github.com/ksnip/ksnip/issues/89))
* Fixed: Text tool cannot be resized. ([#111](https://github.com/ksnip/ksnip/issues/111))
* Fixed: Exe file not showing icon on windows. ([#122](https://github.com/ksnip/ksnip/issues/122))
* Fixed: Buttons for text bold, italic and underlined are not correctly shown under windows. ([#118](https://github.com/ksnip/ksnip/issues/118))
* Fixed: ksnip not running on windows when qt not installed. ([#145](https://github.com/ksnip/ksnip/issues/145))
* Fixed: Imgur upload not working under windows. ([#144](https://github.com/ksnip/ksnip/issues/144))
* Fixed: Snipping area with freezed background image not working. ([#149](https://github.com/ksnip/ksnip/issues/149))
* Fixed: Snipping area cursor included in screenshot. ([#148](https://github.com/ksnip/ksnip/issues/148))
* Fixed kImageAnnotator: Double-click on annotation area causes SIGSEGV crash. ([#29](https://github.com/ksnip/kImageAnnotator/issues/29))
* Fixed kImageAnnotator: CAPS LOCK doesnt work on image editor. ([#27](https://github.com/ksnip/kImageAnnotator/issues/27))
* Fixed kImageAnnotator: Unable to select text item when clicking on text. ([#32](https://github.com/ksnip/kImageAnnotator/issues/32))
* Fixed kImageAnnotator: Some blurs get removed when losing focus. ([#35](https://github.com/ksnip/kImageAnnotator/issues/35))
* Fixed kImageAnnotator: Right click on annotation items selects item but doesn't switch tool. ([#40](https://github.com/ksnip/kImageAnnotator/issues/40))
* Fixed kImageAnnotator: Copy number annotation item doesn't increment number. ([#41](https://github.com/ksnip/kImageAnnotator/issues/41))
* Fixed kImageAnnotator: Crash on startup after adding Blur Radius Picker. ([#43](https://github.com/ksnip/kImageAnnotator/issues/43))

## Release 1.4.0
* New: Info text (cursor position and selection area size) for snipping area cursor, can be enabled and disabled via settings.([#49](https://github.com/ksnip/ksnip/issues/49))
* New: Horizontal vertical guiding lines for snipping area cursor, can be enabled and disabled via settings. ([#48](https://github.com/ksnip/ksnip/issues/48))
* New: Drop shadow for paint items, can be enabled and disabled via settings ([#47](https://github.com/ksnip/ksnip/issues/47))
* New: Copy/past paint items. ([#46](https://github.com/ksnip/ksnip/issues/46))
* New: Numbering paint item. ([#45](https://github.com/ksnip/ksnip/issues/45))
* New: Arrow paint item. ([#44](https://github.com/ksnip/ksnip/issues/44))
* New: Select multiple paint items and perform operation on all selected at once. ([#42](https://github.com/ksnip/ksnip/issues/42))
* New: Run last or default capture on startup. ([#40](https://github.com/ksnip/ksnip/issues/40))
* New: Run rect capture from command line. ([#39](https://github.com/ksnip/ksnip/issues/39))
* New: Select between default and custom filename for saving screenshots. ([#36](https://github.com/ksnip/ksnip/issues/36))
* New: Keyboard shortcuts for paint tools. ([#43](https://github.com/ksnip/ksnip/issues/43))
* New: Bring to front and send to back paint items. ([#31](https://github.com/ksnip/ksnip/issues/31))
* New: Configurable snipping cursor thickness and color. ([#54](https://github.com/ksnip/ksnip/issues/54))
* Changed: Moving Ksnip from Qt4 to Qt5. ([#22](https://github.com/ksnip/ksnip/issues/22))
* Fixed: Settings window left hand side menu is not correctly selected when opening first time. ([#37](https://github.com/ksnip/ksnip/issues/37))
* Fixed: Snipping area not correctly shown when started on non-primary screen. ([#52](https://github.com/ksnip/ksnip/issues/52))
* Fixed: Active window screenshot ignores delay. ([#53](https://github.com/ksnip/ksnip/issues/53))
* Fixed: Rectangular area screenshot is shifted to the right of actual selected area. ([#51](https://github.com/ksnip/ksnip/issues/51))
* Fixed: Snipping area not closing when pressing Esc on Ubuntu 16.04. ([#57](https://github.com/ksnip/ksnip/issues/57))

## Release 1.3.2
* Fixed: When compositor is disabled, rect are capture shows only black screen. Fix for Qt4 Ksnip version ([#35](https://github.com/ksnip/ksnip/issues/35))

## Release 1.3.1
* Fixed: Ksnip 1.3.0 fails to build - due to missing cmath library ([#29](https://github.com/ksnip/ksnip/issues/29))

## Release 1.3.0
* New: Drawing two shapes, ellipse and rectangle, with and without fill. ([#21](https://github.com/ksnip/ksnip/issues/21))
* New: Customizable color and size (thickness) for drawing tools via button on main tool bar. ([#25](https://github.com/ksnip/ksnip/issues/25))
* New: Writing text on screenshots, with customizable font, size, color etc. ([#8](https://github.com/ksnip/ksnip/issues/8))
* New: Undo/Redo for paint and crop operations. ([#5](https://github.com/ksnip/ksnip/issues/5))
* New: Smooth out free hand pen and marker lines (can be disabled in settings). ([#16](https://github.com/ksnip/ksnip/issues/16))
* New: Print screenshot or save is to prf/ps. ([#23](https://github.com/ksnip/ksnip/issues/23))
* Fixed: Second and subsequent crops don't move painter items correctly ([#27](https://github.com/ksnip/ksnip/issues/27))
* Fixed: Confirming crop via keyboard doesn't close crop panel ([28](https://github.com/ksnip/ksnip/issues/28))

## Release 1.2.1
* Fixed: Ksnip 1.2.0 binary segfaults when compiled in x86_64 with -fPIC in gcc-5.4.0 ([#20](https://github.com/ksnip/ksnip/issues/20))
* Fixed: Incorrect version number in "About" dialog.

## Release 1.2.0
* New: Added functionality to upload screenshots to Imgur.com in anonymous or account mode. ([#14](https://github.com/ksnip/ksnip/issues/14))
* New: Capture mouse cursor on screenshot (feature can be enabled or disabled in settings). ([#18](https://github.com/ksnip/ksnip/issues/18))
* New: In crop window the crop position, width and height can be entered in numeric values, to provide a more precise crop. ([#17](https://github.com/ksnip/ksnip/issues/17))
* Changed: Settings Window Layout was changed and reorganized.
* Fixed: Paint cursor was visible when capturing new screenshot.
* Fixed: Crop could leave scene area.

## Release 1.1.0
* New: Cropping captured image to desired size. ([#4](https://github.com/ksnip/ksnip/issues/4))
* New: Command line support, screenshotsa can be taken now from command line too. ([#11](https://github.com/ksnip/ksnip/issues/11))
* New: Moving drawn lines to desired position by dragging. ([#2](https://github.com/ksnip/ksnip/issues/2))
* New: Setting default save location, filename and format from settings window. ([#9](https://github.com/ksnip/ksnip/issues/9))
* Changed: Capturing current screen captures now the screen where the mouse cursor is located.

## Release 1.0.0
* New: Screenshots from a custom drawn rectangular area.
* New: Screenshots from the screen where ksnip is currently located (for multi monitor environments).
* New: Screenshots from the whole screen, including all monitors.
* New: Screenshot of currently active (on top) window.
* New: Delayed captures.
* New: Drawing on the captured screenshot with Pen or Marker with changeable color and size.
* New: Saving ksnip location and selected tool and loading on startup.
