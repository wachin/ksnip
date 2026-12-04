# OCR table sample

A small spreadsheet turned into a PNG, to try the table recognition and Markdown
conversion of ksnip without hunting for a screenshot.

| File | What it is |
| --- | --- |
| `tabla_ejemplo.xlsx` | The source workbook: a header row, six data rows, accents (María Muñoz, José Peña, Luis Ñacato), a right-aligned amount column and a merged **Total** row. |
| `tabla_ejemplo.png` | The image to open in ksnip (1506 × 574 px). Black borders and a light header on purpose: that reads much better than the usual dark-blue band. |
| `tabla_ejemplo.md` | The expected Markdown, taken from the spreadsheet. |
| `make_sample_table.py` | Builds the workbook with `openpyxl`. |
| `tabla_caracteres.xlsx` | A second workbook full of awkward characters: accents, currency, maths, quotes, Greek, Cyrillic, Chinese, Arabic and emoji. |
| `tabla_caracteres.png` | The image to open in ksnip (1506 × 762 px). |
| `make_symbols_table.py` | Builds the symbols workbook with `openpyxl`. |
| `example_table_en.xlsx`, `example_table_en.png`, `example_table_en.md` | The English version of the clean table (US number format). Most developers read English, so the sample text is in English. |
| `characters_table_en.xlsx`, `characters_table_en.png` | The English version of the symbols table. |

## Try it in ksnip

1. Open the image: **File → Open…** and choose `tabla_ejemplo.png`.
2. Run the table OCR: **Options → OCR Text Recognition (tables + Markdown)** (the
   same entry is in the tray menu). In the OCR variant of the Windows build this
   uses the integrated RapidOCR engine and the SLANet+ table model. With a source
   checkout it needs `paddleocr`, or the same OCR variant.
3. The result appears in the OCR dialog; enable **Settings → OCR → Copy OCR result
   to clipboard automatically** to paste it straight into a document.
4. Compare it with `tabla_ejemplo.md`. On the machine this sample was made with, the
   first run takes about 90 seconds with the PP-OCRv6 Medium models; later runs are
   not faster because the engine is not kept in memory between OCR commands.

## What each sample checks

| Sample | What it exercises |
| --- | --- |
| `tabla_ejemplo.png` | A clean business table: borders, header, amounts and a merged Total row. |
| `tabla_caracteres.png` | The limits of the model: `ñ ü ¿? ¡!`, `€ £ ¥ ± × ÷`, `½ √ ≤ ∞`, `§ © ™ … «»`, Greek, Cyrillic, Chinese, Arabic and emoji. Expect the structure and the rare glyphs to degrade: that is the point. |
| `tabla_ejemplo.md` | The expected Markdown of the clean sample. |
| `example_table_en.md` | The expected Markdown of the English clean sample. |

## Which model reads the symbols table better

`characters_table_en.png` is the sample where the two PP-OCRv6 model sizes differ most.
Same image, same settings, only the models change:

| Cell | Large model | Small model |
| --- | --- | --- |
| Characters (Spanish) | `ñ Ñū Ü á é í ó ú ¿? i!` | `Ña Ü á é ióú ¿? !` |
| Symbols | `@#%&€£¥$±x÷` | `@#%&€£¥$±×÷` |
| Punctuation | `§© © T™ 1 « »` | `§©™M` |
| Maths | `1½ 1/4 % √ ≈ ≤ ≥ ∞` | `1½4%√≈≤≥∞` |
| Greek | `Aθνα Eλλδα Ωμγα` | `θνα Eλλδα Ωμγα` |
| **Total characters** | **516** | **481** |

The small model loses the `ñ`/`ü`, the diacritics of `é í ó ú`, the `¡`, the spaces
inside the cells and several punctuation marks; both read the Cyrillic and Chinese
cells badly, but the large one keeps more text. Use the large model
(*Options → Text OCR (large model…)*) when a table is full of symbols or non-Latin
script; the small one is fine for ordinary Latin text and clean tables and is
93-96 % faster.

## Observed on the machine the samples were made on (2026-12-03)

Windows 10, Intel CPU, PP-OCRv6 Medium models, measured with
`KSNIP_OCR_PERF=1 python -m pytest tests_py/test_ocr_performance.py -s -q`:

| Sample | Seconds | Accuracy |
| --- | --- | --- |
| `tabla_ejemplo.png` | 127.7 | 1.0 (the Markdown matches `tabla_ejemplo.md`) |
| `tabla_caracteres.png` | 97.6 | not scored: the model is expected to struggle |

## Regenerate the files

The generators take `--english` for the English variants (they write the `_en`
files):

```bash
python samples/ocr-tables/make_sample_table.py            # tabla_ejemplo.xlsx
python samples/ocr-tables/make_sample_table.py --english  # example_table_en.xlsx
python samples/ocr-tables/make_symbols_table.py           # tabla_caracteres.xlsx
python samples/ocr-tables/make_symbols_table.py --english # characters_table_en.xlsx
```


From the repository root, with LibreOffice and ImageMagick 7 installed:

```bash
python samples/ocr-tables/make_sample_table.py

tmp=$(mktemp -d)
soffice --headless --convert-to png --outdir "$tmp" samples/ocr-tables/tabla_ejemplo.xlsx
magick "$tmp/tabla_ejemplo.png" -trim +repage -bordercolor white -border 20 \
    -filter Lanczos -resize 200% samples/ocr-tables/tabla_ejemplo.png
rm -rf "$tmp"
```

On Windows (PowerShell) the same steps are:

```powershell
python samples\ocr-tables\make_sample_table.py
$tmp = Join-Path $env:TEMP "ocr-sample"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
& "C:\Program Files\LibreOffice\program\soffice.exe" --headless --convert-to png `
    --outdir $tmp samples\ocr-tables\tabla_ejemplo.xlsx
& "C:\Program Files\ImageMagick-7.1.2-Q8\magick.exe" (Join-Path $tmp "tabla_ejemplo.png") `
    -trim +repage -bordercolor white -border 20 -filter Lanczos -resize 200% `
    samples\ocr-tables\tabla_ejemplo.png
```

Why the native LibreOffice PNG and not a PDF at 220 DPI? Both were tried: the PDF
route produced bigger, crisper text but the table model merged columns and rows,
while the compact native export (96 DPI, then upscaled ×2) is recognised correctly,
including every accent.

## Notes

- The PNG is committed so the sample can be opened without LibreOffice installed;
  the workbook is there to change the data and regenerate it.
- OCR is not byte-exact: this sample comes out complete on the machine it was made
  with, but the exact grid depends on the model. Use it to judge the quality on
  yours, not as an automated fixture.
- The merged **Total** row at the bottom is a weak spot of the SLANet+ table model:
  it is recovered for `example_table_en.png` (the Markdown ends with
  `| Total 8,416.90 | …`) and dropped for `tabla_ejemplo.png`, so the Spanish sample
  ends with the six data rows. The `colspan` support of the Markdown conversion is
  covered by `tests_py/test_table_markdown.py`.
