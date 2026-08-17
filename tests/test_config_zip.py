import zipfile
from pathlib import Path
import pytest
from atbcmder.core.config import Config, _CONFIG_DIR


def test_zip_export_import(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")

    cfg = Config()

    # Create fake files
    (test_config_dir / "atbcmder.xml").write_text("<CONFIG></CONFIG>", encoding="utf-8")
    (test_config_dir / "atbcmder_session.xml").write_text("<SESSION></SESSION>", encoding="utf-8")

    zip_file = tmp_path / "backup.zip"
    cfg.export_all_to_zip(zip_file)

    assert zip_file.exists()

    # Check contents
    with zipfile.ZipFile(zip_file, "r") as zf:
        names = zf.namelist()
        assert "atbcmder.xml" in names
        assert "atbcmder_session.xml" in names

    # Clear session and import
    (test_config_dir / "atbcmder_session.xml").unlink()
    assert not (test_config_dir / "atbcmder_session.xml").exists()

    cfg.import_all_from_zip(zip_file)
    assert (test_config_dir / "atbcmder_session.xml").exists()
    assert (test_config_dir / "atbcmder_session.xml").read_text(encoding="utf-8") == "<SESSION></SESSION>"


def test_zip_export_saves_and_imports_with_str_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")

    cfg = Config()
    cfg.set("window", "width", 1999)

    zip_path_str = str(tmp_path / "str_backup.zip")
    # Export using string path, should trigger self.save()
    cfg.export_all_to_zip(zip_path_str)

    # Change in-memory value
    cfg.set("window", "width", 800)
    cfg.save()
    assert cfg.get("window", "width") == 800

    # Import using string path, should trigger self.load()
    cfg.import_all_from_zip(zip_path_str)
    assert cfg.get("window", "width") == 1999


def test_zip_import_security_zipslip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")

    # Create a malicious zip with traversal/nested paths and non-xml files
    zip_file = tmp_path / "malicious.zip"
    outside_file = tmp_path / "pwned.xml"
    with zipfile.ZipFile(zip_file, "w") as zf:
        zf.writestr("valid.xml", "<CONFIG></CONFIG>")
        zf.writestr("../pwned.xml", "<PWNED></PWNED>")
        zf.writestr("subdir/nested.xml", "<NESTED></NESTED>")
        zf.writestr("subdir\\win_nested.xml", "<WIN_NESTED></WIN_NESTED>")
        zf.writestr("malicious.exe", "binary")

    cfg = Config()
    cfg.import_all_from_zip(zip_file)

    assert (test_config_dir / "valid.xml").exists()
    assert not outside_file.exists()
    assert not (test_config_dir / "subdir").exists()
    assert not (test_config_dir / "malicious.exe").exists()
    assert not (test_config_dir / "win_nested.xml").exists()
