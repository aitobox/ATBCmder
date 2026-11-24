"""Regression tests (xfail) for selected confirmed P1 findings across core, i18n, UI, VFS, and worker (2026-11-23)."""
from __future__ import annotations

import gettext
import os
from pathlib import Path

import polib
import pytest
from PySide6.QtWidgets import QInputDialog

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.differ import detect_file_attributes
from atbcmder.core.macros import expand_macros
from atbcmder.core.media_helpers import PlaybackHistoryManager
from atbcmder.core.trash import TrashTarget, TrashWorker
from atbcmder.ui.dialogs import OverwriteDialog
from atbcmder.ui.multi_rename import MultiRenameDialog
from atbcmder.vfs.connection_manager import ConnectionConfig
from atbcmder.worker.io_engine import ProcessIOEngine


@pytest.mark.xfail(strict=True, reason="P1-07: detect_file_attributes classifies UTF-16 text with BOM as binary due to NUL bytes")
def test_p1_07_detect_file_attributes_utf16_not_binary(tmp_path: Path) -> None:
    f = tmp_path / "readme_utf16.txt"
    f.write_bytes("Hello ATBCmder\n".encode("utf-16"))
    is_binary, encoding, _ = detect_file_attributes(str(f))
    assert encoding.startswith("utf-16")
    assert is_binary is False


@pytest.mark.xfail(strict=True, reason="P1-15: expand_macros replaces sequentially so %t inside active_panel_path is re-expanded")
def test_p1_15_expand_macros_single_pass(tmp_path: Path) -> None:
    out = expand_macros("%p -> %t", "/tmp/dir_%t_name", "/other/dest", "a.txt")
    assert out == "/tmp/dir_%t_name -> /other/dest"


@pytest.mark.xfail(strict=True, reason="P1-17: PlaybackHistoryManager reads non-existent cfg.config_dir and falls back to ~/.atbcmder")
def test_p1_17_playback_history_uses_configured_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_dir = tmp_path / "custom_cfg"
    cfg_dir.mkdir()
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))
    mgr = PlaybackHistoryManager()
    assert Path(mgr.history_file).parent == cfg_dir


@pytest.mark.xfail(strict=True, reason="P1-28: TrashWorker marks symlinks as changed because stat.S_IFLNK is not in (S_IFREG, S_IFDIR)")
def test_p1_28_trash_worker_accepts_symbolic_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "real.txt"
    target.write_text("hi", encoding="utf-8")
    link = tmp_path / "alias.txt"
    link.symlink_to(target)

    trashed: list[str] = []
    monkeypatch.setattr("send2trash.send2trash", lambda p: trashed.append(p))
    worker = TrashWorker(TrashTarget.capture(str(link)))
    worker.run()
    assert not worker.changed
    assert worker.result.success and trashed == [str(link)]


@pytest.mark.xfail(strict=True, reason="P1-30: da, pt, pt_BR shipped .mo files are stale vs .po (missing trailing quote)")
@pytest.mark.parametrize("locale", ["da", "pt", "pt_BR"])
def test_p1_30_shipped_mo_matches_po_entries(locale: str) -> None:
    root = Path(__file__).resolve().parents[3] / "src" / "atbcmder" / "locale" / locale / "LC_MESSAGES"
    po = polib.pofile(str(root / "atbcmder.po"))
    po_map = {
        (f"{e.msgctxt}\x04{e.msgid}" if e.msgctxt else e.msgid): e.msgstr
        for e in po
        if not e.obsolete and e.translated() and e.msgid and not e.msgid_plural
    }
    with open(root / "atbcmder.mo", "rb") as fh:
        mo_cat = gettext.GNUTranslations(fh)._catalog
    for msgid, msgstr in po_map.items():
        assert mo_cat.get(msgid) == msgstr


@pytest.mark.xfail(strict=True, reason="P1-79: cm_FlatViewSel has Ctrl+Shift+B default shortcut and implemented status, yet handler is pass")
def test_p1_79_cm_flat_view_sel_is_not_silent_noop(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atbcmder.core.session_manager import SessionManager
    from atbcmder.ui.main_window import MainWindow

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    monkeypatch.setattr(SessionManager, "load", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_check_for_updates_on_startup", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_update_global_hotkey_status", lambda *a, **kw: None)

    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "inside.txt").write_text("x", encoding="utf-8")

    win = MainWindow()
    qtbot.addWidget(win)
    win.left_panel.current_model().navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not win.left_panel.current_model().is_loading)
    win.left_panel.current_model().toggle_selection(1)

    info = win.command_registry.get_info("cm_FlatViewSel")
    assert info is not None and info.status == "implemented"
    win.command_registry.execute("cm_FlatViewSel")
    is_flat = win.left_panel.current_model().is_flat_view
    for panel in (win.left_panel, win.right_panel):
        for tab in panel.tabs:
            tab.model.shutdown()
    if hasattr(win, "_atbsys_bridge"):
        win._atbsys_bridge.stop_status_watch()
    win.close()
    assert is_flat is True


@pytest.mark.xfail(strict=True, reason="P1-43: Cancelling QInputDialog on OverwriteDialog Rename resolves as auto-rename instead of returning/cancelling")
def test_p1_43_overwrite_dialog_cancel_rename_does_not_auto_rename(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = tmp_path / "a.txt"
    d = tmp_path / "b.txt"
    s.write_text("1")
    d.write_text("2")
    dlg = OverwriteDialog(str(s), str(d))
    qtbot.addWidget(dlg)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("", False))
    dlg._resolve("rename_copied")
    assert dlg.resolution != "rename_copied"


@pytest.mark.xfail(strict=True, reason="P1-82: MultiRenameDialog case-insensitive plain replace passes unescaped backslash to re.sub")
def test_p1_82_multi_rename_case_insensitive_backslash_replacement(
    qtbot, tmp_path: Path
) -> None:
    f = tmp_path / "Alpha.txt"
    f.write_text("1")
    dlg = MultiRenameDialog([str(f)])
    qtbot.addWidget(dlg)
    dlg.find_edit.setText("alpha")
    dlg.replace_edit.setText("\\1")
    dlg.chk_regex.setChecked(False)
    dlg.chk_case.setChecked(False)
    dlg.update_preview()
    assert dlg.table.item(0, 1).text() == "\\1.txt"


@pytest.mark.xfail(strict=True, reason="P1-145: ConnectionConfig.uri injects 'anonymous@' for non-FTP protocols like sftp/webdav")
def test_p1_145_connection_config_uri_no_anonymous_for_sftp() -> None:
    cfg = ConnectionConfig(name="srv", scheme="sftp", host="example.com", remote_path="/data")
    assert "anonymous@" not in cfg.uri


@pytest.mark.xfail(strict=True, reason="P1-156: ProcessIOEngine._remove_file silently ignores unlink OSError on move")
def test_p1_156_io_engine_move_reports_source_unlink_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"data")
    engine = ProcessIOEngine()
    monkeypatch.setattr(os, "rename", lambda *a, **kw: (_ for _ in ()).throw(OSError("EXDEV")))
    monkeypatch.setattr(os, "unlink", lambda *a, **kw: (_ for _ in ()).throw(PermissionError("locked")))
    ok, _ = engine.transfer_single(str(src), str(dst), is_move=True, options=CopyOptions())
    assert not ok or len(engine.errors) > 0


@pytest.mark.xfail(strict=True, reason="P1-157: ProcessIOEngine ignores CopyOptions.verify checksum verification")
def test_p1_157_io_engine_verifies_checksum_when_verify_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"hello verify")
    engine = ProcessIOEngine()
    called = False

    def _spy_verify(*a, **kw):
        nonlocal called
        called = True
        return True

    monkeypatch.setattr("atbcmder.core.verify_worker.verify_file_pair", _spy_verify, raising=False)
    opts = CopyOptions(verify=True, conflict_file=ConflictMode.OVERWRITE)
    engine.copy_file(str(src), str(dst), opts, is_move=False)
    assert called
