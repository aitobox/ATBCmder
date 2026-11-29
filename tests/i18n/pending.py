"""Locales whose catalogs still have untranslated (empty) entries."""
from __future__ import annotations

# Epic #305: copied English was cleared to empty msgstr (#306). A locale leaves
# this set once its translation subtask (#307-#310) fills every entry.
TRANSLATION_PENDING = frozenset({
    "de", "fr", "es", "it", "pt", "pt_BR", "nl",
    "ja", "ko", "zh_CN", "zh_TW", "ru",
    "pl", "cs", "sk", "hu", "ro", "hr", "sl", "sr", "sr@latin", "bg", "uk", "be", "el",
    "da", "nb", "nn", "tr", "ca", "ar",
})
