"""
Tests for Issue #25: Sort by color label column.

Tests the ColorTagSortKey comparator and model sort integration.
"""
from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# ColorTagSortKey tests
# ---------------------------------------------------------------------------

class TestColorTagSortKey:

    def test_sort_key_exists(self) -> None:
        from atbcmder.core.sorting import ColorTagSortKey
        assert ColorTagSortKey is not None

    def test_red_sorts_before_orange(self) -> None:
        from atbcmder.core.sorting import ColorTagSortKey
        assert ColorTagSortKey(["Red"]) < ColorTagSortKey(["Orange"])

    def test_orange_sorts_before_yellow(self) -> None:
        from atbcmder.core.sorting import ColorTagSortKey
        assert ColorTagSortKey(["Orange"]) < ColorTagSortKey(["Yellow"])

    def test_full_finder_order(self) -> None:
        """Red < Orange < Yellow < Green < Blue < Purple < Gray < no-tag."""
        from atbcmder.core.sorting import ColorTagSortKey
        order = ["Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Gray"]
        keys = [ColorTagSortKey([tag]) for tag in order]
        no_tag = ColorTagSortKey([])
        for i in range(len(keys) - 1):
            assert keys[i] < keys[i + 1], f"{order[i]} should sort before {order[i+1]}"
        assert keys[-1] < no_tag, "Gray should sort before no-tag"

    def test_no_tag_sorts_last(self) -> None:
        from atbcmder.core.sorting import ColorTagSortKey
        assert ColorTagSortKey([]) > ColorTagSortKey(["Gray"])
        assert ColorTagSortKey([]) > ColorTagSortKey(["Red"])

    def test_unknown_tag_sorts_before_no_tag(self) -> None:
        """Custom tags not in MACOS_FINDER_TAG_ORDER sort after all color tags but before no-tag."""
        from atbcmder.core.sorting import ColorTagSortKey
        custom = ColorTagSortKey(["MyCustomTag"])
        no_tag = ColorTagSortKey([])
        assert custom < no_tag

    def test_same_tag_equal(self) -> None:
        from atbcmder.core.sorting import ColorTagSortKey
        assert ColorTagSortKey(["Blue"]) == ColorTagSortKey(["Blue"])

    def test_no_tag_equal(self) -> None:
        from atbcmder.core.sorting import ColorTagSortKey
        assert ColorTagSortKey([]) == ColorTagSortKey([])

    def test_localized_chinese_tags_sort_like_canonical(self) -> None:
        """Chinese tag '红色' sorts equally to 'Red' and before '蓝色' ('Blue')."""
        from atbcmder.core.sorting import ColorTagSortKey
        assert ColorTagSortKey(["红色"]) == ColorTagSortKey(["Red"])
        assert ColorTagSortKey(["红色"]) < ColorTagSortKey(["橙色"])
        assert ColorTagSortKey(["红色"]) < ColorTagSortKey(["蓝色"])
        assert ColorTagSortKey(["紫色"]) < ColorTagSortKey(["灰色"])
        assert ColorTagSortKey(["灰色"]) < ColorTagSortKey([])

    def test_list_sort_produces_correct_order(self) -> None:
        """Sorting a mixed list by ColorTagSortKey gives Finder order."""
        from atbcmder.core.sorting import ColorTagSortKey
        items = [
            (["Gray"], "gray_file"),
            ([], "no_tag_file"),
            (["Red"], "red_file"),
            (["Blue"], "blue_file"),
        ]
        sorted_items = sorted(items, key=lambda x: ColorTagSortKey(x[0]))
        names = [name for _, name in sorted_items]
        assert names == ["red_file", "blue_file", "gray_file", "no_tag_file"]


# ---------------------------------------------------------------------------
# Model sort integration tests
# ---------------------------------------------------------------------------

class TestModelSortByColorTag:

    def test_model_sort_col7_does_not_crash(self, qtbot) -> None:
        """Calling sort(col=7) on the model should not raise an exception."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
        from PySide6.QtCore import Qt

        model = FileSystemModel()
        e1 = FileEntry.virtual(name="red.txt", path="/fake/red.txt")
        e2 = FileEntry.virtual(name="blue.txt", path="/fake/blue.txt")
        e3 = FileEntry.virtual(name="none.txt", path="/fake/none.txt")
        model.beginResetModel()
        model._all_entries = [e1, e2, e3]
        model._entries = [e1, e2, e3]
        model.endResetModel()

        model._color_tag_cache["/fake/red.txt"] = ["Red"]
        model._color_tag_cache["/fake/blue.txt"] = ["Blue"]
        model._color_tag_cache["/fake/none.txt"] = []

        # Should not raise
        model.sort(COL_IDX["color_tag"], Qt.SortOrder.AscendingOrder)

    def test_model_sort_col7_ascending_order(self, qtbot) -> None:
        """After sort(col=7, Asc), entries should be Red→Blue→no-tag."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
        from PySide6.QtCore import Qt

        model = FileSystemModel()
        e1 = FileEntry.virtual(name="none.txt", path="/fake/none.txt")
        e2 = FileEntry.virtual(name="blue.txt", path="/fake/blue.txt")
        e3 = FileEntry.virtual(name="red.txt", path="/fake/red.txt")
        model.beginResetModel()
        model._all_entries = [e1, e2, e3]
        model._entries = [e1, e2, e3]
        model.endResetModel()

        model._color_tag_cache["/fake/none.txt"] = []
        model._color_tag_cache["/fake/blue.txt"] = ["Blue"]
        model._color_tag_cache["/fake/red.txt"] = ["Red"]

        model.sort(COL_IDX["color_tag"], Qt.SortOrder.AscendingOrder)

        names = [e.name for e in model._entries]
        assert names == ["red.txt", "blue.txt", "none.txt"], f"Sort order wrong: {names}"

    def test_model_sort_col7_descending_reverses(self, qtbot) -> None:
        """Descending sort reverses: no-tag → Blue → Red."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
        from PySide6.QtCore import Qt

        model = FileSystemModel()
        e1 = FileEntry.virtual(name="none.txt", path="/fake/none.txt")
        e2 = FileEntry.virtual(name="blue.txt", path="/fake/blue.txt")
        e3 = FileEntry.virtual(name="red.txt", path="/fake/red.txt")
        model.beginResetModel()
        model._all_entries = [e1, e2, e3]
        model._entries = [e1, e2, e3]
        model.endResetModel()

        model._color_tag_cache["/fake/none.txt"] = []
        model._color_tag_cache["/fake/blue.txt"] = ["Blue"]
        model._color_tag_cache["/fake/red.txt"] = ["Red"]

        model.sort(COL_IDX["color_tag"], Qt.SortOrder.DescendingOrder)

        names = [e.name for e in model._entries]
        assert names == ["none.txt", "blue.txt", "red.txt"], f"Desc sort order wrong: {names}"
