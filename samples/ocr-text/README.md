# Hard-to-read text sample

A deliberately hostile image for the OCR: small grey text on a light grey background,
rotated 1.2°, softened with a Gaussian blur and film grain. It is the worst case a
screenshot usually throws at the engine (low contrast, tiny glyphs, confusable
characters), which makes it useful to compare accuracy between engines and versions.

| File | What it is |
| --- | --- |
| `texto_dificil.png` | The image to open in ksnip (900 × 420 px). |
| `texto_dificil.txt` | The exact text, so the OCR output can be compared line by line. |
| `make_difficult_text.py` | Renders both files with Pillow. |

## Try it in ksnip

1. Open the image: **File → Open…** and choose `texto_dificil.png`.
2. Run **Options → OCR Text Recognition**.
3. Compare with `texto_dificil.txt`. Accents and the confusable pairs
   (`0/O`, `1/l/I`, `5/S`, `2/Z`, `8/B`) are the interesting part.

## Observed on the machine the sample was made on (2026-12-03)

Windows 10, Intel CPU, PP-OCRv6 Medium models, measured with
`KSNIP_OCR_PERF=1 python -m pytest tests_py/test_ocr_performance.py -s -q`:
**43.2 seconds** and a diff-based accuracy of **0.996** (only the
`1/l/I` line differs: `1/I/I`), which is about as good as this image allows.

## Regenerate the files

```bash
python samples/ocr-text/make_difficult_text.py
```

The script uses `C:/Windows/Fonts/segoeui.ttf` when it exists and falls back to Arial
or DejaVu Sans, so it also runs on Linux. It overwrites both files.

## Notes

- The image is committed so it can be opened without Pillow.
- The text mixes a sentence, accents, confusable characters and currency/percent
  amounts on purpose; a perfect result is not expected, only a stable comparison.
