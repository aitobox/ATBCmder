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

@patch("atbcmder.ui.main_window.QMessageBox.critical")
def test_open_vfs_file_invalid_path(mock_critical, qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    
    window._open_file("vfs://invalid_path_without_scheme")
    qtbot.waitUntil(lambda: mock_critical.called, timeout=5000)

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

