"""
Unit tests for VFS table model, loading_changed, model_error and StreamCopyWorker integration.
"""
from unittest.mock import MagicMock, patch

from atbcmder.ui.file_panel import FilePanel, FilePanelTab
from atbcmder.core.fs_model import DirectoryLoader
from atbcmder.core.vfs_table_model import VfsTableModel
from atbcmder.ui.main_window import MainWindow


def test_file_panel_tab_vfs_model_signals(qtbot, tmp_path):
    with patch.object(DirectoryLoader, "start"), \
         patch("atbcmder.core.fs_loaders.do_isdir", return_value=True), \
         patch("atbcmder.core.io_worker_pool.IoWorkerPool.submit"):
        tab = FilePanelTab(str(tmp_path))
        qtbot.addWidget(tab)

        assert hasattr(tab, "vfs_model")
        assert isinstance(tab.vfs_model, VfsTableModel)

        loading_emitted = []
        error_emitted = []

        tab.loading_changed.connect(loading_emitted.append)
        tab.model_error.connect(error_emitted.append)

        tab.vfs_model.loading_changed.emit(True)
        assert loading_emitted == [True]

        tab.vfs_model.model_error.emit("VFS Test Error")
        assert error_emitted == ["VFS Test Error"]


def test_file_panel_loading_indicator_and_error(qtbot, tmp_path):
    with patch.object(DirectoryLoader, "start"), \
         patch("atbcmder.core.fs_loaders.do_isdir", return_value=True), \
         patch("atbcmder.core.io_worker_pool.IoWorkerPool.submit"):
        panel = FilePanel(str(tmp_path))
        qtbot.addWidget(panel)

        assert hasattr(panel, "loading_bar")
        assert panel.loading_bar.isHidden()

        tab = panel.current_tab()
        tab.loading_changed.emit(True)
        panel._loading_timer.timeout.emit()
        assert not panel.loading_bar.isHidden()

        tab.loading_changed.emit(False)
        assert panel.loading_bar.isHidden()

        tab.model_error.emit("VFS Connection Failed")
        assert not panel.status_notify_label.isHidden()
        assert "VFS Connection Failed" in panel.status_notify_label.text()


def test_file_panel_inactive_background_tab_error_ignored(qtbot, tmp_path):
    with patch.object(DirectoryLoader, "start"), \
         patch("atbcmder.core.fs_loaders.do_isdir", return_value=True), \
         patch("atbcmder.core.io_worker_pool.IoWorkerPool.submit"):
        panel = FilePanel(str(tmp_path))
        qtbot.addWidget(panel)

        tab1 = panel.current_tab()

        # Add a second tab which becomes active
        panel.add_tab(str(tmp_path))
        tab2 = panel.current_tab()
        assert tab2 != tab1

        # Emit error on background Tab 1
        tab1.model_error.emit("Background Tab Error")
        assert panel.status_notify_label.isHidden() or "Background Tab Error" not in panel.status_notify_label.text()


def test_main_window_execute_copy_move_uses_stream_copy_worker(tmp_path):
    with patch.object(DirectoryLoader, "start"), \
         patch("atbcmder.core.fs_loaders.do_isdir", return_value=True), \
         patch("atbcmder.core.io_worker_pool.IoWorkerPool.submit"):
        win = MagicMock(spec=MainWindow)
        src = "vfs://sftp://user@host/remote/file.txt"
        dest = str(tmp_path)

        with patch("atbcmder.core.stream_copy_worker.StreamCopyWorker") as mock_worker_cls:
            mock_worker = MagicMock()
            mock_worker_cls.return_value = mock_worker

            MainWindow._execute_copy_move(win, [src], dest, move=False)

            mock_worker_cls.assert_called_once_with([src], dest, is_move=False, options=None)
            assert win._start_copy_move_worker.called
            worker_passed, title_passed = win._start_copy_move_worker.call_args[0]
            assert worker_passed == mock_worker


def test_main_window_handle_copy_move_vfs_dest_dir():
    dest_path = "vfs://webdav://admin@192.168.100.112:5244/dav/kuake/Videos"
    sources = ["/local/path/A.txt"]

    with patch("atbcmder.vfs.vfs_manager.VFSManager.get_fs") as mock_get_fs:
        win = MagicMock(spec=MainWindow)
        win._get_selected_or_current_paths.return_value = sources
        win._opposite_panel.return_value.current_model.return_value.current_path = dest_path
        mock_dlg = MagicMock()
        mock_dlg.result.accepted = True
        mock_dlg.result.dest_path = dest_path
        mock_dlg.result.options = None
        mock_dlg.result.queue_index = None

        with patch("atbcmder.ui.main_window.CopyDialog", return_value=mock_dlg):
            MainWindow._handle_copy_move(win, move=False)

            mock_get_fs.assert_not_called()
            win._execute_copy_move.assert_called_once_with(sources, dest_path, False, None)

            win._execute_copy_move.reset_mock()
            mock_dlg.result.dest_path = dest_path + "/B.txt"

            MainWindow._handle_copy_move(win, move=False)

            mock_get_fs.assert_not_called()
            win._execute_copy_move.assert_called_once_with(
                sources, dest_path + "/B.txt", False, None, dest_may_be_file=True
            )

