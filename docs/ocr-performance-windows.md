# 2026-12-03 — OCR speed on Windows: RapidOCR tuning of the 0.4.0 OCR build

Measurements of the integrated OCR (`rapidocr` 3.10.0, ONNX Runtime 1.32.0,
PP-OCRv6 Medium models) on Windows, before and after the speed work on branch
`feature/ocr-windows-speed`. Linux keeps using PaddleOCR and is not affected.

## Environment

| | |
| --- | --- |
| Date | 2026-12-03 |
| Machine | Windows 10 (10.0.19045), Intel64 Family 6 Model 142 (4 cores), 3.11.9 |
| Engine | RapidOCR 3.10.0, ONNX Runtime 1.32.0, PP-OCRv6 Medium, SLANet+ |
| Runner | `packaging/scripts/measure_ocr.py` (same `self_test()` as `--ocr-self-test`) |
| Models | `C:\D\ksnip-Dev\ocr-models-test` |

Two measurements are useful here, and they are different:

1. **`--compare` (reliable):** the `accurate` profile (the previous detection
   resolution: `limit_type="min"`, 736 px) and the new `balanced` default
   (`limit_type="max"`, 1280 px) run **back to back in the same process**, so the
   CPU load affects both and the ratio is trustworthy.
2. **Released-exe baseline:** the numbers from `docs/OCR_PERFORMANCE.md`, taken with
   the published 0.4.0 OCR portable with `--ocr-self-test`. They differ from the
   source runs in absolute terms (compiled build, machine load), so they are only a
   reference point.

## Before / after (same process, one run each)

| Sample | accurate (old) | balanced (new default) | Change | Accuracy accurate | Accuracy balanced |
| --- | ---: | ---: | ---: | ---: | ---: |
| `samples/ocr-text/difficult_text_en.png` (text) | 52.17 s | **30.98 s** | **−41 %** | 0.983 | 0.990 |
| `samples/ocr-text/english_text.png` (text) | 176.45 s | **125.65 s** | **−29 %** | 0.999 | 0.999 |
| `samples/ocr-tables/example_table_en.png` (table) | 113.82 s | **100.89 s** | **−11 %** | 0.982 | 0.982 |

The default profile is faster on all three and does not lose accuracy: on the
hard image it is even slightly better (0.990 vs 0.983). The gain comes from not
upscaling small screenshots to 736 px on the short side, from skipping the
orientation classifier and from the shared OCR engine in the table path.

## Profiles

| Profile | `Det.limit_type` | `Det.limit_side_len` | Use |
| --- | --- | ---: | --- |
| `fast` | max | 960 | Large screenshots, when speed matters more than small print |
| `balanced` | max | 1280 | Default |
| `accurate` | min | 736 | The previous behaviour; small text on a small image |

Measured on `difficult_text_en.png` (900 × 420, small grey text): 30.98 s
(`balanced`) and 28.58–28.89 s (`fast`) against 52.17 s (`accurate`); `fast`
recognised the same 258 characters.

## What changed in the engine

- `Global.use_cls = False`: screenshots are not rotated, so the orientation
  classifier is skipped.
- `Det.limit_type = "max"` with a 960/1280 px limit: images are only downscaled,
  never upscaled. The previous `min`/736 upscaled a 900 × 420 capture to about
  1579 × 736 and tripled the pixels the network had to process.
- `EngineConfig.onnxruntime.enable_cpu_mem_arena = True` and
  `Global.log_level = "error"`.
- The table path reuses the text engine (`use_ocr=False` + `ocr_results`) instead of
  building a second RapidOCR with its own ONNX sessions, and rapid-table's tqdm bar
  is silenced.
- The pre-warm builds the engine three seconds after the window opens, so the first
  OCR does not pay for loading the models (the `--ocr-self-test` "cold" column).

## Table output change

With the shared OCR results the table matcher now associates the merged **Total**
row, so `example_table_en.md` and `tabla_ejemplo.md` (the expected Markdown of the
samples) gained the row that the previous path dropped:

```text
| Total 8,416.90 |  |  |  |  |
```

The rest of the grid is unchanged. `tabla_caracteres` still degrades, as expected for
that sample (Cyrillic, Chinese, Arabic, emoji).

## Caveats

- These numbers are CPU inference with the Medium models; a Linux checkout with
  PaddleOCR remains much faster.
- Single runs vary by 20–30 % with machine load; that is why the profile comparison
  above is a same-process one. The absolute figures are not a benchmark of the
  machine.
- The packaged-executable smoke test (`build-windows-portable.ps1`) still has to run
  in CI; the source suite and the engine paths are covered locally.

## 2026-12-03 (second round) — where the time goes, and lighter models

The first round left 30–125 s per image, still unusable. This round measures the
stages, the ONNX threads and the PP-OCRv6 **small** models. Same machine, same
runner (`packaging/scripts/measure_ocr.py`, which now reports the stages), 1 run per
sample unless stated.

### Phase A — stage breakdown (medium models, `balanced`)

`det` and `rec` come from RapidOCR's `elapse_list`; `structure` is the SLANet+ part
of the table path, timed apart from its OCR; `det_input` is the size the detector ran
on (RapidOCR's own resize rule); `CPU` is process CPU time over wall time and logical
cores.

| Sample | Lines | det_input | CPU | det | rec | structure | Total | det % | rec % |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `difficult_text_en.png` | 5 | 896x416 | 42 % | 9.21 s | 22.05 s | — | 32.80 s | 28 % | 67 % |
| `english_text.png` | 10 | 1216x896 | 48 % | 24.12 s | 80.33 s | — | 104.49 s | 23 % | 77 % |
| `clean table (en)` | 37 | 1280x512 | 45 % | 16.87 s | 58.73 s | 0.39 s | 76.03 s | 22 % | 77 % |
| `symbols table (en)` | 33 | 1280x640 | 46 % | 17.68 s | 63.38 s | 0.44 s | 81.55 s | 22 % | 78 % |
| `normal text (es)` | 10 | 1216x896 | 45 % | 24.66 s | 84.54 s | — | 110.44 s | 22 % | 77 % |
| `difficult text (es)` | 5 | 896x416 | 37 % | 9.42 s | 21.45 s | — | 30.90 s | 30 % | 69 % |
| `clean table (es)` | 37 | 1280x480 | 48 % | 12.71 s | 55.91 s | 0.31 s | 71.52 s | 18 % | 78 % |

Conclusions: **recognition is 67–78 % of the time**, detection 18–30 %, the table
structure (SLANet+) is negligible (0.3–0.4 s). The process uses only **37–48 % of the
logical cores**, so the engine does not scale with them; that is why more threads
alone cannot fix this (Phase B). The classifier stage does not appear at all
(`Global.use_cls=False`).

### Phase B — ONNX Runtime threads

`difficult_text_en.png`, three recognitions per configuration, warm mean:

| Configuration | warm | CPU | Change |
| --- | ---: | ---: | ---: |
| default | 31.13 s | 41 % | — |
| `intra_op_num_threads=1` | 59.02 s | 21 % | +90 % |
| `intra_op_num_threads=2` | 31.28 s | 37 % | +0.5 % |
| `intra_op_num_threads=4` | 28.36 s | 57 % | −9 % |
| `intra=4, inter=1` | 24.83 s | 59 % | −20 % |

Not applied: the best combination is **−20 %**, below the 30 % threshold requested,
and it only reaches 59 % CPU. The machine has 4 logical cores (2 physical, Kaby Lake
low-power), which matches the ceiling. Documented instead of enabled.

### Phase C — PP-OCRv6 small models (the main lever)

The rapidocr wheel already contains `PP-OCRv6_det_small.onnx` (9.5 MB) and
`PP-OCRv6_rec_small.onnx` (20.3 MB); the build was deleting them. Measurements with
`--models` (1 run per cell, same process per combination):

| Sample | medium | small det + small rec | Change | Accuracy medium / small_rec / small_both |
| --- | ---: | ---: | ---: | --- |
| `difficult_text_en.png` | 32.80 s | **1.36 s** | **−96 %** | 0.990 / 0.988 / 0.990 |
| `english_text.png` | 104.49 s | **4.26 s** | **−96 %** | 0.999 / 0.999 / 0.999 |
| `difficult_text_es.png` | 30.90 s | **1.76 s** | **−94 %** | 0.996 / 0.993 / 0.993 |
| `clean table (en)` | 65.73 s | **2.77 s** | **−96 %** | 1.0 / 1.0 / 0.989 |
| `clean table (es)` | 71.52 s | **4.78 s** | **−93 %** | 1.0 / 0.998 / 1.0 |
| `symbols table (en)` | 81.55 s | **3.20 s** | **−96 %** | no reference; 516 / 492 / 481 characters |

`medium det + small rec` sits in between (8.09 s on the difficult text, 16–19 s on the
tables) with the same accuracy pattern.

Accuracy checks requested for the small models: the Spanish hard text keeps `ñ`, `ü`,
`á é í ó ú` and `¿?` (it only merges `é í` into `éí` and reads `1/l/I` as `1/1/I`),
and the tables keep every data row. The differences found:

- Spanish table, `fast`: the header cell `Importe (USD)` loses the `I` → `[mporte (USD)`.
- English table, `fast`: the merged `Total 8,416.90` row keeps the label but loses the
  amount.
- `characters_table_en.png` degrades more with the small models (rare glyphs), and it
  has no reference to score.

**Hard characters: large vs small.** The symbols table is the clearest difference.
Same image, same profile, only the models change:

| Cell | Large model | Small model |
| --- | --- | --- |
| `Characters` (es) | `ñ Ñū Ü á é í ó ú ¿? i!` | `Ña Ü á é ióú ¿? !` |
| `Symbols` | `@#%&€£¥$±x÷` | `@#%&€£¥$±×÷` |
| `Punctuation` | `§© © T™ 1 « »` | `§©™M` |
| `Maths` | `1½ 1/4 % √ ≈ ≤ ≥ ∞` | `1½4%√≈≤≥∞` |
| `Greek` | `Aθνα Eλλδα Ωμγα` | `θνα Eλλδα Ωμγα` |
| Total characters | 516 | 481 |

The small model loses the `ñ`/`ü`, the diacritics of `é í ó ú`, the `¡`, the spaces
inside the cells and several punctuation marks; it even invented a `日` in the
Arabic/emoji row. Both read the Cyrillic and Chinese cells badly, but the large one
keeps more text. That is the accuracy point the averages hide: **ordinary Latin text
is almost identical, symbol-heavy content is not**.

**Size:** the two small models are 29.7 MB on disk, **25.3 MB compressed** (0.85
ratio). The OCR artifact is 296 MB, so keeping them gives ~**321 MB**; the CI build
of this branch measured **321.4 MB** for the portable ZIP and **321.7 MB** for the
installer. The size target was raised from 300 MB to **350 MB** and the build now
ships them by default (`build-windows-portable.ps1 -NoSmallModels` drops them for a
smaller artifact).

### Phase D — batching and small recognition input

- `Rec.rec_batch_num=16` on `clean_table_en` (medium): 73.94 s against 65.73 s, i.e.
  no gain (within the noise, slightly worse). Not applied.
- `Rec.rec_img_shape` (the recogniser input is 48x320) was not reduced: it changes
  accuracy for small print and needs its own accuracy study. **Pending.**
- `onnxruntime-directml` (GPU): documented as an idea only; not built, not shipped.

### Recommendation

- **The small models are shipped** (artifact ~321 MB, target 350 MB). `balanced`, the
  default profile, uses them at 1280 px: 93-96 % faster than Medium with at most one
  accuracy point lost on ordinary Latin text and clean tables (1.0 Spanish table,
  0.989 English table, 0.990-0.999 text). On symbol-heavy content the large model is
  clearly better (see *Hard characters* above), so the menu labels warn about it and
  the large entry is one click away.
- `fast` uses the same small models at 960 px (larger screenshots); `accurate` keeps
  the Medium models and the old 736 px resolution for the cases where the small ones
  misread (the symbols table is the clearest example).
- `build-windows-portable.ps1 -NoSmallModels` still builds a smaller artifact that
  falls back to Medium.

