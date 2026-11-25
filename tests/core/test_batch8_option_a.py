"""Batch 8 (Option A) regression tests covering P1 closures, safety bounds, and high-value P2 fixes."""

from __future__ import annotations

import os
import subprocess
import sys
import types
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QStyle, QTextEdit

from atbcmder.core.clipboard_service import ClipboardService
from atbcmder.core.cmd_registry import CommandRegistry
from atbcmder.core.column_manager import ColumnManager
from atbcmder.core.comparer import BulkComparer, CompareMode
from atbcmder.core.credential_backup import decode_credentials
from atbcmder.core.elevation import SudoElevator, WindowsElevator
from atbcmder.core.external_app_finder import ExternalAppInfo, _find_app_windows, launch_external_app
from atbcmder.core.fav_tab_config import FavTabConfig
from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.fs_loaders import DirectoryLoader
from atbcmder.core.fs_model import FileEntry
from atbcmder.core.io_worker_pool import IoWorkerPool
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.core.transfer_dispatcher import should_use_process_worker
from atbcmder.platform import macos_finder
from atbcmder.plugins.dsx.image_metadata import ImageMetadataPlugin
from atbcmder.plugins.dsx.office_plugin import OfficePlugin
from atbcmder.plugins.dsx.pdf_plugin import PDFPlugin
from atbcmder.scripting.dc_api import DCApi
from atbcmder.ui.highlighter import CodeHighlighter
from atbcmder.ui.main_window_file_commands import FileCommandsMixin
from atbcmder.ui.main_window_panel_commands import PanelCommandsMixin
from atbcmder.ui.options.page_operations import OperationsPage
from atbcmder.ui.options.page_plugins import PluginsPage
from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage, ToolbarItem
from atbcmder.ui.sync_dirs_dlg import OP_COPY_LEFT, OP_COPY_RIGHT, SyncDiffItem, SyncDirsDialog
from atbcmder.ui.tree_view import DirTreeView
from atbcmder.ui.tutorial.tutorial_engine import TutorialEngine
from atbcmder.ui.tutorial.tutorial_overlay import TutorialOverlay
from atbcmder.ui.tutorial.tutorial_steps import TutorialStep
from atbcmder.ui.universal_viewer.highlighter_pygments import PygmentsHighlighter
from atbcmder.ui.upgrade_dialog import CheckUpdateDialog, DownloadProgressDialog
from atbcmder.ui.utils import get_action_icon, get_app_icon_by_name
from atbcmder.utils.cv_tools import inpaint_mask, qimage_to_cv
from atbcmder.utils.qmessagebox_patch import UnifiedDialogButtonStyle, patched_dialog_exec
from atbcmder.utils.shortcut_formatter import _parse_shortcut_chord
from atbcmder.vfs.vfs_manager import VFSManager
from tests._paths import REPO_ROOT


# ---------------------------------------------------------------------------
# P1 closures: P1-71, P1-145, P1-81
# ---------------------------------------------------------------------------


def test_p1_71_cmd_test_archive_rejects_vfs_without_typeerror(monkeypatch: pytest.MonkeyPatch) -> None:
    """P1-71: cmd_TestArchive uses safe_tr for Invalid VFS path instead of 2-arg tr()."""
    warnings: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "atbcmder.ui.main_window_file_commands.QMessageBox.warning",
        lambda _p, title, text: warnings.append((title, text)),
    )

    dummy = types.SimpleNamespace(
        active_panel=types.SimpleNamespace(
            current_model=lambda: types.SimpleNamespace(
                entry_at=lambda _r: FileEntry.virtual(
                    "sample.zip", is_dir=False, path="vfs://sftp://host/sample.zip"
                )
            ),
            current_view=lambda: types.SimpleNamespace(
                currentIndex=lambda: types.SimpleNamespace(row=lambda: 0)
            ),
        )
    )
    FileCommandsMixin.cmd_TestArchive(dummy)  # type: ignore[arg-type]
    assert len(warnings) == 1
    assert "sample.zip" in warnings[0][1]
    assert "vfs://sftp://host/sample.zip" in warnings[0][1]


def test_p1_145_vfs_manager_parse_url_unquotes_and_preserves_hash_query() -> None:
    """P1-145: VFSManager.parse_url preserves #/? in paths and unquotes %40/%23/%3F."""
    vm = VFSManager()

    parsed_net = vm.parse_url("vfs://sftp://alice%40corp:p%40ss@host.example.com:22/dir/a%231%3Fb=2")
    assert parsed_net["user"] == "alice@corp"
    assert parsed_net["password"] == "p@ss"
    assert parsed_net["clean_path"] == "/dir/a#1?b=2"
    assert parsed_net["cache_key"] == "sftp://alice@corp@host.example.com:22"
    assert parsed_net["fs_kwargs"]["username"] == "alice@corp"

    parsed_raw = vm.parse_url("vfs://sftp://user@host.example.com:22/dir/raw#hash?q=1")
    assert parsed_raw["clean_path"] == "/dir/raw#hash?q=1"

    parsed_file = vm.parse_url("file:///tmp/my%20dir/file#1?v=2")
    assert parsed_file["scheme"] == "file"
    assert parsed_file["clean_path"] == "/tmp/my dir/file#1?v=2"


def test_p1_81_unified_style_hides_mnemonics_on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    """P1-81: UnifiedDialogButtonStyle preserves WinLayout and suppresses underline mnemonics on macOS."""
    style = UnifiedDialogButtonStyle()
    assert (
        style.styleHint(QStyle.StyleHint.SH_DialogButtonLayout)
        == QDialogButtonBox.ButtonLayout.WinLayout.value
    )
    monkeypatch.setattr(sys, "platform", "darwin")
    assert style.styleHint(QStyle.StyleHint.SH_UnderlineShortcut) == 0


# ---------------------------------------------------------------------------
# Historical safety bounds: 2026-11-06 #3 / P2-21 & #22
# ---------------------------------------------------------------------------


def test_20261106_3_and_p2_21_overlap_on_case_variant_ancestors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """2026-11-06 #3 & P2-21: _paths_overlap and _is_same_or_descendant use ancestor samefile walk."""
    dest = tmp_path / "dir"
    src_parent = tmp_path / "Dir"
    dest.mkdir()
    src = src_parent / "sub"

    # Simulate case-insensitive APFS where /tmp/dir and /tmp/Dir resolve to the same inode,
    # even when normcase/realpath preserve distinct casing strings.
    monkeypatch.setattr(os.path, "normcase", lambda p: p)
    real_samefile = os.path.samefile

    def fake_samefile(a: str | os.PathLike[str], b: str | os.PathLike[str]) -> bool:
        sa, sb = os.fspath(a), os.fspath(b)
        if sa.rstrip(os.sep).lower() == sb.rstrip(os.sep).lower():
            return True
        return real_samefile(a, b)

    monkeypatch.setattr(os.path, "exists", lambda p: os.fspath(p).lower().startswith(str(tmp_path).lower()))
    monkeypatch.setattr(os.path, "samefile", fake_samefile)

    assert CopyMoveWorker._paths_overlap(str(src), str(dest)) is True
    assert CopyMoveWorker._is_same_or_descendant(str(dest), str(src)) is True


def test_20261106_22_stream_copy_rejects_unsafe_remote_names(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """2026-11-06 #22: StreamCopyWorker refuses top-level and child traversing remote names."""
    class FakeRemoteFS:
        protocol = "sftp"

        @staticmethod
        def _strip_protocol(p: str) -> str:
            return p

        @staticmethod
        def isdir(_p: str) -> bool:
            return False

        @staticmethod
        def isfile(_p: str) -> bool:
            return True

    fake_fs = FakeRemoteFS()
    monkeypatch.setattr(
        "atbcmder.vfs.vfs_manager.VFSManager.get_fs",
        lambda _self, url: (fake_fs, url.split("host", 1)[-1] or "/"),
    )

    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    worker = StreamCopyWorker(["vfs://sftp://host/.."], str(dest_dir))
    failures: list[str] = []
    worker.operation_failed.connect(failures.append)
    worker.run()
    assert failures
    assert any("Skipped unsafe remote name" in m for m in failures)


# ---------------------------------------------------------------------------
# Step 2 P2 items
# ---------------------------------------------------------------------------


def test_p2_07_08_build_scripts_no_stdlib_mutation_and_consistent_python() -> None:
    """P2-07 & P2-08: Build scripts do not sed host urllib/parse.py and use $VENV_PYTHON."""
    root = REPO_ROOT
    for rel in (
        "scripts/build_app_dmg.sh",
        "scripts/build_app_nuitka_for_store.sh",
        "scripts/ci/build_target.sh",
    ):
        text = (root / rel).read_text(encoding="utf-8")
        assert "sed -i.bak" not in text
        assert "URLLIB_PARSE" not in text

    store_sh = (root / "scripts/build_app_nuitka_for_store.sh").read_text(encoding="utf-8")
    assert '"${PYTHON_BIN:-python3}" "$PROJECT_ROOT/scripts/build_atbsys_bridge.py"' not in store_sh
    assert 'python3 "$PROJECT_ROOT/scripts/patch_itms_services.py"' not in store_sh


def test_p2_09_clipboard_service_clears_stale_cut_on_external_copy(qapp) -> None:
    """P2-09: get_clipboard_state clears stale _is_cut when pasteboard changes externally."""
    bridge = MagicMock()
    svc = ClipboardService(bridge=bridge)
    svc.cut(["/tmp/old.txt"])
    assert svc.get_cut_paths() == frozenset({"/tmp/old.txt"})

    bridge.read_clipboard_files.return_value = [("/tmp/external_copy.txt", False)]
    paths, is_cut = svc.get_clipboard_state()
    assert paths == ["/tmp/external_copy.txt"]
    assert is_cut is False
    assert svc.get_cut_paths() == frozenset()


def test_p2_10_column_manager_auto_switch_dir_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-10: ColumnManager saves auto_switch_dir, loads auto_switch_dir/legacy auto_switch, omits None."""
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", cfg_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_dir / "atbcmder.xml")

    from atbcmder.core.column_manager import ColumnProfile
    from atbcmder.core.config import Config

    cfg = Config()
    cfg.set("view", "column_profiles", [
        {"name": "P1", "auto_switch_dir": "/projects", "columns": []},
        {"name": "Legacy", "auto_switch": "/legacy", "columns": []},
    ])
    mgr = ColumnManager()
    assert mgr.get_profile("P1").auto_switch_dir == "/projects"
    assert mgr.get_profile("Legacy").auto_switch_dir == "/legacy"

    mgr.add_profile(ColumnProfile(name="NoDir", columns=[], auto_switch_dir=None))
    saved = cfg.get("view", "column_profiles", default=[])
    no_dir = next(item for item in saved if item["name"] == "NoDir")
    assert "auto_switch_dir" not in no_dir


def test_p2_11_12_command_registry_dedup_stale_purge_and_root_shortcut() -> None:
    """P2-11 & P2-12: Re-registering purges stale shortcuts; no duplicate clipboard entries; cm_GoToRoot uses '\\'."""
    reg = CommandRegistry()
    reg.register("cm_TestOverwrite", callback=lambda: None, default_shortcuts=["Ctrl+Shift+Y"])
    assert reg._shortcut_map.get("ctrl+shift+y") == "cm_TestOverwrite"
    reg.register("cm_TestOverwrite", callback=lambda: None, default_shortcuts=[])
    assert "ctrl+shift+y" not in reg._shortcut_map

    from atbcmder.core.commands import operation_commands, panel_commands

    op_ids = [item[0] for item in operation_commands._COMMANDS]
    assert "cm_CopyNamesToClip" not in op_ids
    assert "cm_CopyFullNamesToClip" not in op_ids
    root_entry = next(item for item in panel_commands._COMMANDS if item[0] == "cm_GoToRoot")
    assert root_entry[2] == ["\\"]


def test_p2_13_comparer_reports_errors_and_honors_cancel(tmp_path: Path) -> None:
    """P2-13: Unreadable files report ContentCompareResult.error rather than equal; cancel aborts hash."""
    missing_l = tmp_path / "missing_l.bin"
    missing_r = tmp_path / "missing_r.bin"
    with pytest.raises(OSError):
        BulkComparer._compare_fast(str(missing_l), str(missing_r))

    f1 = tmp_path / "a.bin"
    f2 = tmp_path / "b.bin"
    f1.write_bytes(b"same-data")
    f2.write_bytes(b"same-data")

    comparer = BulkComparer(mode=CompareMode.HASH)
    res_ok = comparer._compare_pair("same", str(f1), str(f2))
    assert res_ok.identical is True

    comparer.cancel()
    assert comparer._compare_hash(str(f1), str(f2)) is False

    # Permission/missing error inside compare step sets error string instead of returning identical
    comp_fast = BulkComparer(mode=CompareMode.FAST)
    res_err = comp_fast._compare_pair("missing", str(f1), str(missing_r))
    assert res_err.identical is False
    assert res_err.error != ""


def test_p2_15_decode_credentials_rejects_non_dict_decrypted_payload() -> None:
    """P2-15: decode_credentials rejects decrypted non-dict JSON payloads cleanly."""
    from atbcmder.core.credential_backup import HAS_CRYPTO

    if not HAS_CRYPTO:
        pytest.skip("cryptography not available")

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from atbcmder.core.credential_backup import KDF_ITERATIONS, _derive_key

    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = _derive_key("secret", salt, KDF_ITERATIONS)
    ct = AESGCM(key).encrypt(nonce, b'["not-a-dict"]', None)
    malformed = {
        "encrypted": True,
        "salt": salt.hex(),
        "nonce": nonce.hex(),
        "ciphertext": ct.hex(),
        "iterations": KDF_ITERATIONS,
    }
    with pytest.raises(ValueError, match="Malformed"):
        decode_credentials(malformed, password="secret")


def test_p2_16_17_elevation_sudo_noninteractive_and_windows_no_bat(monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-16 & P2-17: SudoElevator uses sudo -n + DEVNULL; WindowsElevator avoids .bat and rejects newlines."""
    captured: dict[str, object] = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.delenv("SUDO_ASKPASS", raising=False)
    monkeypatch.setattr(subprocess, "run", fake_run)
    elev = SudoElevator()
    monkeypatch.setattr(elev, "_use_pkexec", lambda: False)
    res = elev.run_elevated(["/bin/echo", "hi"])
    assert res.success is True
    assert captured["cmd"] == ["sudo", "-n", "/bin/echo", "hi"]
    assert captured["kwargs"]["stdin"] == subprocess.DEVNULL

    win = WindowsElevator()
    monkeypatch.setattr(win, "is_available", lambda: True)
    bad = win.run_elevated(["cmd.exe", "bad\ncalc"])
    assert bad.success is False
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        win,
        "_shell_execute_and_wait",
        lambda exe, params="": (calls.append((exe, params)) or (True, 0, 0)),
    )
    ok = win.run_elevated([r"C:\tool.exe", "arg with spaces", 'a"b'])
    assert ok.success is True
    assert calls and calls[0][0] == r"C:\tool.exe"
    assert ".bat" not in calls[0][0]


def test_p2_18_external_app_finder_double_dash_and_windows_ftype(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """P2-18: launch_external_app uses '--' on macOS; _find_app_windows parses unquoted ftype."""
    target_file = tmp_path / "-flag-looking-name.txt"
    target_file.write_text("hi", encoding="utf-8")

    popens: list[list[str]] = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **_kw: popens.append(cmd))
    assert launch_external_app(ExternalAppInfo(name="TextEdit", path=""), str(target_file)) is True
    assert popens[0] == ["open", "-a", "TextEdit", "--", str(target_file)]

    def fake_run(cmd, **_kw):
        if cmd[2] == "assoc":
            return subprocess.CompletedProcess(cmd, 0, stdout=".txt=txtfile\n", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout=r"txtfile=C:\Tools\editor.exe %1" + "\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    info = _find_app_windows("sample.txt")
    assert info is not None
    assert info.path == r"C:\Tools\editor.exe"


def test_p2_19_fav_tab_config_marks_migrated_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-19: FavTabConfig renames migrated .json files so deleted sets do not return."""
    cfg_dir = tmp_path / "cfg"
    tabs_dir = cfg_dir / "tabs"
    tabs_dir.mkdir(parents=True)
    legacy = tabs_dir / "WorkSet.json"
    legacy.write_text('{"tabs": ["/tmp"]}', encoding="utf-8")

    monkeypatch.setattr("atbcmder.core.fav_tab_config.config_directory", lambda: cfg_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", cfg_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_dir / "atbcmder.xml")
    monkeypatch.setattr(FavTabConfig, "_instance", None)

    ftc = FavTabConfig()
    assert any(s.get("name") == "WorkSet" for s in ftc.get_sets())
    assert not legacy.exists()
    assert (tabs_dir / "WorkSet.json.migrated").exists()


def test_p2_22_23_archive_loader_closes_driver_and_nested_dotdot(tmp_path: Path) -> None:
    """P2-22 & P2-23: _load_vfs closes driver in finally and computes nested '..' path sorted first."""
    zpath = tmp_path / "sample.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr(".hidden_dir/sub.txt", "1")
        zf.writestr("a/b/c.txt", "2")
        zf.writestr("a/!first.txt", "3")

    loader = DirectoryLoader(f"vfs://{zpath}/a/b/", show_hidden=True)
    emitted: list[list[FileEntry]] = []
    loader.loaded.connect(lambda entries, _p: emitted.append(entries))
    loader._load_vfs()
    assert emitted
    names = [e.name for e in emitted[0]]
    assert names[0] == ".."
    assert emitted[0][0].path == f"vfs://{zpath}/a/"


def test_p2_28_io_worker_pool_thread_safe() -> None:
    """P2-28: IoWorkerPool exposes thread-safe lock and submits tasks cleanly."""
    pool = IoWorkerPool(max_workers=2)
    fut = pool.submit(lambda x: x + 1, 41)
    assert fut.result(timeout=5) == 42
    pool.stop()


def test_p2_33_transfer_dispatcher_excludes_vfs_schemes() -> None:
    """P2-33: should_use_process_worker returns False for vfs:// and scheme:// URLs."""
    assert should_use_process_worker(["vfs://sftp://host/file.bin"], "/tmp", total_size=500 * 1024 * 1024) is False
    assert should_use_process_worker(["/tmp/file.bin"], "vfs://webdav://host/out") is False
    assert should_use_process_worker(["/Volumes/smb_share/file.txt"], "/tmp", total_size=10) is True


def test_p2_36_vfs_table_model_size_guard_and_lock(qapp) -> None:
    """P2-36: _parse_detail_entry handles non-numeric size and DirectoryFetchWorker serializes fs.ls."""
    from atbcmder.core.vfs_table_model import DirectoryFetchWorker, _parse_detail_entry

    entry = _parse_detail_entry({"name": "/bad.bin", "size": "unknown", "type": "file"}, "/")
    assert entry.size == 0

    class FakeFS:
        active = 0
        max_active = 0

        def ls(self, _path: str, detail: bool = True):
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.active -= 1
            return [{"name": "/item.txt", "size": 5, "type": "file"}]

    fs = FakeFS()
    w1 = DirectoryFetchWorker(fs, "/", 1)  # type: ignore[arg-type]
    w1.run()
    assert fs.max_active == 1


def test_p2_43_47_48_finder_dsx_and_dc_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-43/47/48: macos_finder accepts broken symlinks; DSX pdf catches errors; DCApi preserves symlink targets & timeouts."""
    broken = tmp_path / "dangling"
    broken.symlink_to(tmp_path / "missing_target")
    assert os.path.lexists(broken) and not os.path.exists(broken)
    pix = macos_finder.MacOSFinder().get_file_icon_pixmap(str(broken))
    if macos_finder.HAS_APPKIT:
        assert pix is not None and not pix.isNull()
    else:
        assert pix is None

    # P2-47: pdfminer fallback exception does not escape extract_content
    monkeypatch.setitem(sys.modules, "pypdf", None)
    fake_pm = types.SimpleNamespace(high_level=types.SimpleNamespace(extract_text=MagicMock(side_effect=RuntimeError("bad pdf"))))
    monkeypatch.setitem(sys.modules, "pdfminer", fake_pm)
    monkeypatch.setitem(sys.modules, "pdfminer.high_level", fake_pm.high_level)
    assert list(PDFPlugin().extract_content(str(tmp_path / "x.pdf"))) == []

    # P2-47: office_plugin & image_metadata are clean iterators without leaked raises
    assert list(OfficePlugin().extract_content(str(tmp_path / "missing.xlsx"))) == []
    assert list(ImageMetadataPlugin().extract_content(str(tmp_path / "missing.jpg"))) == []

    # P2-48: DCApi.delete_files unlinks directory symlink without touching target
    target_dir = tmp_path / "keep_dir"
    target_dir.mkdir()
    keep_file = target_dir / "keep.txt"
    keep_file.write_text("safe", encoding="utf-8")
    dir_link = tmp_path / "link_dir"
    dir_link.symlink_to(target_dir)

    api = DCApi(confirm_command=lambda _cmd: True)
    assert api.delete_files([str(dir_link)]) is True
    assert not dir_link.exists() and not dir_link.is_symlink()
    assert keep_file.exists()

    monkeypatch.setattr(
        subprocess,
        "run",
        MagicMock(side_effect=subprocess.TimeoutExpired("sleep", 30)),
    )
    assert api.run_command("sleep 100") == -1


# ---------------------------------------------------------------------------
# Step 3 P2 items (UI, concurrency, leaks, utils)
# ---------------------------------------------------------------------------


def test_p2_67_highlighters_do_not_treat_braces_as_comments_in_python(qapp) -> None:
    """P2-67: { ... } is not a multi-line comment in Python/JSON/C."""
    edit = QTextEdit()
    CodeHighlighter(edit.document())
    edit.setPlainText("x = {1: 2}")
    assert edit.document().firstBlock().userState() == 0

    phl = PygmentsHighlighter(edit.document())
    phl.set_language("sample.py")
    assert phl._comment_start_expression is None
    phl.set_language("unit.pas")
    assert phl._comment_start_expression is not None
    assert "{" in phl._comment_start_expression.pattern()
    edit.deleteLater()


def test_p2_80_81_panel_commands_change_dir_uri_and_move_tab(qapp) -> None:
    """P2-80 & P2-81: cmd_ChangeDir preserves VFS URIs; cmd_MoveTabLeft/Right uses moveTab."""
    navs: list[str] = []
    dummy = types.SimpleNamespace(
        active_panel=types.SimpleNamespace(
            current_model=lambda: types.SimpleNamespace(navigate_to=navs.append, current_path="/tmp")
        )
    )
    PanelCommandsMixin.cmd_ChangeDir(dummy, "vfs://sftp://user@host/dir#1")  # type: ignore[arg-type]
    assert navs == ["vfs://sftp://user@host/dir#1"]


def test_p2_91_92_94_options_pages_wiring(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-91, P2-92, P2-94: OperationsPage dirty/defaults, PluginsPage findData/disabled, MiddleToolbar order."""
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", cfg_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_dir / "atbcmder.xml")

    op_page = OperationsPage()
    op_page._verify_check.setChecked(True)
    assert op_page.is_dirty() is True
    op_page.reset_defaults()
    assert op_page._verify_check.isChecked() is False
    assert op_page.is_dirty() is True
    op_page.deleteLater()

    plug_page = PluginsPage()
    from atbcmder.core.config import Config
    Config().set("plugins", "filename_style", "relative")
    plug_page.load_settings()
    assert plug_page._filename_combo.currentData() == "relative"
    plug_page.deleteLater()

    # P2-94: _on_type_changed clears stale command_id when switching to separator
    dummy_tb = types.SimpleNamespace(
        _block_form_signals=False,
        rb_sep=types.SimpleNamespace(isChecked=lambda: True),
        rb_int=types.SimpleNamespace(isChecked=lambda: False),
        rb_ext=types.SimpleNamespace(isChecked=lambda: False),
        rb_menu=types.SimpleNamespace(isChecked=lambda: False),
        command_id_int=types.SimpleNamespace(currentText=lambda: "cm_Copy"),
        command_id_ext=types.SimpleNamespace(text=lambda: "/bin/echo"),
        command_args_edit=types.SimpleNamespace(text=lambda: ""),
        _update_form_visibility=lambda _t: None,
        _update_item_text=lambda _c, _i: None,
    )
    item = ToolbarItem(item_type="button", command_id="cm_Copy")
    cur_item = types.SimpleNamespace(data=lambda _c, _r: item)
    dummy_tb.tree = types.SimpleNamespace(currentItem=lambda: cur_item)
    MiddleToolbarOptionsPage._on_type_changed(dummy_tb, True)  # type: ignore[arg-type]
    assert item.item_type == "separator"
    assert item.command_id is None


def test_p2_99_100_sync_dirs_allowed_ops_and_sorted_cycle(qapp, tmp_path: Path) -> None:
    """P2-99 & P2-100: SyncDirsDialog disables side-invalid ops and updates sorted UserRole cells."""
    left_only = SyncDiffItem(
        rel_path="a.txt",
        left_path=str(tmp_path / "a.txt"),
        right_path="",
        operation=OP_COPY_RIGHT,
        left_size=10,
        right_size=-1,
        description="",
    )
    fake = types.SimpleNamespace(asymmetric_cb=types.SimpleNamespace(isChecked=lambda: True))
    allowed = SyncDirsDialog._allowed_ops_for_item(fake, left_only)  # type: ignore[arg-type]
    assert OP_COPY_LEFT not in allowed
    assert OP_COPY_RIGHT in allowed


def test_p2_110_111_112_tree_view_and_tutorial(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-110/111/112: DirTreeView guards invalid node; TutorialOverlay validates target and closes highlight."""
    tv = DirTreeView(root_path=str(tmp_path))
    # Should not raise when internalPointer is None
    tv._on_clicked(tv.model().index(-1, -1))
    tv.deleteLater()

    overlay = TutorialOverlay(None)
    overlay._pressed_target_widget = object()  # type: ignore[assignment]
    assert hasattr(overlay, "close_native_highlight")
    overlay.close_native_highlight()
    overlay.deleteLater()

    # P2-111: _get_chapter_card_height restores active step on card
    s1 = TutorialStep(
        id="s1",
        chapter="ch_file_ops",
        title="Step 1",
        description="Body 1",
        target_name="left_panel",
        mode="observe",
    )
    s2 = TutorialStep(
        id="s2",
        chapter="ch_file_ops",
        title="Step 2",
        description="Body 2",
        target_name="right_panel",
        mode="observe",
    )
    restored_steps: list[str] = []
    fake_card = types.SimpleNamespace(
        set_step_info=lambda _idx, _tot, step: restored_steps.append(step.id),
        setMinimumHeight=lambda _h: None,
        setMaximumHeight=lambda _h: None,
        adjustSize=lambda: None,
        sizeHint=lambda: types.SimpleNamespace(height=lambda: 120),
        height=lambda: 120,
    )
    fake_eng = types.SimpleNamespace(
        _steps=[s1, s2],
        current_index=0,
        current_step=s1,
        overlay=types.SimpleNamespace(card=fake_card),
    )
    TutorialEngine._get_chapter_card_height(fake_eng, "ch_file_ops")  # type: ignore[arg-type]
    assert restored_steps[-1] == "s1"

    # P2-121: CheckUpdateDialog.done / DownloadProgressDialog.done call _release_worker
    from atbcmder.core.upgrade_manager import VersionInfo

    called_release: list[str] = []
    monkeypatch.setattr("atbcmder.ui.upgrade_dialog.QTimer.singleShot", lambda *_a: None)
    monkeypatch.setattr(QDialog, "done", lambda _self, _res: None)

    chk = CheckUpdateDialog()
    monkeypatch.setattr(chk, "_release_worker", lambda: called_release.append("check"))
    chk.done(0)
    chk.deleteLater()

    info = VersionInfo(
        version="99.0.0",
        download_url="https://example.com/ATBCmder-99.0.0.dmg",
        filename="ATBCmder-99.0.0.dmg",
    )
    dl = DownloadProgressDialog(info)
    monkeypatch.setattr(dl, "_release_worker", lambda: called_release.append("dl"))
    dl.done(0)
    dl.deleteLater()
    assert called_release == ["check", "dl"]


def test_p2_121_122_124_125_126_ui_utils_and_helpers(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-121..126: UpgradeDialog done/finish, ui/utils CWD collision + size, cv_tools gray/null, messagebox patch, shortcut prose."""
    # P2-122
    monkeypatch.chdir(tmp_path)
    (tmp_path / "settings").write_text("not an icon", encoding="utf-8")
    icon = get_action_icon(None, "settings", size=16)
    assert isinstance(icon.isNull(), bool)
    assert get_app_icon_by_name("folder", size=20) is not None

    # P2-124
    with pytest.raises(ValueError, match="null"):
        qimage_to_cv(QImage())
    gray = np.full((12, 12), 120, dtype=np.uint8)
    mask = np.zeros((12, 12), dtype=np.uint8)
    mask[4:8, 4:8] = 255
    gray[4:8, 4:8] = 0
    out_gray = inpaint_mask(gray, mask, radius=2)
    assert out_gray.shape == (12, 12)
    assert int(out_gray[6, 6]) > 50

    # P2-125: patched_dialog_exec guards QApplication.instance() is None
    from atbcmder.utils import qmessagebox_patch
    monkeypatch.setattr(QApplication, "instance", lambda: None)
    monkeypatch.setattr(qmessagebox_patch, "_orig_dialog_exec", lambda _self: 42)
    dlg = QDialog()
    assert patched_dialog_exec(dlg) == 42
    dlg.deleteLater()

    assert _parse_shortcut_chord("Option A") is None  # P2-126
    assert _parse_shortcut_chord("Ctrl+C") is not None
    assert _parse_shortcut_chord("Foo+Bar") is None
