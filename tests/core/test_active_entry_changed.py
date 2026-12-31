"""Tests for FileSystemModel.active_entry_changed."""
from __future__ import annotations

from collections.abc import Iterator

import pytest

from atbcmder.core.fs_model import FileEntry, FileSystemModel


def _entry(name: str, size: int = 1, mtime: float = 1.0) -> FileEntry:
    return FileEntry.virtual(name, size=size, mtime=mtime, path=f"/tmp/work/{name}")


@pytest.fixture
def model(qapp) -> Iterator[FileSystemModel]:
    m = FileSystemModel()
    m._path = "/tmp/work"
    m._on_loaded([_entry("a.txt"), _entry("b.txt"), _entry("c.txt")], "/tmp/work", m._loader_token)
    yield m
    m.shutdown()


@pytest.fixture
def seen(model: FileSystemModel) -> list[str]:
    """Name of the active entry each time the signal fires."""
    names: list[str] = []
    model.active_entry_changed.connect(lambda: names.append(model.active_entry_name()))
    return names


def test_set_active_row_emits_once_per_change(model, seen) -> None:
    model.set_active_row(2)
    model.set_active_row(2)
    model.set_active_row(-1)
    assert seen == ["c.txt", ""]


def test_filter_reports_new_active_entry(model, seen) -> None:
    model.set_filter("b")
    assert seen[-1] == "b.txt"


def test_filter_without_matches_reports_no_entry(model, seen) -> None:
    model.set_filter("zzz")
    assert seen and seen[-1] == ""


def test_sort_and_reload_emit(model, seen) -> None:
    model.set_active_row(0)
    seen.clear()
    model.sort(2)
    assert seen
    seen.clear()
    model._on_loaded([_entry("new.txt")], "/tmp/work", model._loader_token)
    assert seen[-1] == "new.txt"


def test_search_results_and_cleared_results_emit(model, seen, tmp_path) -> None:
    hit = tmp_path / "hit.txt"
    hit.write_text("x")
    model.set_search_results([str(hit)])
    assert seen[-1] == "hit.txt"
    model.set_search_results([])
    assert seen[-1] == ""


def test_watcher_metadata_refresh_emits_for_replaced_entry(model) -> None:
    sizes: list[int] = []
    model.active_entry_changed.connect(lambda: sizes.append(model.get_active_entry().size))
    fresh = [_entry("a.txt", size=99, mtime=2.0), _entry("b.txt"), _entry("c.txt")]
    model._apply_watcher_refresh(fresh, None)
    assert sizes[-1] == 99
