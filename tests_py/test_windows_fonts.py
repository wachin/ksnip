"""The UI font picked on Windows: pretty first, always installed last."""

from __future__ import annotations

from ksnip_py import platform_support


def test_it_prefers_segoe_ui() -> None:
    assert platform_support.windows_ui_font_family({"Segoe UI", "Arial"}) == "Segoe UI"


def test_it_uses_calibri_when_segoe_ui_is_missing() -> None:
    assert (
        platform_support.windows_ui_font_family({"Calibri", "Tahoma", "Arial"})
        == "Calibri"
    )


def test_it_uses_tahoma_on_old_installations() -> None:
    assert platform_support.windows_ui_font_family({"Tahoma", "Arial"}) == "Tahoma"


def test_arial_is_the_last_resort() -> None:
    assert platform_support.windows_ui_font_family({"Arial"}) == "Arial"


def test_none_known_keeps_the_current_font() -> None:
    assert platform_support.windows_ui_font_family(set()) is None
    assert platform_support.windows_ui_font_family({"Comic Sans MS"}) is None


def test_the_names_are_matched_without_case() -> None:
    assert platform_support.windows_ui_font_family({"segoe ui"}) == "Segoe UI"


def test_the_candidate_order_is_the_documented_one() -> None:
    assert platform_support.UI_FONT_CANDIDATES == ("Segoe UI", "Calibri", "Tahoma", "Arial")
