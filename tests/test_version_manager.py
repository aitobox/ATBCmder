# tests/test_version_manager.py
from atbcmder.core.version_manager import get_current_version, get_release_notes

def test_get_current_version(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text("CurrentVersion: 1.2.3\n\nRelease Note:\n===========\n\n## 1.2.3 (2026-07-18)\n\n> Fixed bugs.", encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    # Test public APIs
    assert get_current_version() == "1.2.3"
    assert "Fixed bugs." in get_release_notes("1.2.3")

    # Test private helpers
    assert version_manager._parse_current_version(mock_file.read_text(encoding="utf-8")) == "1.2.3"
    assert "Fixed bugs." in version_manager._parse_release_notes(mock_file.read_text(encoding="utf-8"), "1.2.3")

def test_fallback_version(monkeypatch, tmp_path):
    from atbcmder.core import version_manager
    mock_file = tmp_path / "NonExistent.md"
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    # Test public APIs fallback
    assert get_current_version() == "0.0.0"
    assert get_release_notes("1.2.3") == ""

    # Test private helpers fallback
    assert version_manager._parse_current_version("") == "0.0.0"
    assert version_manager._parse_release_notes("", "1.2.3") == ""

def test_get_note_path_fallback(monkeypatch, tmp_path):
    from atbcmder.core import version_manager
    
    base_dir = tmp_path / "resources" / "release"
    base_dir.mkdir(parents=True)
    
    en_file = base_dir / "ReleaseNote_en.md"
    en_file.touch()
    
    # Monkeypatch the base directory
    monkeypatch.setattr(version_manager.Path, "parent", type('obj', (object,), {'parent': tmp_path})())
    
    # If zh_CN doesn't exist, it should fallback to en
    assert version_manager._get_note_path("zh_CN").name == "ReleaseNote_en.md"
    
    # If zh_CN exists, it should use it
    zh_file = base_dir / "ReleaseNote_zh_CN.md"
    zh_file.touch()
    assert version_manager._get_note_path("zh_CN").name == "ReleaseNote_zh_CN.md"

