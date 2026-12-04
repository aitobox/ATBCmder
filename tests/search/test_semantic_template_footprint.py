"""SemanticTemplateCatalog keeps fewer regexes and canonicalizes only returned completions (#396)."""

from __future__ import annotations

import gettext
import random
import re
from pathlib import Path

import pytest

from atbcmder.core import semantic_templates as st


_ALPHABET = ["a", "b", "_", " ", "1", "é", "中", "-", ".", "ab", "b_a"]


@pytest.mark.parametrize("seed", range(20))
def test_contains_word_matches_regex_boundary(seed):
    rng = random.Random(seed)
    for _ in range(200):
        text = "".join(rng.choice(_ALPHABET) for _ in range(rng.randint(0, 8)))
        word = "".join(rng.choice(_ALPHABET) for _ in range(rng.randint(1, 3)))
        expected = re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None
        assert st._contains_word(text, word) is expected, (text, word)


@pytest.fixture(scope="module")
def catalog(qapp):
    cat = st.SemanticTemplateCatalog(watch=False)
    cat.ensure_loaded()
    return cat


def test_alias_entries_hold_no_word_regex(catalog):
    assert catalog._aliases
    assert not any(isinstance(getattr(e, "word_pattern", None), re.Pattern) for e in catalog._aliases)
    assert any(e.word_bounded for e in catalog._aliases)


@pytest.mark.parametrize("query,locale", [("", "en"), ("find", "en"), ("pdf", "en"),
                                          ("show", "de"), ("查找", "zh_CN")])
def test_complete_canonicalizes_only_returned_rows(catalog, monkeypatch, query, locale):
    calls: list[str] = []
    real = catalog.canonicalize

    def spy(text: str) -> str:
        calls.append(text)
        return real(text)

    monkeypatch.setattr(catalog, "canonicalize", spy)
    results = catalog.complete(query, locale=locale, limit=8)
    # One call for the typed query itself, then one per returned row only.
    assert len(calls) == len(results) + 1
    assert len(results) <= 8
    for candidate in results:
        assert candidate.canonical_text == real(candidate.completion)


_LOCALE_DIR = str(Path(st.__file__).parent.parent / "locale")


def _stdlib_translation(locale: str) -> gettext.NullTranslations:
    return gettext.translation("atbcmder", localedir=_LOCALE_DIR, languages=[locale], fallback=True)


def test_mo_lookup_matches_stdlib_gettext(catalog):
    msgids = {
        msgid
        for definition in catalog.definitions.values()
        for msgid in (definition.label_source, *definition.alias_sources)
    }
    assert len(catalog.locales) == 31 and len(msgids) > 50
    for locale in catalog.locales:
        stdlib = _stdlib_translation(locale)
        # Singular ids of plural entries also resolve through stdlib gettext().
        plural_ids = {
            key[0]
            for t in (stdlib, getattr(stdlib, "_fallback", None))
            if t is not None
            for key in getattr(t, "_catalog", {})
            if isinstance(key, tuple)
        }
        for msgid in sorted(msgids | plural_ids | {"", "no such msgid", "a\ud800"}):
            assert catalog._translation(locale).gettext(msgid) == stdlib.gettext(msgid), (locale, msgid)


class _StdlibTranslation:
    def __init__(self, locale: str) -> None:
        self._translation = _stdlib_translation(locale)

    def preload(self, messages: object) -> None:
        pass

    def gettext(self, message: str) -> str:
        return self._translation.gettext(message)


def test_alias_index_and_examples_match_stdlib_gettext(qapp, monkeypatch):
    lean = st.SemanticTemplateCatalog(watch=False, defer_load=True)
    lean.ensure_loaded()
    reference = st.SemanticTemplateCatalog(watch=False, defer_load=True)
    monkeypatch.setattr(reference, "_translation", _StdlibTranslation)
    reference.ensure_loaded()
    assert lean._aliases == reference._aliases
    assert lean.examples == reference.examples


def test_ensure_loaded_leaves_gettext_cache_alone(qapp):
    cat = st.SemanticTemplateCatalog(watch=False, defer_load=True)
    before = set(gettext._translations)
    cat.ensure_loaded()
    assert cat._aliases
    assert set(gettext._translations) == before

