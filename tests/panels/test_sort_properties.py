"""Property tests for panel sorting, driven through ``FileSystemModel.sort``.

Each property restates a sorting bug that was fixed once, so it now holds for
generated listings instead of the one listing in the original regression test:

* sorting never raises and never drops, duplicates or invents an entry
  (natural sort once crashed on names such as ``x1²``);
* folder grouping follows ``sort_folder_mode`` in both directions (30c96588);
* natural sort orders digit runs as numbers (0814a893);
* the selection and the cursor follow their entries, not their row numbers (#113);
* the order depends only on the entries, never on the order the loader
  delivered them in, so a refresh cannot reshuffle the panel.

Entries are real files, each in its own folder so names that differ only by
case or Unicode normalization can coexist on a case-insensitive volume.
"""
from __future__ import annotations

import errno
import os
import re
import tempfile
import unicodedata
from unittest.mock import patch

from hypothesis import HealthCheck, example, given, reject, settings
from hypothesis import strategies as st
from PySide6.QtCore import Qt

from atbcmder.core.fs_entry import COL_IDX
from atbcmder.core.fs_model import FileSystemModel
from tests._strategies import DIGITISH

SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])

_ORDERS = [Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder]

# Any character a macOS file name can hold, except the path separator, NUL and
# ':' (Finder's alias for '/'). Surrogates, private-use and unassigned code
# points are left out; APFS refuses the ones its Unicode table does not know.
names_st = st.text(
    alphabet=st.one_of(
        st.characters(blacklist_categories=("Cs", "Co", "Cn"), blacklist_characters="/\x00:"),
        st.sampled_from(DIGITISH),
    ),
    min_size=1,
    max_size=24,
).filter(lambda n: n not in (".", "..") and len(n.encode("utf-8")) <= 255)

entry_st = st.tuples(
    names_st,
    st.booleans(),                               # is_dir
    st.integers(min_value=0, max_value=5000),    # size (files only)
    st.integers(min_value=0, max_value=3),       # mtime bucket, so ties happen
)

# Distinct names that a collation may still call equal: case twins, NFC/NFD
# twins and zero-padded digit runs. Random text almost never produces them.
_TWIN_MAKERS = [
    str.swapcase,
    lambda n: unicodedata.normalize("NFD", n),
    lambda n: re.sub(r"\d+", lambda m: "0" + m.group(), n, count=1),
]


@st.composite
def twin_names_st(draw: st.DrawFn) -> list[str]:
    bases = draw(st.lists(
        st.one_of(names_st, st.from_regex(r"[A-Za-zé]{1,3}[0-9]{1,3}(\.[a-z]{1,3})?", fullmatch=True)),
        min_size=1, max_size=6,
    ))
    names = list(bases)
    for base in bases:
        for make in draw(st.lists(st.sampled_from(_TWIN_MAKERS), max_size=2)):
            names.append(make(base))
    return list(dict.fromkeys(n for n in names if n not in (".", "..")))

view_cfg_st = st.fixed_dictionaries({
    "sort_folder_mode": st.sampled_from(["folders_first", "files_first", "mixed"]),
    "sort_natural": st.booleans(),
    "sort_case_sensitive": st.booleans(),
    "sort_special": st.booleans(),
})


def _materialize(root: str, entries: list[tuple[str, bool, int, int]]) -> list[str]:
    """Create each entry as ``root/<i>/<name>`` and return the paths.

    A name the volume refuses (EILSEQ) cannot exist on it, so the example is dropped.
    """
    paths = []
    for i, (name, is_dir, size, mtime) in enumerate(entries):
        holder = os.path.join(root, str(i))
        os.mkdir(holder)
        path = os.path.join(holder, name)
        try:
            if is_dir:
                os.mkdir(path)
            else:
                with open(path, "wb") as fh:
                    fh.write(b"x" * size)
        except OSError as exc:
            if exc.errno == errno.EILSEQ:
                reject()
            raise
        os.utime(path, (1_000_000 + mtime, 1_000_000 + mtime))
        paths.append(path)
    return paths


def _sort(model: FileSystemModel, col: int, order: Qt.SortOrder, view_cfg: dict) -> None:
    def _get(section, key, *, default=None):
        return view_cfg.get(key, default) if section == "view" else default

    with patch("atbcmder.core.config.Config.get", side_effect=_get):
        model.sort(col, order)


def _listed_paths(model: FileSystemModel) -> list[str]:
    return [e.path for e in model.entries]


@settings(SETTINGS)
@given(
    entries=st.lists(entry_st, min_size=1, max_size=12),
    col=st.sampled_from(sorted(COL_IDX.values())),
    order=st.sampled_from(_ORDERS),
    view_cfg=view_cfg_st,
)
@example(
    entries=[("0", False, 0, 0), ("x1²", False, 0, 0)], col=COL_IDX["name"],
    order=Qt.SortOrder.AscendingOrder,
    view_cfg={"sort_folder_mode": "mixed", "sort_natural": True, "sort_case_sensitive": False,
              "sort_special": False},
)
def test_sort_is_a_total_permutation_with_folder_grouping(qapp, entries, col, order, view_cfg) -> None:
    """Sorting keeps every entry exactly once and groups folders as configured."""
    model = FileSystemModel()
    try:
        with tempfile.TemporaryDirectory() as root:
            paths = _materialize(root, entries)
            model.set_search_results(paths)
            _sort(model, col, order, view_cfg)

            assert sorted(_listed_paths(model)) == sorted(paths)

            kinds = [e.is_dir for e in model.entries]
            mode = view_cfg["sort_folder_mode"]
            if mode != "mixed":
                dirs_lead = (mode == "folders_first")
                # Group order is fixed: descending reverses within a group only.
                lead = [k for k in kinds if k == dirs_lead]
                assert kinds == lead + [k for k in kinds if k != dirs_lead]
    finally:
        model.shutdown()


@settings(SETTINGS)
@given(
    names=twin_names_st(),
    attrs=st.lists(entry_st, min_size=20, max_size=20),
    col=st.sampled_from(sorted(COL_IDX.values())),
    order=st.sampled_from(_ORDERS),
    view_cfg=view_cfg_st,
    seed=st.randoms(use_true_random=False),
)
def test_sort_order_does_not_depend_on_load_order(qapp, names, attrs, col, order, view_cfg, seed) -> None:
    """Two loads of the same distinct names, delivered in different orders, sort identically.

    The loader delivers entries in scandir and batch order, so a tie broken by
    arrival order reshuffles the panel on refresh. The raw name breaks every tie.
    """
    entries = [(name, *rest) for name, (_, *rest) in zip(names, attrs, strict=False)]
    model = FileSystemModel()
    try:
        with tempfile.TemporaryDirectory() as root:
            paths = _materialize(root, entries)
            by_name = {os.path.basename(p): p for p in paths}

            model.set_search_results(paths)
            _sort(model, col, order, view_cfg)
            first = [e.name for e in model.entries]

            shuffled = list(paths)
            seed.shuffle(shuffled)
            # Same names, same folders: only the delivery order differs.
            model.set_search_results(shuffled)
            _sort(model, col, order, view_cfg)
            second = [e.name for e in model.entries]

            assert sorted(first) == sorted(by_name)
            assert first == second
    finally:
        model.shutdown()


@settings(SETTINGS)
@given(
    prefix=st.text(alphabet="abcXYZ_ -", max_size=4),
    suffix=st.sampled_from(["", ".txt", ".tar.gz", "b"]),
    numbers=st.lists(st.integers(min_value=0, max_value=10**6), min_size=2, max_size=8, unique=True),
    order=st.sampled_from(_ORDERS),
)
def test_natural_sort_orders_digit_runs_numerically(qapp, prefix, suffix, numbers, order) -> None:
    """With sort_natural on, ``file2`` sorts before ``file10`` (0814a893)."""
    model = FileSystemModel()
    try:
        with tempfile.TemporaryDirectory() as root:
            paths = _materialize(root, [(f"{prefix}{n}{suffix}", False, 0, 0) for n in numbers])
            model.set_search_results(paths)
            _sort(model, COL_IDX["name"], order, {"sort_natural": True})

            expected = [f"{prefix}{n}{suffix}" for n in sorted(numbers)]
            if order == Qt.SortOrder.DescendingOrder:
                expected.reverse()
            assert [e.name for e in model.entries] == expected
    finally:
        model.shutdown()


@settings(SETTINGS)
@given(
    entries=st.lists(entry_st, min_size=1, max_size=10),
    picks=st.sets(st.integers(min_value=0, max_value=9)),
    cursor=st.integers(min_value=0, max_value=9),
    col=st.sampled_from(sorted(COL_IDX.values())),
    order=st.sampled_from(_ORDERS),
    view_cfg=view_cfg_st,
)
def test_selection_and_cursor_follow_their_entries_across_sort(
    qapp, entries, picks, cursor, col, order, view_cfg,
) -> None:
    """Re-sorting keeps the same entries selected and under the cursor (#113)."""
    model = FileSystemModel()
    try:
        with tempfile.TemporaryDirectory() as root:
            paths = _materialize(root, entries)
            model.set_search_results(paths)
            model.select_indices({i for i in picks if i < len(paths)})
            model.set_active_row(min(cursor, len(paths) - 1))
            selected_before = {e.path for e in model.selected_entries()}
            active_before = model.get_active_entry().path

            _sort(model, col, order, view_cfg)

            assert {e.path for e in model.selected_entries()} == selected_before
            assert model.get_active_entry().path == active_before
    finally:
        model.shutdown()
