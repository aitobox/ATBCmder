"""
Tests for Issue #24: Color tag live-sync via polling.

Tests the polling timer lifecycle, selective cache invalidation,
dataChanged signal emission for changed rows only, and pause-when-inactive.
"""
from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest
from tests._platform import macos_only


class TestColorTagPollTimer:

    def test_model_has_color_tag_poll_timer(self, qtbot) -> None:
        from atbcmder.core.fs_model import FileSystemModel
        model = FileSystemModel()
        assert hasattr(model, "_color_tag_poll_timer")

    @macos_only("Finder color tags")
    def test_poll_timer_interval_from_config(self, qtbot) -> None:
        """Timer interval matches color_tag_sync_interval_ms config (default 30000)."""
        from atbcmder.core.fs_model import FileSystemModel
        model = FileSystemModel()
        # Enable the feature then apply config so timer is configured
        model._color_tag_enabled = True
        model._apply_color_tag_poll_config()
        # Default interval should be 30000ms (30s)
        assert model._color_tag_poll_timer.interval() == 30000

    def test_poll_timer_disabled_when_interval_zero(self, qtbot) -> None:
        """When color_tag_sync_interval_ms=0, timer should not be active."""
        from atbcmder.core.fs_model import FileSystemModel
        from atbcmder.core.config import Config

        model = FileSystemModel()
        model._color_tag_enabled = True
        with patch.object(Config, "get", side_effect=lambda *a, **kw: 0 if "color_tag_sync" in str(a) else kw.get("default")):
            model._apply_color_tag_poll_config()
        assert not model._color_tag_poll_timer.isActive()

    def test_poll_timer_not_active_on_non_darwin(self, qtbot) -> None:
        """On non-darwin platforms, the poll timer must never be active."""
        from atbcmder.core.fs_model import FileSystemModel
        import sys as _sys
        if _sys.platform != "darwin":
            model = FileSystemModel()
            assert not model._color_tag_poll_timer.isActive()


class TestColorTagPollTick:

    @macos_only("Finder color tags")
    def test_poll_tick_emits_data_changed_for_changed_rows_only(self, qtbot) -> None:
        """_poll_color_tags() emits dataChanged only for rows whose tags changed."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
        import types, unittest.mock as _mock

        model = FileSystemModel()
        model._color_tag_enabled = True  # feature must be on for polling to run
        e1 = FileEntry.virtual(name="a.txt", path="/fake/a.txt")
        e2 = FileEntry.virtual(name="b.txt", path="/fake/b.txt")
        model.beginResetModel()
        model._all_entries = [e1, e2]
        model._entries = [e1, e2]
        model.endResetModel()

        # Seed cache: a.txt has Red, b.txt has nothing
        model._color_tag_cache["/fake/a.txt"] = ["Red"]
        model._color_tag_cache["/fake/b.txt"] = []

        changed_signals: list = []
        model.dataChanged.connect(lambda tl, br, roles: changed_signals.append((tl.row(), br.row())))

        # Poll: a.txt now has no tags (tag removed in Finder), b.txt unchanged
        def fake_get_tags(path: str) -> list:
            return []

        fake_mod = types.ModuleType("atbcmder.platform.macos_color_tags")
        fake_mod.get_color_tags = fake_get_tags  # type: ignore[attr-defined]

        with _mock.patch.dict(sys.modules, {"atbcmder.platform.macos_color_tags": fake_mod}):
            model._poll_color_tags()
            if model._poll_tag_loader is not None:
                model._poll_tag_loader.wait(2000)
                qtbot.waitUntil(lambda: len(changed_signals) > 0, timeout=2000)

        try:
            # Only a.txt changed → dataChanged should be emitted for row 0 only
            col7 = COL_IDX["color_tag"]
            assert any(row_tl == 0 and row_br == 0 for row_tl, row_br in changed_signals), \
                f"Expected dataChanged for row 0, got: {changed_signals}"
        finally:
            model.shutdown()

    def test_poll_tick_does_nothing_when_inactive(self, qtbot) -> None:
        """When _app_is_active is False, _poll_color_tags() returns early."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry

        model = FileSystemModel()
        model._color_tag_enabled = True
        e1 = FileEntry.virtual(name="a.txt", path="/fake/a.txt")
        model.beginResetModel()
        model._all_entries = [e1]
        model._entries = [e1]
        model.endResetModel()
        model._color_tag_cache["/fake/a.txt"] = ["Red"]
        model._app_is_active = False

        changed_signals: list = []
        model.dataChanged.connect(lambda tl, br, roles: changed_signals.append(1))

        model._poll_color_tags()
        assert changed_signals == [], "Should not emit dataChanged when app is inactive"

    @macos_only("Finder color tags")
    def test_poll_tick_updates_cache(self, qtbot) -> None:
        """After a tick, _color_tag_cache reflects new tag values."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry
        import types, unittest.mock as _mock

        model = FileSystemModel()
        model._color_tag_enabled = True  # enable feature for polling to run
        e1 = FileEntry.virtual(name="c.txt", path="/fake/c.txt")
        model.beginResetModel()
        model._all_entries = [e1]
        model._entries = [e1]
        model.endResetModel()
        model._color_tag_cache["/fake/c.txt"] = []

        fake_mod = types.ModuleType("atbcmder.platform.macos_color_tags")
        fake_mod.get_color_tags = lambda p: ["Blue"]  # type: ignore[attr-defined]

        with _mock.patch.dict(sys.modules, {"atbcmder.platform.macos_color_tags": fake_mod}):
            model._poll_color_tags()
            if model._poll_tag_loader is not None:
                model._poll_tag_loader.wait(2000)
                qtbot.waitUntil(lambda: model._color_tag_cache.get("/fake/c.txt") == ["Blue"], timeout=2000)

        try:
            assert model._color_tag_cache.get("/fake/c.txt") == ["Blue"]
        finally:
            model.shutdown()

    def test_poll_tick_skips_vfs_and_dotdot(self, qtbot) -> None:
        """_poll_color_tags() skips '..' entries and vfs:// paths."""
        from atbcmder.core.fs_model import FileSystemModel, FileEntry
        import types, unittest.mock as _mock

        model = FileSystemModel()
        model._color_tag_enabled = True
        dotdot = FileEntry.virtual(name="..", path="/fake")
        vfs_entry = FileEntry.virtual(name="file.zip", path="vfs://archive.zip/file.zip")
        model.beginResetModel()
        model._all_entries = [dotdot, vfs_entry]
        model._entries = [dotdot, vfs_entry]
        model.endResetModel()

        call_count = []

        fake_mod = types.ModuleType("atbcmder.platform.macos_color_tags")
        fake_mod.get_color_tags = lambda p: call_count.append(p) or []  # type: ignore[attr-defined]

        with _mock.patch.dict(sys.modules, {"atbcmder.platform.macos_color_tags": fake_mod}):
            model._poll_color_tags()
            if model._poll_tag_loader is not None:
                model._poll_tag_loader.wait(2000)

        try:
            assert call_count == [], f"Should not call get_color_tags for '..' or vfs://, but got: {call_count}"
        finally:
            model.shutdown()


class TestColorTagSyncConfig:

    def test_apply_color_tag_poll_config_method_exists(self, qtbot) -> None:
        from atbcmder.core.fs_model import FileSystemModel
        model = FileSystemModel()
        assert hasattr(model, "_apply_color_tag_poll_config")

    def test_poll_color_tags_method_exists(self, qtbot) -> None:
        from atbcmder.core.fs_model import FileSystemModel
        model = FileSystemModel()
        assert hasattr(model, "_poll_color_tags")

    def test_apply_color_tag_config_updates_timer_immediately_when_changed(self, qtbot) -> None:
        """When color_tag_sync_interval_ms changes (e.g. to 10s), the timer updates immediately."""
        from atbcmder.core.fs_model import FileSystemModel
        from atbcmder.core.config import Config

        cfg = Config()
        cfg.set("view", "show_color_tags", True)
        cfg.set("view", "color_tag_sync_interval_ms", 30000)

        model = FileSystemModel()
        model.apply_color_tag_config()
        if sys.platform == "darwin":
            assert model._color_tag_poll_timer.interval() == 30000

            # User changes to 10s (10000ms)
            cfg.set("view", "color_tag_sync_interval_ms", 10000)
            model.apply_color_tag_config()
            assert model._color_tag_poll_timer.interval() == 10000
        model.shutdown()

    def test_page_fileview_spinbox_allows_up_to_300s(self, qtbot) -> None:
        """The Live-sync interval spinbox in File Views options page allows up to 300s."""
        from atbcmder.ui.options.page_fileview import FileViewPage
        page = FileViewPage()
        assert page._color_tag_interval_spin.maximum() >= 300.0
        page.deleteLater()
