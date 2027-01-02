"""Quick View of files on a server: download with progress, cancel, size limits and errors."""
from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QMessageBox

from atbcmder.core import remote_preview
from atbcmder.core.fs_model import FileEntry
from atbcmder.core.stream_copy_worker import CancelledError
from atbcmder.ui import quick_view_panel
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer.text_panel import TextPanel
from atbcmder.vfs.vfs_manager import VFSManager
from tests.vfs._helpers import MiniFTPServer, ftp_server

TEXT = b"first line\nsecond line\n"


@pytest.fixture
def server() -> Iterator[MiniFTPServer]:
    VFSManager.reset_instance()
    yield from ftp_server("350")
    VFSManager.reset_instance()


@pytest.fixture
def view(qapp, monkeypatch) -> Iterator[QuickViewContainer]:
    monkeypatch.setattr(quick_view_panel, "REMOTE_SETTLE_MS", 1)
    container = QuickViewContainer()
    container.show()
    yield container
    container.cleanup()


def _uri(server: MiniFTPServer, name: str) -> str:
    return f"vfs://ftp://u:p@127.0.0.1:{server.port}/{name}"


def _wait(condition: Callable[[], object], seconds: float = 10) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        QCoreApplication.processEvents()
        time.sleep(0.002)


def _open(view: QuickViewContainer, server: MiniFTPServer, name: str, size: int) -> str:
    uri = _uri(server, name)
    view.load_file(uri, FileEntry.virtual(name, is_dir=False, size=size, path=uri))
    return uri


def _shows_text(view: QuickViewContainer) -> bool:
    panel = view._current_viewer_panel
    return isinstance(panel, TextPanel) and "second line" in panel.code_viewer.toPlainText()


def test_small_file_is_downloaded_and_removed_again(view, server):
    server.files["/notes.txt"] = TEXT
    uri = _open(view, server, "notes.txt", len(TEXT))
    assert view.stack.currentWidget() is view.remote_page
    assert view.remote_page.cancel_button.isVisible() and view.remote_page.progress_bar.isVisible()
    _wait(lambda: _shows_text(view))
    copy = view._local_path
    assert os.path.isfile(copy)

    view.quick_copy.copy_path.trigger()
    assert QCoreApplication.instance().clipboard().text() == uri  # not the temporary copy

    view.clear()
    view.load_file("")
    assert not os.path.exists(os.path.dirname(copy))


def test_cancel_stops_the_download_and_offers_it_again(view, server):
    server.files["/slow.txt"] = TEXT * 1000
    server.hold_retr()
    _open(view, server, "slow.txt", len(TEXT) * 1000)
    _wait(server.retr_started.is_set)
    _wait(lambda: view.remote_page.progress_bar.value() > 0)
    view.remote_page.cancel_button.click()
    assert not view.is_loading
    assert view.remote_page.start_button.isVisible() and not view.remote_page.progress_bar.isVisible()
    server.release_retr()
    server.retr_gate = None
    view.remote_page.start_button.click()
    _wait(lambda: _shows_text(view))


def test_large_file_waits_for_the_user(view, server, monkeypatch):
    monkeypatch.setattr(remote_preview, "auto_preview_limit", lambda: 10)
    server.files["/big.txt"] = TEXT
    _open(view, server, "big.txt", len(TEXT))
    QCoreApplication.processEvents()
    time.sleep(0.05)
    QCoreApplication.processEvents()
    assert not view.is_loading and not server.sent("RETR")
    assert "big.txt" in view.remote_page.message_label.text()
    view.remote_page.start_button.click()
    _wait(lambda: _shows_text(view))


def test_unknown_size_stops_at_the_limit(view, server, monkeypatch):
    monkeypatch.setattr(remote_preview, "auto_preview_limit", lambda: 100)
    server.files["/unknown.txt"] = TEXT * 1000
    _open(view, server, "unknown.txt", 0)
    _wait(lambda: not view.is_loading and not view._settle_timer.isActive())
    assert view._current_viewer_panel is None
    assert view.stack.currentWidget() is view.properties_widget


def test_lost_connection_is_explained_and_can_be_retried(view, server):
    server.files["/notes.txt"] = TEXT
    server.reject_logins = True
    _open(view, server, "notes.txt", len(TEXT))
    _wait(lambda: view.remote_page.start_button.isVisible())
    assert view.stack.currentWidget() is view.remote_page
    assert len(view.remote_page.message_label.text().splitlines()) >= 2  # what happened, and why
    server.reject_logins = False
    view.remote_page.start_button.click()
    _wait(lambda: _shows_text(view))


def test_moving_on_drops_the_download(view, server, tmp_path):
    server.files["/slow.txt"] = TEXT * 1000
    server.hold_retr()
    _open(view, server, "slow.txt", len(TEXT) * 1000)
    _wait(server.retr_started.is_set)
    local = tmp_path / "local.txt"
    local.write_bytes(TEXT)
    view.load_file(str(local))
    server.release_retr()
    _wait(lambda: _shows_text(view))
    time.sleep(0.1)
    QCoreApplication.processEvents()
    assert view._local_path == str(local) and _shows_text(view)


def test_files_without_a_viewer_and_passed_files_are_not_downloaded(view, server, monkeypatch):
    monkeypatch.setattr(quick_view_panel, "REMOTE_SETTLE_MS", 50)
    server.files["/a.txt"] = server.files["/disk.vmdk"] = TEXT
    _open(view, server, "a.txt", len(TEXT))
    _open(view, server, "disk.vmdk", len(TEXT))
    time.sleep(0.1)
    QCoreApplication.processEvents()
    assert view.stack.currentWidget() is view.properties_widget
    assert not server.sent("RETR")


def test_cancelled_download_leaves_no_file(server, tmp_path, monkeypatch):
    server.files["/slow.txt"] = TEXT * 1000
    folder = tmp_path / "preview"
    folder.mkdir()
    monkeypatch.setattr(remote_preview, "make_archive_temp_dir", lambda: str(folder))
    with pytest.raises(CancelledError):
        remote_preview.fetch(
            _uri(server, "slow.txt"), progress=lambda done: None, cancelled=lambda: bool(server.sent("RETR")))
    assert not folder.exists()


def test_viewer_asks_before_a_very_large_download(qapp, monkeypatch):
    from types import SimpleNamespace

    from atbcmder.ui.main_window import MainWindow

    uri = "vfs://sftp://host/film.mkv"
    entry = FileEntry.virtual("film.mkv", is_dir=False, size=5 * 1024**3, path=uri)
    window = SimpleNamespace(active_panel=SimpleNamespace(
        current_model=lambda: SimpleNamespace(get_active_entry=lambda: entry)))
    asked: list[str] = []

    def answer(_parent, _title, text):
        asked.append(text)
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", answer)
    assert not MainWindow._confirm_large_download(window, uri)
    assert "film.mkv" in asked[0] and "5" in asked[0]
    entry.size = 1000
    assert MainWindow._confirm_large_download(window, uri)
    assert len(asked) == 1


def test_main_window_previews_what_is_inside_an_archive(qapp, tmp_path):
    """Members and remote files need their panel entry; the path alone says too little about them."""
    import zipfile

    from atbcmder.ui.main_window import MainWindow

    archive = tmp_path / "pack.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("readme.txt", TEXT)
    window = MainWindow()
    try:
        window._set_active_panel(window.left_panel)
        model = window.left_panel.current_model()
        uri = f"vfs://{archive}/readme.txt"
        entry = FileEntry.virtual("readme.txt", is_dir=False, size=len(TEXT), path=uri)
        model.get_active_entry = lambda: entry
        window.execute_command("cm_QuickView")
        view = window.right_panel.findChild(QuickViewContainer)
        _wait(lambda: _shows_text(view))
        view.load_file("")
        window._pending_quick_view_path = uri
        window._on_quick_view_timer_timeout()
        _wait(lambda: _shows_text(view))
    finally:
        window.close()
