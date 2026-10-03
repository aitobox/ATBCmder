"""
Tests for atbcmder.platform.macos_color_tags

Tests use mocking to avoid PyObjC / real filesystem dependency in CI.
"""
from __future__ import annotations

import sys
import types
from unittest import mock
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_nsworkspace(tags: list[str] | None) -> MagicMock:
    """Return a mock NSWorkspace whose tagsForItemAtURL_error_ returns (tags, None)."""
    mock_ws = MagicMock()
    mock_ws.sharedWorkspace.return_value = mock_ws
    mock_ws.tagsForItemAtURL_error_.return_value = (tags, None)
    return mock_ws


# ---------------------------------------------------------------------------
# MACOS_FINDER_TAGS constant
# ---------------------------------------------------------------------------

class TestMacosFinderTagsConstant:
    def test_has_seven_entries(self) -> None:
        from atbcmder.platform.macos_color_tags import MACOS_FINDER_TAGS
        assert len(MACOS_FINDER_TAGS) == 7

    def test_all_values_are_rgb_tuples(self) -> None:
        from atbcmder.platform.macos_color_tags import MACOS_FINDER_TAGS
        for name, rgb in MACOS_FINDER_TAGS.items():
            assert isinstance(rgb, tuple), f"{name} value should be a tuple"
            assert len(rgb) == 3, f"{name} RGB tuple should have 3 elements"
            assert all(0 <= c <= 255 for c in rgb), f"{name} RGB values out of range"

    def test_expected_tag_names(self) -> None:
        from atbcmder.platform.macos_color_tags import MACOS_FINDER_TAGS
        expected = {"Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Gray"}
        assert set(MACOS_FINDER_TAGS.keys()) == expected


# ---------------------------------------------------------------------------
# MACOS_FINDER_TAG_ORDER constant
# ---------------------------------------------------------------------------

class TestMacosFinderTagOrder:
    def test_has_seven_entries(self) -> None:
        from atbcmder.platform.macos_color_tags import MACOS_FINDER_TAG_ORDER
        assert len(MACOS_FINDER_TAG_ORDER) == 7

    def test_correct_finder_order(self) -> None:
        from atbcmder.platform.macos_color_tags import MACOS_FINDER_TAG_ORDER
        expected = ["Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Gray"]
        assert MACOS_FINDER_TAG_ORDER == expected

    def test_matches_finder_tags_keys(self) -> None:
        from atbcmder.platform.macos_color_tags import MACOS_FINDER_TAGS, MACOS_FINDER_TAG_ORDER
        assert set(MACOS_FINDER_TAG_ORDER) == set(MACOS_FINDER_TAGS.keys())


# ---------------------------------------------------------------------------
# get_color_tags — core functionality
# ---------------------------------------------------------------------------

class TestGetColorTags:

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_returns_tags_for_tagged_file(self) -> None:
        """NSWorkspace returning ['Red'] → get_color_tags returns ['Red']."""
        mock_ws = _make_mock_nsworkspace(["Red"])
        fake_appkit = types.ModuleType("AppKit")
        fake_appkit.NSWorkspace = mock_ws
        fake_appkit.NSURL = MagicMock()
        fake_appkit.NSURL.fileURLWithPath_ = MagicMock(return_value=MagicMock())

        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            # Re-import to pick up mock
            import importlib
            import atbcmder.platform.macos_color_tags as mod
            importlib.reload(mod)
            result = mod.get_color_tags("/some/real/path.txt")

        assert result == ["Red"]

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_returns_multiple_tags(self) -> None:
        """NSWorkspace returning ['Red', 'Blue'] → get_color_tags returns both."""
        mock_ws = _make_mock_nsworkspace(["Red", "Blue"])
        fake_appkit = types.ModuleType("AppKit")
        fake_appkit.NSWorkspace = mock_ws
        fake_appkit.NSURL = MagicMock()
        fake_appkit.NSURL.fileURLWithPath_ = MagicMock(return_value=MagicMock())

        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            import importlib
            import atbcmder.platform.macos_color_tags as mod
            importlib.reload(mod)
            result = mod.get_color_tags("/some/file.txt")

        assert result == ["Red", "Blue"]

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_returns_empty_for_untagged_file(self) -> None:
        """NSWorkspace returning None → get_color_tags returns []."""
        mock_ws = _make_mock_nsworkspace(None)
        fake_appkit = types.ModuleType("AppKit")
        fake_appkit.NSWorkspace = mock_ws
        fake_appkit.NSURL = MagicMock()
        fake_appkit.NSURL.fileURLWithPath_ = MagicMock(return_value=MagicMock())

        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            import importlib
            import atbcmder.platform.macos_color_tags as mod
            importlib.reload(mod)
            result = mod.get_color_tags("/some/untagged.txt")

        assert result == []

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_returns_empty_for_empty_tag_list(self) -> None:
        """NSWorkspace returning [] → get_color_tags returns []."""
        mock_ws = _make_mock_nsworkspace([])
        fake_appkit = types.ModuleType("AppKit")
        fake_appkit.NSWorkspace = mock_ws
        fake_appkit.NSURL = MagicMock()
        fake_appkit.NSURL.fileURLWithPath_ = MagicMock(return_value=MagicMock())

        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            import importlib
            import atbcmder.platform.macos_color_tags as mod
            importlib.reload(mod)
            result = mod.get_color_tags("/some/file.txt")

        assert result == []

    def test_returns_empty_for_vfs_path(self) -> None:
        """VFS paths should return [] immediately without any system call."""
        from atbcmder.platform import macos_color_tags as mod
        with patch.object(mod, "get_color_tags", wraps=mod.get_color_tags) as wrapped:
            result = mod.get_color_tags("vfs://archive.zip/somefile.txt")
        assert result == []

    def test_returns_empty_on_non_macos(self) -> None:
        """On non-macOS, get_color_tags must return [] without error."""
        import importlib
        import atbcmder.platform.macos_color_tags as mod

        with patch.object(sys, "platform", "linux"):
            importlib.reload(mod)
            result = mod.get_color_tags("/some/path.txt")

        # Reload back to darwin for subsequent tests
        with patch.object(sys, "platform", "darwin"):
            importlib.reload(mod)

        assert result == []

    def test_returns_empty_when_pyobjc_unavailable(self) -> None:
        """If AppKit/PyObjC is not installed, get_color_tags returns []."""
        import importlib
        import atbcmder.platform.macos_color_tags as mod

        # Simulate ImportError for AppKit
        original = sys.modules.get("AppKit")
        sys.modules["AppKit"] = None  # type: ignore[assignment]
        try:
            importlib.reload(mod)
            result = mod.get_color_tags("/some/path.txt")
        finally:
            if original is None:
                sys.modules.pop("AppKit", None)
            else:
                sys.modules["AppKit"] = original
            importlib.reload(mod)

        assert result == []

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_returns_empty_on_exception_from_nsworkspace(self) -> None:
        """If NSWorkspace throws unexpectedly, returns [] — no exception to caller."""
        mock_ws = MagicMock()
        mock_ws.sharedWorkspace.return_value = mock_ws
        mock_ws.tagsForItemAtURL_error_.side_effect = RuntimeError("simulated crash")

        fake_appkit = types.ModuleType("AppKit")
        fake_appkit.NSWorkspace = mock_ws
        fake_appkit.NSURL = MagicMock()
        fake_appkit.NSURL.fileURLWithPath_ = MagicMock(return_value=MagicMock())

        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            import importlib
            import atbcmder.platform.macos_color_tags as mod
            importlib.reload(mod)
            result = mod.get_color_tags("/some/path.txt")

        assert result == []

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_includes_custom_non_color_tags(self) -> None:
        """Custom user tags (not in MACOS_FINDER_TAGS) are still returned."""
        mock_ws = _make_mock_nsworkspace(["Red", "MyCustomTag"])
        fake_appkit = types.ModuleType("AppKit")
        fake_appkit.NSWorkspace = mock_ws
        fake_appkit.NSURL = MagicMock()
        fake_appkit.NSURL.fileURLWithPath_ = MagicMock(return_value=MagicMock())

        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            import importlib
            import atbcmder.platform.macos_color_tags as mod
            importlib.reload(mod)
            result = mod.get_color_tags("/some/file.txt")

        assert "Red" in result
        assert "MyCustomTag" in result


# ---------------------------------------------------------------------------
# get_primary_tag
# ---------------------------------------------------------------------------

class TestGetPrimaryTag:

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
    def test_returns_first_tag(self) -> None:
        mock_ws = _make_mock_nsworkspace(["Green", "Blue"])
        fake_appkit = types.ModuleType("AppKit")
        fake_appkit.NSWorkspace = mock_ws
        fake_appkit.NSURL = MagicMock()
        fake_appkit.NSURL.fileURLWithPath_ = MagicMock(return_value=MagicMock())

        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            import importlib
            import atbcmder.platform.macos_color_tags as mod
            importlib.reload(mod)
            result = mod.get_primary_tag("/some/file.txt")

        assert result == "Green"

    def test_returns_none_for_untagged(self) -> None:
        from atbcmder.platform import macos_color_tags as mod
        with patch.object(mod, "get_color_tags", return_value=[]):
            result = mod.get_primary_tag("/some/untagged.txt")
        assert result is None

    def test_returns_none_for_vfs_path(self) -> None:
        from atbcmder.platform import macos_color_tags as mod
        result = mod.get_primary_tag("vfs://archive.zip/file.txt")
        assert result is None
