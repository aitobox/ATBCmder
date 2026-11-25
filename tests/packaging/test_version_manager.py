# tests/test_version_manager.py
from atbcmder.core.version_manager import (
    get_all_release_notes,
    get_current_version,
    get_incremental_release_notes,
    get_release_notes,
)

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

    monkeypatch.setattr(version_manager, "_get_release_dir", lambda: base_dir)

    # If zh_CN doesn't exist, it should fallback to en
    assert version_manager._get_note_path("zh_CN").name == "ReleaseNote_en.md"

    # If zh_CN exists, it should use it
    zh_file = base_dir / "ReleaseNote_zh_CN.md"
    zh_file.touch()
    assert version_manager._get_note_path("zh_CN").name == "ReleaseNote_zh_CN.md"

def test_parse_semver():
    from atbcmder.core.version_manager import _parse_semver
    assert _parse_semver("1.5.0") == (1, 5, 0)
    assert _parse_semver("v1.4.9") == (1, 4, 9)
    assert _parse_semver("1.2") == (1, 2, 0)
    assert _parse_semver("2") == (2, 0, 0)
    assert _parse_semver("invalid") is None
    assert _parse_semver("") is None
    assert _parse_semver(None) is None

MOCK_MULTI_RELEASE_MD = """CurrentVersion: 1.5.0

Release Note:
===========

## 1.5.0 (2026-08-17)

- Global Session Manager implemented

## 1.4.9 (2026-08-17)

- Advanced Image Editor added

## 1.4.8 (2026-08-16)

- Comprehensive Localization audit

## 1.4.7 (2026-08-16)

- Media Player Enhancements
"""

def test_parse_release_sections():
    from atbcmder.core.version_manager import _parse_release_sections
    sections = _parse_release_sections(MOCK_MULTI_RELEASE_MD)
    assert len(sections) == 4
    assert sections[0][0] == "1.5.0"
    assert "Global Session Manager" in sections[0][1]
    assert sections[1][0] == "1.4.9"
    assert "Advanced Image Editor" in sections[1][1]
    assert sections[2][0] == "1.4.8"
    assert sections[3][0] == "1.4.7"

def test_get_incremental_release_notes_fresh_install(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(MOCK_MULTI_RELEASE_MD, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    notes = get_incremental_release_notes(from_version=None, target_version="1.5.0")
    assert "## 1.5.0" in notes
    assert "Global Session Manager" in notes
    assert "## 1.4.9" not in notes
    assert "Advanced Image Editor" not in notes

def test_get_incremental_release_notes_upgrade(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(MOCK_MULTI_RELEASE_MD, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    notes = get_incremental_release_notes(from_version="1.4.8", target_version="1.5.0")
    assert "## 1.5.0" in notes
    assert "Global Session Manager" in notes
    assert "## 1.4.9" in notes
    assert "Advanced Image Editor" in notes
    assert "## 1.4.8" not in notes
    assert "Localization audit" not in notes
    assert "## 1.4.7" not in notes

def test_get_incremental_release_notes_invalid_from_version(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(MOCK_MULTI_RELEASE_MD, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    notes = get_incremental_release_notes(from_version="invalid-version", target_version="1.5.0")
    # Falls back to target_version single block
    assert "## 1.5.0" in notes
    assert "Global Session Manager" in notes
    assert "## 1.4.9" not in notes

def test_get_incremental_release_notes_same_or_newer_version(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(MOCK_MULTI_RELEASE_MD, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    assert get_incremental_release_notes(from_version="1.5.0", target_version="1.5.0") == ""
    assert get_incremental_release_notes(from_version="1.6.0", target_version="1.5.0") == ""

def test_get_incremental_release_notes_default_target_version(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(MOCK_MULTI_RELEASE_MD, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    # target_version defaults to current_version ("1.5.0")
    notes = get_incremental_release_notes(from_version="1.4.9")
    assert "## 1.5.0" in notes
    assert "## 1.4.9" not in notes

def test_get_all_release_notes(monkeypatch, tmp_path):
    mock_file = tmp_path / "ReleaseNote_en.md"
    mock_file.write_text(MOCK_MULTI_RELEASE_MD, encoding="utf-8")
    
    from atbcmder.core import version_manager
    monkeypatch.setattr(version_manager, "_get_note_path", lambda lang="en": mock_file)
    monkeypatch.setattr("atbcmder.core.version_manager.current_language", lambda: "en")
    
    all_notes = get_all_release_notes()
    assert "CurrentVersion:" not in all_notes
    assert "Release Note:" not in all_notes
    assert "## 1.5.0" in all_notes
    assert "## 1.4.7" in all_notes


def test_get_note_path_multi_tier_fallback(monkeypatch, tmp_path):
    from atbcmder.core import version_manager

    release_dir = tmp_path / "resources" / "release"
    release_dir.mkdir(parents=True)

    en_file = release_dir / "ReleaseNote_en.md"
    en_file.write_text("CurrentVersion: 1.5.0\n\nRelease Note:\n===========\n\n## 1.5.0 (2026-08-17)\n\n- EN note", encoding="utf-8")

    zh_cn_file = release_dir / "ReleaseNote_zh_CN.md"
    zh_cn_file.write_text("CurrentVersion: 1.5.0\n\nRelease Note:\n===========\n\n## 1.5.0 (2026-08-17)\n\n- ZH_CN note", encoding="utf-8")

    pt_file = release_dir / "ReleaseNote_pt.md"
    pt_file.write_text("CurrentVersion: 1.5.0\n\nRelease Note:\n===========\n\n## 1.5.0 (2026-08-17)\n\n- PT note", encoding="utf-8")

    monkeypatch.setattr(version_manager, "_get_release_dir", lambda: release_dir)

    # 1. Exact match
    assert version_manager._get_note_path("zh_CN").name == "ReleaseNote_zh_CN.md"
    assert version_manager._get_note_path("en").name == "ReleaseNote_en.md"
    assert version_manager._get_note_path("pt").name == "ReleaseNote_pt.md"

    # 2. Base language fallback (pt_BR -> pt)
    assert version_manager._get_note_path("pt_BR").name == "ReleaseNote_pt.md"

    # 3. Chinese family fallback (zh_HK -> zh_CN when zh_HK is missing)
    assert version_manager._get_note_path("zh_HK").name == "ReleaseNote_zh_CN.md"
    assert version_manager._get_note_path("zh_TW").name == "ReleaseNote_zh_CN.md"

    # 4. Unknown locale fallback to en
    assert version_manager._get_note_path("de_DE").name == "ReleaseNote_en.md"
    assert version_manager._get_note_path("ja").name == "ReleaseNote_en.md"


def test_list_supported_release_note_languages(monkeypatch, tmp_path):
    from atbcmder.core import version_manager

    release_dir = tmp_path / "resources" / "release"
    release_dir.mkdir(parents=True)

    (release_dir / "ReleaseNote_en.md").touch()
    (release_dir / "ReleaseNote_zh_CN.md").touch()
    (release_dir / "ReleaseNote_ja.md").touch()
    (release_dir / "ReleaseNote_de.md").touch()

    monkeypatch.setattr(version_manager, "_get_release_dir", lambda: release_dir)

    langs = version_manager.list_supported_release_note_languages()
    assert langs == ["de", "en", "ja", "zh_CN"]


def test_all_standard_release_notes_exist():
    from atbcmder.core.version_manager import (
        _get_note_path,
        _parse_current_version,
        _read_notes_text,
        list_supported_release_note_languages,
    )

    expected_langs = ["de", "en", "es", "fr", "ja", "ko", "ru", "zh_CN", "zh_TW"]
    supported = list_supported_release_note_languages()

    curr_ver = get_current_version()
    for lang in expected_langs:
        assert lang in supported, f"Language {lang} missing from supported release notes"
        path = _get_note_path(lang)
        assert path.exists(), f"File for {lang} does not exist"
        text = _read_notes_text(lang)
        assert len(text) > 0, f"File for {lang} is empty"
        ver = _parse_current_version(text)
        assert ver == curr_ver, f"Version in {lang} release note is {ver}, expected {curr_ver}"
