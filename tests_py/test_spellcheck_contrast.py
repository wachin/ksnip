import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from unittest.mock import patch

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from ksnip_py.spellcheck import SpellCheckTextEdit, refresh_spellcheck_surface


APP = QApplication.instance() or QApplication([])


def _editor_without_qt_widget() -> SpellCheckTextEdit:
    editor = SpellCheckTextEdit()
    editor._spellcheck_scheme = [
        ("Red", QColor("#df5a17"), QColor("#ffffff")),
        ("White", QColor("#ffffff"), QColor("#000000")),
    ]
    return editor


def test_red_background_and_white_text_do_not_use_white_underline() -> None:
    editor = _editor_without_qt_widget()

    underline = editor._resolve_underline_color(QColor("#df5a17"), QColor("#ffffff"))

    assert underline == QColor("#000000")


def test_configured_color_is_kept_when_it_contrasts_with_background_and_text() -> None:
    editor = _editor_without_qt_widget()
    editor._spellcheck_scheme = [("White", QColor("#ffffff"), QColor("#c2255c"))]

    underline = editor._resolve_underline_color(QColor("#ffffff"), QColor("#000000"))

    assert underline == QColor("#c2255c")


def test_red_box_uses_a_readable_underline() -> None:
    """The red text box needs an underline that reads over the red fill."""

    editor = _editor_without_qt_widget()

    underline = editor._resolve_underline_color(QColor("#ff0000"), QColor("#ffffff"))

    assert SpellCheckTextEdit._contrast_ratio(underline, QColor("#ff0000")) >= 3.0


def test_refresh_re_resolves_the_underline_from_the_new_scheme() -> None:
    editor = _editor_without_qt_widget()
    editor.set_spellcheck_reference_colors(QColor("#ffffff"), QColor("#000000"))
    before = editor._spell_highlighter._misspelled_format.underlineColor()
    new_scheme = [("White", QColor("#ffffff"), QColor("#c2255c"))]

    with patch("ksnip_py.spellcheck.load_spellcheck_scheme", return_value=new_scheme):
        editor.refresh_spellcheck()

    after = editor._spell_highlighter._misspelled_format.underlineColor()
    assert after == QColor("#c2255c")
    assert after != before


def test_saving_the_scheme_reaches_the_open_editors() -> None:
    editor = SpellCheckTextEdit()
    editor.set_spellcheck_reference_colors(QColor("#ffffff"), QColor("#000000"))
    new_scheme = [("White", QColor("#ffffff"), QColor("#c2255c"))]

    with patch("ksnip_py.spellcheck.load_spellcheck_scheme", return_value=new_scheme):
        refresh_spellcheck_surface()

    assert editor._spell_highlighter._misspelled_format.underlineColor() == QColor("#c2255c")


def test_contrast_ratio_is_symmetric() -> None:
    black = QColor("#000000")
    white = QColor("#ffffff")

    assert SpellCheckTextEdit._contrast_ratio(black, white) == SpellCheckTextEdit._contrast_ratio(white, black)
