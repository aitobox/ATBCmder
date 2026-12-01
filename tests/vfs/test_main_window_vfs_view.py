import os
import pytest
from unittest.mock import patch, MagicMock, ANY
from PySide6.QtWidgets import QMainWindow
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.fs_model import FileEntry

@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("tempfile.NamedTemporaryFile")
def test_open_vfs_file(mock_tempfile, mock_cache, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    
    mock_driver = MagicMock()
    mock_driver.local_path.return_value = None  # SFTP has no local mount
    mock_cache.get_or_connect.return_value = mock_driver
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread
    
    mock_temp = MagicMock()
    mock_temp.name = "/tmp/test.txt"
    mock_temp.__enter__.return_value = mock_temp
    mock_tempfile.return_value = mock_temp
    
    with patch.object(window, '_show_viewer') as mock_show_viewer:
        window._open_file("vfs://sftp://user@host/path/file.txt")
        
        mock_cache.get_or_connect.assert_called_with("vfs://sftp://user@host/path/file.txt")
        mock_driver.download.assert_called_with("/path/file.txt", "/tmp/test.txt", progress_callback=ANY)
        mock_show_viewer.assert_called()

@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("tempfile.NamedTemporaryFile")
def test_cmd_view_vfs_file(mock_tempfile, mock_cache, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    mock_driver = MagicMock()
    mock_driver.local_path.return_value = None  # SFTP has no local mount
    mock_cache.get_or_connect.return_value = mock_driver
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread

    mock_temp = MagicMock()
    mock_temp.name = "/tmp/test.txt"
    mock_temp.__enter__.return_value = mock_temp
    mock_tempfile.return_value = mock_temp

    vfs_entry = FileEntry.virtual("file.txt", is_dir=False, size=100, path="vfs://sftp://user@host/path/file.txt")
    model = window.active_panel.current_model()
    model._entries = [vfs_entry]
    view = window.active_panel.current_view()
    view.setCurrentIndex(model.index(0, 0))

    with patch.object(window, '_show_viewer') as mock_show_viewer:
        window.cmd_View()
        
        mock_cache.get_or_connect.assert_called_with("vfs://sftp://user@host/path/file.txt")
        mock_driver.download.assert_called_with("/path/file.txt", "/tmp/test.txt", progress_callback=ANY)
        mock_show_viewer.assert_called()

@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("tempfile.NamedTemporaryFile")
@patch("atbcmder.ui.main_window.EditorDialog")
def test_cmd_edit_vfs_file(mock_editor, mock_tempfile, mock_cache, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    mock_driver = MagicMock()
    mock_driver.local_path.return_value = None  # SFTP has no local mount
    mock_cache.get_or_connect.return_value = mock_driver
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread

    mock_temp = MagicMock()
    mock_temp.name = "/tmp/test.txt"
    mock_temp.__enter__.return_value = mock_temp
    mock_tempfile.return_value = mock_temp

    mock_dlg = MagicMock()
    mock_editor.return_value = mock_dlg

    vfs_entry = FileEntry.virtual("file.txt", is_dir=False, size=100, path="vfs://sftp://user@host/path/file.txt")
    model = window.active_panel.current_model()
    model._entries = [vfs_entry]
    view = window.active_panel.current_view()
    view.setCurrentIndex(model.index(0, 0))

    window.cmd_Edit()
    
    mock_cache.get_or_connect.assert_called_with("vfs://sftp://user@host/path/file.txt")
    mock_driver.download.assert_called_with("/path/file.txt", "/tmp/test.txt", progress_callback=ANY)
    mock_editor.assert_called_with("/tmp/test.txt", window)
    mock_dlg.show.assert_called_once()

def test_open_vfs_file_invalid_path(qtbot):
    """A vfs:// path naming no real archive member reports the failure instead of opening anything."""
    window = MainWindow()
    qtbot.addWidget(window)

    with patch.object(window, "_show_panel_message") as message, \
            patch.object(window, "_show_viewer") as show_viewer:
        window._open_file("vfs://invalid_path_without_scheme")
    message.assert_called_once()
    show_viewer.assert_not_called()

@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("atbcmder.ui.main_window.QMessageBox.critical")
def test_open_vfs_file_connect_failed(mock_critical, mock_cache, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    mock_cache.get_or_connect.return_value = None
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread

    window._open_file("vfs://sftp://user@host/path/file.txt")
    qtbot.waitUntil(lambda: mock_critical.called, timeout=5000)

@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("tempfile.NamedTemporaryFile")
@patch("atbcmder.ui.main_window.QMessageBox.critical")
def test_open_vfs_file_download_exception(mock_critical, mock_tempfile, mock_cache, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    mock_driver = MagicMock()
    mock_driver.local_path.return_value = None  # SFTP: no local mount → use slow path
    mock_driver.download.side_effect = RuntimeError("Connection timed out")
    mock_cache.get_or_connect.return_value = mock_driver
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread

    mock_temp = MagicMock()
    mock_temp.name = "/tmp/test.txt"
    mock_temp.__enter__.return_value = mock_temp
    mock_tempfile.return_value = mock_temp

    window._open_file("vfs://sftp://user@host/path/file.txt")
    mock_critical.assert_called_once()

@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("tempfile.NamedTemporaryFile")
def test_open_vfs_image_file(mock_tempfile, mock_cache, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    mock_driver = MagicMock()
    mock_driver.local_path.return_value = None  # SFTP has no local mount
    mock_cache.get_or_connect.return_value = mock_driver
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread

    mock_temp = MagicMock()
    mock_temp.name = "/tmp/photo.jpg"
    mock_temp.__enter__.return_value = mock_temp
    mock_tempfile.return_value = mock_temp

    with patch.object(window, '_show_viewer') as mock_show_viewer:
        window._open_file("vfs://sftp://user@host/path/photo.jpg")

        mock_cache.get_or_connect.assert_called_with("vfs://sftp://user@host/path/photo.jpg")
        mock_driver.download.assert_called_with("/path/photo.jpg", "/tmp/photo.jpg", progress_callback=ANY)
        mock_show_viewer.assert_called_once()


@patch("atbcmder.ui.main_window.VFSSessionCache")
def test_open_vfs_smb_fast_path(mock_cache, tmp_path, qtbot):
    """SambaMounter fast path: viewer opens the mounted local file directly, no download."""
    window = MainWindow()
    qtbot.addWidget(window)

    # Simulate a real file on the SMB mount point
    mounted_video = tmp_path / "movie.mp4"
    mounted_video.write_bytes(b"\x00" * 16)

    mock_driver = MagicMock()
    mock_driver.local_path.return_value = str(mounted_video)
    mock_cache.get_or_connect.return_value = mock_driver
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread

    with patch.object(window, '_show_viewer') as mock_show_viewer:
        with patch("atbcmder.core.file_type_detector.is_viewer_supported", return_value=True):
            with patch("atbcmder.ui.main_window.UniversalViewerDialog") as mock_dlg_cls:
                mock_dlg_cls.return_value = MagicMock()
                window._open_file("vfs://smb://server/share/movie.mp4")

    # Fast path: download() must never be called
    mock_driver.download.assert_not_called()
    mock_show_viewer.assert_called_once()



@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("atbcmder.ui.main_window.QMessageBox.critical")
def test_open_vfs_file_download_returns_false(mock_critical, mock_cache, tmp_path, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    mock_driver = MagicMock()
    mock_driver.download.return_value = False
    mock_cache.get_or_connect.return_value = mock_driver
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread

    result = window._download_vfs_temp("vfs://sftp://user@host/path/file.txt")
    assert result is None
    mock_critical.assert_called_once()


@patch("atbcmder.ui.main_window.VFSSessionCache")
@patch("atbcmder.ui.main_window.EditorDialog")
def test_cmd_edit_vfs_file_upload_on_save(mock_editor, mock_cache, tmp_path, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    mock_driver = MagicMock()
    mock_driver.download.return_value = True
    mock_driver.upload.return_value = True
    mock_cache.get_or_connect.return_value = mock_driver
    mock_cache.get_session.return_value = None  # no live session: connect off the GUI thread

    temp_file = tmp_path / "test.txt"
    temp_file.write_text("initial content")

    mock_dlg = MagicMock()
    mock_editor.return_value = mock_dlg

    vfs_entry = FileEntry.virtual("file.txt", is_dir=False, size=100, path="vfs://sftp://user@host/path/file.txt")
    model = window.active_panel.current_model()
    model._entries = [vfs_entry]
    view = window.active_panel.current_view()
    view.setCurrentIndex(model.index(0, 0))

    with patch("atbcmder.ui.main_window.tempfile.NamedTemporaryFile") as mock_tempfile:
        mock_temp = MagicMock()
        mock_temp.name = str(temp_file)
        mock_temp.__enter__.return_value = mock_temp
        mock_tempfile.return_value = mock_temp

        window.cmd_Edit()

        mock_driver.download.assert_called_with("/path/file.txt", str(temp_file), progress_callback=ANY)
        # Simulate user saving edited file
        temp_file.write_text("modified content")
        # Trigger file_saved signal callback on mock_dlg
        save_callback = mock_dlg.file_saved.connect.call_args[0][0]
        save_callback(str(temp_file))
        mock_driver.upload.assert_called_with(str(temp_file), "/path/file.txt", progress_callback=ANY)


def test_show_viewer_with_deleted_cpp_object(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    mock_deleted_viewer = MagicMock()
    mock_deleted_viewer.isVisible.side_effect = RuntimeError("libshiboken: Internal C++ object already deleted.")
    window._open_viewers = [mock_deleted_viewer]

    new_viewer = MagicMock()
    window._show_viewer(new_viewer)

    assert new_viewer in window._open_viewers
    assert mock_deleted_viewer not in window._open_viewers


def test_update_network_menu_state(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    with patch("atbcmder.vfs.session_cache.VFSSessionCache.iter_session_items", return_value=[]):
        # Local path, no sessions
        window.active_panel.current_model()._path = "/tmp"
        window._update_network_menu_state()
        assert not window.act_net_disconnect.isEnabled()

        # VFS path
        window.active_panel.current_model()._path = "vfs://sftp://user@host/path"
        window._update_network_menu_state()
        assert window.act_net_disconnect.isEnabled()

    with patch("atbcmder.vfs.session_cache.VFSSessionCache.iter_session_items", return_value=[("vfs://sftp://user@host/path", MagicMock())]):
        # Local path, but has active sessions
        window.active_panel.current_model()._path = "/tmp"
        window._update_network_menu_state()
        assert window.act_net_disconnect.isEnabled()


def test_cmd_network_disconnect_on_vfs_path(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    vfs_path = "vfs://sftp://user@host/remote/path"
    window.active_panel.current_model()._path = vfs_path

    with patch("atbcmder.vfs.session_cache.VFSSessionCache.disconnect") as mock_disconnect:
        with patch.object(window.active_panel.current_model(), "navigate_to") as mock_nav:
            window.cmd_NetworkDisconnect()
            mock_disconnect.assert_called_once_with(vfs_path)
            mock_nav.assert_called_once()


def test_cmd_network_disconnect_via_dialog_selection(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    window.active_panel.current_model()._path = "/tmp"
    session_key = "ftp://ftp.example.com:21"  # VFSSessionCache keys carry no vfs:// prefix

    with patch("atbcmder.vfs.session_cache.VFSSessionCache.iter_session_items", return_value=[(session_key, MagicMock())]):
        with patch("PySide6.QtWidgets.QInputDialog.getItem", return_value=(session_key, True)):
            with patch("atbcmder.vfs.session_cache.VFSSessionCache.disconnect_key") as mock_disconnect:
                window.cmd_NetworkDisconnect()
                mock_disconnect.assert_called_once_with(session_key, "")



# ---------------------------------------------------------------------------
# Archive VFS (vfs:///abs/archive.zip/member), upload failures, Shift+F3 (#365)
# ---------------------------------------------------------------------------

def _make_zip(tmp_path, member="docs/readme.txt", text="hello from the archive\n"):
    import zipfile
    archive = tmp_path / "bundle.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr(member, text)
    return archive, f"vfs://{archive}/{member}"


def test_is_archive_vfs_path_distinguishes_network_paths():
    from atbcmder.core.fs_loaders import is_archive_vfs_path
    assert is_archive_vfs_path("vfs:///Users/me/a.zip/inner.txt")
    assert not is_archive_vfs_path("vfs://sftp://host/path/file.txt")
    assert not is_archive_vfs_path("/Users/me/a.zip")


def test_discard_vfs_temp_removes_archive_extract_folder(tmp_path):
    from atbcmder.core.vfs_temp import discard_vfs_temp, make_archive_temp_dir
    session = make_archive_temp_dir()
    nested = os.path.join(session, "docs", "readme.txt")
    os.makedirs(os.path.dirname(nested))
    open(nested, "w").close()
    discard_vfs_temp(nested)
    assert not os.path.exists(session)


def test_cmd_view_archive_member_opens_extracted_copy(tmp_path, qtbot):
    _archive, uri = _make_zip(tmp_path)
    window = MainWindow()
    qtbot.addWidget(window)
    entry = FileEntry.virtual("readme.txt", is_dir=False, size=10, path=uri)
    model = window.active_panel.current_model()
    model._entries = [entry]
    window.active_panel.current_view().setCurrentIndex(model.index(0, 0))

    with patch.object(window, "_show_viewer") as show_viewer, \
            patch.object(window, "_connect_vfs_in_background") as connect:
        window.cmd_View()
    connect.assert_not_called()  # archive members never touch the network path
    viewer = show_viewer.call_args[0][0]
    assert viewer.filepath.endswith("readme.txt")
    with open(viewer.filepath, encoding="utf-8") as fh:
        assert fh.read() == "hello from the archive\n"
    viewer.close()


def test_edit_archive_member_is_read_only_with_banner(tmp_path, qtbot):
    _archive, uri = _make_zip(tmp_path)
    window = MainWindow()
    qtbot.addWidget(window)
    with patch.object(window, "_show_editor") as show_editor:
        editor = window._open_editor(uri)
    show_editor.assert_called_once()
    assert editor.code_editor.isReadOnly()
    assert editor._notice_label.isVisibleTo(editor)
    assert "archive" in editor._notice_label.text().lower()
    with patch("atbcmder.ui.editor.window.QMessageBox.information") as info:
        assert editor.save_file() is False
    info.assert_called_once()
    tmp_copy = editor.filepath
    editor.close()
    assert not os.path.exists(tmp_copy)


def test_failed_upload_keeps_editor_dirty_and_temp_file(tmp_path, qtbot):
    from PySide6.QtCore import QObject, Signal

    class _FakeEditor(QObject):
        file_saved = Signal(str)
        closed = Signal()

        def __init__(self):
            super().__init__()
            self.unsaved = False

        def mark_unsaved(self):
            self.unsaved = True

    window = MainWindow()
    qtbot.addWidget(window)
    tmp_file = tmp_path / "remote.txt"
    tmp_file.write_text("edited", encoding="utf-8")
    editor = _FakeEditor()
    window._wire_vfs_editor_temp_lifecycle(editor, "vfs://sftp://h/remote.txt", str(tmp_file))

    with patch.object(window, "_upload_vfs_temp", return_value=False) as upload, \
            patch.object(window, "_ask_retry_failed_upload", side_effect=[True, False]):
        editor.file_saved.emit(str(tmp_file))
    assert upload.call_count == 2  # one retry, then the user kept editing
    assert editor.unsaved is True

    with patch("atbcmder.ui.main_window.QMessageBox.warning") as warn:
        editor.closed.emit()
    warn.assert_called_once()
    assert tmp_file.exists()  # the only up-to-date copy is never deleted


def test_successful_upload_retry_clears_failure(tmp_path, qtbot):
    from PySide6.QtCore import QObject, Signal

    class _FakeEditor(QObject):
        file_saved = Signal(str)
        closed = Signal()

    window = MainWindow()
    qtbot.addWidget(window)
    tmp_file = tmp_path / "remote.txt"
    tmp_file.write_text("edited", encoding="utf-8")
    editor = _FakeEditor()
    window._wire_vfs_editor_temp_lifecycle(editor, "vfs://sftp://h/remote.txt", str(tmp_file))
    with patch.object(window, "_upload_vfs_temp", side_effect=[False, True]), \
            patch.object(window, "_ask_retry_failed_upload", return_value=True):
        editor.file_saved.emit(str(tmp_file))
    editor.closed.emit()
    assert not tmp_file.exists()


def test_shift_f3_is_its_own_command(qtbot):
    from atbcmder.core.cmd_registry import get_registry
    window = MainWindow()
    qtbot.addWidget(window)
    reg = get_registry()
    assert "Shift+F3" not in reg.get_info("cm_View").default_shortcuts
    assert "Shift+F3" in reg.get_info("cm_InternalViewer").default_shortcuts


def test_internal_viewer_skips_external_associations(tmp_path, qtbot):
    target = tmp_path / "notes.txt"
    target.write_text("x", encoding="utf-8")
    window = MainWindow()
    qtbot.addWidget(window)
    entry = FileEntry(filepath=str(target))
    model = window.active_panel.current_model()
    model._entries = [entry]
    window.active_panel.current_view().setCurrentIndex(model.index(0, 0))

    with patch.object(window, "_launch_associated_action") as launch, \
            patch.object(window, "_show_viewer") as show_viewer, \
            patch("atbcmder.core.file_associations.AssociationManager.get_action_for_mode",
                  return_value=MagicMock(is_internal=False)):
        window.cmd_InternalViewer()
    launch.assert_not_called()
    show_viewer.assert_called_once()
    show_viewer.call_args[0][0].close()


def test_cmd_view_opens_images_in_universal_viewer(tmp_path, qtbot):
    from PySide6.QtGui import QColor, QImage
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    from atbcmder.ui.universal_viewer.image_panel import ImagePanel

    img_path = tmp_path / "photo.png"
    img = QImage(8, 8, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(img_path))
    window = MainWindow()
    qtbot.addWidget(window)
    model = window.active_panel.current_model()
    model._entries = [FileEntry(filepath=str(img_path))]
    window.active_panel.current_view().setCurrentIndex(model.index(0, 0))
    with patch.object(window, "_show_viewer") as show_viewer, \
            patch("atbcmder.core.file_associations.AssociationManager.get_action_for_mode", return_value=None):
        window.cmd_View()
    viewer = show_viewer.call_args[0][0]
    assert isinstance(viewer, UniversalViewerDialog)
    assert isinstance(viewer.stack.currentWidget(), ImagePanel)
    viewer.close()
