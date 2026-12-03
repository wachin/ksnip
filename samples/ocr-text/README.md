# Text samples for the plain OCR option

Two images for **Options → OCR Text Recognition** (the plain text path, not the
tables one):

| File | What it is |
| --- | --- |
| `texto_normal.png` | A document-like page: bold title, three paragraphs of ordinary dark text and, at the bottom, a light grey box with small grey text (a footnote in a scan). Most of it is easy; the last block is the hard part. |
| `texto_dificil.png` | All of it is hostile: small grey text on light grey, rotated 1.2°, softened with a Gaussian blur and film grain. |
| `english_text.png` | The same document layout in English. It proves that OCR follows the recognition model, not the UI or system language: the default `latin` family reads it without touching any setting. |
| `difficult_text_en.png` | The all-difficult image in English, so English-speaking developers can compare the output with `difficult_text_en.txt`. |
| `texto_normal.txt` | The exact text of the normal page, to compare the OCR output. |
| `texto_dificil.txt` | The exact text of the hard image. |
| `english_text.txt` | The exact text of the English page. |
| `difficult_text_en.txt` | The exact text of the English all-difficult image. |
| `make_normal_text.py` | Renders `texto_normal.png` and its `.txt` with Pillow. |
| `make_difficult_text.py` | Renders `texto_dificil.png` and its `.txt` with Pillow. |
| `make_english_text.py` | Renders `english_text.png` and its `.txt` with Pillow. |

## Try them in ksnip

1. Open the image: **File → Open…**.
2. Run **Options → OCR Text Recognition**.
3. Compare the result with the matching `.txt`. `english_text.png` needs **no**
   configuration change: the default `latin` family covers English and Spanish (and
   the other Latin-script languages). In `texto_normal.png` the interesting
   part is the grey box: `0/O`, `1/l/I`, `5/S`, `2/Z`, `8/B`, `1.234,56 €`, `15 %`,
   `Ñ-42`. In `texto_dificil.png` everything is small and low contrast on purpose.

Use these images with the **plain** OCR entry. The spreadsheets in
[`../ocr-tables/`](../ocr-tables/) are for **OCR Text Recognition (tables +
Markdown)**.

## Regenerate the files

```bash
python samples/ocr-text/make_normal_text.py
python samples/ocr-text/make_difficult_text.py
python samples/ocr-text/make_difficult_text.py --english
python samples/ocr-text/make_english_text.py
```

`make_difficult_text.py --english` writes `difficult_text_en.png` and
`difficult_text_en.txt`; without the flag it writes the Spanish pair.

The English page is intentionally kept out of the timing set to keep that run short;
it is checked with `--ocr-self-test` or by opening it in ksnip.

The scripts use `C:/Windows/Fonts/segoeui.ttf` when it exists and fall back to
Arial or DejaVu Sans, so they also run on Linux. They overwrite the PNG and the
`.txt` of their sample.

## Timing them

The timing tests recognise every sample in `samples/` and compare the two paths:

```bash
KSNIP_OCR_PERF=1 python -m pytest tests_py/test_ocr_performance.py -s -q
```

It prints the seconds and accuracy per image plus a `plain text` vs `tables`
summary, and writes `build/ocr-performance.json`. Measured on the machine the
samples were made on (2026-12-03, Windows 10, Intel CPU, PP-OCRv6 Medium models):

| Sample | Seconds | Accuracy |
| --- | --- | --- |
| `texto_normal.png` | 140.7 | 0.996 |
| `english_text.png` | not timed (functional sample) | 0.999 |
| `texto_dificil.png` | 43.2 | 0.996 (only `1/l/I` differs) |
| `tabla_ejemplo.png` | 99.9 | 1.0 |
| `tabla_caracteres.png` | 117.0 | not scored |

Grouped by path (the summary the test prints and stores under `paths`):

| Path | Samples | Average | Accuracy |
| --- | --- | --- | --- |
| Plain text | 2 | 92.0 s | 0.996 |
| Tables | 2 | 108.4 s | 1.0 |

A page full of text (`texto_normal.png`) is the slowest case here: the plain path runs
detection and recognition over every line. The timings move by 20–30 % between runs
depending on CPU load, so compare several runs before drawing conclusions.

The packaged Windows build can be timed without pytest:

```powershell
ksnip-pyqt6.exe --ocr-self-test samples\ocr-text\texto_normal.png
ksnip-pyqt6.exe --ocr-self-test-table samples\ocr-tables\tabla_ejemplo.png
```

Each one prints the text and, on stderr, a line such as
`ocr self test: 31.42s (latin)`. The numbers measured with the released Windows build
are in [`../../docs/OCR_PERFORMANCE.md`](../../docs/OCR_PERFORMANCE.md).
