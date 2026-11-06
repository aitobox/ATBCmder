"""Regression tests for issue #128 — FileSystemModel correctness.

Covers: flat-view soft cap finishing its load, set_flat_view streaming in
navigation mode, watcher refresh reorders (layoutChanged + persistent indexes),
updated_files_position, case-sensitive / accent-aware sorting, and the
QAbstractItemModel contract (rowCount parent, thumbnail emit, mtime guard,
loading flag after search/semantic results).
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtTest import QAbstractItemModelTester

from atbcmder.core.config import Config
from atbcmder.core.fs_model import COL_IDX, FileEntry, FileSystemModel


def _wait_loaded(qtbot, model: FileSystemModel, timeout: int = 10000) -> None:
    qtbot.waitUntil(lambda: not model.is_loading, timeout=timeout)


def _names(model: FileSystemModel) -> list[str]:
    return [e.name for e in model.entries if e.name != ".."]


def _fresh_entries(root: Path) -> list[FileEntry]:
    entries = [FileEntry(filepath=str(root.parent), display_name="..")]
    entries += [FileEntry(entry=e) for e in os.scandir(root)]
    return entries


@pytest.fixture
def model(qtbot):
    m = FileSystemModel()
    yield m
    m.shutdown()


# ---------------------------------------------------------------------------
# Flat view
# ---------------------------------------------------------------------------

def test_flat_view_soft_cap_finishes_loading(qtbot, tmp_path, model) -> None:
    for i in range(60):
        (tmp_path / f"f{i:03d}.txt").write_text("x")
    cfg = Config()
    cfg.set("flat_view", "soft_cap", 25)
    cfg.set("flat_view", "batch_size", 10)
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    model.set_flat_view(True)
    _wait_loaded(qtbot, model)
    assert model._flat_capped
    assert len(model.entries) == 25
    assert not model.is_loading


def test_set_flat_view_streams_in_navigation_mode(qtbot, tmp_path, model) -> None:
    (tmp_path / "a.txt").write_text("x")
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    model._is_navigation = False  # as left behind by a watcher refresh
    model.set_flat_view(True)
    assert model._is_navigation is True
    _wait_loaded(qtbot, model)
    assert [e.name for e in model.entries] == ["a.txt"]


# ---------------------------------------------------------------------------
# Watcher refresh
# ---------------------------------------------------------------------------

def test_watcher_refresh_reorder_emits_layout_changed(qtbot, tmp_path, model) -> None:
    for name, size in (("a.txt", 1), ("b.txt", 2), ("c.txt", 3)):
        (tmp_path / name).write_text("x" * size)
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    model.sort(COL_IDX["size"], Qt.SortOrder.AscendingOrder)
    assert _names(model) == ["a.txt", "b.txt", "c.txt"]
    pidx = QPersistentModelIndex(model.index(model.index_of_name("a.txt"), 0))

    (tmp_path / "a.txt").write_text("x" * 10)
    layout_events: list[str] = []
    model.layoutChanged.connect(lambda *a: layout_events.append("layout"))
    model._apply_watcher_refresh(_fresh_entries(tmp_path))

    assert _names(model) == ["b.txt", "c.txt", "a.txt"]
    assert layout_events == ["layout"]
    assert pidx.isValid()
    assert model.entry_at(pidx.row()).name == "a.txt"


def test_watcher_refresh_same_order_uses_data_changed(qtbot, tmp_path, model) -> None:
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text("x")
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    layout_events: list[str] = []
    data_events: list[str] = []
    model.layoutChanged.connect(lambda *a: layout_events.append("layout"))
    model.dataChanged.connect(lambda *a: data_events.append("data"))
    model._apply_watcher_refresh(_fresh_entries(tmp_path))
    assert layout_events == []
    assert data_events


def test_updated_files_position_top(qtbot, tmp_path, model) -> None:
    for name in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / name).write_text("x")
        os.utime(tmp_path / name, (1_000_000, 1_000_000))
    Config().set("view", "updated_files_position", "top")
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    assert _names(model) == ["a.txt", "b.txt", "c.txt"]
    os.utime(tmp_path / "c.txt", (2_000_000, 2_000_000))
    model._apply_watcher_refresh(_fresh_entries(tmp_path))
    assert _names(model) == ["c.txt", "a.txt", "b.txt"]
    assert model.entries[0].name == ".."


# ---------------------------------------------------------------------------
# Sorting
# ---------------------------------------------------------------------------

def _sorted_names(model: FileSystemModel, names: list[str]) -> list[str]:
    model._entries = [FileEntry.virtual(n) for n in names]
    model._sort_col = COL_IDX["name"]
    model._sort_order = Qt.SortOrder.AscendingOrder
    model._sort_entries()
    return [e.name for e in model._entries]


def test_case_sensitive_sort_is_honoured(model) -> None:
    Config().set("view", "sort_case_sensitive", True)
    assert _sorted_names(model, ["b", "a", "B", "A"]) == ["A", "B", "a", "b"]


def test_case_insensitive_sort_ignores_case(model) -> None:
    Config().set("view", "sort_case_sensitive", False)
    result = _sorted_names(model, ["b", "A", "c"])
    assert result == ["A", "b", "c"]


def test_accented_names_sort_with_base_letter(model) -> None:
    Config().set("view", "sort_case_sensitive", False)
    assert _sorted_names(model, ["fichier", "école", "dossier"]) == ["dossier", "école", "fichier"]


# ---------------------------------------------------------------------------
# Model contract
# ---------------------------------------------------------------------------

def test_model_passes_qabstractitemmodeltester(qtbot, tmp_path, model) -> None:
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text("x")
    (tmp_path / "sub").mkdir()
    QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Fatal)
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    model.sort(COL_IDX["size"], Qt.SortOrder.DescendingOrder)
    (tmp_path / "c.txt").write_text("x")
    model._apply_watcher_refresh(_fresh_entries(tmp_path))


def test_row_and_column_count_zero_for_valid_parent(qtbot, tmp_path, model) -> None:
    (tmp_path / "a.txt").write_text("x")
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    parent = model.index(0, 0)
    assert parent.isValid()
    assert model.rowCount(parent) == 0
    assert model.columnCount(parent) == 0
    assert model.rowCount() > 0


def test_set_thumbnail_mode_on_empty_model_emits_no_invalid_index(model) -> None:
    emitted: list[tuple[QModelIndex, QModelIndex]] = []
    model.dataChanged.connect(lambda tl, br, roles=None: emitted.append((tl, br)))
    model.set_thumbnail_mode(True)
    assert all(tl.isValid() and br.isValid() for tl, br in emitted)


def test_mtime_str_out_of_range_returns_empty() -> None:
    fe = FileEntry.virtual("x", mtime=1e20)
    assert fe.mtime_str == ""


def test_search_results_clear_loading_flag(qtbot, tmp_path, model) -> None:
    f = tmp_path / "hit.txt"
    f.write_text("x")
    model.navigate_to(str(tmp_path))
    assert model.is_loading
    model.set_search_results([str(f)])
    assert not model.is_loading


def test_semantic_results_clear_loading_flag(qtbot, tmp_path, model) -> None:
    f = tmp_path / "hit.txt"
    f.write_text("x")
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    model.refresh()
    assert model.is_loading
    model.set_semantic_results([FileEntry(filepath=str(f))], "query")
    assert not model.is_loading


def test_watcher_refresh_row_count_change_restores_cursor(qtbot, tmp_path, model) -> None:
    for name in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / name).write_text("x")
    model.navigate_to(str(tmp_path))
    _wait_loaded(qtbot, model)
    model.set_active_row(0)  # "..": same row before and after the reset
    # Simulate a metadata-dependent filter hiding a row on refresh.
    real_filter = model._apply_filter

    def hide_a(emit_reset: bool = True) -> None:
        real_filter(emit_reset)
        model._entries = [e for e in model._entries if e.name != "a.txt"]

    model._apply_filter = hide_a
    restored: list[int] = []
    resets: list[str] = []
    model.cursor_restored.connect(restored.append)
    model.modelReset.connect(lambda: resets.append("reset"))
    model._apply_watcher_refresh(_fresh_entries(tmp_path))
    assert resets == ["reset"]
    assert restored and model.entry_at(restored[-1]).name == ".."
