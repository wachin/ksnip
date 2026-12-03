"""Create the sample Excel table used to try the OCR table recognition in ksnip.

Run from the repository root::

    python samples/ocr-tables/make_sample_table.py            # Spanish sample
    python samples/ocr-tables/make_sample_table.py --english  # English sample

It writes ``tabla_ejemplo.xlsx`` (or ``example_table_en.xlsx`` with ``--english``)
next to this file. The PNG is produced from that workbook with LibreOffice and
ImageMagick (see README.md in this folder) so the image really looks like a
spreadsheet, including the merged "Total" row that exercises the colspan handling of
the Markdown conversion.

The English workbook exists because most developers who browse the repository read
English and want a sample whose text they can check by eye.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent

SAMPLES = {
    "es": {
        "target": "tabla_ejemplo.xlsx",
        "sheet": "Ventas",
        "headers": ("Nombre y apellidos", "Edad", "Ciudad", "Correo electrónico", "Importe (USD)"),
        "rows": (
            ("María Muñoz", 34, "Quito", "maria.munoz@example.com", 1250.50),
            ("José Peña", 41, "Guayaquil", "jose.pena@example.com", 980.00),
            ("Ana Lucía Cárdenas", 29, "Cuenca", "ana.cardenas@example.com", 1430.75),
            ("Luis Ñacato", 52, "Loja", "luis.nacato@example.com", 2100.00),
            ("Sofía Álvarez", 38, "Ambato", "sofia.alvarez@example.com", 765.25),
            ("Carlos Zambrano", 45, "Manta", "carlos.zambrano@example.com", 1890.40),
        ),
        "total": "Total",
        "number_format": '#,##0.00',
    },
    "en": {
        "target": "example_table_en.xlsx",
        "sheet": "Sales",
        "headers": ("Full name", "Age", "City", "Email address", "Amount (USD)"),
        "rows": (
            ("Mary Smith", 34, "Boston", "mary.smith@example.com", 1250.50),
            ("Joseph Brown", 41, "Chicago", "joseph.brown@example.com", 980.00),
            ("Ann Collins", 29, "Denver", "ann.collins@example.com", 1430.75),
            ("Louis Walker", 52, "Austin", "louis.walker@example.com", 2100.00),
            ("Sophie Turner", 38, "Seattle", "sophie.turner@example.com", 765.25),
            ("Charles Reed", 45, "Miami", "charles.reed@example.com", 1890.40),
        ),
        "total": "Total",
        # Force US English formatting (comma thousands, dot decimals) so the
        # English sample does not inherit the Spanish locale of this machine.
        "number_format": '[$-409]#,##0.00',
    },
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--english", action="store_true", help="write the English sample instead"
    )
    arguments = parser.parse_args(argv)

    sample = SAMPLES["en" if arguments.english else "es"]
    target = HERE / sample["target"]

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sample["sheet"]

    # Black borders and dark text on a light header read much better for OCR than
    # the usual dark-blue band: screenshot tools and the table model need contrast.
    header_font = Font(bold=True, size=12, color="000000")
    header_fill = PatternFill("solid", fgColor="D9E2F3")
    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    centered = Alignment(horizontal="center", vertical="center")

    sheet.append(sample["headers"])
    for cell in sheet[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = centered
        cell.border = border

    for row in sample["rows"]:
        sheet.append(row)

    last_data_row = 1 + len(sample["rows"])
    for row in sheet.iter_rows(min_row=2, max_row=last_data_row):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(vertical="center")
        row[1].alignment = centered
        row[4].number_format = sample["number_format"]
        row[4].alignment = Alignment(horizontal="right", vertical="center")

    # A merged total row: the Markdown conversion must keep the columns aligned.
    total_row = last_data_row + 1
    sheet.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=4)
    total_cell = sheet.cell(row=total_row, column=1, value=sample["total"])
    total_cell.font = Font(bold=True, size=12)
    total_cell.alignment = Alignment(horizontal="right", vertical="center")
    amount = sheet.cell(row=total_row, column=5)
    amount.value = f"=SUM(E2:E{last_data_row})"
    amount.number_format = sample["number_format"]
    amount.font = Font(bold=True, size=12)
    amount.alignment = Alignment(horizontal="right", vertical="center")
    for column in range(1, 6):
        sheet.cell(row=total_row, column=column).border = border

    for column, width in zip(range(1, 6), (28, 8, 14, 32, 14)):
        sheet.column_dimensions[get_column_letter(column)].width = width

    sheet.row_dimensions[1].height = 26
    for row_index in range(2, total_row + 1):
        sheet.row_dimensions[row_index].height = 24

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
