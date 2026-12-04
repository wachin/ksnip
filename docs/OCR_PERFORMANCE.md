# 2026-12-03 — OCR performance of the Windows OCR build (ksnip-pyqt6 0.4.0)

Measurements of the OCR speed on Windows, taken with the **v0.4.0 OCR build**
(`ksnip-pyqt6-0.4.0-Windows-x64-OCR-portable.zip`) and the four English sample
images, so the numbers can be compared across machines and versions.

> The later speed work (stage breakdown, speed profiles, small vs large models and
> the four menu entries) is measured in
> [`ocr-performance-windows.md`](ocr-performance-windows.md), which is the current
> reference.

## Environment

| | |
| --- | --- |
| Date | 2026-12-03 |
| Application | ksnip-pyqt6 0.4.0, Windows OCR variant (RapidOCR) |
| Operating system | Windows 10 (10.0.19045) |
| Processor | Intel64 Family 6 Model 142 Stepping 9 |
| OCR engine | RapidOCR 3.10.0 with ONNX Runtime 1.32.0 |
| Models | PP-OCRv6 Medium (detector and recogniser), SLANet+ for tables |
| Language family | `latin` (default) |
| Measurements | 1 run per image, with `--ocr-self-test` |

`Internal` is the time the application reports for the recognition
(`ocr self test: …`); `Total` is the whole process, about 1.1–1.3 s more
(start-up and model loading).

## Results

| Image | Path | Kind | Internal | Total | Characters |
| --- | --- | --- | ---: | ---: | ---: |
| `difficult_text_en.png` | plain text OCR | text | 57.65 s | 58.95 s | 258 |
| `english_text.png` | plain text OCR | text | 135.11 s | 136.41 s | 787 |
| `characters_table_en.png` | tables + Markdown | table | 110.51 s | 111.57 s | 516 |
| `example_table_en.png` | tables + Markdown | table | 83.48 s | 84.19 s | 527 |

Averages: **96.4 s** for the two text images and **97.0 s** for the two tables.

## How the numbers were taken

```powershell
$exe = "…\ksnip-pyqt6-0.4.0-Windows-x64-OCR-portable\ksnip-pyqt6.exe"
$env:QT_QPA_PLATFORM = "offscreen"

# Plain text path
Measure-Command { & $exe --ocr-self-test samples\ocr-text\english_text.png }

# Tables path (Markdown output)
Measure-Command {
    & $exe --ocr-self-test samples\ocr-tables\example_table_en.png --ocr-self-test-table
}
```

The `ocr self test: …` line is printed on stderr by the executable itself, so the
numbers do not depend on the shell.

From a source checkout the same engine can be measured with the opt-in test suite,
which also stores a JSON report:

```bash
KSNIP_OCR_PERF=1 python -m pytest tests_py/test_ocr_performance.py -s -q
# report: build/ocr-performance.json
```

## Notes

- **A page full of text is the slowest case.** `english_text.png` (1200 × 900, three
  paragraphs) takes 135 s, more than twice the small hard-to-read page, because the
  detector and the recogniser run over every text line. The table path is not
  inherently faster: it also runs OCR over the image and then recognises each cell,
  but these tables hold fewer lines.
- **The cost is CPU inference**, not the interface: the PP-OCRv6 Medium models are
  5–10× heavier than the mobile models PaddleOCR uses on Linux, which is why the
  same page is faster there.
- **Runs vary by 20–30 %** depending on CPU load (the clean table measured 99.9 s,
  127.7 s and 83.5 s in different runs). Compare several runs or the same run
  before and after a change, not single values.
- The plain (non-OCR) Windows build has no OCR engine: these numbers only apply to
  the `…-OCR-setup.exe` / `…-OCR-portable.zip` artifacts.
