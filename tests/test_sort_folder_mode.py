"""Unit tests for sort_folder_mode in _sort_entries.

Tests the three modes:
  - folders_first: directories sorted before files
  - files_first:   files sorted before directories
  - mixed:         files and directories interleaved purely by sort column value
"""
from __future__ import annotations

from threading import Event
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_model(tmp_path):
    """Return a FileSystemModel pointed at tmp_path (needs _wait_loaded after)."""
    import os
    from atbcmder.core.fs_model import FileSystemModel

    # Create two dirs and two files with distinct mtimes so we can assert order.
    dirs = ["dir_old", "dir_new"]
    files = ["file_mid", "file_newest"]
    for d in dirs:
        (tmp_path / d).mkdir()
    for f in files:
        (tmp_path / f).write_text(f)

    # Tweak mtimes so we have a predictable total order:
    #   dir_old=100, file_mid=200, dir_new=300, file_newest=400
    os.utime(tmp_path / "dir_old",  (100, 100))
    os.utime(tmp_path / "file_mid", (200, 200))
    os.utime(tmp_path / "dir_new",  (300, 300))
    os.utime(tmp_path / "file_newest", (400, 400))

    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    return model


def _entry_names(model) -> list[str]:
    """Return names of all entries except '..'"""
    return [e.name for e in model._entries if e.name != ".."]


def _wait_loaded(model, qtbot, expected_count: int = 4):
    """Block until the model has finished its initial directory load."""
    from atbcmder.utils.qt_utils import is_thread_running

    qtbot.waitUntil(
        lambda: len(_entry_names(model)) == expected_count and not model.is_loading,
        timeout=10000,
    )
    if is_thread_running(model._loader):
        model._loader.wait(3000)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestSortFolderMode:
    """Parametrised tests for folders_first / files_first / mixed."""

    def _sort_by_date_with_mode(self, model, qtbot, folder_mode: str) -> list[str]:
        """Apply sort-by-date under the given folder_mode and return name order."""
        COL_MODIFIED = 3
        with patch("atbcmder.core.config.Config.get", side_effect=lambda *args, **kw: (
            folder_mode if args == ("view", "sort_folder_mode") else kw.get("default")
        )):
            model.sort(COL_MODIFIED, Qt.SortOrder.AscendingOrder)
        return _entry_names(model)

    def test_folders_first_asc(self, qtbot, tmp_path):
        """folders_first: both dirs come before both files, each sub-group sorted by mtime asc."""
        model = _make_model(tmp_path)
        _wait_loaded(model, qtbot)
        names = self._sort_by_date_with_mode(model, qtbot, "folders_first")
        # dirs (by asc mtime): dir_old, dir_new — then files (by asc mtime): file_mid, file_newest
        assert names == ["dir_old", "dir_new", "file_mid", "file_newest"], names

    def test_files_first_asc(self, qtbot, tmp_path):
        """files_first: both files come before both dirs, each sub-group sorted by mtime asc."""
        model = _make_model(tmp_path)
        _wait_loaded(model, qtbot)
        names = self._sort_by_date_with_mode(model, qtbot, "files_first")
        # files (by asc mtime): file_mid, file_newest — then dirs (by asc mtime): dir_old, dir_new
        assert names == ["file_mid", "file_newest", "dir_old", "dir_new"], names

    def test_mixed_asc(self, qtbot, tmp_path):
        """mixed: all entries sorted purely by mtime ascending, regardless of type."""
        model = _make_model(tmp_path)
        _wait_loaded(model, qtbot)
        names = self._sort_by_date_with_mode(model, qtbot, "mixed")
        # mtime order: dir_old(100) < file_mid(200) < dir_new(300) < file_newest(400)
        assert names == ["dir_old", "file_mid", "dir_new", "file_newest"], names

    def test_mixed_desc(self, qtbot, tmp_path):
        """mixed descending: newest first regardless of type."""
        model = _make_model(tmp_path)
        _wait_loaded(model, qtbot)
        COL_MODIFIED = 3
        with patch("atbcmder.core.config.Config.get", side_effect=lambda *args, **kw: (
            "mixed" if args == ("view", "sort_folder_mode") else kw.get("default")
        )):
            model.sort(COL_MODIFIED, Qt.SortOrder.DescendingOrder)
        names = _entry_names(model)
        assert names == ["file_newest", "dir_new", "file_mid", "dir_old"], names

    def test_default_is_folders_first(self, qtbot, tmp_path):
        """With no override the default config value is folders_first."""
        model = _make_model(tmp_path)
        _wait_loaded(model, qtbot)
        # Do NOT patch — let the real Config default kick in.
        COL_MODIFIED = 3
        model.sort(COL_MODIFIED, Qt.SortOrder.AscendingOrder)
        names = _entry_names(model)
        # Dirs should precede files
        dir_indices = [i for i, n in enumerate(names) if "dir" in n]
        file_indices = [i for i, n in enumerate(names) if "file" in n]
        assert max(dir_indices) < min(file_indices), (
            f"Expected all dirs before all files, got: {names}"
        )

    def test_folders_first_desc_keeps_dirs_first(self, qtbot, tmp_path):
        """folders_first descending: dirs still come before files, each sub-group descending."""
        model = _make_model(tmp_path)
        _wait_loaded(model, qtbot)
        COL_MODIFIED = 3
        with patch("atbcmder.core.config.Config.get", side_effect=lambda *args, **kw: (
            "folders_first" if args == ("view", "sort_folder_mode") else kw.get("default")
        )):
            model.sort(COL_MODIFIED, Qt.SortOrder.DescendingOrder)
        names = _entry_names(model)
        assert names == ["dir_new", "dir_old", "file_newest", "file_mid"], names

    def test_files_first_desc_keeps_files_first(self, qtbot, tmp_path):
        """files_first descending: files still come before dirs, each sub-group descending."""
        model = _make_model(tmp_path)
        _wait_loaded(model, qtbot)
        COL_MODIFIED = 3
        with patch("atbcmder.core.config.Config.get", side_effect=lambda *args, **kw: (
            "files_first" if args == ("view", "sort_folder_mode") else kw.get("default")
        )):
            model.sort(COL_MODIFIED, Qt.SortOrder.DescendingOrder)
        names = _entry_names(model)
        assert names == ["file_newest", "file_mid", "dir_new", "dir_old"], names


def test_loaded_directory_finishes_while_path_checker_retires(qtbot, tmp_path, monkeypatch):
    """Delivered rows must finish loading before checker thread cleanup arrives."""
    from atbcmder.core import fs_model

    release_checker = Event()

    class RetiringChecker(fs_model.IsDirChecker):
        def run(self) -> None:
            super().run()  # Real isdir result; delay only its thread's retirement.
            release_checker.wait(5)

    monkeypatch.setattr(fs_model, "IsDirChecker", RetiringChecker)
    model = _make_model(tmp_path)
    try:
        qtbot.waitUntil(lambda: len(_entry_names(model)) == 4, timeout=5000)
        assert model._isdir_checkers, "the checker must still await retirement"
        assert not model.is_loading, "published rows must clear the loading indicator"
        names = TestSortFolderMode()._sort_by_date_with_mode(model, qtbot, "files_first")
        assert names == ["file_mid", "file_newest", "dir_old", "dir_new"]
    finally:
        release_checker.set()
        model.shutdown()


def test_old_directory_result_keeps_new_navigation_loading(qtbot, tmp_path, monkeypatch):
    """A new pending navigation must survive completion of the previous load."""
    from atbcmder.core import fs_model

    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "from-first").touch()
    (second / "from-second").touch()
    publish_first, check_second, retire_second = Event(), Event(), Event()

    class DelayedLoader(fs_model.DirectoryLoader):
        def run(self) -> None:
            if self._path == str(first):
                publish_first.wait(5)
            super().run()

    class DelayedChecker(fs_model.IsDirChecker):
        def run(self) -> None:
            if self.path == str(second):
                check_second.wait(5)
            super().run()
            if self.path == str(second):
                retire_second.wait(5)

    monkeypatch.setattr(fs_model, "DirectoryLoader", DelayedLoader)
    monkeypatch.setattr(fs_model, "IsDirChecker", DelayedChecker)
    model = fs_model.FileSystemModel()
    try:
        model.navigate_to(str(first))
        qtbot.waitUntil(lambda: model._loader is not None, timeout=5000)
        model.navigate_to(str(second))
        publish_first.set()
        qtbot.waitUntil(lambda: "from-first" in _entry_names(model), timeout=5000)
        assert model.is_loading, "the second path check has not returned yet"
        check_second.set()
        qtbot.waitUntil(lambda: "from-second" in _entry_names(model), timeout=5000)
        assert not model.is_loading, "the latest navigation has delivered its rows"
    finally:
        publish_first.set()
        check_second.set()
        retire_second.set()
        model.shutdown()

