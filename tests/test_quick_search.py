"""Tests for Double Commander-compatible quick search semantics."""
from atbcmder.core.quick_search import (
    QuickSearchOptions,
    item_type_matches,
    matches_name,
    prepare_mask,
)


def test_ending_only_constrains_text_before_dot() -> None:
    options = QuickSearchOptions(match_beginning=True, match_ending=True)

    assert prepare_mask("hello", options) == "hello*"
    assert matches_name("hello-world.txt", "hello", options)
    assert not matches_name("say-hello.txt", "hello", options)


def test_dot_uses_beginning_and_ending_independently() -> None:
    exact_stem_end = QuickSearchOptions(match_beginning=False, match_ending=True)
    loose_stem_end = QuickSearchOptions(match_beginning=False, match_ending=False)

    assert matches_name("my-report.txt.bak", "port.txt", exact_stem_end)
    assert not matches_name("report-final.txt", "port.txt", exact_stem_end)
    assert matches_name("report-final.txt", "port.txt", loose_stem_end)


def test_case_and_diacritics_options() -> None:
    sensitive = QuickSearchOptions(match_beginning=False, case_sensitive=True)
    insensitive = QuickSearchOptions(match_beginning=False, case_sensitive=False)
    accents_ignored = QuickSearchOptions(
        match_beginning=False,
        case_sensitive=False,
        diacritics=False,
    )

    assert not matches_name("ReadMe.txt", "read", sensitive)
    assert matches_name("ReadMe.txt", "read", insensitive)
    assert matches_name("r\u00e9sum\u00e9.txt", "resume", accents_ignored)


def test_item_scope_distinguishes_files_and_directories() -> None:
    assert item_type_matches(False, "files")
    assert not item_type_matches(True, "files")
    assert item_type_matches(True, "directories")
    assert not item_type_matches(False, "directories")
    assert item_type_matches(True, "files_and_directories")
    assert item_type_matches(False, "files_and_directories")
