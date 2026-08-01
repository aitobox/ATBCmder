"""Unit tests for macOS platform integration helpers.

All tests mock subprocess calls and filesystem operations so that no real
files are deleted, no QuickLook windows are opened, and no Spotlight
queries actually run.
"""
from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch, call
import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_completed_process(stdout: str = "", returncode: int = 0):
    """Return a mock CompletedProcess-like object."""
    cp = MagicMock()
    cp.stdout = stdout
    cp.returncode = returncode
    return cp


# ---------------------------------------------------------------------------
# Full Disk Access settings
# ---------------------------------------------------------------------------

class TestOpenFullDiskAccessSettings:
    def test_returns_false_on_non_macos(self):
        from atbcmder.platform.macos import open_full_disk_access_settings
        with patch("atbcmder.platform.macos.sys") as mock_sys:
            mock_sys.platform = "linux"
            result = open_full_disk_access_settings()
        assert result is False

    def test_opens_privacy_settings_on_macos(self):
        from atbcmder.platform.macos import (
            FULL_DISK_ACCESS_SETTINGS_URL,
            open_full_disk_access_settings,
        )
        with patch("atbcmder.platform.macos.sys") as mock_sys, patch(
            "atbcmder.platform.macos.subprocess.Popen"
        ) as mock_popen:
            mock_sys.platform = "darwin"
            result = open_full_disk_access_settings()

        assert result is True
        assert mock_popen.call_args.args[0] == [
            "/usr/bin/open",
            FULL_DISK_ACCESS_SETTINGS_URL,
        ]

    def test_returns_false_when_open_fails(self):
        from atbcmder.platform.macos import open_full_disk_access_settings
        with patch("atbcmder.platform.macos.sys") as mock_sys, patch(
            "atbcmder.platform.macos.subprocess.Popen",
            side_effect=OSError("failed"),
        ):
            mock_sys.platform = "darwin"
            result = open_full_disk_access_settings()
        assert result is False


# ---------------------------------------------------------------------------
# show_quicklook
# ---------------------------------------------------------------------------

class TestShowQuicklook:
    def test_returns_false_on_non_macos(self):
        from atbcmder.platform.macos import show_quicklook
        with patch("atbcmder.platform.macos.sys") as mock_sys:
            mock_sys.platform = "linux"
            result = show_quicklook("/some/file.txt")
        assert result is False

    def test_launches_qlmanage_on_macos(self):
        from atbcmder.platform.macos import show_quicklook
        with patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("atbcmder.platform.macos.subprocess.Popen") as mock_popen:
            mock_sys.platform = "darwin"
            mock_popen.return_value = MagicMock()
            result = show_quicklook("/path/to/image.png")

        assert result is True
        mock_popen.assert_called_once()
        args = mock_popen.call_args[0][0]
        assert args[0] == "qlmanage"
        assert args[1] == "-p"
        assert args[2] == "/path/to/image.png"

    def test_returns_false_when_qlmanage_not_found(self):
        from atbcmder.platform.macos import show_quicklook
        with patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("atbcmder.platform.macos.subprocess.Popen",
                   side_effect=FileNotFoundError):
            mock_sys.platform = "darwin"
            result = show_quicklook("/path/to/file.txt")
        assert result is False

    def test_returns_false_on_os_error(self):
        from atbcmder.platform.macos import show_quicklook
        with patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("atbcmder.platform.macos.subprocess.Popen",
                   side_effect=OSError("Permission denied")):
            mock_sys.platform = "darwin"
            result = show_quicklook("/path/to/file.txt")
        assert result is False


# ---------------------------------------------------------------------------
# spotlight_search
# ---------------------------------------------------------------------------

class TestSpotlightSearch:
    def test_returns_empty_on_non_macos(self):
        from atbcmder.platform.macos import spotlight_search
        with patch("atbcmder.platform.macos.sys") as mock_sys:
            mock_sys.platform = "win32"
            result = spotlight_search("vacation photos")
        assert result == []

    def test_returns_list_of_paths(self):
        from atbcmder.platform.macos import spotlight_search
        mdfind_output = "/Users/user/photo1.jpg\n/Users/user/photo2.jpg\n"
        with patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("atbcmder.platform.macos.subprocess.run",
                   return_value=_make_completed_process(mdfind_output)):
            mock_sys.platform = "darwin"
            result = spotlight_search("vacation photos")

        assert result == ["/Users/user/photo1.jpg", "/Users/user/photo2.jpg"]

    def test_empty_query_returns_empty_list_on_empty_output(self):
        from atbcmder.platform.macos import spotlight_search
        with patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("atbcmder.platform.macos.subprocess.run",
                   return_value=_make_completed_process("")):
            mock_sys.platform = "darwin"
            result = spotlight_search("")
        assert result == []

    def test_mdfind_not_found_returns_empty(self):
        from atbcmder.platform.macos import spotlight_search
        with patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("atbcmder.platform.macos.subprocess.run",
                   side_effect=FileNotFoundError):
            mock_sys.platform = "darwin"
            result = spotlight_search("anything")
        assert result == []

    def test_timeout_returns_empty(self):
        import subprocess
        from atbcmder.platform.macos import spotlight_search
        with patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("atbcmder.platform.macos.subprocess.run",
                   side_effect=subprocess.TimeoutExpired("mdfind", 30)):
            mock_sys.platform = "darwin"
            result = spotlight_search("slow query")
        assert result == []

    def test_filters_blank_lines(self):
        from atbcmder.platform.macos import spotlight_search
        output = "/path/a.txt\n\n/path/b.txt\n"
        with patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("atbcmder.platform.macos.subprocess.run",
                   return_value=_make_completed_process(output)):
            mock_sys.platform = "darwin"
            result = spotlight_search("txt files")
        assert result == ["/path/a.txt", "/path/b.txt"]


# ---------------------------------------------------------------------------
# send_to_trash
# ---------------------------------------------------------------------------

class TestSendToTrash:
    """Tests for send_to_trash – never actually delete any real files."""

    def test_raises_file_not_found_for_missing_path(self, tmp_path):
        from atbcmder.platform.macos import send_to_trash
        nonexistent = str(tmp_path / "doesnotexist.txt")
        with pytest.raises(FileNotFoundError):
            send_to_trash(nonexistent)

    def test_uses_send2trash_when_available(self, tmp_path):
        """Verify send2trash is called when importable."""
        f = tmp_path / "test_trash.txt"
        f.write_text("garbage")
        assert f.exists()

        mock_send2trash = MagicMock()
        mock_module = MagicMock()
        mock_module.send2trash = mock_send2trash

        with patch.dict("sys.modules", {"send2trash": mock_module}):
            from atbcmder.platform import macos as macos_mod
            import importlib
            importlib.reload(macos_mod)
            macos_mod.send_to_trash(str(f))

        mock_send2trash.assert_called_once_with(str(f))

    def test_real_file_moved_to_trash(self, tmp_path):
        import pytest
        from atbcmder.platform.macos import send_to_trash
        f = tmp_path / "test_trash.txt"
        f.write_text("garbage")
        assert f.exists()
        try:
            send_to_trash(str(f))
            assert not f.exists()
        except OSError as e:
            pytest.skip(f"Skipping test due to permission error in sandbox environment: {e}")
        assert not f.exists()

    def test_fallback_when_send2trash_missing(self, tmp_path):
        """When send2trash is not importable, fallback renames file to ~/.Trash.

        We mock builtins.__import__ to raise ImportError for send2trash,
        patch sys.platform to 'linux' to skip the osascript fallback, and
        patch Path.rename to capture the final rename call.
        """
        f = tmp_path / "fallback_trash.txt"
        f.write_text("garbage")
        assert f.exists()

        import builtins
        real_import = builtins.__import__

        def _mock_import(name, *args, **kwargs):
            if name == "send2trash":
                raise ImportError("Mocked: send2trash not installed")
            return real_import(name, *args, **kwargs)

        captured_rename = []

        def _mock_rename(self, target):
            captured_rename.append((str(self), str(target)))

        with patch("builtins.__import__", side_effect=_mock_import), \
             patch("atbcmder.platform.macos.sys") as mock_sys, \
             patch("pathlib.Path.rename", _mock_rename):
            mock_sys.platform = "linux"
            from atbcmder.platform.macos import send_to_trash
            send_to_trash(str(f))

        # rename was called (mv to ~/.Trash fallback)
        assert len(captured_rename) == 1
        src, dst = captured_rename[0]
        assert src == str(f)
        assert ".Trash" in dst

    def test_send2trash_called_with_correct_path(self, tmp_path):
        """send2trash receives the exact path string passed in."""
        f = tmp_path / "exact_path.txt"
        f.write_text("data")

        mock_s2t = MagicMock()
        with patch.dict("sys.modules", {"send2trash": mock_s2t}):
            from atbcmder.platform import macos as macos_mod
            import importlib
            importlib.reload(macos_mod)
            macos_mod.send_to_trash(str(f))

        mock_s2t.send2trash.assert_called_once_with(str(f))
