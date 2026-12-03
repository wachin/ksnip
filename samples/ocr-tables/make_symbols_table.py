"""Create the "strange characters" table used to test OCR accuracy.

Run from the repository root::

    python samples/ocr-tables/make_symbols_table.py            # Spanish sample
    python samples/ocr-tables/make_symbols_table.py --english  # English sample

It writes ``tabla_caracteres.xlsx`` (or ``characters_table_en.xlsx`` with
``--english``) next to this file. The PNG is rendered with LibreOffice's native PNG
export (see README.md) because that grid is recognised much better than a PDF
rendered at high DPI.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent

# Deliberately awkward: accents, ligatures, currency, maths, quotes, Greek,
# Cyrillic, Chinese and Arabic. Emoji are included on purpose: no OCR model reads
# them, so the sample shows where the engine gives up.
ROWS = (
    ("Español", "ñ Ñ ü Ü á é í ó ú ¿? ¡!", "Ñandú, pingüino, ¿qué tal?", "«comillas»"),
    ("Símbolos", "@ # % & € £ ¥ $ ± × ÷", "100 % · 3 × 4 = 12", "20 °C ± 0,1"),
    ("Puntuación", "§ © ® ™ … – — ‘ ’ “ ”", "Texto… (paréntesis) [corchetes]", "a/b · c\\d"),
    ("Matemáticas", "½ ¼ ¾ √ ≈ ≤ ≥ ∞", "5 ≈ 5,0 · √16 = 4", "µ Ω π ∑"),
    ("Griego", "Αθήνα Ελλάδα Ωμέγα", "Αθήνα, Ελλάδα", "α β γ δ"),
    ("Cirílico", "Москва Київ", "Москва и Київ", "Привет"),
    ("Chino", "北京 上海", "北京, 上海", "中文"),
    ("Árabe", "القاهرة", "القاهرة", "مرحبا"),
    ("Emoji", "😀 👍 🚀", "(no reconocible por OCR)", "—"),
)

ENGLISH = {
    "target": "characters_table_en.xlsx",
    "sheet": "Characters",
    "headers": ("Category", "Characters", "Real example", "Value"),
    "rows": (
        ("Spanish", "ñ Ñ ü Ü á é í ó ú ¿? ¡!", "Ñandú, pingüino, ¿qué tal?", "«quotes»"),
        ("Symbols", "@ # % & € £ ¥ $ ± × ÷", "100 % · 3 × 4 = 12", "20 °C ± 0.1"),
        ("Punctuation", "§ © ® ™ … – — ‘ ’ “ ”", "Text… (parentheses) [brackets]", "a/b · c\\d"),
        ("Maths", "½ ¼ ¾ √ ≈ ≤ ≥ ∞", "5 ≈ 5.0 · √16 = 4", "µ Ω π ∑"),
        ("Greek", "Αθήνα Ελλάδα Ωμέγα", "Αθήνα, Ελλάδα", "α β γ δ"),
        ("Cyrillic", "Москва Київ", "Москва и Київ", "Привет"),
        ("Chinese", "北京 上海", "北京, 上海", "中文"),
        ("Arabic", "القاهرة", "القاهرة", "مرحبا"),
        ("Emoji", "😀 👍 🚀", "(not readable by OCR)", "—"),
    ),
}

SPANISH = {
    "target": "tabla_caracteres.xlsx",
    "sheet": "Caracteres",
    "headers": ("Categoría", "Caracteres", "Ejemplo real", "Valor"),
    "rows": ROWS,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--english", action="store_true", help="write the English sample")
    arguments = parser.parse_args(argv)
    sample = ENGLISH if arguments.english else SPANISH
    target = HERE / sample["target"]

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sample["sheet"]

    header_font = Font(bold=True, size=11, color="000000")
    header_fill = PatternFill("solid", fgColor="D9E2F3")
    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    sheet.append(sample["headers"])
    for cell in sheet[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for row in sample["rows"]:
        sheet.append(row)

    for row in sheet.iter_rows(min_row=2, max_row=1 + len(sample["rows"])):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(vertical="center")
        sheet.row_dimensions[row[0].row].height = 26

    for column, width in zip(range(1, 5), (14, 30, 34, 18)):
        sheet.column_dimensions[get_column_letter(column)].width = width
    sheet.row_dimensions[1].height = 26
    sheet.freeze_panes = "A2"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True

    workbook.save(target)
    print(f"wrote {target} ({target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
