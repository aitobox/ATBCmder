"""The main window title names the open folders, not the app (issue #453)."""
import os
from unittest.mock import patch

import pytest

from atbcmder.ui.window_title import MAX_NAME_CHARS, folder_title, is_local_folder, window_title


@pytest.mark.parametrize(("path", "expected"), [
    ("/Users/ana/Documents", "Documents"),
    ("/Users/ana/Documents/", "Documents"),
    ("/", "/"),
    ("vfs:///Users/ana/backup.zip/photos", "photos"),
    ("sftp://ana:secret@example.com/home/ana/www", "www"),
    ("sftp://ana:secret@example.com/", "example.com"),
    ("vfs://ftp://bob:hunter2@ftp.example.org/pub", "pub"),
    ("webdav://carol@dav.example.net", "dav.example.net"),
    ("smb://dave:pw@nas.local/share", "share"),
])
def test_folder_title(path, expected):
    assert folder_title(path) == expected


@pytest.mark.parametrize("path", [
    "sftp://ana:secret@example.com/home/ana/www",
    "sftp://ana:secret@example.com/",
    "vfs://ftp://bob:hunter2@ftp.example.org/pub",
    "smb://dave:pw@nas.local/",
])
def test_network_titles_never_include_credentials(path):
    title = window_title(path, "/tmp")
    for secret in ("secret", "hunter2", "pw@", "ana:", "bob", "dave"):
        assert secret not in title


def test_title_reads_left_dash_right():
    assert window_title("/a/Projects", "/b/Downloads") == "Projects — Downloads"


def test_long_names_are_shortened_in_the_middle():
    name = "a" * 30 + "-middle-" + "z" * 30
    short = folder_title(f"/tmp/{name}")
    assert len(short) == MAX_NAME_CHARS
    assert short.startswith("aaaa") and short.endswith("zzzz") and "…" in short


def test_search_results_title():
    assert folder_title("search://") == "Search Results"


def test_is_local_folder():
    assert is_local_folder("/Users/ana")
    assert not is_local_folder("vfs:///x.zip/a")
    assert not is_local_folder("sftp://host/dir")
    assert not is_local_folder("search://")
    assert not is_local_folder("")


@pytest.fixture
def main_win(qapp, tmp_path):
    from atbcmder.core.config import Config
    from atbcmder.ui.main_window import MainWindow
    left, right = tmp_path / "LeftFolder", tmp_path / "RightFolder"
    left.mkdir()
    right.mkdir()
    cfg = Config()
    with patch.object(cfg, "save"):
        cfg.set("panels", "left_path", str(left))
        cfg.set("panels", "right_path", str(right))
        win = MainWindow()
        yield win, left, right
        win.close()


def test_main_window_title_follows_navigation(main_win, qtbot):
    win, left, right = main_win
    win.left_panel.current_model().navigate_to(str(left))
    win.right_panel.current_model().navigate_to(str(right))
    qtbot.waitUntil(lambda: win.windowTitle() == "LeftFolder — RightFolder", timeout=3000)
    sub = left / "Inner"
    sub.mkdir()
    win.left_panel.current_model().navigate_to(str(sub))
    qtbot.waitUntil(lambda: win.windowTitle() == "Inner — RightFolder", timeout=3000)
    assert win.windowTitle() != "ATBCmder"


def test_window_file_path_tracks_active_local_folder(main_win, qtbot):
    win, left, right = main_win
    win.left_panel.current_model().navigate_to(str(left))
    win.right_panel.current_model().navigate_to(str(right))
    win._set_active_panel(win.right_panel)
    qtbot.waitUntil(lambda: os.path.normpath(win.windowFilePath()) == os.path.normpath(str(right)), timeout=3000)
