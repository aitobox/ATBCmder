"""Regression tests for Batch 7 core hygiene, ruff security rules, and P2 fixes."""

from __future__ import annotations

import os
import plistlib
import shlex
import stat
import sys
import types
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from atbcmder.core.config import Config
from atbcmder.core.hotkeys import HotkeyManager
from atbcmder.platform import macos, macos_xattr, terminal
from atbcmder.platform.macos_sandbox import SandboxBookmarkManager
from atbcmder.scripting.script_manager import ScriptManager


def test_p2_14_import_all_from_zip_creates_missing_config_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P2-14: import_all_from_zip() creates _CONFIG_DIR if it does not exist yet."""
    missing_dir = tmp_path / "fresh_prefs" / "atbcmder"
    assert not missing_dir.exists()

    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", missing_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", missing_dir / "atbcmder.xml")

    zip_path = tmp_path / "backup.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("atbcmder.xml", '<CONFIG><window><width Value="1440" /></window></CONFIG>')

    cfg = Config()
    cfg.import_all_from_zip(zip_path, import_credentials=False)

    assert missing_dir.is_dir()
    assert (missing_dir / "atbcmder.xml").exists()
    assert cfg.get("window", "width") == 1440


def test_p2_41_build_mdfind_query_escapes_backslashes_and_quotes() -> None:
    """P2-41: build_mdfind_query() escapes backslashes and double quotes."""
    query = macos.build_mdfind_query(
        pattern='a\\b"c',
        content_text='hello "world" \\ test',
    )
    assert 'kMDItemDisplayName == "*a\\\\b\\"c*"c' in query
    assert 'kMDItemTextContent == "*hello \\"world\\" \\\\ test*"c' in query


def test_p2_42_relaunch_app_uses_shlex_quote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P2-42: relaunch_app() quotes bundle path, executable, and argv via shlex.quote."""
    popen_calls: list[list[str]] = []

    def fake_popen(cmd: list[str], **kwargs: object) -> MagicMock:
        popen_calls.append(cmd)
        return MagicMock()

    monkeypatch.setattr("subprocess.Popen", fake_popen)

    fake_app = MagicMock()
    with monkeypatch.context() as mp:
        mp.setattr("PySide6.QtWidgets.QApplication.instance", lambda: fake_app)

        # Case 1: packaged .app bundle with spaces and single quote in path
        bundle_dir = tmp_path / "ATB's $(id) App.app"
        bundle_dir.mkdir()
        mp.setattr(
            "atbcmder.platform.macos_drag_grant.get_app_bundle_path", lambda: bundle_dir
        )
        mp.setattr(sys, "platform", "darwin")
        with pytest.raises(SystemExit):
            macos.relaunch_app()

        assert len(popen_calls) == 1
        assert popen_calls[0][:2] == ["/bin/sh", "-c"]
        assert f"/usr/bin/open -n {shlex.quote(str(bundle_dir))}" in popen_calls[0][2]

        # Case 2: non-bundle fallback with unsafe chars in executable & argv
        popen_calls.clear()
        mp.setattr("atbcmder.platform.macos_drag_grant.get_app_bundle_path", lambda: None)
        mp.setattr(sys, "executable", "/tmp/py'thon $(whoami)")
        mp.setattr(sys, "argv", ["main.py", "--dir=/tmp/a'b;rm -rf /"])
        with pytest.raises(SystemExit):
            macos.relaunch_app()

        assert len(popen_calls) == 1
        expected_exec = shlex.quote("/tmp/py'thon $(whoami)")
        expected_arg0 = shlex.quote("main.py")
        expected_arg1 = shlex.quote("--dir=/tmp/a'b;rm -rf /")
        assert f"exec {expected_exec} {expected_arg0} {expected_arg1}" in popen_calls[0][2]


def test_p2_45_sandbox_bookmark_save_uses_atomic_write_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P2-45: SandboxBookmarkManager._save() serializes with plistlib.dumps + atomic_write_bytes."""
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    mgr = SandboxBookmarkManager()
    mgr._bookmarks_file = tmp_path / "nested" / "sandbox_bookmarks.plist"
    mgr._bookmarks = {"/Users/demo/Docs": b"bookmark-bytes"}

    recorded: list[tuple[Path, bytes]] = []
    from atbcmder.utils import atomic_write as atomic_write_mod

    orig_atomic = atomic_write_mod.atomic_write_bytes

    def spy_atomic(path: Path | str, data: bytes) -> None:
        recorded.append((Path(path), data))
        orig_atomic(path, data)

    monkeypatch.setattr(atomic_write_mod, "atomic_write_bytes", spy_atomic)

    mgr._save()

    assert len(recorded) == 1
    assert recorded[0][0] == mgr._bookmarks_file
    parsed = plistlib.loads(mgr._bookmarks_file.read_bytes())
    assert parsed == {"/Users/demo/Docs": b"bookmark-bytes"}


def test_p2_46_clear_xattrs_passes_symlink_true(monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-46: clear_xattrs() passes symlink=True to _xattr.removexattr()."""
    removed_calls: list[tuple[str, str, bool]] = []

    fake_xattr = types.SimpleNamespace(
        listxattr=lambda path, symlink=False: ["com.apple.quarantine"] if symlink else [],
        removexattr=lambda path, name, symlink=False: removed_calls.append((path, name, symlink)),
    )
    monkeypatch.setattr(macos_xattr, "_HAS_XATTR", True)
    monkeypatch.setattr(macos_xattr, "_xattr", fake_xattr)

    macos_xattr.clear_xattrs("/tmp/dangling-link")

    assert removed_calls == [("/tmp/dangling-link", "com.apple.quarantine", True)]


def test_p2_49_script_manager_create_script_validation_and_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P2-49: create_script() rejects traversal/invalid names and inserts ScriptInfo into _scripts."""
    monkeypatch.setattr("atbcmder.scripting.script_manager.config_directory", lambda: tmp_path)
    mgr = ScriptManager()

    for bad_name in ("", "   ", ".", "..", "../evil", "sub/evil", "sub\\evil", "bad\x00name"):
        assert mgr.create_script(bad_name, "-- nope") is False

    assert not (tmp_path / "evil.lua").exists()

    ok = mgr.create_script("hello_world", "-- @description = Demo script\n-- @author = Tester\n")
    assert ok is True
    assert (mgr.scripts_dir / "hello_world.lua").is_file()

    info = mgr.get_script("hello_world")
    assert info is not None
    assert info.name == "hello_world"
    assert info.description == "Demo script"
    assert info.author == "Tester"


def test_defusedxml_xxe_rejected_in_config_and_hotkeys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S314: XXE DOCTYPE/ENTITY payloads are rejected safely in config and hotkey XML loaders."""
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("TOP_SECRET_VALUE", encoding="utf-8")

    xxe_payload = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "{secret_file.as_uri()}">]>\n'
        "<CONFIG><window><title>&xxe;</title></window></CONFIG>\n"
    )

    # 1. Config._load() treats XXE XML as corrupt: backs up file and falls back to defaults.
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    cfg_file = cfg_dir / "atbcmder.xml"
    cfg_file.write_text(xxe_payload, encoding="utf-8")
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", cfg_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_file)

    cfg = Config()
    cfg.load()
    backups = list(cfg_dir.glob("atbcmder.xml.bak.*"))
    assert len(backups) >= 1

    # 2. Config.import_from() and import_all_from_zip() reject XXE payloads.
    evil_xml = tmp_path / "evil.xml"
    evil_xml.write_text(xxe_payload, encoding="utf-8")
    with pytest.raises(ValueError):
        cfg.import_from(evil_xml)

    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("atbcmder.xml", xxe_payload)
    with pytest.raises(ValueError, match="Invalid XML"):
        cfg.import_all_from_zip(evil_zip, import_credentials=False)

    # 3. HotkeyManager.load_user_hotkeys() rejects XXE and backs up corrupt file.
    hk_xxe = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "{secret_file.as_uri()}">]>\n'
        '<atbcmder_hotkeys><context name="Main">'
        '<shortcut key="F9" command="&xxe;"/>'
        "</context></atbcmder_hotkeys>\n"
    )
    hk_file = cfg_dir / "atbcmder_hotkeys.xml"
    hk_file.write_text(hk_xxe, encoding="utf-8")
    monkeypatch.setattr("atbcmder.core.hotkeys.hotkey_config_path", lambda: hk_file)

    HotkeyManager._reset_instance()
    try:
        hk_mgr = HotkeyManager()
        assert hk_mgr.command_for_key("F9", "Main") != "TOP_SECRET_VALUE"
        assert hk_mgr._save_blocked or list(cfg_dir.glob("atbcmder_hotkeys.xml.bak*"))
    finally:
        HotkeyManager._reset_instance()


def test_terminal_temp_script_permissions_0700(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S103: _open_terminal_macos_tempscript() sets mode 0o700 on generated script."""
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    captured_paths: list[str] = []

    def fake_open(cmd: list[str]) -> bool:
        captured_paths.append(cmd[-1])
        mode = stat.S_IMODE(os.stat(cmd[-1]).st_mode)
        assert mode == 0o700
        return True

    monkeypatch.setattr(terminal, "_run_macos_open", fake_open)

    ok = terminal._open_terminal_macos_tempscript("echo hi", str(tmp_path), "Terminal")
    assert ok is True
    assert len(captured_paths) == 1
