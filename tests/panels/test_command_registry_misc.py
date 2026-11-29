"""Regression tests for issue #129 — unregistered cm_* menu commands and
minor robustness items (command logging, retranslate callback dispatch, VFS
temp cleanup, license mock gating, temp files on failed writes).
"""
from __future__ import annotations

import logging
import os
import re
import sys
from pathlib import Path

import pytest

import atbcmder.core.commands  # noqa: F401  (registers all stubs)
from atbcmder.core.cmd_registry import CommandRegistry, get_registry
from tests._paths import REPO_ROOT
from tests.i18n.pending import TRANSLATION_PENDING

SRC = REPO_ROOT / "src" / "atbcmder"


# --- menu cm_* names vs registry ---------------------------------------------

def _menu_command_ids() -> set[str]:
    # ``_init_menu`` moved to the ``MenusMixin`` module in the issue #130 split.
    text = (SRC / "ui" / "main_window_menus.py").read_text(encoding="utf-8")
    return set(re.findall(r'_add_cmd_action\("(cm_\w+)"', text))


def test_every_menu_command_has_a_core_stub() -> None:
    reg = get_registry()
    ids = _menu_command_ids()
    assert len(ids) > 100  # sanity: the regex really found the menu wiring
    missing = sorted(i for i in ids if not reg.is_registered(i))
    assert missing == []


def test_menu_command_stubs_have_descriptions() -> None:
    reg = get_registry()
    undocumented = sorted(
        i for i in _menu_command_ids()
        if not (reg.get_info(i) and reg.get_info(i).description)
    )
    assert undocumented == []


def test_new_stub_descriptions_are_translated_in_all_locales() -> None:
    reg = get_registry()
    new_ids = [
        "cm_CheckForUpdates", "cm_CloseDuplicateTabs", "cm_CompareContents",
        "cm_ConfigArchivers", "cm_ConfigFolderTabs", "cm_ConfigSavePos",
        "cm_ConfigSaveSettings", "cm_CopyAllTabsToOpposite",
        "cm_CopyFileDetailsToClip", "cm_FileLinker", "cm_FileProperties",
        "cm_FileSpliter", "cm_GrantFilesystemAccess", "cm_HorizontalPanels",
        "cm_LoadSelectionFromClip", "cm_ManageConnections",
        "cm_MarkCurrentNameExt", "cm_OpenDirInNewTab", "cm_ReleaseNotes",
        "cm_RenameTab", "cm_TreeViewBoth", "cm_TreeViewSplit",
        "cm_UnmarkCurrentExtension", "cm_UnmarkCurrentNameExt",
        "cm_VisKeyButtons", "cm_VisSemanticCommand", "cm_VisitHomePage",
    ]
    descs = {reg.get_info(i).description for i in new_ids}
    locale_dir = SRC / "locale"
    gaps: list[str] = []
    for po in sorted(locale_dir.glob("*/LC_MESSAGES/atbcmder.po")):
        if po.parent.parent.name in TRANSLATION_PENDING:
            continue
        text = po.read_text(encoding="utf-8")
        for d in descs:
            m = re.search(r'^msgid "%s"\nmsgstr "(.*)"$' % re.escape(d), text, re.M)
            if not m or not m.group(1):
                gaps.append(f"{po.parent.parent.name}: {d}")
    assert gaps == []


def test_hotkey_page_names_resolve_for_main_commands() -> None:
    reg = get_registry()
    for name in ("cm_CompareContents", "cm_UnmarkCurrentExtension"):
        assert reg.is_registered(name)


# --- execute() logging ---------------------------------------------------------

def test_execute_unknown_command_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    reg = CommandRegistry()
    with caplog.at_level(logging.WARNING, logger="atbcmder.core.cmd_registry"):
        assert reg.execute("cm_DoesNotExist") is None
    assert "cm_DoesNotExist" in caplog.text


def test_execute_unbound_stub_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    reg = CommandRegistry()
    reg.register_stub("cm_Placeholder", description="Placeholder")
    with caplog.at_level(logging.WARNING, logger="atbcmder.core.cmd_registry"):
        assert reg.execute("cm_Placeholder") is None
    assert "cm_Placeholder" in caplog.text


def test_execute_bound_command_runs_without_warning(caplog: pytest.LogCaptureFixture) -> None:
    reg = CommandRegistry()
    reg.register("cm_Ok", lambda: 42)
    with caplog.at_level(logging.WARNING, logger="atbcmder.core.cmd_registry"):
        assert reg.execute("cm_Ok") == 42
    assert caplog.text == ""


# --- retranslate callback dispatch ---------------------------------------------

def test_accepts_language_arg_detection() -> None:
    from atbcmder.core.i18n import _accepts_language_arg

    def no_args() -> None: ...
    def one_arg(lang: str) -> None: ...
    def var_args(*args: object) -> None: ...
    def kw_default(lang: str = "en") -> None: ...

    class Widget:
        def retranslate_ui(self) -> None: ...

    assert _accepts_language_arg(no_args) is False
    assert _accepts_language_arg(Widget().retranslate_ui) is False
    assert _accepts_language_arg(one_arg) is True
    assert _accepts_language_arg(var_args) is True
    assert _accepts_language_arg(kw_default) is True


def test_typeerror_inside_callback_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core import i18n

    calls: list[tuple] = []

    def buggy(lang: str = "") -> None:
        calls.append((lang,))
        raise TypeError("real bug inside the callback")

    monkeypatch.setattr(i18n, "_subscribers", [buggy])
    monkeypatch.setattr(i18n, "_current_language", "__none__")
    monkeypatch.setattr(i18n, "_apply_language", lambda lang: lang)
    i18n.set_language("de")
    assert calls == [("de",)]  # called exactly once, never again with no args


def test_zero_arg_callback_still_called(monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core import i18n

    calls: list[str] = []
    monkeypatch.setattr(i18n, "_subscribers", [lambda: calls.append("x")])
    monkeypatch.setattr(i18n, "_current_language", "__none__")
    monkeypatch.setattr(i18n, "_apply_language", lambda lang: lang)
    i18n.set_language("fr")
    assert calls == ["x"]


# --- VFS temp dir purge ----------------------------------------------------------

@pytest.fixture
def vfs_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from atbcmder.core import vfs_temp
    root = tmp_path / "atbcmder-vfs"
    monkeypatch.setattr(vfs_temp, "vfs_temp_root", lambda: root)
    return root


def test_vfs_temp_dir_is_per_process(vfs_root: Path) -> None:
    from atbcmder.core.vfs_temp import vfs_temp_dir
    d = vfs_temp_dir()
    assert d == vfs_root / str(os.getpid())
    assert d.is_dir()


def test_purge_removes_only_dead_process_dirs(vfs_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core import vfs_temp

    own = vfs_temp.vfs_temp_dir()
    (own / "keep.txt").write_text("x")
    alive = vfs_root / "111111"
    dead = vfs_root / "222222"
    for d in (alive, dead):
        d.mkdir(parents=True)
        (d / "file.bin").write_bytes(b"data")
    stray = vfs_root / "not-a-pid"
    stray.mkdir()

    monkeypatch.setattr(vfs_temp.psutil, "pid_exists", lambda pid: pid == 111111)
    assert vfs_temp.purge_stale_vfs_temp_dirs() == 1
    assert not dead.exists()
    assert alive.exists() and own.exists() and stray.exists()
    assert (own / "keep.txt").exists()


def test_vfs_temp_dir_falls_back_when_planted_as_symlink(vfs_root: Path, tmp_path: Path) -> None:
    from atbcmder.core import vfs_temp
    elsewhere = tmp_path / "attacker"
    elsewhere.mkdir()
    vfs_root.mkdir()
    (vfs_root / str(os.getpid())).symlink_to(elsewhere, target_is_directory=True)
    d = vfs_temp.vfs_temp_dir()
    assert d.resolve() != elsewhere.resolve()
    assert d.is_dir() and not d.is_symlink()


def test_purge_skips_symlinked_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core import vfs_temp
    real = tmp_path / "real"
    (real / "222222").mkdir(parents=True)
    link = tmp_path / "atbcmder-vfs"
    link.symlink_to(real, target_is_directory=True)
    monkeypatch.setattr(vfs_temp, "vfs_temp_root", lambda: link)
    monkeypatch.setattr(vfs_temp.psutil, "pid_exists", lambda pid: False)
    assert vfs_temp.purge_stale_vfs_temp_dirs() == 0
    assert (real / "222222").exists()


def test_purge_without_root_is_noop(vfs_root: Path) -> None:
    from atbcmder.core.vfs_temp import purge_stale_vfs_temp_dirs
    assert purge_stale_vfs_temp_dirs() == 0


def test_download_vfs_temp_uses_process_dir() -> None:
    text = (SRC / "ui" / "main_window.py").read_text(encoding="utf-8")
    body = text.split("def _download_vfs_temp", 1)[1].split("\n    def ", 1)[0]
    assert "dir=vfs_temp_dir()" in body


def test_main_purges_stale_vfs_temp_on_start() -> None:
    text = (SRC / "main.py").read_text(encoding="utf-8")
    assert "purge_stale_vfs_temp_dirs()" in text


# --- license mock gating ---------------------------------------------------------

def test_license_mock_honored_in_dev_build(monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core.license_service import LicenseService, LicenseState
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    svc = LicenseService(dylib_path="/nonexistent/libatblicense.dylib")
    svc._lib = None
    assert svc.check() == LicenseState.TRIAL_EXPIRED


def test_license_mock_ignored_in_frozen_build(monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core.license_service import LicenseService, LicenseState
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    svc = LicenseService(dylib_path="/nonexistent/libatblicense.dylib")
    svc._lib = None
    assert svc.check() != LicenseState.LICENSED


# --- temp files on failed writes -------------------------------------------------

def test_write_xml_removes_temp_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core import config as config_mod

    target = tmp_path / "atbcmder.xml"

    def boom(src: object, dst: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(config_mod.os, "replace", boom)
    with pytest.raises(OSError):
        config_mod.Config.write_xml(target, {"a": "1"}, with_meta=False)
    assert list(tmp_path.iterdir()) == []


def test_editor_save_removes_temp_on_non_oserror(tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.ui.editor import window as editor_window

    target = tmp_path / "note.txt"
    target.write_text("old", encoding="utf-8")
    ed = editor_window.EditorWindow(str(target))
    qtbot.addWidget(ed)
    ed.code_editor.setPlainText("new content")

    def boom(src: object, dst: object) -> None:
        raise RuntimeError("unexpected")

    monkeypatch.setattr(editor_window.os, "replace", boom)
    with pytest.raises(RuntimeError):
        ed.save_file(str(target))
    leftovers = [p.name for p in tmp_path.iterdir() if p.name.startswith(".tmp_atb_edit_")]
    assert leftovers == []
    assert target.read_text(encoding="utf-8") == "old"
