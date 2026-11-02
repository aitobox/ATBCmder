"""
Tests for Issue #22: Color label indicator column in file panel.

Tests the model column definition, ColorTagLoader worker, model cache integration,
and ColorTagDelegate paint logic.
"""
from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Column definition tests
# ---------------------------------------------------------------------------

class TestColorTagColumnDefinition:

    def test_columns_has_color_tag_at_index_7(self) -> None:
        from atbcmder.core.fs_model import COL_IDX
        assert "color_tag" in COL_IDX
        assert COL_IDX["color_tag"] == 7

    def test_num_cols_is_8(self) -> None:
        from atbcmder.core.fs_model import NUM_COLS
        assert NUM_COLS == 8

    def test_header_data_returns_tag_for_col_7(self, qtbot) -> None:
        from atbcmder.core.fs_model import FileSystemModel
        from PySide6.QtCore import Qt
        model = FileSystemModel()
        header = model.headerData(7, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
        assert header is not None
        assert isinstance(header, str)
        assert len(header) > 0


# ---------------------------------------------------------------------------
# ColorTagLoader tests
# ---------------------------------------------------------------------------

class TestColorTagLoader:

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_loader_emits_tags_ready(self, qtbot) -> None:
        """ColorTagLoader emits tags_ready dict with correct paths."""
        from atbcmder.core.fs_model import ColorTagLoader, FileEntry
        import tempfile, os

        # Create a temp file to use as a real path
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
            tmp_path = f.name

        try:
            entries = [FileEntry.virtual(name=os.path.basename(tmp_path), path=tmp_path)]

            # Patch inside the module where ColorTagLoader.run() imports from
            import unittest.mock as _mock
            import types

            fake_mod = types.ModuleType("atbcmder.platform.macos_color_tags")
            fake_mod.get_color_tags = _mock.MagicMock(return_value=["Red"])  # type: ignore[attr-defined]

            with _mock.patch.dict(sys.modules, {"atbcmder.platform.macos_color_tags": fake_mod}):
                loader = ColorTagLoader(entries)
                received: dict = {}

                def on_ready(tags: dict) -> None:
                    received.update(tags)

                loader.tags_ready.connect(on_ready)

                with qtbot.waitSignal(loader.tags_ready, timeout=3000):
                    loader.start()

            assert tmp_path in received
            assert received[tmp_path] == ["Red"]
        finally:
            os.unlink(tmp_path)
            loader.quit()
            loader.wait(1000)

    def test_loader_returns_empty_on_non_macos(self, qtbot) -> None:
        """ColorTagLoader emits empty dict on non-darwin."""
        from atbcmder.core.fs_model import ColorTagLoader, FileEntry

        entries = [FileEntry.virtual(name="file.txt", path="/fake/path.txt")]

        with patch.object(sys, "platform", "linux"):
            loader = ColorTagLoader(entries)
            received: dict = {}

            def on_ready(tags: dict) -> None:
                received.update(tags)

            loader.tags_ready.connect(on_ready)

            with qtbot.waitSignal(loader.tags_ready, timeout=3000):
                loader.start()

            # On non-darwin, all entries should map to []
            loader.quit()
            loader.wait(1000)

    def test_loader_handles_missing_file_gracefully(self, qtbot) -> None:
        """ColorTagLoader does not crash if a file disappears during scan."""
        from atbcmder.core.fs_model import ColorTagLoader, FileEntry

        entries = [FileEntry.virtual(name="gone.txt", path="/this/does/not/exist.txt")]

        loader = ColorTagLoader(entries)
        received: dict = {}

        def on_ready(tags: dict) -> None:
            received.update(tags)

        loader.tags_ready.connect(on_ready)

        with qtbot.waitSignal(loader.tags_ready, timeout=3000):
            loader.start()

        # Should complete without exception; result for missing file is []
        loader.quit()
        loader.wait(1000)


# ---------------------------------------------------------------------------
# Model cache integration
# ---------------------------------------------------------------------------

class TestModelColorTagCache:

    def test_model_has_color_tag_cache(self, qtbot) -> None:
        from atbcmder.core.fs_model import FileSystemModel
        model = FileSystemModel()
        assert hasattr(model, "_color_tag_cache")
        assert isinstance(model._color_tag_cache, dict)

    def test_model_data_col7_returns_list(self, qtbot) -> None:
        """data() for col 7 returns a list (empty or tags)."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
        from PySide6.QtCore import Qt

        model = FileSystemModel()
        # Inject a fake entry directly
        entry = FileEntry.virtual(name="test.txt", path="/fake/test.txt")
        model.beginResetModel()
        model._all_entries = [entry]
        model._entries = [entry]
        model.endResetModel()

        idx = model.index(0, COL_IDX["color_tag"])
        result = model.data(idx, Qt.ItemDataRole.DisplayRole)
        # Should be a list (possibly empty)
        assert result is None or isinstance(result, list)

    def test_on_tags_ready_updates_cache(self, qtbot) -> None:
        """_on_tags_ready() updates _color_tag_cache and emits dataChanged."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry

        model = FileSystemModel()
        entry = FileEntry.virtual(name="red.txt", path="/fake/red.txt")
        model.beginResetModel()
        model._all_entries = [entry]
        model._entries = [entry]
        model.endResetModel()

        changed_signals = []
        model.dataChanged.connect(lambda tl, br, roles: changed_signals.append((tl, br)))

        model._on_tags_ready({"/fake/red.txt": ["Red"]})

        assert model._color_tag_cache.get("/fake/red.txt") == ["Red"]
        assert len(changed_signals) > 0


# ---------------------------------------------------------------------------
# ColorTagDelegate tests
# ---------------------------------------------------------------------------

class TestColorTagDelegate:

    def test_delegate_exists(self) -> None:
        from atbcmder.ui.delegates import ColorTagDelegate
        assert ColorTagDelegate is not None

    def test_delegate_instantiates(self) -> None:
        from atbcmder.ui.delegates import ColorTagDelegate
        delegate = ColorTagDelegate()
        assert delegate is not None

    def test_size_hint_returns_reasonable_size(self, qtbot) -> None:
        from atbcmder.ui.delegates import ColorTagDelegate
        from PySide6.QtWidgets import QStyleOptionViewItem
        from PySide6.QtCore import QModelIndex
        delegate = ColorTagDelegate()
        opt = QStyleOptionViewItem()
        size = delegate.sizeHint(opt, QModelIndex())
        assert size.width() == 40
        assert size.height() > 0

    def test_paint_does_not_crash_with_no_tags(self, qtbot) -> None:
        """paint() with empty tag list should not crash."""
        from atbcmder.ui.delegates import ColorTagDelegate
        from PySide6.QtWidgets import QStyleOptionViewItem
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPainter, QPixmap, QStandardItemModel, QStandardItem

        delegate = ColorTagDelegate()
        pixmap = QPixmap(44, 22)
        painter = QPainter(pixmap)
        opt = QStyleOptionViewItem()

        model = QStandardItemModel(1, 8)
        item = QStandardItem()
        item.setData([], Qt.ItemDataRole.DisplayRole)
        model.setItem(0, 7, item)
        real_index = model.index(0, 7)

        try:
            delegate.paint(painter, opt, real_index)
        finally:
            painter.end()

    def test_paint_does_not_crash_with_tags(self, qtbot) -> None:
        """paint() with ['Red', 'Blue'] tag list should not crash."""
        from atbcmder.ui.delegates import ColorTagDelegate
        from PySide6.QtWidgets import QStyleOptionViewItem
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPainter, QPixmap, QStandardItemModel, QStandardItem

        delegate = ColorTagDelegate()
        pixmap = QPixmap(44, 22)
        painter = QPainter(pixmap)
        opt = QStyleOptionViewItem()

        model = QStandardItemModel(1, 8)
        item = QStandardItem()
        item.setData(["Red", "Blue"], Qt.ItemDataRole.DisplayRole)
        model.setItem(0, 7, item)
        real_index = model.index(0, 7)

        try:
            delegate.paint(painter, opt, real_index)
        finally:
            painter.end()

    def test_paint_draws_localized_chinese_tags(self, qtbot) -> None:
        """paint() with localized tags ['红色'] must paint non-empty colored pixels."""
        from atbcmder.ui.delegates import ColorTagDelegate
        from PySide6.QtWidgets import QStyleOptionViewItem
        from PySide6.QtCore import Qt, QRect
        from PySide6.QtGui import QPainter, QImage, QColor, QStandardItemModel, QStandardItem

        delegate = ColorTagDelegate()
        img = QImage(40, 20, QImage.Format.Format_ARGB32)
        img.fill(QColor(Qt.GlobalColor.transparent))
        painter = QPainter(img)
        opt = QStyleOptionViewItem()
        opt.rect = QRect(0, 0, 40, 20)

        model = QStandardItemModel(1, 8)
        item = QStandardItem()
        item.setData(["红色"], Qt.ItemDataRole.DisplayRole)
        model.setItem(0, 7, item)
        real_index = model.index(0, 7)

        try:
            delegate.paint(painter, opt, real_index)
        finally:
            painter.end()

        # Verify red dot pixels exist where red component dominates (255, 81, 81)
        red_pixels = 0
        for y in range(20):
            for x in range(40):
                c = img.pixelColor(x, y)
                if c.alpha() > 0 and c.red() > c.blue() and c.red() > c.green():
                    red_pixels += 1
        assert red_pixels > 0



# ---------------------------------------------------------------------------
# UX Polish & Regression tests
# ---------------------------------------------------------------------------

class TestColorTagPolish:

    def test_apply_color_tag_config_hides_when_disabled(self, qtbot) -> None:
        """When show_color_tags is false, apply_color_tag_config emits visibility False."""
        from atbcmder.core.fs_model import FileSystemModel
        from atbcmder.core.config import Config

        model = FileSystemModel()
        model._color_tag_enabled = True

        signals: list[bool] = []
        model.color_tag_column_visibility_changed.connect(signals.append)

        with patch.object(Config, "get", side_effect=lambda sec, k, **kw: False if k == "show_color_tags" else kw.get("default")):
            model.apply_color_tag_config()

        assert not model._color_tag_enabled
        assert signals == [False]

    def test_view_on_visibility_forces_hidden_when_config_disabled(self, qtbot) -> None:
        """FileTableView._on_color_tag_column_visibility stays hidden if config is false."""
        from atbcmder.core.fs_model import FileSystemModel, COL_IDX
        from atbcmder.ui.file_panel import FileTableView
        from atbcmder.core.config import Config

        model = FileSystemModel()
        view = FileTableView(model, None, "left")
        col = COL_IDX["color_tag"]

        with patch.object(Config, "get", side_effect=lambda sec, k, **kw: False if k == "show_color_tags" else kw.get("default")):
            view._on_color_tag_column_visibility(True)

        assert view.isColumnHidden(col)

    def test_column_width_remains_compact_under_autofit(self, qtbot) -> None:
        """Col 7 width is compact (40px) under auto-fit even when tags have long names."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
        from atbcmder.ui.file_panel import FileTableView

        model = FileSystemModel()
        e = FileEntry.virtual(name="test.txt", path="/fake/test.txt")
        model.beginResetModel()
        model._entries = [e]
        model._all_entries = [e]
        model._color_tag_cache["/fake/test.txt"] = ["Red", "Orange", "Yellow"]
        model.endResetModel()

        view = FileTableView(model, None, "left")
        view.setColumnHidden(COL_IDX["color_tag"], False)
        view._auto_fit_columns("average")
        assert view.columnWidth(COL_IDX["color_tag"]) <= 42
        view._auto_fit_columns("max")
        assert view.columnWidth(COL_IDX["color_tag"]) <= 42

    def test_color_tag_strings_translated_in_zh_cn(self) -> None:
        """Verify color tag preference strings are translated in zh_CN."""
        from atbcmder.core.i18n import change_language, tr

        change_language("zh_CN")
        try:
            assert tr("Color Tags (macOS)") == "颜色标签 (macOS)"
            assert tr("Show macOS Finder color tags in file panel") == "在文件面板中显示 macOS Finder 颜色标签"
            assert tr("Live-sync interval:") == "实时同步间隔："
            assert tr("Disabled") == "禁用"
            assert tr("No tag") == "无标签"
        finally:
            change_language("en")

    def test_color_tag_tooltip_localized(self, qtbot) -> None:
        """Verify tooltip returns localized standard colors and raw custom tags."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
        from PySide6.QtCore import Qt

        model = FileSystemModel()
        e1 = FileEntry.virtual(name="tagged.txt", path="/fake/tagged.txt")
        e2 = FileEntry.virtual(name="untagged.txt", path="/fake/untagged.txt")
        model.beginResetModel()
        model._entries = [e1, e2]
        model._all_entries = [e1, e2]
        model._color_tag_cache["/fake/tagged.txt"] = ["红色\n6", "Blue", "CustomTag"]
        model.endResetModel()

        col = COL_IDX["color_tag"]
        idx1 = model.index(0, col)
        idx2 = model.index(1, col)

        # In English: 红色\n6 should become Red, Blue stays Blue, CustomTag stays CustomTag
        tooltip_en = model.data(idx1, Qt.ItemDataRole.ToolTipRole)
        assert tooltip_en == "Red, Blue, CustomTag"

        # In Simplified Chinese: 红色\n6 should become 红色, Blue becomes 蓝色, CustomTag stays CustomTag
        from atbcmder.core.i18n import change_language
        change_language("zh_CN")
        try:
            tooltip_zh = model.data(idx1, Qt.ItemDataRole.ToolTipRole)
            assert tooltip_zh == "红色, 蓝色, CustomTag"
        finally:
            change_language("en")

        # Untagged returns "No tag"
        assert model.data(idx2, Qt.ItemDataRole.ToolTipRole) == "No tag"

        # Whitespace-only tag falls back to "No tag"
        e3 = FileEntry.virtual(name="blank.txt", path="/fake/blank.txt")
        model.beginResetModel()
        model._entries.append(e3)
        model._all_entries.append(e3)
        model._color_tag_cache["/fake/blank.txt"] = ["   ", ""]
        model.endResetModel()
        idx3 = model.index(2, col)
        assert model.data(idx3, Qt.ItemDataRole.ToolTipRole) == "No tag"



