"""Tests for sort_natural and sort_case_sensitive settings in fs_model."""
from __future__ import annotations

import os
import pytest
from unittest.mock import patch
from PySide6.QtCore import Qt

from atbcmder.core.fs_model import FileSystemModel

COL_NAME = 0


def _make_model_with_names(tmp_path, names: list[str]) -> FileSystemModel:
    """Create files with given names, return loaded model."""
    for n in names:
        (tmp_path / n).write_text(n)
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    return model


def _names(model) -> list[str]:
    return [e.name for e in model._entries if e.name != ".."]


def _wait(model, qtbot, expected_count: int | None = None):
    from atbcmder.utils.qt_utils import is_thread_running

    if expected_count is not None:
        qtbot.waitUntil(
            lambda: len(_names(model)) == expected_count and not model.is_loading,
            timeout=5000,
        )
    else:
        qtbot.waitUntil(
            lambda: len(_names(model)) > 0 and not model.is_loading,
            timeout=5000,
        )
    if is_thread_running(model._loader):
        model._loader.wait(2000)


def _sort_with_cfg(model, col, order, cfg_overrides: dict):
    """Sort model, patching Config.get to return overrides for view/* keys."""
    def _mock_get(section, key, *, default=None):
        if section == "view":
            return cfg_overrides.get(key, default)
        return default

    with patch("atbcmder.core.config.Config.get", side_effect=_mock_get):
        model.sort(col, order)


class TestSortNatural:
    def test_natural_sort_numbers(self, qtbot, tmp_path):
        """Natural sort: file2 < file10, not file10 < file2 (lexicographic)."""
        names = ["file10.txt", "file2.txt", "file1.txt", "file20.txt"]
        model = _make_model_with_names(tmp_path, names)
        _wait(model, qtbot, len(names))
        _sort_with_cfg(model, COL_NAME, Qt.SortOrder.AscendingOrder,
                       {"sort_natural": True, "sort_case_sensitive": False,
                        "sort_folder_mode": "folders_first"})
        result = _names(model)
        assert result == ["file1.txt", "file2.txt", "file10.txt", "file20.txt"], result

    def test_lexicographic_default(self, qtbot, tmp_path):
        """Default (sort_natural=False): lexicographic → file10 before file2."""
        names = ["file10.txt", "file2.txt", "file1.txt"]
        model = _make_model_with_names(tmp_path, names)
        _wait(model, qtbot, len(names))
        _sort_with_cfg(model, COL_NAME, Qt.SortOrder.AscendingOrder,
                       {"sort_natural": False, "sort_case_sensitive": False,
                        "sort_folder_mode": "folders_first"})
        result = _names(model)
        assert result == ["file1.txt", "file10.txt", "file2.txt"], result


class TestSortCaseSensitive:
    def test_case_insensitive_default(self, qtbot, tmp_path):
        """Default (case_sensitive=False): lower() applied so 'a' < 'b' regardless of case."""
        names = ["banana.txt", "cherry.txt", "apricot.txt"]
        model = _make_model_with_names(tmp_path, names)
        _wait(model, qtbot, len(names))
        _sort_with_cfg(model, COL_NAME, Qt.SortOrder.AscendingOrder,
                       {"sort_natural": False, "sort_case_sensitive": False,
                        "sort_folder_mode": "folders_first"})
        result = _names(model)
        assert result == ["apricot.txt", "banana.txt", "cherry.txt"], result

    def test_natural_sort_key_static(self):
        """Unit test the _natural_sort_key helper directly without filesystem."""
        nk = FileSystemModel._natural_sort_key
        # Numbers parsed as int
        assert nk("file10") == ["file", 10, ""]
        assert nk("file2") == ["file", 2, ""]
        # natural order: file2 < file10
        assert nk("file2") < nk("file10")
        # lexicographic order would give the opposite
        assert "file2" > "file10"

    def test_natural_sort_case_insensitive(self, qtbot, tmp_path):
        """sort_natural=True + sort_case_sensitive=False: numeric order wins."""
        names = ["report10.pdf", "report2.pdf", "report1.pdf"]
        model = _make_model_with_names(tmp_path, names)
        _wait(model, qtbot, len(names))
        _sort_with_cfg(model, COL_NAME, Qt.SortOrder.AscendingOrder,
                       {"sort_natural": True, "sort_case_sensitive": False,
                        "sort_folder_mode": "folders_first"})
        result = _names(model)
        assert result == ["report1.pdf", "report2.pdf", "report10.pdf"], result
