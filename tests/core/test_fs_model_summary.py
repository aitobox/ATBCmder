"""Tests for FileSystemModel.summary_stats(), max_visible_size(), and size helpers."""
from __future__ import annotations

from PySide6.QtCore import Qt

from atbcmder.core.fs_model import (
    _COL_SIZE,
    FileEntry,
    FileSystemModel,
    PanelSummaryStats,
)


def _make_entry(name: str, path: str, *, is_dir: bool = False, size: int = 0) -> FileEntry:
    entry = FileEntry.__new__(FileEntry)
    entry.name = name
    entry.path = path
    entry.is_dir = is_dir
    entry.is_link = False
    entry.is_hidden = name.startswith(".")
    entry.size = size
    entry.mtime = 0.0
    entry.mode = 0
    entry.owner = ""
    entry._pinyin = None
    entry._pinyin_full = None
    entry.rel_dir = ""
    entry._ext_cache = None
    entry._size_cache = None
    entry._mtime_cache = None
    entry._perm_cache = None
    return entry


def _populate_model(model: FileSystemModel, path: str, entries: list[FileEntry]) -> None:
    model._path = path
    model._is_navigation = True
    model._is_path_navigation = False
    model._on_loaded(entries, path, model._loader_token)


def test_summary_stats_excludes_parent_and_negative_sentinels(qapp) -> None:
    model = FileSystemModel()
    try:
        entries = [
            _make_entry("..", "/tmp", is_dir=True, size=-1),
            _make_entry("alpha_dir", "/tmp/work/alpha_dir", is_dir=True, size=-1),
            _make_entry("calc_dir", "/tmp/work/calc_dir", is_dir=True, size=-2),
            _make_entry("sized_dir", "/tmp/work/sized_dir", is_dir=True, size=5000),
            _make_entry("empty.txt", "/tmp/work/empty.txt", is_dir=False, size=0),
            _make_entry("small.txt", "/tmp/work/small.txt", is_dir=False, size=120),
            _make_entry("big.bin", "/tmp/work/big.bin", is_dir=False, size=4096),
        ]
        _populate_model(model, "/tmp/work", entries)

        stats = model.summary_stats()
        assert isinstance(stats, PanelSummaryStats)
        assert stats == PanelSummaryStats(
            dir_count=3,
            file_count=3,
            total_size=5000 + 120 + 4096,
            selected_count=0,
            selected_size=0,
            max_item_size=5000,
        )
        assert model.max_visible_size() == 5000
    finally:
        model.shutdown()


def test_summary_stats_cache_reuse_and_invalidation_on_selection_filter_sort(qapp) -> None:
    model = FileSystemModel()
    try:
        entries = [
            _make_entry("..", "/tmp", is_dir=True, size=-1),
            _make_entry("docs", "/tmp/work/docs", is_dir=True, size=-1),
            _make_entry("a.txt", "/tmp/work/a.txt", is_dir=False, size=300),
            _make_entry("b.log", "/tmp/work/b.log", is_dir=False, size=900),
        ]
        _populate_model(model, "/tmp/work", entries)

        summary_hits: list[int] = []
        model.summary_changed.connect(lambda: summary_hits.append(1))

        first = model.summary_stats()
        second = model.summary_stats()
        assert first is second
        assert model.max_visible_size() == 900
        assert not summary_hits

        # Selection invalidates cache and updates selected_count/selected_size
        row_a = model.index_of_name("a.txt")
        row_docs = model.index_of_name("docs")
        model.toggle_selection(row_a)
        model.toggle_selection(row_docs)
        assert len(summary_hits) == 2

        after_sel = model.summary_stats()
        assert after_sel is not first
        assert after_sel.selected_count == 2
        assert after_sel.selected_size == 300  # docs has -1 sentinel

        # Filter hides b.log, dropping max_item_size and file_count
        hits_before_filter = len(summary_hits)
        model.set_filter("a.txt")
        assert len(summary_hits) > hits_before_filter
        filtered = model.summary_stats()
        assert filtered.dir_count == 0
        assert filtered.file_count == 1
        assert filtered.total_size == 300
        assert filtered.max_item_size == 300
        assert filtered.selected_count == 1
        assert filtered.selected_size == 300

        # Clearing filter restores full listing and hidden selection
        model.set_filter("")
        restored = model.summary_stats()
        assert restored.dir_count == 1
        assert restored.file_count == 2
        assert restored.max_item_size == 900
        assert restored.selected_count == 2

        # Sorting emits layoutChanged and invalidates cache
        hits_before_sort = len(summary_hits)
        model.sort(0, Qt.SortOrder.DescendingOrder)
        assert len(summary_hits) > hits_before_sort
        assert model.summary_stats() is not restored
        assert model.summary_stats().max_item_size == 900
    finally:
        model.shutdown()


def test_set_entry_size_and_by_path_invalidate_cache_and_emit_signals(qapp) -> None:
    model = FileSystemModel()
    try:
        entries = [
            _make_entry("..", "/tmp", is_dir=True, size=-1),
            _make_entry("folder", "/tmp/work/folder", is_dir=True, size=-1),
            _make_entry("file.bin", "/tmp/work/file.bin", is_dir=False, size=512),
        ]
        _populate_model(model, "/tmp/work", entries)

        folder_row = model.index_of_name("folder")
        model.toggle_selection(folder_row)
        assert model.summary_stats().selected_size == 0
        assert model.max_visible_size() == 512

        data_changed_cols: list[tuple[int, int]] = []
        summary_count = 0
        status_messages: list[str] = []

        def on_data_changed(tl, br, _roles=None):
            data_changed_cols.append((tl.column(), br.column()))

        def on_summary():
            nonlocal summary_count
            summary_count += 1

        model.dataChanged.connect(on_data_changed)
        model.summary_changed.connect(on_summary)
        model.status_changed.connect(status_messages.append)

        # set_entry_size updates entry, emits dataChanged on _COL_SIZE, summary_changed, and status_changed
        model.set_entry_size(folder_row, 8192)
        assert model.entry_at(folder_row).size == 8192
        assert data_changed_cols == [(_COL_SIZE, _COL_SIZE)]
        assert summary_count == 1
        assert len(status_messages) == 1
        assert model.max_visible_size() == 8192
        assert model.summary_stats().total_size == 8192 + 512
        assert model.summary_stats().selected_size == 8192

        # set_entry_size_by_path respects only_if_eq mismatch
        assert not model.set_entry_size_by_path("/tmp/work/folder", -1, only_if_eq=-2)
        assert model.entry_at(folder_row).size == 8192
        assert summary_count == 1

        # set_entry_size_by_path works with stale hint_row and missing path
        assert not model.set_entry_size_by_path("/tmp/work/missing", 100)
        assert model.set_entry_size_by_path(
            "/tmp/work/folder", -2, hint_row=99, only_if_eq=8192
        )
        assert model.entry_at(folder_row).size == -2
        assert summary_count == 2
        assert model.max_visible_size() == 512
        assert model.summary_stats().total_size == 512
        assert model.summary_stats().selected_size == 0
    finally:
        model.shutdown()


def test_batch_and_dir_size_callbacks_invalidate_summary_cache(qapp) -> None:
    model = FileSystemModel()
    try:
        model._path = "/tmp/stream"
        model._is_navigation = True
        model._flat_soft_cap = 1000
        assert model.summary_stats() == PanelSummaryStats(0, 0, 0, 0, 0, 0)

        batch_entries = [
            _make_entry("sub", "/tmp/stream/sub", is_dir=True, size=-1),
            _make_entry("one.dat", "/tmp/stream/one.dat", is_dir=False, size=2048),
        ]
        model._on_batch(batch_entries, "/tmp/stream", model._loader_token)
        assert model.summary_stats() == PanelSummaryStats(1, 1, 2048, 0, 0, 2048)

        # Simulate _on_dir_size_completed updating sub's calculated size
        model._dir_size_pending.add("/tmp/stream/sub")
        model._on_dir_size_completed(0, "/tmp/stream/sub", 3, 0, 10000)
        assert model.max_visible_size() == 10000
        assert model.summary_stats().total_size == 12048

        # Simulate watcher fast-path refresh changing a file's size with identical filenames
        model._is_navigation = False
        refreshed = [
            _make_entry("sub", "/tmp/stream/sub", is_dir=True, size=-1),
            _make_entry("one.dat", "/tmp/stream/one.dat", is_dir=False, size=25000),
        ]
        model._on_loaded(refreshed, "/tmp/stream", model._loader_token)
        assert model.max_visible_size() == 25000
        # sub's calculated size (10000) is preserved across watcher refresh
        assert model.summary_stats().total_size == 35000
    finally:
        model.shutdown()
