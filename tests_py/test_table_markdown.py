"""HTML table to Markdown conversion (the RapidOCR tables backend).

Run with:  QT_QPA_PLATFORM=offscreen python -m pytest tests_py/test_table_markdown.py
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ksnip_py.table_markdown import html_tables_to_markdown

SIMPLE = """<html><body><table><tr><td>Nombre</td><td>Edad</td></tr>
<tr><td>Ana</td><td>31</td></tr><tr><td>Luis</td><td>42</td></tr></table></body></html>"""


def test_a_simple_table_becomes_a_pipe_table() -> None:
    markdown = html_tables_to_markdown(SIMPLE)

    assert markdown.splitlines() == [
        "| Nombre | Edad |",
        "| --- | --- |",
        "| Ana | 31 |",
        "| Luis | 42 |",
    ]


def test_colspan_and_rowspan_keep_the_grid_aligned() -> None:
    html = (
        "<table>"
        "<tr><th colspan='2'>Datos</th><th>Total</th></tr>"
        "<tr><td rowspan='2'>A</td><td>1</td><td>10</td></tr>"
        "<tr><td>2</td><td>20</td></tr>"
        "</table>"
    )

    assert html_tables_to_markdown(html).splitlines() == [
        "| Datos |  | Total |",
        "| --- | --- | --- |",
        "| A | 1 | 10 |",
        "|  | 2 | 20 |",
    ]


def test_pipes_are_escaped_and_whitespace_is_collapsed() -> None:
    html = "<table><tr><td>a | b</td><td>  dos   palabras </td></tr></table>"

    lines = html_tables_to_markdown(html).splitlines()

    assert lines[0] == "| a \\| b | dos palabras |"


def test_line_breaks_become_spaces() -> None:
    html = "<table><tr><td>primera<br/>segunda</td><td>x</td></tr></table>"

    assert html_tables_to_markdown(html).splitlines()[0] == "| primera segunda | x |"


def test_several_tables_are_separated_by_a_blank_line() -> None:
    html = (
        "<table><tr><td>uno</td></tr></table>"
        "<table><tr><td>dos</td></tr></table>"
    )

    blocks = html_tables_to_markdown(html).split("\n\n")

    assert len(blocks) == 2
    assert "uno" in blocks[0]
    assert "dos" in blocks[1]


def test_text_without_a_table_returns_nothing() -> None:
    assert html_tables_to_markdown("") == ""
    assert html_tables_to_markdown("<p>hola</p>") == ""


def test_leading_and_trailing_empty_rows_are_dropped() -> None:
    html = (
        "<table><tr><td></td><td></td></tr>"
        "<tr><td>Nombre</td><td>Edad</td></tr>"
        "<tr><td>Ana</td><td>31</td></tr>"
        "<tr><td></td><td></td></tr></table>"
    )

    assert html_tables_to_markdown(html).splitlines() == [
        "| Nombre | Edad |",
        "| --- | --- |",
        "| Ana | 31 |",
    ]


def test_an_empty_table_returns_nothing() -> None:
    assert html_tables_to_markdown("<table></table>") == ""
