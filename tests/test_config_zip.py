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


def test_zip_export_import_credentials_unencrypted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify exporting and importing unencrypted credentials along with XML configs."""
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")
    (test_config_dir / "atbcmder.xml").write_text("<CONFIG></CONFIG>", encoding="utf-8")

    import json
    from atbcmder.vfs.cloud_auth import CloudAuthManager
    from atbcmder.vfs.connection_manager import ConnectionManager
    CloudAuthManager.reset_cache()

    fake_keyring: dict[str, str] = {
        "ATBCmder_VFS:VFS_Passwords_JSON": json.dumps({"ServerA": "PassA123"}),
        "ATBCmder_VFS:VFS_Cloud_Tokens_JSON": json.dumps({"gdrive:user@gmail.com": "TokenGdrive999"}),
    }
    monkeypatch.setattr("keyring.get_password", lambda s, u: fake_keyring.get(f"{s}:{u}"))
    monkeypatch.setattr("keyring.set_password", lambda s, u, p: fake_keyring.update({f"{s}:{u}": p}))
    monkeypatch.setattr("keyring.delete_password", lambda s, u: fake_keyring.pop(f"{s}:{u}", None))

    cfg = Config()
    zip_path = tmp_path / "backup_with_creds.zip"
    cfg.export_all_to_zip(zip_path, include_credentials=True, credential_password=None, allow_plaintext_credentials=True)

    # 1. Inspect archive
    info = cfg.inspect_zip_archive(zip_path)
    assert info["has_credentials"] is True
    assert info["credentials_encrypted"] is False
    assert "atbcmder.xml" in info["xml_files"]

    # 2. Clear keyring to test restoration
    fake_keyring.clear()
    CloudAuthManager.reset_cache()
    cm = ConnectionManager()
    cm._passwords_cache = None

    # 3. Import archive
    summary = cfg.import_all_from_zip(zip_path, import_credentials=True)
    assert summary["passwords_count"] == 1
    assert summary["tokens_count"] == 1

    # 4. Verify restored into keyring
    assert "ATBCmder_VFS:VFS_Passwords_JSON" in fake_keyring
    assert "ATBCmder_VFS:VFS_Cloud_Tokens_JSON" in fake_keyring
    restored_pwds = json.loads(fake_keyring["ATBCmder_VFS:VFS_Passwords_JSON"])
    restored_tokens = json.loads(fake_keyring["ATBCmder_VFS:VFS_Cloud_Tokens_JSON"])
    assert restored_pwds["ServerA"] == "PassA123"
    assert restored_tokens["gdrive:user@gmail.com"] == "TokenGdrive999"


def test_zip_export_import_credentials_encrypted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify exporting with AES-GCM password encryption and importing with password validation."""
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")
    (test_config_dir / "atbcmder.xml").write_text("<CONFIG></CONFIG>", encoding="utf-8")

    import json
    from atbcmder.vfs.cloud_auth import CloudAuthManager
    from atbcmder.vfs.connection_manager import ConnectionManager
    CloudAuthManager.reset_cache()

    fake_keyring: dict[str, str] = {
        "ATBCmder_VFS:VFS_Passwords_JSON": json.dumps({"SecureFTP": "SuperSecretPass"}),
        "ATBCmder_VFS:VFS_Cloud_Tokens_JSON": json.dumps({"dropbox:me@box.com": "DbxToken123"}),
    }
    monkeypatch.setattr("keyring.get_password", lambda s, u: fake_keyring.get(f"{s}:{u}"))
    monkeypatch.setattr("keyring.set_password", lambda s, u, p: fake_keyring.update({f"{s}:{u}": p}))
    monkeypatch.setattr("keyring.delete_password", lambda s, u: fake_keyring.pop(f"{s}:{u}", None))

    cfg = Config()
    zip_path = tmp_path / "encrypted_backup.zip"
    password = "MyStrongBackupPassword!2026"
    cfg.export_all_to_zip(zip_path, include_credentials=True, credential_password=password)

    # Inspect archive indicates encrypted
    info = cfg.inspect_zip_archive(zip_path)
    assert info["has_credentials"] is True
    assert info["credentials_encrypted"] is True

    # Clear keyring
    fake_keyring.clear()
    CloudAuthManager.reset_cache()
    cm = ConnectionManager()
    cm._passwords_cache = None

    # Test 1: Attempt import with no password or wrong password raises ValueError
    with pytest.raises(ValueError, match="A password is required"):
        cfg.import_all_from_zip(zip_path, import_credentials=True, credential_password=None)

    with pytest.raises(ValueError, match="Incorrect password"):
        cfg.import_all_from_zip(zip_path, import_credentials=True, credential_password="WrongPassword123")

    # Test 2: Import with correct password succeeds
    summary = cfg.import_all_from_zip(zip_path, import_credentials=True, credential_password=password)
    assert summary["passwords_count"] == 1
    assert summary["tokens_count"] == 1

    restored_pwds = json.loads(fake_keyring["ATBCmder_VFS:VFS_Passwords_JSON"])
    restored_tokens = json.loads(fake_keyring["ATBCmder_VFS:VFS_Cloud_Tokens_JSON"])
    assert restored_pwds["SecureFTP"] == "SuperSecretPass"
    assert restored_tokens["dropbox:me@box.com"] == "DbxToken123"


def test_zip_import_credentials_incremental_merge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify that importing credentials merges incrementally without destroying existing unique local items."""
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")
    (test_config_dir / "atbcmder.xml").write_text("<CONFIG></CONFIG>", encoding="utf-8")

    import json
    from atbcmder.vfs.cloud_auth import CloudAuthManager
    from atbcmder.vfs.connection_manager import ConnectionManager
    CloudAuthManager.reset_cache()

    # Create backup with ServerA (updated) and ServerB (new)
    fake_keyring: dict[str, str] = {
        "ATBCmder_VFS:VFS_Passwords_JSON": json.dumps({"ServerA": "PassA_Backup", "ServerB": "PassB_Backup"}),
        "ATBCmder_VFS:VFS_Cloud_Tokens_JSON": json.dumps({"gdrive:u1@g.com": "Tok1"}),
    }
    monkeypatch.setattr("keyring.get_password", lambda s, u: fake_keyring.get(f"{s}:{u}"))
    monkeypatch.setattr("keyring.set_password", lambda s, u, p: fake_keyring.update({f"{s}:{u}": p}))
    monkeypatch.setattr("keyring.delete_password", lambda s, u: fake_keyring.pop(f"{s}:{u}", None))

    cfg = Config()
    zip_path = tmp_path / "merge_backup.zip"
    cfg.export_all_to_zip(zip_path, include_credentials=True, allow_plaintext_credentials=True)

    # Now simulate local machine having ServerA (older) and LocalOnlyServer (unique)
    fake_keyring["ATBCmder_VFS:VFS_Passwords_JSON"] = json.dumps({
        "ServerA": "PassA_LocalOld",
        "LocalOnlyServer": "PassLocalStayIntact",
    })
    fake_keyring["ATBCmder_VFS:VFS_Cloud_Tokens_JSON"] = json.dumps({
        "dropbox:local@dbx.com": "LocalDbxTok",
    })
    CloudAuthManager.reset_cache()
    cm = ConnectionManager()
    cm._passwords_cache = None

    # Perform import
    summary = cfg.import_all_from_zip(zip_path, import_credentials=True)
    assert summary["passwords_count"] == 2
    assert summary["tokens_count"] == 1

    pwds = json.loads(fake_keyring["ATBCmder_VFS:VFS_Passwords_JSON"])
    tokens = json.loads(fake_keyring["ATBCmder_VFS:VFS_Cloud_Tokens_JSON"])

    # ServerA was updated
    assert pwds["ServerA"] == "PassA_Backup"
    # ServerB was added
    assert pwds["ServerB"] == "PassB_Backup"
    # LocalOnlyServer was PRESERVED!
    assert pwds["LocalOnlyServer"] == "PassLocalStayIntact"
    # Local dropbox token was PRESERVED!
    assert tokens["dropbox:local@dbx.com"] == "LocalDbxTok"
    assert tokens["gdrive:u1@g.com"] == "Tok1"

