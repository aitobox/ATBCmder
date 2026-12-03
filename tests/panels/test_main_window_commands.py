"""Comprehensive regression tests for Batch 5 P1 fixes (MainWindow commands, drag, paywall, onboarding, tutorial)."""
from __future__ import annotations

import json
import os
import threading
import time
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import shiboken6
from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QProgressDialog, QWidget

from atbcmder.core import i18n
from atbcmder.core.favorite_tabs import FavoriteTabEntry, FavoriteTabSet
from atbcmder.core.fs_model import FileEntry
from atbcmder.core.license_service import reset_license_service
from atbcmder.core.session_manager import SessionManager
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.drag_helper import DragPayloadHelper
from atbcmder.ui.drag_to_grant_panel import DragToGrantPanel
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.main_window_archive import _resolve_archive_parent_dir
from atbcmder.ui.paywall_dialog import PaywallDialog
from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog
from atbcmder.ui.tutorial.tutorial_engine import TutorialEngine
from atbcmder.ui.tutorial.tutorial_steps import TutorialStep


@pytest.fixture
def isolated_main_win(qtbot, tmp_path, monkeypatch):
    """Construct a MainWindow isolated from host config and session state."""
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(exist_ok=True)
    left_dir = tmp_path / "left"
    right_dir = tmp_path / "right"
    left_dir.mkdir(exist_ok=True)
    right_dir.mkdir(exist_ok=True)

    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    monkeypatch.setattr(SessionManager, "load", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_check_for_updates_on_startup", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_update_global_hotkey_status", lambda *a, **kw: None)

    win = MainWindow()
    qtbot.addWidget(win)
    win._skip_app_quit = True
    win.left_panel.current_model().navigate_to(str(left_dir))
    win.right_panel.current_model().navigate_to(str(right_dir))
    qtbot.waitUntil(lambda: not win.left_panel.current_model().is_loading, timeout=5000)
    qtbot.waitUntil(lambda: not win.right_panel.current_model().is_loading, timeout=5000)
    win._set_active_panel(win.left_panel)
    yield win
    win.close()


# ---------------------------------------------------------------------------
# P1-66: cmd_LoadList
# ---------------------------------------------------------------------------


def test_p1_66_cmd_load_list_handles_unicode_decode_error(isolated_main_win, tmp_path, monkeypatch):
    bad_file = tmp_path / "binary_list.txt"
    bad_file.write_bytes(b"\xff\xfe\x80\x81invalid")

    critical_calls: list[tuple] = []
    monkeypatch.setattr(
        "PySide6.QtWidgets.QFileDialog.getOpenFileName",
        lambda *a, **kw: (str(bad_file), "Text Files (*.txt)"),
    )
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda *a, **kw: critical_calls.append(a) or QMessageBox.StandardButton.Ok,
    )

    isolated_main_win.cmd_LoadList()
    assert len(critical_calls) == 1


def test_p1_66_cmd_load_list_loads_into_results_tab(isolated_main_win, tmp_path, monkeypatch):
    d1 = tmp_path / "dir_one"
    d2 = tmp_path / "dir_two"
    d1.mkdir()
    d2.mkdir()
    f1 = d1 / "alpha.txt"
    f2 = d2 / "beta.py"
    f1.write_text("a", encoding="utf-8")
    f2.write_text("b", encoding="utf-8")

    list_file = tmp_path / "targets.txt"
    list_file.write_text(f"{f1}\n{f2}\n", encoding="utf-8")

    monkeypatch.setattr(
        "PySide6.QtWidgets.QFileDialog.getOpenFileName",
        lambda *a, **kw: (str(list_file), "Text Files (*.txt)"),
    )

    before_tabs = len(isolated_main_win.active_panel.tabs)
    isolated_main_win.cmd_LoadList()
    assert len(isolated_main_win.active_panel.tabs) == before_tabs + 1
    model = isolated_main_win.active_panel.current_model()
    assert model.current_path.startswith("search://")
    names = {e.name for e in model.entries}
    assert {"alpha.txt", "beta.py"} <= names


# ---------------------------------------------------------------------------
# P1-67: cmd_SaveTabs / cmd_LoadTabs
# ---------------------------------------------------------------------------


def test_p1_67_save_and_load_tabs_error_validation_and_lock_ui(isolated_main_win, tmp_path, monkeypatch):
    critical_calls: list[tuple] = []
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda *a, **kw: critical_calls.append(a) or QMessageBox.StandardButton.Ok,
    )

    # 1. Save error (e.g. target path is an existing directory)
    bad_save_dir = tmp_path / "dir_not_file"
    bad_save_dir.mkdir()
    monkeypatch.setattr(
        "PySide6.QtWidgets.QFileDialog.getSaveFileName",
        lambda *a, **kw: (str(bad_save_dir), "Tab Files (*.json)"),
    )
    isolated_main_win.cmd_SaveTabs()
    assert len(critical_calls) == 1

    # 2. Load non-dict JSON root (list) -> shows critical, does not crash
    list_json = tmp_path / "bad_root.json"
    list_json.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    monkeypatch.setattr(
        "PySide6.QtWidgets.QFileDialog.getOpenFileName",
        lambda *a, **kw: (str(list_json), "Tab Files (*.json)"),
    )
    isolated_main_win.cmd_LoadTabs()
    assert len(critical_calls) == 2

    # 3. Load invalid JSON syntax -> shows critical
    corrupt_json = tmp_path / "corrupt.json"
    corrupt_json.write_text("{broken", encoding="utf-8")
    monkeypatch.setattr(
        "PySide6.QtWidgets.QFileDialog.getOpenFileName",
        lambda *a, **kw: (str(corrupt_json), "Tab Files (*.json)"),
    )
    isolated_main_win.cmd_LoadTabs()
    assert len(critical_calls) == 3

    # 4. Valid tabs JSON refreshes lock UI state (title '*' and tooltip)
    tab_dir = tmp_path / "tab_folder"
    tab_dir.mkdir()
    good_json = tmp_path / "tabs.json"
    good_json.write_text(
        json.dumps({"tabs": [{"path": str(tab_dir), "lock_mode": "locked"}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "PySide6.QtWidgets.QFileDialog.getOpenFileName",
        lambda *a, **kw: (str(good_json), "Tab Files (*.json)"),
    )
    isolated_main_win.cmd_LoadTabs()
    panel = isolated_main_win.active_panel
    idx = panel.tab_widget.currentIndex()
    assert panel.current_tab().lock_mode == "locked"
    assert panel.tab_widget.tabText(idx).startswith("*")
    assert panel.tab_widget.tabToolTip(idx).startswith("* ")


# ---------------------------------------------------------------------------
# P1-68: Archive PackHere / ExtractHere / Pack / Extract URI safety
# ---------------------------------------------------------------------------


def test_p1_68_archive_parent_resolution_and_guards(isolated_main_win, monkeypatch):
    assert _resolve_archive_parent_dir("vfs:///a.zip/sub/item.txt") == "vfs:///a.zip/sub"
    assert _resolve_archive_parent_dir("vfs://sftp://host/dir/item.zip") == "vfs://sftp://host/dir"
    assert _resolve_archive_parent_dir("/tmp/folder/file.txt") == os.path.normpath("/tmp/folder")

    warnings: list[tuple] = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *a, **kw: warnings.append(a) or QMessageBox.StandardButton.Ok,
    )

    with patch("atbcmder.ui.main_window.ArchiveDialog") as mock_dlg:
        isolated_main_win.cmd_PackHere(
            panel=isolated_main_win.left_panel,
            sources=["vfs:///archive.zip/member.txt"],
        )
        isolated_main_win.cmd_ExtractHere(
            panel=isolated_main_win.left_panel,
            sources=["vfs:///archive.zip/nested.zip"],
        )
        mock_dlg.assert_not_called()
    assert len(warnings) == 2

    # cmd_Pack / cmd_Extract handle opp=None and search:// safely
    isolated_main_win.left_panel.current_model()._path = "search://Results"
    isolated_main_win.right_panel.current_model()._path = "search://Results"
    with patch.object(isolated_main_win, "_get_selected_or_current_paths", return_value=["/tmp/x.txt"]), \
         patch.object(isolated_main_win, "_opposite_panel", return_value=None), \
         patch("atbcmder.ui.main_window.ArchiveDialog") as mock_dlg:
        isolated_main_win.cmd_Pack()
        isolated_main_win.cmd_Extract()
        mock_dlg.assert_not_called()
    assert len(warnings) == 4


# ---------------------------------------------------------------------------
# P1-69: Audio background reconnect, bounds check & retranslate_ui
# ---------------------------------------------------------------------------


def test_p1_69_audio_background_reconnect_bounds_and_retranslate(isolated_main_win, monkeypatch):
    from PySide6.QtCore import QObject
    from PySide6.QtMultimedia import QMediaPlayer

    class FakeMediaPlayer(QObject):
        playbackStateChanged = Signal(object)

        def __init__(self) -> None:
            super().__init__()
            self._state = QMediaPlayer.PlaybackState.PlayingState

        def playbackState(self):
            return self._state

    class FakeAudioDialog(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.player = FakeMediaPlayer()
            self.filepaths: list[str] = []
            self.current_index: int = 5  # intentionally out of bounds

        def showNormal(self) -> None:
            pass

    monkeypatch.setattr(
        "atbcmder.ui.audio_player_dialog.extract_audio_metadata",
        lambda path: ("TrackName", "Unknown Artist", "", ""),
    )

    fake_dlg = FakeAudioDialog()
    isolated_main_win._active_audio_player = fake_dlg

    # First backgrounding: out-of-bounds index falls back cleanly to "Audio Playing"
    isolated_main_win._on_audio_background_requested()
    assert isolated_main_win._audio_marquee_text == i18n.tr("Audio Playing")

    # Restore disconnects playbackStateChanged
    isolated_main_win._restore_audio_dialog()

    # Second backgrounding with valid track: reconnects playbackStateChanged without duplicates
    fake_dlg.filepaths = ["/tmp/song.mp3"]
    fake_dlg.current_index = 0
    isolated_main_win._on_audio_background_requested()

    fake_dlg.player.playbackStateChanged.emit(QMediaPlayer.PlaybackState.PausedState)
    assert isolated_main_win._audio_play_btn.text() == "▶"
    fake_dlg.player.playbackStateChanged.emit(QMediaPlayer.PlaybackState.PlayingState)
    assert isolated_main_win._audio_play_btn.text() == "⏸"

    # Live language change retranslates audio mini-bar tooltips
    orig_lang = i18n.current_language()
    try:
        i18n.change_language("zh_CN")
        assert isolated_main_win._audio_prev_btn.toolTip() == i18n.tr("Previous Track")
        assert isolated_main_win._audio_restore_btn.toolTip() == i18n.tr("Restore Audio Player")
    finally:
        i18n.change_language(orig_lang)
        isolated_main_win._on_audio_player_finished()


# ---------------------------------------------------------------------------
# P1-70: cmd_ImportConfiguration & cmd_CompareDirectories empty panel
# ---------------------------------------------------------------------------


def test_p1_70_import_config_applies_live_settings_and_empty_compare(isolated_main_win, tmp_path, monkeypatch):
    zip_path = tmp_path / "backup.zip"
    zip_path.write_bytes(b"PK\x05\x06" + b"\x00" * 18)

    monkeypatch.setattr(
        "PySide6.QtWidgets.QFileDialog.getOpenFileName",
        lambda *a, **kw: (str(zip_path), "zip"),
    )
    monkeypatch.setattr(
        isolated_main_win._cfg,
        "inspect_zip_archive",
        lambda _p: {"has_credentials": False, "credentials_encrypted": False},
    )
    monkeypatch.setattr(
        isolated_main_win._cfg,
        "import_all_from_zip",
        lambda *a, **kw: {"passwords_count": 0, "tokens_count": 0},
    )
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **kw: QMessageBox.StandardButton.Yes)

    called: list[str] = []
    monkeypatch.setattr(isolated_main_win, "_apply_options_changes", lambda: called.append("apply"))
    monkeypatch.setattr(isolated_main_win, "retranslate_ui", lambda: called.append("retranslate"))
    monkeypatch.setattr(isolated_main_win, "populate_toolbar", lambda: called.append("toolbar"))

    isolated_main_win.cmd_ImportConfiguration()
    assert "apply" in called
    assert "retranslate" in called
    assert "toolbar" in called

    # Explicit non-auto language in imported config switches active language
    from atbcmder.core import i18n

    def _import_french(*_a, **_kw):
        isolated_main_win._cfg.set("language", "po_file", "fr")
        return {"passwords_count": 0, "tokens_count": 0}

    monkeypatch.setattr(isolated_main_win._cfg, "import_all_from_zip", _import_french)
    try:
        isolated_main_win.cmd_ImportConfiguration()
        assert i18n.current_language() == "fr"
    finally:
        i18n.change_language("en")

    # Empty active panel in cmd_CompareDirectories must not emit invalid dataChanged
    model_act = isolated_main_win.active_panel.current_model()
    model_act._entries = []
    emitted: list[tuple] = []
    model_act.dataChanged.connect(lambda tl, br: emitted.append((tl.row(), br.row())))
    isolated_main_win.cmd_CompareDirectories()
    assert emitted == []


# ---------------------------------------------------------------------------
# P1-71: cmd_TestArchive, cmd_EditNew, cmd_EditComment
# ---------------------------------------------------------------------------


def test_p1_71_cmd_test_archive_worker_closes_driver_on_exception(isolated_main_win, tmp_path, monkeypatch):
    archive = tmp_path / "left" / "bad.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("a.txt", "hello")

    gui_thread = QApplication.instance().thread()
    worker_threads: list[QThread] = []
    closed_calls: list[bool] = []

    class ExplodingDriver:
        def __init__(self, path: str, mode: str) -> None:
            self.path = path

        def test_integrity(self) -> bool:
            worker_threads.append(QThread.currentThread())
            raise RuntimeError("corrupt crc")

        def close(self) -> None:
            closed_calls.append(True)

    warnings: list[tuple] = []
    monkeypatch.setattr("atbcmder.core.archive_drivers.get_driver", lambda _p: ExplodingDriver)
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *a, **kw: warnings.append(a) or QMessageBox.StandardButton.Ok,
    )

    model = isolated_main_win.active_panel.current_model()
    model._entries = [FileEntry(filepath=str(archive))]
    isolated_main_win.active_panel.current_view().setCurrentIndex(model.index(0, 0))

    isolated_main_win.cmd_TestArchive()
    assert closed_calls == [True]
    assert len(worker_threads) == 1
    assert worker_threads[0] is not gui_thread
    assert len(warnings) == 1


def test_p1_71_cmd_edit_new_and_edit_comment_guards_and_spaces(isolated_main_win, tmp_path, monkeypatch):
    left_dir = tmp_path / "left"
    sub_dir = left_dir / "existing_dir"
    sub_dir.mkdir(exist_ok=True)
    target = left_dir / "real.txt"
    target.write_text("hi", encoding="utf-8")
    link_path = left_dir / "dangling_link"
    link_path.symlink_to(left_dir / "missing_target.txt")

    criticals: list[str] = []
    warnings: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda _p, _t, msg, *a, **kw: criticals.append(msg) or QMessageBox.StandardButton.Ok,
    )
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _p, _t, msg, *a, **kw: warnings.append(msg) or QMessageBox.StandardButton.Ok,
    )

    # cmd_EditNew rejects existing dir and symlink
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *a, **kw: ("existing_dir", True))
    isolated_main_win.cmd_EditNew()
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *a, **kw: ("dangling_link", True))
    isolated_main_win.cmd_EditNew()
    assert len(criticals) == 2

    # cmd_EditNew rejects archive VFS
    model = isolated_main_win.active_panel.current_model()
    model._path = "vfs:///sample.zip"
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *a, **kw: ("new.txt", True))
    isolated_main_win.cmd_EditNew()
    assert len(warnings) == 1

    # cmd_EditComment handles filename with spaces properly in descript.ion
    spaced = left_dir / "my report.txt"
    spaced.write_text("data", encoding="utf-8")
    model._path = str(left_dir)
    model._entries = [FileEntry(filepath=str(spaced))]
    isolated_main_win.active_panel.current_view().setCurrentIndex(model.index(0, 0))

    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *a, **kw: ("important note", True))
    isolated_main_win.cmd_EditComment()
    desc_file = left_dir / "descript.ion"
    assert desc_file.read_text(encoding="utf-8").strip() == '"my report.txt" important note'

    # Reading it back populates `text="important note"` (not corrupted by space in filename)
    captured_text: list[str] = []

    def _capture_comment(*a, **kw):
        captured_text.append(kw.get("text", ""))
        return ("", False)

    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", _capture_comment)
    isolated_main_win.cmd_EditComment()
    assert captured_text == ["important note"]

    # Reject symlink descript.ion
    desc_file.unlink()
    desc_file.symlink_to(target)
    isolated_main_win.cmd_EditComment()
    assert len(warnings) == 2
    assert target.read_text(encoding="utf-8") == "hi"


# ---------------------------------------------------------------------------
# P1-72 & P1-73: cmd_Edit dir/blank guard & _cancel_all_operations _active_workers
# ---------------------------------------------------------------------------


def test_p1_72_cmd_edit_rejects_blank_and_directory(isolated_main_win, tmp_path, monkeypatch):
    left_dir = tmp_path / "left"
    (left_dir / "folder_name").mkdir(exist_ok=True)
    model = isolated_main_win.active_panel.current_model()
    view = isolated_main_win.active_panel.current_view()
    view.setCurrentIndex(model.index(-1, -1))

    criticals: list[str] = []
    opened: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        lambda _p, _t, msg, *a, **kw: criticals.append(msg) or QMessageBox.StandardButton.Ok,
    )
    monkeypatch.setattr(isolated_main_win, "_open_editor", lambda p: opened.append(p))

    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *a, **kw: ("   ", True))
    isolated_main_win.cmd_Edit()
    assert opened == [] and criticals == []

    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *a, **kw: ("folder_name", True))
    isolated_main_win.cmd_Edit()
    assert opened == []
    assert len(criticals) == 1


def test_p1_73_cancel_all_operations_waits_for_active_workers(isolated_main_win):
    class SlowWorker(QThread):
        def __init__(self) -> None:
            super().__init__()
            self._stop_evt = threading.Event()
            self.cancel_called = False

        def cancel(self) -> None:
            self.cancel_called = True
            self._stop_evt.set()

        def run(self) -> None:
            self._stop_evt.wait(2.0)
            time.sleep(0.05)

    worker = SlowWorker()
    isolated_main_win._active_workers.add(worker)
    worker.start()
    try:
        isolated_main_win._cancel_all_operations()
        assert worker.cancel_called is True
        assert not worker.isRunning()
    finally:
        isolated_main_win._active_workers.discard(worker)
        if worker.isRunning():
            worker.cancel()
            worker.wait(1000)


# ---------------------------------------------------------------------------
# P1-74: _load_favorite_set locked tabs + VFS tabs + lock UI state
# ---------------------------------------------------------------------------


def test_p1_74_load_favorite_set_skips_confirm_preserves_vfs_and_lock_ui(isolated_main_win, tmp_path, monkeypatch):
    panel = isolated_main_win.left_panel
    d1 = tmp_path / "fav_one"
    d2 = tmp_path / "fav_two"
    d1.mkdir()
    d2.mkdir()

    # Pre-populate panel with locked tabs; any modal QMessageBox.question must NOT be raised.
    panel.add_tab(str(d1))
    panel.set_tab_lock_mode(0, "locked", emit_command=False)
    panel.set_tab_lock_mode(1, "locked", emit_command=False)

    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Unexpected locked-tab prompt")),
    )
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **kw: QMessageBox.StandardButton.Ok)

    zip_path = tmp_path / "fav_archive.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("inside.txt", "ok")
    vfs_uri = f"vfs://{zip_path}"

    fav_set = FavoriteTabSet(
        name="work",
        left_tabs=[
            FavoriteTabEntry(path=str(d2), lock_mode="locked"),
            FavoriteTabEntry(path=vfs_uri, lock_mode="normal"),
        ],
        right_tabs=[],
    )

    monkeypatch.setattr(
        "atbcmder.core.favorite_tabs.FavoriteTabsManager.get_set",
        lambda _self, name: fav_set if name == "work" else None,
    )
    monkeypatch.setattr("atbcmder.core.fav_tab_config.FavTabConfig.save", lambda _self: None)
    monkeypatch.setattr(isolated_main_win, "_build_favorites_menu", lambda: None)

    isolated_main_win._load_favorite_set("work")
    for tab in panel.tabs:
        if getattr(tab.model, "_loader", None) and tab.model._loader.isRunning():
            tab.model._loader.wait(2000)
    assert len(panel.tabs) == 2
    assert panel.tabs[0].lock_mode == "locked"
    assert panel.tab_widget.tabText(0).startswith("*")
    assert vfs_uri in panel.tabs[1].initial_path
    for tab in panel.tabs:
        tab.model.shutdown()


# ---------------------------------------------------------------------------
# P1-75: cmd_Execute & cmd_SpotlightSearch
# ---------------------------------------------------------------------------


def test_p1_75_cmd_execute_vfs_and_spotlight_background(isolated_main_win, tmp_path, monkeypatch):
    opened_vfs: list[str] = []
    monkeypatch.setattr(isolated_main_win, "_open_vfs_file", lambda p: opened_vfs.append(p))

    model = isolated_main_win.active_panel.current_model()
    vfs_entry = FileEntry.virtual(
        name="remote.pdf",
        is_dir=False,
        size=10,
        path="vfs://sftp://host/remote.pdf",
    )
    model._entries = [vfs_entry]
    isolated_main_win.active_panel.current_view().setCurrentIndex(model.index(0, 0))
    isolated_main_win.cmd_Execute()
    assert opened_vfs == ["vfs://sftp://host/remote.pdf"]

    # Spotlight runs off GUI thread
    gui_thread = QApplication.instance().thread()
    search_threads: list[QThread] = []
    match_file = tmp_path / "left" / "spot.txt"
    match_file.write_text("ok", encoding="utf-8")

    def _fake_spotlight(query: str) -> list[str]:
        search_threads.append(QThread.currentThread())
        return [str(match_file)]

    info_calls: list[str] = []
    monkeypatch.setattr("atbcmder.ui.main_window_open._MACOS_AVAILABLE", True)
    monkeypatch.setattr("atbcmder.ui.main_window_open._spotlight_search", _fake_spotlight, raising=False)
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *a, **kw: ("spot", True))
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda _p, title, _msg, *a, **kw: info_calls.append(title) or QMessageBox.StandardButton.Ok,
    )

    isolated_main_win.cmd_SpotlightSearch()
    assert len(search_threads) == 1
    assert search_threads[0] is not gui_thread
    assert len(info_calls) == 1


# ---------------------------------------------------------------------------
# P1-76: cmd_MarkCurrentNameExt / cmd_UnmarkCurrentNameExt
# ---------------------------------------------------------------------------


def test_p1_76_mark_and_unmark_current_name_ext(isolated_main_win, tmp_path):
    left_dir = tmp_path / "left"
    sub = left_dir / "folder"
    sub.mkdir(exist_ok=True)
    f_txt1 = left_dir / "a.txt"
    f_txt2 = left_dir / "b.txt"
    f_no_dot = left_dir / "my_txt"
    f_plain = left_dir / "Makefile"
    for f in (f_txt1, f_txt2, f_no_dot, f_plain):
        f.write_text("x", encoding="utf-8")

    model = isolated_main_win.active_panel.current_model()
    view = isolated_main_win.active_panel.current_view()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, path=str(tmp_path)),
        FileEntry(filepath=str(sub)),
        FileEntry(filepath=str(f_plain)),
        FileEntry(filepath=str(f_no_dot)),
        FileEntry(filepath=str(f_txt1)),
        FileEntry(filepath=str(f_txt2)),
    ]

    # Cursor on "..", dir, and extensionless file selects nothing
    for row in (0, 1, 2):
        model.deselect_all()
        view.setCurrentIndex(model.index(row, 0))
        isolated_main_win.cmd_MarkCurrentNameExt()
        assert model.selected_entries() == []

    # Cursor on a.txt selects only *.txt (not my_txt)
    view.setCurrentIndex(model.index(4, 0))
    isolated_main_win.cmd_MarkCurrentNameExt()
    selected_names = {e.name for e in model.selected_entries()}
    assert selected_names == {"a.txt", "b.txt"}

    isolated_main_win.cmd_UnmarkCurrentNameExt()
    assert model.selected_entries() == []


# ---------------------------------------------------------------------------
# P1-77: Shell tab completion casing & cancelled semantic loading bar
# ---------------------------------------------------------------------------


def test_p1_77_shell_completion_preserves_case_and_stops_loading_bar(isolated_main_win, tmp_path, monkeypatch):
    left_dir = tmp_path / "left"
    model = isolated_main_win.active_panel.current_model()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, path=str(tmp_path)),
        FileEntry.virtual("Makefile", is_dir=False, path=str(left_dir / "Makefile")),
        FileEntry.virtual("Main.py", is_dir=False, path=str(left_dir / "Main.py")),
    ]

    # Must reuse model.entries without calling os.listdir
    monkeypatch.setattr(os, "listdir", lambda _p: (_ for _ in ()).throw(AssertionError("os.listdir called")))
    isolated_main_win.cmd_edit.setText("m")
    isolated_main_win.cmd_edit.setCursorPosition(1)
    isolated_main_win._do_shell_tab_completion()
    assert isolated_main_win.cmd_edit.text() == "Ma"

    # Cancelled semantic search stops loading bar on target panel
    panel = isolated_main_win.active_panel
    panel._loading_timer.start()
    panel.loading_bar.show()

    class FakeSemanticWorker:
        def __init__(self) -> None:
            self.interrupted = False

        def isRunning(self) -> bool:
            return True

        def requestInterruption(self) -> None:
            self.interrupted = True

    fake_worker = FakeSemanticWorker()
    isolated_main_win._semantic_worker = fake_worker
    isolated_main_win._semantic_worker_panel = panel
    isolated_main_win._semantic_workers.add(fake_worker)
    isolated_main_win._semantic_input_active = True

    isolated_main_win.exit_semantic_filter()
    assert not panel._loading_timer.isActive()
    assert panel.loading_bar.isHidden()

    # Also when _on_semantic_worker_finished runs with explicit panel or cleared worker
    panel._loading_timer.start()
    panel.loading_bar.show()
    isolated_main_win._on_semantic_worker_finished(fake_worker, panel=panel)
    assert not panel._loading_timer.isActive()
    assert panel.loading_bar.isHidden()


# ---------------------------------------------------------------------------
# P1-78: cmd_VisButtonbar / cmd_VisSemanticCommand / cmd_VisKeyButtons toggles
# ---------------------------------------------------------------------------


def test_p1_78_visibility_commands_toggle_and_sync_actions(isolated_main_win):
    win = isolated_main_win
    win.show()
    QApplication.processEvents()

    fake_evt = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F1, Qt.KeyboardModifier.NoModifier)

    # Buttonbar starts visible -> toggle off -> toggle on
    init_tb = not win.main_toolbar.isHidden()
    win.cmd_VisButtonbar()
    assert (not win.main_toolbar.isHidden()) is (not init_tb)
    for act in win._cmd_actions.get("cm_VisButtonbar", []):
        if act.isCheckable():
            assert act.isChecked() is (not init_tb)
    win.cmd_VisButtonbar(fake_evt)
    assert (not win.main_toolbar.isHidden()) is init_tb

    # Semantic command bar
    init_cmd = not win.cmd_line_widget.isHidden()
    win.cmd_VisSemanticCommand()
    assert (not win.cmd_line_widget.isHidden()) is (not init_cmd)
    for act in win._cmd_actions.get("cm_VisSemanticCommand", []):
        if act.isCheckable():
            assert act.isChecked() is (not init_cmd)
    win.cmd_VisSemanticCommand()
    assert (not win.cmd_line_widget.isHidden()) is init_cmd

    # Function keys bar
    init_fk = not win.fkeys_widget.isHidden()
    win.cmd_VisKeyButtons()
    assert (not win.fkeys_widget.isHidden()) is (not init_fk)
    for act in win._cmd_actions.get("cm_VisKeyButtons", []):
        if act.isCheckable():
            assert act.isChecked() is (not init_fk)
    win.cmd_VisKeyButtons()
    assert (not win.fkeys_widget.isHidden()) is init_fk


# ---------------------------------------------------------------------------
# P1-45: DragPayloadHelper background extraction & scheme recognition
# ---------------------------------------------------------------------------


def test_p1_45_drag_helper_schemes_off_thread_and_cancel(qapp, tmp_path, monkeypatch):
    assert DragPayloadHelper._is_vfs_uri("vfs:///a.zip/f.txt") is True
    assert DragPayloadHelper._is_vfs_uri("sftp://host/dir/f.txt") is True
    assert DragPayloadHelper._is_vfs_uri("file:///tmp/a.txt") is False
    assert DragPayloadHelper._is_vfs_uri("search://Results") is False

    zip_path = tmp_path / "drag.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("doc.txt", "drag content")

    gui_thread = qapp.thread()
    extract_threads: list[QThread] = []
    orig_extract = DragPayloadHelper.extract_vfs_file

    def _spy_extract(vfs_path, session_dir, cancel_check=None):
        extract_threads.append(QThread.currentThread())
        return orig_extract(vfs_path, session_dir, cancel_check=cancel_check)

    monkeypatch.setattr(DragPayloadHelper, "extract_vfs_file", classmethod(lambda cls, *a, **kw: _spy_extract(*a, **kw)))

    entry = FileEntry.virtual(name="doc.txt", is_dir=False, size=12, path=f"vfs://{zip_path}/doc.txt")
    paths = DragPayloadHelper.resolve_local_paths([entry])
    assert len(paths) == 1
    assert os.path.exists(paths[0])
    assert len(extract_threads) == 1
    assert extract_threads[0] is not gui_thread

    # Test cancelling mid-extraction (while worker + QEventLoop are running) returns []
    def _slow_cancel_extract(cls, vfs_path, session_dir, cancel_check=None):
        for _ in range(50):
            if cancel_check and cancel_check():
                return None
            time.sleep(0.01)
        return None

    monkeypatch.setattr(DragPayloadHelper, "extract_vfs_file", classmethod(_slow_cancel_extract))
    orig_show = QProgressDialog.show

    def _cancel_on_show(self):
        orig_show(self)
        QTimer.singleShot(20, self.canceled.emit)

    monkeypatch.setattr(QProgressDialog, "show", _cancel_on_show)
    cancelled_paths = DragPayloadHelper.resolve_local_paths([entry])
    assert cancelled_paths == []


# ---------------------------------------------------------------------------
# P1-46: DragToGrantPanel._re_raise preserves callbacks
# ---------------------------------------------------------------------------


def test_p1_46_drag_to_grant_panel_re_raise_preserves_callbacks(qapp, monkeypatch):
    calls: list[dict] = []

    def _fake_show(bundle_path: str, on_drag_started=None, on_dismissed=None) -> bool:
        calls.append({
            "bundle": bundle_path,
            "on_drag_started": on_drag_started,
            "on_dismissed": on_dismissed,
        })
        return True

    monkeypatch.setattr("atbcmder.ui.drag_to_grant_panel.get_app_bundle_path", lambda: Path("/Applications/ATBCmder.app"))
    monkeypatch.setattr("atbcmder.platform.macos_drag_grant.get_app_bundle_path", lambda: Path("/Applications/ATBCmder.app"))
    monkeypatch.setattr("atbcmder.platform.macos_native_drag_panel.show_native_panel", _fake_show)

    panel = DragToGrantPanel()
    panel.show()
    panel.show()  # triggers _re_raise()
    assert len(calls) == 2
    assert calls[1]["on_drag_started"] == panel._on_drag_started
    assert calls[1]["on_dismissed"] == panel._on_dismissed


# ---------------------------------------------------------------------------
# P1-96: PaywallDialog closed mid-flight & UNKNOWN/UNREGISTERED distinct UI
# ---------------------------------------------------------------------------


def test_p1_96_paywall_closed_midflight_safe_and_unknown_distinct(qtbot, monkeypatch):
    reset_license_service()
    monkeypatch.setenv("ATB_LICENSE_MOCK", "UNKNOWN")
    dlg = PaywallDialog()
    assert "expired" not in dlg.info_label.text().lower()
    assert i18n.tr("License: Unregistered") in dlg.info_label.text()

    captured_cb = []
    monkeypatch.setattr(dlg.service, "purchase", lambda cb: captured_cb.append(cb))
    dlg._on_purchase()
    assert len(captured_cb) == 1

    dlg.close()
    qapp = QApplication.instance()
    qapp.processEvents()
    # Wait/process deferred delete
    if shiboken6.isValid(dlg):
        dlg.deleteLater()
        qapp.processEvents()

    # Invoking async callback after close/deletion must not raise RuntimeError
    captured_cb[0](False, "Cancelled")
    captured_cb[0](True, None)


# ---------------------------------------------------------------------------
# P1-97: PermissionOnboardingDialog owned timers & DragToGrantPanel teardown
# ---------------------------------------------------------------------------


def test_p1_97_onboarding_owned_timers_and_drag_panel_teardown(qtbot, monkeypatch):
    monkeypatch.setattr("atbcmder.ui.permission_onboarding.has_full_disk_access", lambda: False)
    monkeypatch.setattr("atbcmder.ui.permission_onboarding.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.permission_onboarding.DragToGrantPanel.is_supported", staticmethod(lambda: True))
    monkeypatch.setattr("atbcmder.ui.permission_onboarding.open_full_disk_access_settings", lambda: True)

    mock_mgr = MagicMock()
    mock_mgr.has_access_to.return_value = False
    monkeypatch.setattr("atbcmder.ui.permission_onboarding.get_bookmark_manager", lambda: mock_mgr)

    dlg = PermissionOnboardingDialog(target_path="/opt/custom_dir")
    qtbot.addWidget(dlg)

    with patch("atbcmder.platform.macos_drag_grant.get_app_bundle_path", return_value=Path("/Applications/ATBCmder.app")), \
         patch("atbcmder.platform.macos_native_drag_panel.show_native_panel", return_value=True), \
         patch("atbcmder.platform.macos_native_drag_panel.hide_native_panel") as mock_hide:
        dlg._show_drag_panel()
        assert dlg._drag_panel is not None

        # Start both deferred timers then reject dialog before they fire
        dlg._grant_target_timer.start(50)
        dlg._auto_accept_timer.start(50)
        dlg.reject()

        assert not dlg._grant_target_timer.isActive()
        assert not dlg._auto_accept_timer.isActive()
        assert not dlg._fda_poll_timer.isActive()
        assert dlg._drag_panel is None
        mock_hide.assert_called()


# ---------------------------------------------------------------------------
# P1-118: TutorialEngine restartable after stop()/finish() & advance timer cancel
# ---------------------------------------------------------------------------


def test_p1_118_tutorial_engine_restart_and_cancelled_advance_timer(qtbot, tmp_path, monkeypatch):
    cfg_file = tmp_path / "atbcmder.xml"
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_file)
    monkeypatch.setattr("atbcmder.core.config.resolve_config_directory", lambda: tmp_path)
    from atbcmder.core.config import Config
    Config._instance = None

    win = QMainWindow()
    win.resize(640, 480)
    qtbot.addWidget(win)
    win.show()

    steps = [
        TutorialStep("s1", "ch1", "Step 1", "Desc 1", "window_center", "interactive", expected_command="cm_NewTab"),
        TutorialStep("s2", "ch1", "Step 2", "Desc 2", "window_center", "observe"),
    ]
    engine = TutorialEngine(win)
    engine._steps = steps
    engine.advance_delay_ms = 200

    # Trigger match then stop before 200ms timer fires, then restart
    engine.start(0)
    engine.handle_command_executed("cm_NewTab")
    assert engine._advance_timer.isActive()
    engine.stop()
    assert not engine._advance_timer.isActive()

    # Restart after stop: pending timer must NOT fire, resize eventFilter & card listeners must work
    engine.start(0)
    qtbot.wait(300)
    assert engine.current_index == 0

    win.resize(900, 600)
    QApplication.processEvents()
    assert engine.overlay.width() == 900
    assert engine.overlay.height() == 600

    orig_lang = i18n.current_language()
    try:
        i18n.change_language("zh_CN")
        assert engine.overlay.card.exit_btn.text() == i18n.tr("Exit")

        # Finish and restart again: theme listener & event filter still active
        engine.finish()
        engine.start(0)
        win.resize(750, 550)
        QApplication.processEvents()
        assert engine.overlay.width() == 750
        ThemeManager.instance().theme_changed.emit("dark")
        assert engine.overlay.card._theme_connected is True
    finally:
        engine.stop()
        i18n.change_language(orig_lang)


def test_open_audio_paths_prepends_without_restoring_background_player(
    isolated_main_win, tmp_path, monkeypatch
) -> None:
    from PySide6.QtMultimedia import QMediaPlayer

    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)
    song_a = tmp_path / "song_a.mp3"
    song_b = tmp_path / "song_b.mp3"
    song_a.write_bytes(b"ID3")
    song_b.write_bytes(b"ID3")

    isolated_main_win._open_audio_paths([str(song_a)])
    dlg = isolated_main_win._active_audio_player
    assert dlg is not None
    try:
        # Move player to background mini-bar
        dlg._on_background_clicked()
        assert not dlg.isVisible()
        assert not isolated_main_win._audio_bg_widget.isHidden()

        # Pressing F3 (cmd_View) on song B prepends and plays B without popping dialog back up
        model = isolated_main_win.active_panel.current_model()
        model._entries = [FileEntry.virtual("song_b.mp3", is_dir=False, size=3, path=str(song_b))]
        model._selected = {0}
        isolated_main_win.cmd_View()

        assert isolated_main_win._active_audio_player is dlg
        assert dlg.filepaths == [str(song_b), str(song_a)]
        assert dlg.current_index == 0
        assert not dlg.isVisible()
        assert not isolated_main_win._audio_bg_widget.isHidden()
        assert "song_b.mp3" in isolated_main_win._audio_marquee_label.text()
    finally:
        dlg.cleanup()
        dlg.close()
        isolated_main_win._on_audio_player_finished()


def test_search_view_audio_delegates_to_open_audio_paths(
    isolated_main_win, tmp_path
) -> None:
    song = tmp_path / "found.mp3"
    song.write_bytes(b"ID3")
    mock_player = MagicMock()
    isolated_main_win._active_audio_player = mock_player

    isolated_main_win._on_search_view_file(str(song))

    mock_player.prepend_and_play.assert_called_once_with([str(song)])


def test_open_audio_paths_recreates_when_active_player_is_invalid(
    isolated_main_win, tmp_path, monkeypatch
) -> None:
    song = tmp_path / "fresh.mp3"
    song.write_bytes(b"ID3")
    dead_player = MagicMock()
    isolated_main_win._active_audio_player = dead_player
    new_player = MagicMock()

    monkeypatch.setattr("atbcmder.ui.main_window.shiboken_is_valid", lambda obj: obj is not dead_player)
    with patch("atbcmder.ui.main_window.AudioPlayerDialog", return_value=new_player) as mock_cls:
        isolated_main_win._open_audio_paths([str(song)])

    mock_cls.assert_called_once_with([str(song)], 0, isolated_main_win)
    dead_player.prepend_and_play.assert_not_called()
    new_player.show.assert_called_once()


def test_audio_track_change_after_closing_backgrounded_player_does_not_crash(
    isolated_main_win, tmp_path, monkeypatch
) -> None:
    from PySide6.QtMultimedia import QMediaPlayer

    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)
    song_a = tmp_path / "session_a.mp3"
    song_b = tmp_path / "session_b.mp3"
    song_a.write_bytes(b"ID3")
    song_b.write_bytes(b"ID3")

    # Session 1: open -> background -> restore -> close, then let Qt delete _audio_bg_widget.
    isolated_main_win._open_audio_paths([str(song_a)])
    dlg1 = isolated_main_win._active_audio_player
    assert dlg1 is not None
    dlg1._on_background_clicked()
    isolated_main_win._restore_audio_dialog()
    dlg1.cleanup()
    dlg1.close()
    isolated_main_win._on_audio_player_finished()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QApplication.processEvents()

    # Session 2: open new player and trigger prepend_and_play (emits track_changed).
    isolated_main_win._open_audio_paths([str(song_a)])
    dlg2 = isolated_main_win._active_audio_player
    assert dlg2 is not None
    try:
        isolated_main_win._open_audio_paths([str(song_b)])
        assert dlg2.filepaths == [str(song_b), str(song_a)]
        assert dlg2.current_index == 0
    finally:
        dlg2.cleanup()
        dlg2.close()
        isolated_main_win._on_audio_player_finished()
