"""SemanticTemplateCatalog keeps fewer regexes and canonicalizes only returned completions (#396)."""

from __future__ import annotations

import random
import re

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

