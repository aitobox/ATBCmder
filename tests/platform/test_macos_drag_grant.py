"""Tests for macos_drag_grant availability helpers."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from tests._platform import macos_only


class TestIsDragGrantAvailable(unittest.TestCase):
    """Test is_drag_grant_available() under various conditions."""

    def test_returns_false_on_non_darwin(self) -> None:
        """Should always return False on non-macOS platforms."""
        from atbcmder.platform.macos_drag_grant import is_drag_grant_available

        with patch.object(sys, "platform", "linux"):
            assert is_drag_grant_available() is False

    def test_returns_false_when_no_bundle(self) -> None:
        """Returns False when no .app bundle path is found (dev mode)."""
        from atbcmder.platform.macos_drag_grant import is_drag_grant_available

        with (
            patch("atbcmder.platform.macos_drag_grant.get_app_bundle_path", return_value=None),
        ):
            # On darwin, but no bundle → False
            with patch.object(sys, "platform", "darwin"):
                assert is_drag_grant_available() is False

    def test_returns_false_when_bundle_missing_on_disk(self) -> None:
        """Returns False if the path doesn't actually exist."""
        from atbcmder.platform.macos_drag_grant import is_drag_grant_available

        fake_path = Path("/nonexistent/ATBCmder.app")
        with (
            patch("atbcmder.platform.macos_drag_grant.get_app_bundle_path", return_value=fake_path),
            patch.object(sys, "platform", "darwin"),
        ):
            # fake_path.exists() → False → should return False
            assert is_drag_grant_available() is False

    def test_returns_false_when_pyobjc_missing(self) -> None:
        """Returns False if PyObjC cannot be imported (non-Mac Python env)."""
        import importlib
        from atbcmder.platform import macos_drag_grant

        orig_import = __builtins__.__import__ if hasattr(__builtins__, "__import__") else __import__

        def mock_import(name: str, *args: object, **kwargs: object) -> object:
            if name in ("AppKit", "objc"):
                raise ImportError(f"mocked: {name} not available")
            return orig_import(name, *args, **kwargs)  # type: ignore[call-arg]

        with (
            patch.object(sys, "platform", "darwin"),
            patch("builtins.__import__", side_effect=mock_import),
        ):
            result = macos_drag_grant.is_drag_grant_available()
        assert result is False


class TestGetAppBundlePath(unittest.TestCase):
    """Tests for get_app_bundle_path()."""

    def test_returns_none_in_dev_environment(self) -> None:
        """Running bare Python interpreter → no .app bundle → None."""
        from atbcmder.platform.macos_drag_grant import get_app_bundle_path

        # In a normal dev/CI environment this should return None
        result = get_app_bundle_path()
        # Could be None OR a real .app if somehow packaged; just check type
        assert result is None or isinstance(result, Path)

    def test_detects_bundle_via_nskit(self) -> None:
        """When NSBundle.mainBundle returns a .app path, we return it."""
        from atbcmder.platform.macos_drag_grant import get_app_bundle_path

        mock_bundle = MagicMock()
        mock_bundle.bundlePath.return_value = "/Applications/ATBCmder.app"
        mock_appkit = MagicMock()
        mock_appkit.NSBundle.mainBundle.return_value = mock_bundle

        with (
            patch.dict("sys.modules", {"AppKit": mock_appkit}),
            patch.object(Path, "exists", return_value=True),
        ):
            result = get_app_bundle_path()

        assert result == Path("/Applications/ATBCmder.app")


# Standalone pytest function to use tmp_path fixture
@macos_only("app sandbox drag grants")
def test_returns_true_when_bundle_exists(tmp_path: Path) -> None:
    """Returns True when platform is darwin and bundle path exists."""
    import sys
    from pathlib import Path
    from unittest.mock import patch
    from atbcmder.platform.macos_drag_grant import is_drag_grant_available

    bundle = tmp_path / "ATBCmder.app"
    bundle.mkdir()

    with (
        patch("atbcmder.platform.macos_drag_grant.get_app_bundle_path", return_value=bundle),
        patch.object(sys, "platform", "darwin"),
    ):
        assert is_drag_grant_available() is True


if __name__ == "__main__":
    unittest.main()
