"""
Tests for atbcmder.platform.macos_sandbox.

Covers:
- is_sandboxed() detection via environment variable
- SandboxBookmarkManager initialisation and bookmarks_file path
- _save() / restore_all() round-trip via plist (mocked Foundation)
- get_bookmark_manager() singleton behaviour
- request_access() returns True when not sandboxed
- restore_all() is a no-op when not sandboxed
"""
from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from tests._platform import macos_only



# ---------------------------------------------------------------------------
# is_sandboxed()
# ---------------------------------------------------------------------------

class TestIsSandboxed:
    def test_not_sandboxed_by_default(self, monkeypatch):
        monkeypatch.delenv("APP_SANDBOX_CONTAINER_ID", raising=False)
        from atbcmder.platform.macos_sandbox import is_sandboxed
        assert is_sandboxed() is False

    @macos_only("app sandbox security-scoped bookmarks")
    def test_sandboxed_when_env_set(self, monkeypatch):
        monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.example.app")
        from atbcmder.platform.macos_sandbox import is_sandboxed
        assert is_sandboxed() is True

    def test_not_sandboxed_on_non_darwin(self, monkeypatch):
        monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.example.app")
        with patch("atbcmder.platform.macos_sandbox.sys.platform", "linux"):
            # We need to re-check with patched platform
            import atbcmder.platform.macos_sandbox as mod
            assert mod.is_sandboxed() is False


# ---------------------------------------------------------------------------
# SandboxBookmarkManager – initialisation
# ---------------------------------------------------------------------------

class TestSandboxBookmarkManagerInit:
    def test_bookmarks_file_path(self, tmp_path, monkeypatch):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        assert mgr._bookmarks_file == tmp_path / "sandbox_bookmarks.plist"

    def test_initial_bookmarks_empty(self, tmp_path, monkeypatch):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        assert mgr._bookmarks == {}
        assert mgr._accessed_urls == []

    def test_has_access_to_bookmarked_directory_and_descendants(self, tmp_path, monkeypatch):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        mgr._bookmarks = {"/Users/example": b"bookmark"}

        assert mgr.has_access_to("/Users/example") is True
        assert mgr.has_access_to("/Users/example/Documents/report.txt") is True
        assert mgr.has_access_to("/Users/other") is False


# ---------------------------------------------------------------------------
# SandboxBookmarkManager – _save() / plist round-trip
# ---------------------------------------------------------------------------

class TestSandboxBookmarkManagerSave:
    def test_save_creates_plist(self, tmp_path, monkeypatch):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        mgr._bookmarks = {"/some/path": b"\x00\x01\x02\x03"}
        mgr._save()

        assert mgr._bookmarks_file.exists()
        with open(mgr._bookmarks_file, "rb") as fh:
            loaded = plistlib.load(fh)
        assert loaded == {"/some/path": b"\x00\x01\x02\x03"}

    def test_save_overwrites_existing(self, tmp_path, monkeypatch):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        # Write first version
        mgr._bookmarks = {"/path/a": b"\xaa"}
        mgr._save()
        # Overwrite
        mgr._bookmarks = {"/path/b": b"\xbb"}
        mgr._save()

        with open(mgr._bookmarks_file, "rb") as fh:
            loaded = plistlib.load(fh)
        assert loaded == {"/path/b": b"\xbb"}

    @macos_only("app sandbox security-scoped bookmarks")
    def test_save_handles_exception_gracefully(self, tmp_path, monkeypatch, capsys):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        mgr._bookmarks_file = Path("/nonexistent_root_dir/bookmarks.plist")
        # Should not raise
        mgr._save()
        captured = capsys.readouterr()
        assert "Error saving bookmarks" in captured.out


# ---------------------------------------------------------------------------
# SandboxBookmarkManager – restore_all() when not sandboxed
# ---------------------------------------------------------------------------

class TestRestoreAllNotSandboxed:
    def test_restore_all_noop_when_not_sandboxed(self, tmp_path, monkeypatch):
        monkeypatch.delenv("APP_SANDBOX_CONTAINER_ID", raising=False)
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        # Write a real plist so we can confirm it is NOT loaded
        plist_file = tmp_path / "sandbox_bookmarks.plist"
        with open(plist_file, "wb") as fh:
            plistlib.dump({"/some/path": b"\xff"}, fh)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        mgr.restore_all()

        # Bookmarks dict must remain empty (plist was not read)
        assert mgr._bookmarks == {}


# ---------------------------------------------------------------------------
# SandboxBookmarkManager – restore_all() via mocked Foundation
# ---------------------------------------------------------------------------

class TestRestoreAllMocked:
    def _make_manager(self, tmp_path, monkeypatch) -> object:
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        return SandboxBookmarkManager()

    def test_restore_all_sandboxed_no_plist(self, tmp_path, monkeypatch):
        """No crash when plist does not exist."""
        monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.example.app")
        mgr = self._make_manager(tmp_path, monkeypatch)

        # Foundation not available in test env – but is_sandboxed() returns True,
        # so we patch Foundation import inside restore_all to simulate it.
        mock_url = MagicMock()
        mock_url.startAccessingSecurityScopedResource.return_value = True
        mock_nsurl_cls = MagicMock()
        mock_nsdata_cls = MagicMock()
        mock_nsurl_cls.URLByResolvingBookmarkData_options_relativeToURL_bookmarkDataIsStale_error_.return_value = (
            mock_url, False, None
        )

        with patch.dict("sys.modules", {
            "Foundation": MagicMock(NSURL=mock_nsurl_cls, NSData=mock_nsdata_cls),
        }):
            # plist file does not exist – should return immediately
            mgr.restore_all()

        assert mgr._bookmarks == {}
        assert mgr._accessed_urls == []

    @macos_only("app sandbox security-scoped bookmarks")
    def test_restore_all_loads_valid_bookmarks(self, tmp_path, monkeypatch):
        """Valid bookmarks are loaded and access is started."""
        monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.example.app")
        mgr = self._make_manager(tmp_path, monkeypatch)

        test_data = b"\xde\xad\xbe\xef"
        with open(mgr._bookmarks_file, "wb") as fh:
            plistlib.dump({"/mnt/nas": test_data}, fh)

        mock_url = MagicMock()
        mock_url.startAccessingSecurityScopedResource.return_value = True
        mock_url.path.return_value = "/mnt/nas"

        mock_nsdata = MagicMock()
        mock_nsdata_cls = MagicMock()
        mock_nsdata_cls.dataWithBytes_length_.return_value = mock_nsdata

        mock_nsurl_cls = MagicMock()
        mock_nsurl_cls.URLByResolvingBookmarkData_options_relativeToURL_bookmarkDataIsStale_error_.return_value = (
            mock_url, False, None
        )

        foundation_mock = MagicMock()
        foundation_mock.NSURL = mock_nsurl_cls
        foundation_mock.NSData = mock_nsdata_cls

        with patch.dict("sys.modules", {"Foundation": foundation_mock}):
            mgr.restore_all()

        assert "/mnt/nas" in mgr._bookmarks
        assert len(mgr._accessed_urls) == 1

    @macos_only("app sandbox security-scoped bookmarks")
    def test_restore_all_falls_back_when_url_path_is_none_or_non_string(self, tmp_path, monkeypatch):
        """When resolved url.path() is None or non-string, path falls back to the original key."""
        monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.example.app")
        mgr = self._make_manager(tmp_path, monkeypatch)

        test_data = b"\xde\xad\xbe\xef"
        with open(mgr._bookmarks_file, "wb") as fh:
            plistlib.dump({"/mnt/nas": test_data}, fh)

        mock_url = MagicMock()
        mock_url.startAccessingSecurityScopedResource.return_value = True
        mock_url.path.return_value = None

        mock_nsdata = MagicMock()
        mock_nsdata_cls = MagicMock()
        mock_nsdata_cls.dataWithBytes_length_.return_value = mock_nsdata

        mock_nsurl_cls = MagicMock()
        mock_nsurl_cls.URLByResolvingBookmarkData_options_relativeToURL_bookmarkDataIsStale_error_.return_value = (
            mock_url, False, None
        )

        foundation_mock = MagicMock()
        foundation_mock.NSURL = mock_nsurl_cls
        foundation_mock.NSData = mock_nsdata_cls

        with patch.dict("sys.modules", {"Foundation": foundation_mock}):
            mgr.restore_all()

        assert "/mnt/nas" in mgr._bookmarks
        assert len(mgr._accessed_urls) == 1

    @macos_only("app sandbox security-scoped bookmarks")
    def test_restore_all_updates_canonicalized_path(self, tmp_path, monkeypatch):
        """When resolved url.path() returns a new path, the bookmarks key and plist are updated."""
        monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.example.app")
        mgr = self._make_manager(tmp_path, monkeypatch)

        test_data = b"\xde\xad\xbe\xef"
        with open(mgr._bookmarks_file, "wb") as fh:
            plistlib.dump({"/mnt/nas": test_data}, fh)

        mock_url = MagicMock()
        mock_url.startAccessingSecurityScopedResource.return_value = True
        mock_url.path.return_value = "/System/Volumes/Data/mnt/nas"

        mock_nsdata = MagicMock()
        mock_nsdata_cls = MagicMock()
        mock_nsdata_cls.dataWithBytes_length_.return_value = mock_nsdata

        mock_nsurl_cls = MagicMock()
        mock_nsurl_cls.URLByResolvingBookmarkData_options_relativeToURL_bookmarkDataIsStale_error_.return_value = (
            mock_url, False, None
        )

        foundation_mock = MagicMock()
        foundation_mock.NSURL = mock_nsurl_cls
        foundation_mock.NSData = mock_nsdata_cls

        with patch.dict("sys.modules", {"Foundation": foundation_mock}):
            mgr.restore_all()

        assert "/System/Volumes/Data/mnt/nas" in mgr._bookmarks
        assert "/mnt/nas" not in mgr._bookmarks
        with open(mgr._bookmarks_file, "rb") as fh:
            saved = plistlib.load(fh)
        assert "/System/Volumes/Data/mnt/nas" in saved

    @macos_only("app sandbox security-scoped bookmarks")
    def test_restore_all_prunes_stale_bookmarks(self, tmp_path, monkeypatch):
        """Bookmarks that fail to resolve are pruned and plist is re-saved."""
        monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.example.app")
        mgr = self._make_manager(tmp_path, monkeypatch)

        test_data = b"\xff\xff"
        with open(mgr._bookmarks_file, "wb") as fh:
            plistlib.dump({"/gone/path": test_data}, fh)

        mock_nsdata_cls = MagicMock()
        mock_nsdata_cls.dataWithBytes_length_.return_value = MagicMock()

        mock_nsurl_cls = MagicMock()
        # Simulate resolution failure: url is None, error is set
        mock_nsurl_cls.URLByResolvingBookmarkData_options_relativeToURL_bookmarkDataIsStale_error_.return_value = (
            None, False, MagicMock(localizedDescription=lambda: "Stale")
        )

        foundation_mock = MagicMock()
        foundation_mock.NSURL = mock_nsurl_cls
        foundation_mock.NSData = mock_nsdata_cls

        with patch.dict("sys.modules", {"Foundation": foundation_mock}):
            mgr.restore_all()

        # Stale bookmark should be pruned
        assert mgr._bookmarks == {}
        # Plist should be re-saved with empty dict
        with open(mgr._bookmarks_file, "rb") as fh:
            saved = plistlib.load(fh)
        assert saved == {}


# ---------------------------------------------------------------------------
# SandboxBookmarkManager – request_access() when not sandboxed
# ---------------------------------------------------------------------------

class TestRequestAccessNotSandboxed:
    def test_returns_true_when_not_sandboxed(self, tmp_path, monkeypatch):
        monkeypatch.delenv("APP_SANDBOX_CONTAINER_ID", raising=False)
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        assert mgr.request_access("/any/path") is True


# ---------------------------------------------------------------------------
# get_bookmark_manager() – singleton
# ---------------------------------------------------------------------------

class TestGetBookmarkManagerSingleton:
    def test_returns_same_instance(self, tmp_path, monkeypatch):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        import atbcmder.platform.macos_sandbox as mod
        mod._instance = None  # reset for isolation

        mgr1 = mod.get_bookmark_manager()
        mgr2 = mod.get_bookmark_manager()
        assert mgr1 is mgr2

        # Cleanup
        mod._instance = None

    def test_returns_sandbox_bookmark_manager(self, tmp_path, monkeypatch):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        import atbcmder.platform.macos_sandbox as mod
        mod._instance = None

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = mod.get_bookmark_manager()
        assert isinstance(mgr, SandboxBookmarkManager)

        mod._instance = None


# ---------------------------------------------------------------------------
# SandboxBookmarkManager – stop_all()
# ---------------------------------------------------------------------------

class TestStopAll:
    def test_stop_all_clears_urls(self, tmp_path, monkeypatch):
        import atbcmder.core.config as cfg_mod
        monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)

        from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
        mgr = SandboxBookmarkManager()
        mock_url = MagicMock()
        mgr._accessed_urls = [mock_url]
        mgr.stop_all()

        mock_url.stopAccessingSecurityScopedResource.assert_called_once()
        assert mgr._accessed_urls == []
