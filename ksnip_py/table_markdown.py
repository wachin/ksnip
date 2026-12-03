"""Convert the HTML tables produced by RapidTable into Markdown.

RapidTable returns PP-Structure style HTML (``<html><body><table><tr><td>…``) with
``colspan``/``rowspan`` attributes. GitHub-flavoured Markdown has no merged cells,
so every covered slot is materialised as an empty cell and the table stays aligned.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

_WHITESPACE = re.compile(r"\s+")


def _clean(text: str) -> str:
    return _WHITESPACE.sub(" ", text.replace("\xa0", " ")).strip()


class _TableHTMLParser(HTMLParser):
    """Collect every table as a list of rows of ``(text, colspan, rowspan)``."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[tuple[str, int, int]]]] = []
        self._rows: list[list[tuple[str, int, int]]] | None = None
        self._cell: list[str] | None = None
        self._colspan = 1
        self._rowspan = 1

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        attributes = dict(attrs)
        if tag == "table":
            self.tables.append([])
            self._rows = self.tables[-1]
        elif tag == "tr" and self._rows is not None:
            self._rows.append([])
        elif tag in {"td", "th"} and self._rows is not None:
            self._cell = []
            self._colspan = max(1, _int(attributes.get("colspan")))
            self._rowspan = max(1, _int(attributes.get("rowspan")))
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self._cell is not None and self._rows:
            self._rows[-1].append((_clean("".join(self._cell)), self._colspan, self._rowspan))
            self._cell = None
        elif tag == "table":
            self._rows = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _int(value: object) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 1


def _table_grid(rows: list[list[tuple[str, int, int]]]) -> list[list[str]]:
    """Expand colspan/rowspan into a rectangular grid of plain strings."""

    grid: dict[tuple[int, int], str] = {}
    for row_index, row in enumerate(rows):
        column = 0
        for text, colspan, rowspan in row:
            while (row_index, column) in grid:
                column += 1
            for row_offset in range(rowspan):
                for column_offset in range(colspan):
                    position = (row_index + row_offset, column + column_offset)
                    if position in grid:
                        continue
                    grid[position] = text if (row_offset == 0 and column_offset == 0) else ""
            column += colspan

    if not grid:
        return []
    width = max(column for _row, column in grid) + 1
    height = max(row for row, _column in grid) + 1
    expanded = [
        [grid.get((row, column), "") for column in range(width)] for row in range(height)
    ]
    # The structure model sometimes wraps the table in an empty row: drop the
    # leading/trailing ones so the first real row becomes the Markdown header.
    while expanded and all(not cell for cell in expanded[0]):
        expanded.pop(0)
    while expanded and all(not cell for cell in expanded[-1]):
        expanded.pop()
    return expanded


def _escape(text: str) -> str:
    return text.replace("|", "\\|")


def _markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    padded = [row + [""] * (width - len(row)) for row in rows]

    lines = []
    header = padded[0]
    lines.append("| " + " | ".join(_escape(cell) for cell in header) + " |")
    lines.append("| " + " | ".join("---" for _ in range(width)) + " |")
    for row in padded[1:]:
        lines.append("| " + " | ".join(_escape(cell) for cell in row) + " |")
    return "\n".join(lines)


def html_tables_to_markdown(html: str) -> str:
    """Return the Markdown of every table in *html* (empty string when none)."""

    if not html or "<table" not in html.lower():
        return ""
    parser = _TableHTMLParser()
    parser.feed(html)
    blocks = []
    for table in parser.tables:
        grid = _table_grid(table)
        markdown = _markdown_table(grid)
        if markdown:
            blocks.append(markdown)
    return "\n\n".join(blocks)
