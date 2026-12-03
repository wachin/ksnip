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
