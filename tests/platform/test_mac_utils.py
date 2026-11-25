"""Tests for macOS specific utilities."""
import sys
import pathlib
import pytest
from atbcmder.platform.mac_utils import get_apps_for_file

@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_get_apps_for_file(tmp_path: pathlib.Path) -> None:
    # Try with a standard file extension like txt
    # We create a dummy file to ensure path exists
    test_file = tmp_path / "test_file.txt"
    test_file.write_text("test")
    
    apps = get_apps_for_file(str(test_file))
    assert isinstance(apps, list)
    # Should at least find TextEdit on macOS
    assert any(name == "TextEdit" for name, path in apps)
