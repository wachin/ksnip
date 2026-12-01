"""Tests for the optional pyqt6-linguistic-tools bridge.

The toolkit is a git submodule, so these tests check the bridge itself and the
locale selection rules with a fake service; they never download dictionaries.
"""

from __future__ import annotations

import types
import unittest
from pathlib import Path

from ksnip_py import linguistics
from ksnip_py.spellcheck import SpellChecker


class _FakeCapabilities:
    def __init__(self, spell_check: bool, thesaurus: bool = False) -> None:
        self.spell_check = spell_check
        self.thesaurus = thesaurus


class _FakeService:
    """Minimal stand-in for ``LinguisticService``."""

    def __init__(self, available: tuple[str, ...], spelling: tuple[str, ...]) -> None:
        self._available = available
        self._spelling = spelling
        self.language = available[0] if available else ""

    def available_languages(self) -> tuple[str, ...]:
        return self._available

    def capabilities(self, locale: str | None = None) -> _FakeCapabilities:
        return _FakeCapabilities(locale in self._spelling)


class ToolkitLocationTest(unittest.TestCase):
    def test_toolkit_lives_under_the_repository_root(self):
        expected = (
            linguistics.repository_root()
            / "libs"
            / linguistics.TOOLKIT_DIRECTORY_NAME
        )
        self.assertEqual(linguistics.toolkit_directory(), expected)

    def test_missing_toolkit_reports_why_it_is_unavailable(self):
        original_directory = linguistics.toolkit_directory
        original_platform = linguistics.toolkit_supported_platform
        original_importlib = linguistics.importlib

        def failing_import(name):
            raise ModuleNotFoundError(name)

        try:
            linguistics.toolkit_supported_platform = lambda: True
            linguistics.toolkit_directory = lambda: Path("missing-toolkit-directory")
            # Pretend the package is not installed either: otherwise this machine
            # (or a packaged build) would resolve the toolkit with a plain import.
            linguistics.importlib = types.SimpleNamespace(import_module=failing_import)
            linguistics.reset_toolkit_cache()
            self.assertFalse(linguistics.ensure_toolkit_importable())
            self.assertFalse(linguistics.toolkit_available())
            error = linguistics.toolkit_error() or ""
            self.assertIn("does not exist", error)
            self.assertIn("missing-toolkit-directory", error)
            self.assertIsNone(linguistics.shared_service())
        finally:
            linguistics.toolkit_directory = original_directory
            linguistics.toolkit_supported_platform = original_platform
            linguistics.importlib = original_importlib
            linguistics.reset_toolkit_cache()

    def test_linux_and_macos_never_use_the_toolkit(self):
        original = linguistics.toolkit_supported_platform
        try:
            linguistics.toolkit_supported_platform = lambda: False
            linguistics.reset_toolkit_cache()
            self.assertFalse(linguistics.toolkit_available())
            self.assertIn("Windows only", linguistics.toolkit_error() or "")
            self.assertIsNone(linguistics.shared_service())
            self.assertIsNone(linguistics.dictionary_storage_directory())
        finally:
            linguistics.toolkit_supported_platform = original
            linguistics.reset_toolkit_cache()


class LocaleSelectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self._original_system_languages = linguistics._system_languages
        linguistics._system_languages = lambda: ["es_EC"]

    def tearDown(self) -> None:
        linguistics._system_languages = self._original_system_languages
        linguistics.reset_toolkit_cache()

    def test_exact_regional_match_wins(self):
        service = _FakeService(("es_EC", "es_ES"), ("es_EC", "es_ES"))
        self.assertEqual(
            linguistics.resolve_spellcheck_locale(service, ("es",)),
            "es_EC",
        )

    def test_same_language_variant_is_used_when_the_exact_one_is_absent(self):
        service = _FakeService(("es_ES", "es_MX"), ("es_ES", "es_MX"))
        self.assertEqual(
            linguistics.resolve_spellcheck_locale(service, ("es_AR",)),
            "es_ES",
        )

    def test_a_thesaurus_only_bundle_never_shadows_spelling(self):
        # "es" holds only the thesaurus; the spelling dictionary is es_ES.
        service = _FakeService(("es", "es_ES"), ("es_ES",))
        self.assertEqual(
            linguistics.resolve_spellcheck_locale(service, ("es",)),
            "es_ES",
        )

    def test_no_dictionaries_means_no_locale(self):
        service = _FakeService((), ())
        self.assertIsNone(linguistics.resolve_spellcheck_locale(service, ("es_EC",)))

    def test_installed_dictionary_is_used_when_the_language_does_not_match(self):
        service = _FakeService(("es_ES",), ("es_ES",))
        self.assertEqual(
            linguistics.resolve_spellcheck_locale(service, ("en_US",)),
            "es_ES",
        )


class SpellCheckerTest(unittest.TestCase):
    def test_backend_is_one_of_the_supported_values(self):
        checker = SpellChecker()
        self.assertIn(checker.backend_name(), {"toolkit", "hunspell", "none"})

    def test_every_requested_word_gets_a_result(self):
        checker = SpellChecker()
        results = checker.check_words(["canción", "hoola", ""])
        self.assertEqual(set(results), {"canción", "hoola", ""})
        # Without a backend, words are never reported as misspelled, which keeps
        # the annotator quiet instead of underlining everything.
        if checker.backend_name() == "none":
            self.assertTrue(all(result.correct for result in results.values()))


class SuggestionsAreLazyTest(unittest.TestCase):
    """Checking a word must not pay for its suggestions.

    With Spylls one ``suggest()`` call costs more than a second, and the
    highlighter asks about every word while the user types.
    """

    def _checker_with(self, stub) -> SpellChecker:
        import threading

        checker = object.__new__(SpellChecker)
        checker._lock = threading.RLock()
        checker._cache = {}
        checker._suggestions = {}
        checker._backend = "toolkit"
        checker._locale = "es_ES"
        checker._service = stub
        checker._hunspell = None
        checker._dictionary_names = ()
        return checker

    def test_checking_a_word_does_not_ask_for_suggestions(self):
        calls: list[tuple[str, str]] = []

        class Stub:
            def check_word(self, word, locale=None):
                calls.append(("check", word))
                return word == "hola"

            def suggestions(self, word, locale=None):
                calls.append(("suggest", word))
                return ["hola", "hola"]

        checker = self._checker_with(Stub())
        result = checker.result_for_word("hoola")

        self.assertFalse(result.correct)
        self.assertEqual(result.suggestions, ())
        self.assertEqual(calls, [("check", "hoola")])

    def test_suggestions_are_computed_on_demand_and_cached(self):
        calls: list[tuple[str, str]] = []

        class Stub:
            def check_word(self, word, locale=None):
                return False

            def suggestions(self, word, locale=None):
                calls.append(("suggest", word))
                return ["hola"]

        checker = self._checker_with(Stub())
        checker.result_for_word("hoola")

        self.assertEqual(checker.suggestions("hoola"), ("hola",))
        self.assertEqual(checker.suggestions("hoola"), ("hola",))
        self.assertEqual(calls, [("suggest", "hoola")])


if __name__ == "__main__":
    unittest.main()
