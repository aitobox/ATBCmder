"""Comprehensive tests for FileTailWatcher and ViewerFileNavigator in universal_viewer."""
from __future__ import annotations

import os
import time
import pytest
from PySide6.QtCore import QCoreApplication

from atbcmder.ui.universal_viewer import FileTailWatcher, ViewerFileNavigator
from atbcmder.ui.universal_viewer.file_navigator import _natural_sort_key


# ============================================================================
# ViewerFileNavigator Tests
# ============================================================================

def test_natural_sort_key():
    filenames = ["file10.txt", "file2.txt", "file1.txt", "FILE20.txt", "file3.txt"]
    sorted_files = sorted(filenames, key=_natural_sort_key)
    assert sorted_files == ["file1.txt", "file2.txt", "file3.txt", "file10.txt", "FILE20.txt"]


def test_file_navigator_explicit_list(tmp_path):
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f3 = tmp_path / "c.txt"
    f1.write_text("1")
    f2.write_text("2")
    f3.write_text("3")

    nav = ViewerFileNavigator(str(f2), [str(f1), str(f2), str(f3)])

    assert nav.has_next() is True
    assert nav.has_prev() is True
    assert nav.current_index == 1
    assert nav.total_files == 3
    assert nav.current_file == os.path.abspath(str(f2))
    assert nav.file_list == [os.path.abspath(str(f1)), os.path.abspath(str(f2)), os.path.abspath(str(f3))]

    # Advance
    assert nav.next_file() == os.path.abspath(str(f3))
    assert nav.has_next() is False
    assert nav.next_file() is None
    assert nav.current_index == 2

    # Go back
    assert nav.prev_file() == os.path.abspath(str(f2))
    assert nav.has_prev() is True
    assert nav.prev_file() == os.path.abspath(str(f1))
    assert nav.has_prev() is False
    assert nav.prev_file() is None
    assert nav.current_index == 0


def test_file_navigator_dir_scan_with_natural_sorting(tmp_path):
    # Create files and a subdirectory
    subdir = tmp_path / "subdir"
    subdir.mkdir()
    (subdir / "nested.txt").write_text("nested")

    f1 = tmp_path / "log1.txt"
    f2 = tmp_path / "log2.txt"
    f10 = tmp_path / "log10.txt"
    f20 = tmp_path / "log20.txt"
    f1.write_text("1")
    f2.write_text("2")
    f10.write_text("10")
    f20.write_text("20")

    nav = ViewerFileNavigator()
    nav.set_context(str(f2))

    assert nav.total_files == 4
    # Ensure subdirectory was excluded
    for f in nav.file_list:
        assert os.path.isfile(f)
        assert "subdir" not in os.path.basename(f)

    # Verify natural order: log1, log2, log10, log20
    assert nav.file_list == [
        os.path.abspath(str(f1)),
        os.path.abspath(str(f2)),
        os.path.abspath(str(f10)),
        os.path.abspath(str(f20)),
    ]
    assert nav.current_index == 1
    assert nav.current_file == os.path.abspath(str(f2))

    assert nav.next_file() == os.path.abspath(str(f10))
    assert nav.next_file() == os.path.abspath(str(f20))
    assert nav.has_next() is False


def test_file_navigator_edge_cases(tmp_path):
    nav = ViewerFileNavigator()

    # Empty path
    nav.set_context("")
    assert nav.current_file == ""
    assert nav.current_index == -1
    assert nav.total_files == 0
    assert nav.has_next() is False
    assert nav.has_prev() is False
    assert nav.next_file() is None
    assert nav.prev_file() is None

    # Single file in directory
    single = tmp_path / "only.txt"
    single.write_text("lone")
    nav.set_context(str(single))
    assert nav.total_files == 1
    assert nav.current_index == 0
    assert nav.current_file == os.path.abspath(str(single))
    assert nav.has_next() is False
    assert nav.has_prev() is False

    # Current path not in explicit file_list -> prepended
    f1 = tmp_path / "other.txt"
    f1.write_text("other")
    nav.set_context(str(single), [str(f1)])
    assert nav.total_files == 2
    assert nav.current_index == 0
    assert nav.current_file == os.path.abspath(str(single))
    assert nav.next_file() == os.path.abspath(str(f1))

    # Non-existent directory
    missing_path = "/non_existent_dir_9999/test.txt"
    nav.set_context(missing_path)
    assert nav.total_files == 0
    assert nav.current_index == -1
    assert nav.current_file == ""


# ============================================================================
# FileTailWatcher Tests
# ============================================================================

def test_tail_watcher_append(tmp_path, qtbot):
    log_file = tmp_path / "app.log"
    log_file.write_text("initial\n")

    watcher = FileTailWatcher()
    watcher.start_tail(str(log_file), initial_offset=len("initial\n"), encoding="utf-8")
    assert watcher.is_tailing is True
    assert watcher.current_offset == len("initial\n")
    assert watcher.filepath == os.path.abspath(str(log_file))
    assert watcher.encoding == "utf-8"

    # Append new line
    with qtbot.waitSignal(watcher.tail_appended, timeout=2000) as blocker:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write("second line\n")
            f.flush()
        watcher.poll_now()

    assert blocker.args == ["second line\n"]
    assert watcher.current_offset == len("initial\nsecond line\n")

    # Another append with multiple lines
    with qtbot.waitSignal(watcher.tail_appended, timeout=2000) as blocker:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write("third line\nfourth line\n")
            f.flush()
        watcher.poll_now()

    assert blocker.args == ["third line\nfourth line\n"]

    watcher.stop_tail()
    assert watcher.is_tailing is False


def test_tail_watcher_truncation(tmp_path, qtbot):
    log_file = tmp_path / "rotate.log"
    log_file.write_text("line 1\nline 2\nline 3\nlong text here\n")
    initial_len = os.path.getsize(str(log_file))

    watcher = FileTailWatcher()
    watcher.start_tail(str(log_file), initial_offset=initial_len, encoding="utf-8")
    assert watcher.current_offset == initial_len

    # Truncate / rotate file
    with qtbot.waitSignal(watcher.file_truncated, timeout=2000):
        with open(log_file, "w", encoding="utf-8") as f:
            f.write("new 1\n")
            f.flush()
        watcher.poll_now()

    assert watcher.current_offset == 0

    # Next poll reads from 0
    with qtbot.waitSignal(watcher.tail_appended, timeout=2000) as blocker:
        watcher.poll_now()

    assert blocker.args == ["new 1\n"]
    assert watcher.current_offset == len("new 1\n")
    watcher.stop_tail()


def test_tail_watcher_file_deletion(tmp_path, qtbot):
    log_file = tmp_path / "temp.log"
    log_file.write_text("temp\n")

    watcher = FileTailWatcher()
    watcher.start_tail(str(log_file), initial_offset=0, encoding="utf-8")

    # Delete the file
    with qtbot.waitSignal(watcher.file_deleted, timeout=2000):
        os.remove(str(log_file))
        watcher.poll_now()

    watcher.stop_tail()


def test_tail_watcher_encoding_and_offsets(tmp_path, qtbot):
    log_file = tmp_path / "gbk.log"
    gbk_text = "测试中文字符日志\n"
    gbk_bytes = gbk_text.encode("gbk")
    with open(log_file, "wb") as f:
        f.write(gbk_bytes)

    watcher = FileTailWatcher()
    watcher.start_tail(str(log_file), initial_offset=0, encoding="gbk")
    assert watcher.encoding == "gbk"

    # Read from 0
    with qtbot.waitSignal(watcher.tail_appended, timeout=2000) as blocker:
        watcher.poll_now()

    assert blocker.args == [gbk_text]

    # Change encoding and set offset manually
    watcher.set_encoding("utf-8")
    assert watcher.encoding == "utf-8"
    watcher.set_offset(0)
    assert watcher.current_offset == 0

    watcher.stop_tail()


def test_tail_watcher_lifecycle_and_safeguards(tmp_path):
    f1 = tmp_path / "f1.log"
    f2 = tmp_path / "f2.log"
    f1.write_text("f1")
    f2.write_text("f2")

    watcher = FileTailWatcher()

    # poll_now when not active does nothing
    watcher.poll_now()

    # start tail
    watcher.start_tail(str(f1), 0)
    assert watcher.is_tailing is True
    assert watcher.filepath == os.path.abspath(str(f1))

    # start tail again with different file (re-arming)
    watcher.start_tail(str(f2), 0)
    assert watcher.is_tailing is True
    assert watcher.filepath == os.path.abspath(str(f2))

    # stop tail
    watcher.stop_tail()
    assert watcher.is_tailing is False
    assert watcher._timer.isActive() is False


# ---------------------------------------------------------------------------
# VFS URIs, wrap-around, selection sync and prefetch
# ---------------------------------------------------------------------------

def test_file_navigator_keeps_vfs_uris_intact():
    uris = [
        "vfs://sftp://host/home/a.txt",
        "vfs://sftp://host/home/b.txt",
        "vfs:///Users/me/archive.zip/c.txt",
    ]
    nav = ViewerFileNavigator(uris[1], uris)
    assert nav.current_file == uris[1]
    assert nav.file_list == uris
    assert nav.next_file() == uris[2]
    assert nav.prev_file() == uris[1]


def test_file_navigator_uri_without_list_is_standalone():
    nav = ViewerFileNavigator("vfs://ftp://host/x.bin")
    assert nav.file_list == ["vfs://ftp://host/x.bin"]
    assert not nav.has_next() and not nav.has_prev()


def test_file_navigator_wraps_when_enabled(tmp_path):
    files = [str(tmp_path / f"{n}.txt") for n in "abc"]
    nav = ViewerFileNavigator(files[2], files, wrap=True)
    assert nav.has_next()
    assert nav.peek_next() == files[0]
    assert nav.next_file() == files[0]
    assert nav.prev_file() == files[2]

    single = ViewerFileNavigator(files[0], [files[0]], wrap=True)
    assert not single.has_next()


def test_file_navigator_select_follows_external_switch(tmp_path):
    files = [str(tmp_path / f"{n}.mp4") for n in "ab"]
    nav = ViewerFileNavigator(files[0], files)
    nav.select(files[1])
    assert nav.current_index == 1
    extra = str(tmp_path / "z.mp4")
    nav.select(extra)
    assert nav.current_file == extra and nav.total_files == 3


def test_prefetch_file_head_reads_local_regular_files_only(tmp_path):
    from atbcmder.ui.universal_viewer.file_navigator import prefetch_file_head
    f = tmp_path / "big.bin"
    f.write_bytes(b"x" * 1000)
    assert prefetch_file_head(str(f), limit=100) == 100
    assert prefetch_file_head("vfs://sftp://h/a") == 0
    assert prefetch_file_head(str(tmp_path / "missing")) == 0
    assert prefetch_file_head(str(tmp_path)) == 0


def test_viewer_dialog_keeps_vfs_path_and_syncs_navigator(tmp_path, qtbot):
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    local = tmp_path / "a.txt"
    local.write_text("a")
    dlg = UniversalViewerDialog(str(local))
    qtbot.addWidget(dlg)
    uri = "vfs://sftp://host/b.txt"
    dlg.sync_current_file(uri)
    assert dlg.filepath == uri
    assert dlg.navigator.current_file == uri
    dlg.close()


def test_viewer_navigation_syncs_file_panel_cursor(tmp_path, qtbot, monkeypatch):
    from PySide6.QtWidgets import QMainWindow
    from atbcmder.core.config import Config
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

    class _Panel:
        def __init__(self):
            self.focused: list[str] = []

        def focus_file(self, path):
            self.focused.append(path)
            return True

    class _Owner(QMainWindow):
        def __init__(self):
            super().__init__()
            self.active_panel = _Panel()

    Config().set("viewer", "sync_panel_cursor", True)
    files = [tmp_path / "a.txt", tmp_path / "b.txt"]
    for f in files:
        f.write_text("x")
    owner = _Owner()
    qtbot.addWidget(owner)
    dlg = UniversalViewerDialog(str(files[0]), owner, file_list=[str(f) for f in files])
    dlg.navigate_next_file()
    assert owner.active_panel.focused == [str(files[1])]
    dlg.close()


def test_media_panel_leaves_n_and_p_to_the_viewer(qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from atbcmder.ui.universal_viewer.media_panel import MediaPanel
    panel = MediaPanel()
    qtbot.addWidget(panel)
    for key in (Qt.Key.Key_N, Qt.Key.Key_P):
        event = QKeyEvent(QKeyEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
        assert panel.handle_key_event(event) is False
    panel.cleanup()


# --- Properties -------------------------------------------------------------

from hypothesis import example, given  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from tests._strategies import digitish_text  # noqa: E402


@given(digitish_text())
@example("x1²")
def test_natural_sort_key_accepts_any_name(name):
    """Superscript and circled digits (``x1²``) once raised ValueError here."""
    _natural_sort_key(name)


@given(st.text(alphabet="abc_-. ", max_size=4), st.text(alphabet="abc_-. ", max_size=4),
       st.lists(st.integers(min_value=0, max_value=10**9), min_size=2, max_size=8, unique=True))
def test_natural_sort_key_orders_digit_runs_numerically(prefix, suffix, numbers):
    names = [f"{prefix}{n}{suffix}" for n in numbers]
    assert sorted(names, key=_natural_sort_key) == [f"{prefix}{n}{suffix}" for n in sorted(numbers)]
