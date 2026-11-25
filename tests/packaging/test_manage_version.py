import pytest
from pathlib import Path
from scripts.manage_version import VersionManager, parse_semver, bump_semver

def test_parse_semver():
    assert parse_semver("1.0.1") == (1, 0, 1)
    assert parse_semver("2.3.4") == (2, 3, 4)
    with pytest.raises(ValueError):
        parse_semver("invalid")

def test_bump_semver():
    assert bump_semver("1.0.1", "patch") == "1.0.2"
    assert bump_semver("1.0.1", "minor") == "1.1.0"
    assert bump_semver("1.0.1", "major") == "2.0.0"

def test_version_manager_read_and_set(tmp_path):
    rel_en = tmp_path / "ReleaseNote_en.md"
    rel_en.write_text("CurrentVersion: 1.0.1\n\n## 1.0.1 (2026-07-22)\n- Initial release\n", encoding="utf-8")
    
    pyproj = tmp_path / "pyproject.toml"
    pyproj.write_text('[project]\nname = "atbcmder"\nversion = "1.0.1"\n', encoding="utf-8")
    
    dmg_sh = tmp_path / "build_app_dmg.sh"
    dmg_sh.write_text('APP_VERSION="1.0.1"\n', encoding="utf-8")

    vm = VersionManager(root_dir=tmp_path)
    vm.targets = [
        vm.create_target(rel_en, "ReleaseNote EN", r"^CurrentVersion:\s*([^\s]+)", "CurrentVersion: {version}"),
        vm.create_target(pyproj, "pyproject.toml", r'^version\s*=\s*"([^"]+)"', 'version = "{version}"'),
        vm.create_target(dmg_sh, "build_app_dmg.sh", r'^APP_VERSION="([^"]+)"', 'APP_VERSION="{version}"'),
    ]

    status = vm.get_status()
    assert len(status) == 3
    assert all(s["version"] == "1.0.1" for s in status)
    assert vm.is_consistent()

    # Test update to 1.0.2
    results = vm.set_version("1.0.2", dry_run=False)
    assert all(r["success"] for r in results)

    assert "CurrentVersion: 1.0.2" in rel_en.read_text(encoding="utf-8")
    assert 'version = "1.0.2"' in pyproj.read_text(encoding="utf-8")
    assert 'APP_VERSION="1.0.2"' in dmg_sh.read_text(encoding="utf-8")

def test_release_note_header_update(tmp_path):
    rel_en = tmp_path / "ReleaseNote_en.md"
    rel_en.write_text("CurrentVersion: 1.0.1\n\nRelease Note:\n===========\n\n## 1.0.1 (2026-07-22)\n- Initial release\n", encoding="utf-8")
    
    vm = VersionManager(root_dir=tmp_path)
    vm.update_release_note_header(rel_en, "1.0.2")
    content = rel_en.read_text(encoding="utf-8")
    assert "## 1.0.2 (" in content
    # Assert 1.0.2 header comes before 1.0.1 header (reverse chronological order)
    pos_102 = content.index("## 1.0.2")
    pos_101 = content.index("## 1.0.1")
    pos_title = content.index("Release Note:")
    assert pos_title < pos_102 < pos_101

def test_dry_run_does_not_modify(tmp_path):
    pyproj = tmp_path / "pyproject.toml"
    pyproj.write_text('[project]\nversion = "1.0.1"\n', encoding="utf-8")
    
    vm = VersionManager(root_dir=tmp_path)
    vm.targets = [
        vm.create_target(pyproj, "pyproject.toml", r'^version\s*=\s*"([^"]+)"', 'version = "{version}"'),
    ]
    
    results = vm.set_version("1.0.2", dry_run=True)
    assert results[0]["success"]
    assert 'version = "1.0.1"' in pyproj.read_text(encoding="utf-8")

def test_version_manager_excludes_default_config_last_version():
    vm = VersionManager()
    descriptions = [t.description for t in vm.targets]
    assert "default_config.xml System/LastVersion" not in descriptions

def test_xml_last_version_remains_empty_after_set_version(tmp_path):
    xml_file = tmp_path / "src/atbcmder/resources/default_config.xml"
    xml_file.parent.mkdir(parents=True, exist_ok=True)
    xml_file.write_text('<?xml version="1.0"?>\n<!-- ATBCmder 1.0.0 exported -->\n<CONFIG app_version="1.0.0">\n  <Item Value="" Key="System/LastVersion"/>\n</CONFIG>\n', encoding="utf-8")
    
    vm = VersionManager(root_dir=tmp_path)
    descriptions = [t.description for t in vm.targets]
    assert "default_config.xml System/LastVersion" not in descriptions
    
    vm.set_version("1.0.2", dry_run=False)
    content = xml_file.read_text(encoding="utf-8")
    assert '<!-- ATBCmder 1.0.2 exported' in content
    assert '<CONFIG app_version="1.0.2">' in content
    assert '<Item Value="" Key="System/LastVersion"/>' in content

def test_git_commit_notes(tmp_path):
    vm = VersionManager(root_dir=tmp_path)
    notes = vm.get_git_commit_notes()
    # When not a git repo or no tags, returns string or empty string gracefully
    assert isinstance(notes, str)

def test_version_manager_includes_default_llm():
    vm = VersionManager()
    descriptions = [t.description for t in vm.targets]
    assert "default_llm.xml app_version" in descriptions

def test_version_manager_status():
    vm = VersionManager()
    status = vm.get_status()
    llm_target = next((s for s in status if s["description"] == "default_llm.xml app_version"), None)
    assert llm_target is not None
    assert llm_target["exists"] is True


def test_dynamic_release_note_discovery(tmp_path):
    from scripts.manage_version import VersionManager

    release_dir = tmp_path / "src" / "atbcmder" / "resources" / "release"
    release_dir.mkdir(parents=True)

    (release_dir / "ReleaseNote_en.md").write_text("CurrentVersion: 1.0.0\n\nRelease Note:\n===========\n\n## 1.0.0\n- Init", encoding="utf-8")
    (release_dir / "ReleaseNote_zh_CN.md").write_text("CurrentVersion: 1.0.0\n\nRelease Note:\n===========\n\n## 1.0.0\n- Init", encoding="utf-8")
    (release_dir / "ReleaseNote_custom.md").write_text("CurrentVersion: 1.0.0\n\nRelease Note:\n===========\n\n## 1.0.0\n- Init", encoding="utf-8")

    vm = VersionManager(root_dir=tmp_path)
    descriptions = [t.description for t in vm.targets]

    assert "ReleaseNote (en)" in descriptions
    assert "ReleaseNote (zh_CN)" in descriptions
    assert "ReleaseNote (custom)" in descriptions




