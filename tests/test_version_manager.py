# tests/test_version_manager.py
from atbcmder.core.version_manager import get_current_version, get_release_notes

def test_get_current_version(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote.md"
    mock_file.write_text("CurrentVersion: 1.2.3\n\nRelease Note:\n===========\n\n## 1.2.3 (2026-07-18)\n\n> Fixed bugs.", encoding="utf-8")
    
    # Mock the path logic in version_manager if necessary, or pass path directly
    # For simplicity, we can have a _parse_version(text) helper to test logic
    from atbcmder.core import version_manager
    assert version_manager._parse_current_version(mock_file.read_text(encoding="utf-8")) == "1.2.3"
    assert "Fixed bugs." in version_manager._parse_release_notes(mock_file.read_text(encoding="utf-8"), "1.2.3")

def test_fallback_version():
    from atbcmder.core import version_manager
    assert version_manager._parse_current_version("") == "0.0.0"
    assert version_manager._parse_release_notes("", "1.2.3") == ""
