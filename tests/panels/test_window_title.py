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
    title = window_title(path, "left")
    for secret in ("secret", "hunter2", "pw@", "ana:", "bob", "dave"):
        assert secret not in title


def test_title_includes_active_side_badge():
    assert window_title("/a/Projects", "left") == "[Left] Projects"
    assert window_title("/b/Downloads", "right") == "[Right] Downloads"
    assert window_title("/a/Projects") == "Projects"
    assert window_title("", "left") == "ATBCmder"
    assert window_title("") == "ATBCmder"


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
    qtbot.waitUntil(lambda: win.windowTitle() == "[Left] LeftFolder", timeout=3000)
    sub = left / "Inner"
    sub.mkdir()
    win.left_panel.current_model().navigate_to(str(sub))
    qtbot.waitUntil(lambda: win.windowTitle() == "[Left] Inner", timeout=3000)
    right_sub = right / "Other"
    right_sub.mkdir()
    win.right_panel.current_model().navigate_to(str(right_sub))
    qtbot.waitUntil(
        lambda: os.path.basename(win.right_panel.current_model().current_path) == "Other",
        timeout=3000,
    )
    assert win.windowTitle() == "[Left] Inner"
    assert win.windowTitle() != "ATBCmder"


def test_window_file_path_tracks_active_local_folder(main_win, qtbot):
    win, left, right = main_win
    win.left_panel.current_model().navigate_to(str(left))
    win.right_panel.current_model().navigate_to(str(right))
    win._set_active_panel(win.right_panel)
    qtbot.waitUntil(lambda: win.windowTitle() == "[Right] RightFolder", timeout=3000)
    qtbot.waitUntil(lambda: os.path.normpath(win.windowFilePath()) == os.path.normpath(str(right)), timeout=3000)
    win.toggle_panel_focus()
    qtbot.waitUntil(lambda: win.windowTitle() == "[Left] LeftFolder", timeout=3000)
    qtbot.waitUntil(lambda: os.path.normpath(win.windowFilePath()) == os.path.normpath(str(left)), timeout=3000)
    win.active_panel = win.right_panel
    assert win.windowTitle() == "[Right] RightFolder"


def test_window_title_side_badge_is_localized(main_win, qtbot):
    from atbcmder.core import i18n

    win, left, right = main_win
    prev_lang = i18n.current_language()
    try:
        i18n.set_language("zh_CN")
        win.left_panel.current_model().navigate_to(str(left))
        win.right_panel.current_model().navigate_to(str(right))
        win._set_active_panel(win.left_panel)
        win.retranslate_ui()
        assert win.windowTitle() == "[左] LeftFolder"
        win._set_active_panel(win.right_panel)
        assert win.windowTitle() == "[右] RightFolder"
    finally:
        i18n.set_language(prev_lang)
