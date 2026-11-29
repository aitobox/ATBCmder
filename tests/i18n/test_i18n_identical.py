"""Issue #306: the allow-list that decides when msgstr may equal msgid."""
from __future__ import annotations

import pytest

from scripts import i18n_identical
from scripts.i18n_identical import has_words, is_identical_ok


@pytest.mark.parametrize("msgid", [
    "OK", "PDF", "1:1", "GPU: %s (%.0f%%)", "%s: %s (%s)", " ms", "650 MB (CD)",
    "Google Drive", "iCloud Drive", "WebDAV VFS", "SetExportCommand", "CopyByPanel 1",
    "LF (Unix / macOS)", "{host}:{port}", "SHA-256: %s", "⏳...",
])
def test_strings_without_words_may_stay_identical(msgid: str) -> None:
    assert not has_words(msgid)
    assert is_identical_ok(msgid, "fr")


@pytest.mark.parametrize("msgid", [
    "Name", "Drive", "Ln %d, Col %d", "UPPERCASE", "ETA: %s", "Open %(path)s",
    "Double-click to equalize panel widths (5:5)", "Saved %0.1f%%", "Regex",
])
def test_strings_with_words_must_be_translated(msgid: str) -> None:
    assert has_words(msgid)
    assert not is_identical_ok(msgid, "fr")


def test_per_locale_entry_applies_only_to_that_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(i18n_identical.IDENTICAL_OK, "de", frozenset({"Name"}))
    assert is_identical_ok("Name", "de")
    assert not is_identical_ok("Name", "fr")


def test_per_locale_lists_only_hold_strings_with_words() -> None:
    """An entry the rule already accepts is noise in the per-locale list."""
    redundant = {loc: sorted(m for m in ids if not has_words(m))
                 for loc, ids in i18n_identical.IDENTICAL_OK.items()}
    assert all(not v for v in redundant.values()), redundant
