"""Sorting a panel orders entries exactly as the original per-entry key did.

``_make_sort_key`` hoists every per-sort decision out of the key for speed. This
test keeps the original key verbatim as the reference and checks that both
produce the same order for every column, direction, folder mode and
natural / case-sensitive / special-character combination, over names that
exercise accent folding, compatibility characters, CJK, digits and punctuation.
"""
from __future__ import annotations

import itertools
import os

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from atbcmder.core.fs_entry import COL_IDX, FileEntry, _fold_accents
from atbcmder.core.fs_model import FileSystemModel, _make_sort_key

NAMES = [
    "alpha.txt", "Alpha.TXT", "beta.md", "école.txt", "Ecole.txt", "ecole.txt", "ℌello.txt",
    "ﬁle.pdf", "中文.doc", "测试.doc", "file10.log", "file2.log", "File1.log",
    "_under", "-dash", "a b c", "zeta", "Z", "noext", "archive.tar.gz", ".hidden", "Ünïcödé.Py",
]


def _corpus() -> list[FileEntry]:
    entries = []
    for i, name in enumerate(NAMES):
        is_dir = i % 4 == 0
        size = -1 if is_dir else (i * 37) % 11
        if i == 8:
            size = -2
        e = FileEntry.virtual(name, is_dir=is_dir, size=size, mtime=float((i * 7) % 5), path=f"/x/{name}")
        e.mode = (0o40755 if is_dir else 0o100644) ^ (i % 3)
        e.owner = ("root", "me", "Me")[i % 3]
        e.rel_dir = ("", "sub", "Sub/deeper")[i % 3]
        entries.append(e)
    return entries


def _legacy_key(col, reverse, folder_mode, sort_natural, sort_case, sort_special, color_tag_cache):
    def _dir_prefix(e: FileEntry) -> int:
        """Return type-grouping prefix based on folder_mode setting.

        folders_first: dirs=0, files=1 (classic behaviour)
        files_first  : files=0, dirs=1
        mixed        : all=0 (no type separation – pure column sort)
        """
        if folder_mode == "mixed":
            return 0
        if folder_mode == "files_first":
            p = 0 if not e.is_dir else 1
        else:
            # default: folders_first
            p = 0 if e.is_dir else 1
        return (1 - p) if reverse else p

    def _primary_text(e: FileEntry) -> str:
        """Collation text for the primary name key.

        Case-insensitive: pinyin (CJK-friendly), accent-folded so ``école``
        sorts beside ``ecole`` instead of after ``z``.
        Case-sensitive: case-preserving text compared ordinally (DC's
        ``cstCharValue``); the lowercased pinyin key would hide case.
        """
        if not sort_case:
            return _fold_accents(e.pinyin_full)
        if e.name.isascii():
            return e.name
        try:
            from pypinyin import lazy_pinyin
            return "".join(lazy_pinyin(e.name))
        except ImportError:
            return e.name

    def _name_key(name: str):
        """Return a sort key for a filename obeying sort_natural, sort_case, sort_special.

        sort_special mirrors DC's SORT_STRINGSORT: punctuation / special characters
        are sorted *before* alphanumeric characters when enabled.  We implement this
        by prepending a tuple of (is_special_char, char) pairs so that any character
        outside [a-z0-9] sorts first in the collation order.
        """
        s = name if sort_case else name.lower()
        if sort_special:
            # Build a key where special chars sort before letters/digits.
            # Encode each char as (0, ch) if it's a special char, (1, ch) otherwise,
            # so special-character names bubble to the top (ascending).
            special_key = tuple(
                (0, c) if not (c.isalnum() or c == " ") else (1, c)
                for c in s
            )
            if sort_natural:
                return (special_key, FileSystemModel._natural_sort_key(s))
            return (special_key, s)
        if sort_natural:
            return FileSystemModel._natural_sort_key(s)
        return s

    def key(e: FileEntry):
        prefix = _dir_prefix(e)
        # pinyin_full is used as the primary Chinese-friendly sort key; for
        # ASCII names it equals name.lower(). Pass it through _name_key so
        # natural-sort and case-sensitivity both apply uniformly.
        if col == COL_IDX.get("name", 0):
            return (prefix, _name_key(_primary_text(e)), _name_key(e.name))
        elif col == COL_IDX.get("ext", 1):
            if folder_mode == "mixed" and e.is_dir:
                raw_ext = os.path.splitext(e.name)[1].lstrip(".")
            else:
                raw_ext = e.ext
            ext_val = raw_ext if sort_case else raw_ext.lower()
            return (prefix, ext_val,
                    _name_key(_primary_text(e)), _name_key(e.name))
        elif col == COL_IDX.get("size", 2):
            if e.size >= 0:
                sz = e.size
            else:
                sz = 0 if folder_mode == "mixed" else -1
            return (prefix, sz, _name_key(_primary_text(e)), _name_key(e.name))
        elif col == COL_IDX.get("modified", 3):
            return (prefix, e.mtime, _name_key(_primary_text(e)), _name_key(e.name))
        elif col == COL_IDX.get("permissions", 4):
            perm_val = e.perm_str[1:] if folder_mode == "mixed" and len(e.perm_str) > 1 else e.perm_str
            return (prefix, perm_val, _name_key(_primary_text(e)), _name_key(e.name))
        elif col == COL_IDX.get("owner", 5):
            return (prefix, e.owner, _name_key(_primary_text(e)), _name_key(e.name))
        elif col == COL_IDX.get("path", 6):
            return (prefix, e.rel_dir, _name_key(e.name))
        elif col == COL_IDX.get("color_tag", 7):
            from atbcmder.core.sorting import ColorTagSortKey
            path = getattr(e, "path", None) or getattr(e, "full_path", None)
            tags = color_tag_cache.get(path, []) if path else []
            return (prefix, ColorTagSortKey(tags), _name_key(e.name))
        return (prefix, _name_key(_primary_text(e)), _name_key(e.name))

    # The raw name now breaks every tie, so equal keys no longer keep arrival
    # order (see test_sort_properties.py). The reference gets the same final key.
    return lambda e: (*key(e), e.name)


TAGS = {"/x/alpha.txt": ["Red"], "/x/beta.md": ["Blue", "Red"], "/x/zeta": ["Green"]}


@pytest.mark.parametrize("col", sorted(COL_IDX.values()))
def test_sort_order_matches_original_key(col: int) -> None:
    corpus = _corpus()
    for reverse, folder_mode, natural, case, special in itertools.product(
        (False, True), ("folders_first", "files_first", "mixed"), (False, True), (False, True), (False, True)
    ):
        args = (col, reverse, folder_mode, natural, case, special, TAGS)
        expected = [e.name for e in sorted(corpus, key=_legacy_key(*args), reverse=reverse)]
        actual = [e.name for e in sorted(corpus, key=_make_sort_key(*args), reverse=reverse)]
        assert actual == expected, args


# Any name a file can have: no NUL (the string key's separator) and no "/".
_file_names = st.text(st.characters(blacklist_categories=("Cs",), blacklist_characters="\0/"), min_size=1, max_size=12)


@settings(max_examples=300, deadline=None)
@given(
    entries=st.lists(st.tuples(_file_names, st.booleans()), max_size=40),
    reverse=st.booleans(),
    folder_mode=st.sampled_from(["folders_first", "files_first", "mixed"]),
)
@example(entries=[("a", False), ("a\x01", False), ("A", True), ("á", False), ("", False)][:4],
         reverse=False, folder_mode="folders_first")
def test_default_name_sort_matches_original_key_for_any_names(entries, reverse, folder_mode) -> None:
    """The default name sort uses one string per entry; it must order exactly as the tuple key."""
    corpus = [FileEntry.virtual(name, is_dir=is_dir, path=f"/x/{i}") for i, (name, is_dir) in enumerate(entries)]
    args = (COL_IDX["name"], reverse, folder_mode, False, False, False, {})
    expected = [id(e) for e in sorted(corpus, key=_legacy_key(*args), reverse=reverse)]
    actual = [id(e) for e in sorted(corpus, key=_make_sort_key(*args), reverse=reverse)]
    assert actual == expected
