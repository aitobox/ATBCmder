"""Issue #121: config/hotkeys robustness against corrupt values, files and archives."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

import atbcmder.core.config as cfg_mod
from atbcmder.core.config import Config, coerce_types
from atbcmder.core.hotkeys import HotkeyManager, hotkey_config_path


def _write_config(xml: str) -> Path:
    cfg_mod._CONFIG_FILE.write_text(xml, encoding="utf-8")
    return cfg_mod._CONFIG_FILE


# --- numeric coercion & singleton ------------------------------------------------

def test_non_numeric_poll_interval_falls_back_to_default() -> None:
    _write_config(
        '<?xml version="1.0"?><CONFIG><auto_refresh>'
        '<attr_poll_interval Value="abc" /></auto_refresh></CONFIG>'
    )
    cfg = Config()
    assert cfg.get("auto_refresh", "attr_poll_interval") == 30


def test_scalar_where_section_expected_falls_back_to_default() -> None:
    _write_config('<?xml version="1.0"?><CONFIG><auto_refresh Value="oops" /></CONFIG>')
    cfg = Config()
    assert isinstance(cfg.get("auto_refresh"), dict)
    assert cfg.get("auto_refresh", "attr_poll_interval") == 30


def test_coerce_types_invalid_numbers_use_default() -> None:
    assert coerce_types("abc", 7) == 7
    assert coerce_types("x.y", 1.5) == 1.5
    assert coerce_types("12", 7) == 12
    assert coerce_types("true", False) is True


def test_singleton_not_half_initialised_when_load_crashes(monkeypatch: pytest.MonkeyPatch) -> None:
    original = cfg_mod._CONFIG_FILE.read_bytes() if cfg_mod._CONFIG_FILE.exists() else None

    def boom(self: Config) -> None:
        self._data = {"partial": True}
        raise RuntimeError("unexpected")

    monkeypatch.setattr(Config, "_load", boom)
    cfg = Config()
    assert "partial" not in cfg._data
    assert cfg.get("auto_refresh", "attr_poll_interval") == 30
    assert Config() is cfg
    current = cfg_mod._CONFIG_FILE.read_bytes() if cfg_mod._CONFIG_FILE.exists() else None
    assert current == original


# --- corrupt hotkey file -----------------------------------------------------------

def test_corrupt_hotkey_file_backed_up_before_overwrite() -> None:
    path = hotkey_config_path()
    corrupt = b'<atbcmder_hotkeys><context name="Main"><shortcut key="F3" command="cm_X"'
    path.write_bytes(corrupt)

    mgr = HotkeyManager()
    backups = list(path.parent.glob(path.name + ".bak.*"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == corrupt

    mgr.bind("Main", "Ctrl+Alt+Shift+F12", "cm_View")
    mgr.save_user_hotkeys()
    ET.parse(path)  # now valid
    assert backups[0].read_bytes() == corrupt


def test_corrupt_hotkey_file_not_overwritten_when_backup_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    path = hotkey_config_path()
    corrupt = b"<not-closed"
    path.write_bytes(corrupt)

    import shutil

    def fail_copy(*_a: object, **_k: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr(shutil, "copy2", fail_copy)
        mgr = HotkeyManager()
        mgr.bind("Main", "Ctrl+Alt+Shift+F12", "cm_View")
        mgr.save_user_hotkeys()
        assert path.read_bytes() == corrupt

    # Once the file is repaired and reloaded, saving works again.
    path.write_bytes(b'<?xml version="1.0"?><atbcmder_hotkeys version="1.0" />')
    mgr._load()
    mgr.bind("Main", "Ctrl+Alt+Shift+F12", "cm_View")
    mgr.save_user_hotkeys()
    assert b"Ctrl+Alt+Shift+F12" in path.read_bytes()


# --- legacy hotkeys block ----------------------------------------------------------

_LEGACY = (
    '<?xml version="1.0"?><CONFIG app_version="0.0.1"><hotkeys>'
    '<Main><Item Key="Ctrl+Alt+Shift+F11" Value="cm_View" /></Main>'
    '</hotkeys></CONFIG>'
)


def test_legacy_hotkeys_migrated_to_standalone_file() -> None:
    _write_config(_LEGACY)
    cfg = Config()
    assert cfg.get("hotkeys", default=None) is None
    assert "<hotkeys" not in cfg_mod._CONFIG_FILE.read_text(encoding="utf-8")

    path = hotkey_config_path()
    assert path.exists()
    mgr = HotkeyManager()
    assert mgr.command_for_key("Ctrl+Alt+Shift+F11", "Main") == "cm_View"


def test_legacy_hotkeys_never_overwrite_existing_standalone_file() -> None:
    path = hotkey_config_path()
    existing = (
        b'<?xml version="1.0"?><atbcmder_hotkeys version="1.0"><context name="Main">'
        b'<shortcut key="Ctrl+Alt+Shift+F10" command="cm_Edit" /></context></atbcmder_hotkeys>'
    )
    path.write_bytes(existing)
    _write_config(_LEGACY)
    Config()
    assert path.read_bytes() == existing


# --- ZIP import ----------------------------------------------------------------------

def _make_zip(tmp_path: Path, files: dict[str, str]) -> Path:
    zp = tmp_path / "backup.zip"
    with zipfile.ZipFile(zp, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return zp


def test_zip_with_malformed_xml_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Config()
    live = cfg_mod._CONFIG_DIR / "atbcmder_session.xml"
    live.write_text("<SESSION>live</SESSION>", encoding="utf-8")

    restored: list[object] = []
    import atbcmder.core.credential_backup as cb
    monkeypatch.setattr(cb, "merge_credentials", lambda *a, **k: restored.append(a) or (0, 0))

    zp = _make_zip(tmp_path, {
        "atbcmder_session.xml": "<SESSION>new</SESSION>",
        "atbcmder_hotlist.xml": "<HOTLIST><broken>",
        "credentials.json": json.dumps({"encrypted": False, "passwords": {"a": "b"}}),
    })
    with pytest.raises(ValueError):
        cfg.import_all_from_zip(zp, import_credentials=True)
    assert live.read_text(encoding="utf-8") == "<SESSION>live</SESSION>"
    assert not (cfg_mod._CONFIG_DIR / "atbcmder_hotlist.xml").exists()
    assert restored == []


def test_zip_with_bad_credentials_payload_changes_nothing(tmp_path: Path) -> None:
    cfg = Config()
    live = cfg_mod._CONFIG_DIR / "atbcmder_session.xml"
    live.write_text("<SESSION>live</SESSION>", encoding="utf-8")
    zp = _make_zip(tmp_path, {
        "atbcmder_session.xml": "<SESSION>new</SESSION>",
        "credentials.json": "{not json",
    })
    with pytest.raises(ValueError):
        cfg.import_all_from_zip(zp, import_credentials=True)
    assert live.read_text(encoding="utf-8") == "<SESSION>live</SESSION>"
