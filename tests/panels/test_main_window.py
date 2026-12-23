"""
Tests for main_window.py
Specifically focusing on the context menu and open with functionality.
"""
import sys
import pytest
from unittest.mock import patch, MagicMock

from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QApplication, QMessageBox, QDialogButtonBox

from atbcmder.ui.main_window import MainWindow

@pytest.fixture
def app(qapp):
    return qapp

@pytest.fixture
def main_win(app):
    with patch('atbcmder.core.config.Config.save'):
        win = MainWindow()
        yield win
        win.close()

def test_open_with_app_success(main_win):
    with patch('subprocess.Popen') as mock_popen:
        main_win._open_with_app('/test/app.app', ['/test/file.txt'])
        
        if sys.platform == "darwin":
            mock_popen.assert_called_once_with(["open", "-a", "/test/app.app", "/test/file.txt"])
        else:
            mock_popen.assert_called_once_with(["/test/app.app", "/test/file.txt"])

def test_open_with_app_failure(main_win):
    with patch('subprocess.Popen', side_effect=OSError("Test error")), \
         patch('PySide6.QtWidgets.QMessageBox.critical') as mock_critical:
        
        main_win._open_with_app('/test/app.app', ['/test/file.txt'])
        
        mock_critical.assert_called_once()
        args = mock_critical.call_args[0]
        assert "Test error" in args[2]

def test_open_with_other(main_win):
    with patch('PySide6.QtWidgets.QFileDialog.getOpenFileName', return_value=('/selected/app.exe', '')) as mock_dialog, \
         patch.object(main_win, '_open_with_app') as mock_open:
        
        main_win._open_with_other(['/test/file.txt'])
        
        mock_dialog.assert_called_once()
        mock_open.assert_called_once_with('/selected/app.exe', ['/test/file.txt'])
        
        # Check defaults based on platform
        call_args = mock_dialog.call_args[0]
        if sys.platform == 'darwin':
            assert call_args[2] == "/Applications"
        else:
            from pathlib import Path
            assert call_args[2] == str(Path.home())

def test_app_state_change_notifies_models(app, main_win):
    from PySide6.QtCore import Qt, QCoreApplication
    
    with patch.object(main_win.left_panel.current_model(), 'set_app_active') as mock_left, \
         patch.object(main_win.right_panel.current_model(), 'set_app_active') as mock_right:
        # Simulate inactive state
        QCoreApplication.instance().applicationStateChanged.emit(Qt.ApplicationState.ApplicationInactive)
        mock_left.assert_called_with(False)
        mock_right.assert_called_with(False)
        
        # Simulate active state
        QCoreApplication.instance().applicationStateChanged.emit(Qt.ApplicationState.ApplicationActive)
        mock_left.assert_called_with(True)
        mock_right.assert_called_with(True)

def test_startup_version_check_first_run(main_win):
    from atbcmder import __version__
    def cfg_get_side_effect(k, *args, **kwargs):
        if k == "System/LastVersion":
            return ""
        return False

    with patch.object(main_win._cfg, 'get', side_effect=cfg_get_side_effect), \
         patch.object(main_win._cfg, 'set') as mock_set, \
         patch.object(main_win._cfg, 'save') as mock_save, \
         patch('PySide6.QtCore.QTimer.singleShot') as mock_timer:
        
        main_win._check_for_updates_on_startup()
        
        mock_set.assert_called_with("System/LastVersion", __version__)
        mock_save.assert_called_once()
        mock_timer.assert_not_called()

def test_startup_version_check_upgrade(main_win):
    from atbcmder import __version__
    def cfg_get_side_effect(k, *args, **kwargs):
        if k == "System/LastVersion":
            return "0.0.1"
        return False

    with patch.object(main_win._cfg, 'get', side_effect=cfg_get_side_effect), \
         patch.object(main_win._cfg, 'set') as mock_set, \
         patch.object(main_win._cfg, 'save') as mock_save, \
         patch('PySide6.QtCore.QTimer.singleShot') as mock_timer:
        
        main_win._check_for_updates_on_startup()
        
        mock_set.assert_called_with("System/LastVersion", __version__)
        mock_save.assert_called_once()
        mock_timer.assert_not_called()

def test_startup_version_check_noop(main_win):
    from atbcmder import __version__
    def cfg_get_side_effect(k, *args, **kwargs):
        if k == "System/LastVersion":
            return __version__
        return False

    with patch.object(main_win._cfg, 'get', side_effect=cfg_get_side_effect), \
         patch.object(main_win._cfg, 'set') as mock_set, \
         patch.object(main_win._cfg, 'save') as mock_save, \
         patch('PySide6.QtCore.QTimer.singleShot') as mock_timer:
        
        main_win._check_for_updates_on_startup()
        
        mock_set.assert_not_called()
        mock_save.assert_not_called()
        mock_timer.assert_not_called()


def test_cmd_delete_default_button_is_yes(main_win):
    with patch.object(main_win, '_get_selected_or_current_paths', return_value=['/tmp/test_file.txt']):
        created_box = None

        def fake_exec(self):
            nonlocal created_box
            created_box = self
            return QMessageBox.StandardButton.No

        with patch.object(QMessageBox, 'exec', fake_exec):
            main_win.cmd_Delete()

        assert created_box is not None
        assert created_box.defaultButton() == created_box.button(QMessageBox.StandardButton.Yes)
        bb = created_box.findChild(QDialogButtonBox)
        assert bb is not None
        widgets = [bb.layout().itemAt(i).widget() for i in range(bb.layout().count()) if bb.layout().itemAt(i).widget()]
        assert widgets[0] == created_box.button(QMessageBox.StandardButton.Yes)
        assert widgets[1] == created_box.button(QMessageBox.StandardButton.No)


def test_cmd_delete_vfs_default_button_is_yes(main_win):
    with patch.object(main_win, '_get_selected_or_current_paths', return_value=['vfs://test/file.txt']):
        created_box = None

        def fake_exec(self):
            nonlocal created_box
            created_box = self
            return QMessageBox.StandardButton.No

        with patch.object(QMessageBox, 'exec', fake_exec):
            main_win.cmd_Delete()

        assert created_box is not None
        assert created_box.defaultButton() == created_box.button(QMessageBox.StandardButton.Yes)
        bb = created_box.findChild(QDialogButtonBox)
        assert bb is not None
        widgets = [bb.layout().itemAt(i).widget() for i in range(bb.layout().count()) if bb.layout().itemAt(i).widget()]
        assert widgets[0] == created_box.button(QMessageBox.StandardButton.Yes)
        assert widgets[1] == created_box.button(QMessageBox.StandardButton.No)


def test_cmd_file_assoc_opens_file_associations_page(main_win):
    with patch("atbcmder.ui.options.options_dialog.OptionsDialog.exec") as mock_exec, \
         patch("atbcmder.ui.options.options_dialog.OptionsDialog._switch_to_page") as mock_switch:
        main_win.cmd_FileAssoc()
        mock_switch.assert_called_once_with("File Associations")


def test_menu_file_assoc_action_triggers_file_associations(main_win):
    with patch.object(main_win, "cmd_FileAssoc") as mock_cmd:
        main_win.execute_command("cm_FileAssoc")
        mock_cmd.assert_called_once()


def test_file_assoc_aliases_trigger_file_associations(main_win):
    with patch.object(main_win, "cmd_FileAssoc") as mock_cmd:
        main_win.cmd_FileAssociation()
        mock_cmd.assert_called_once()

    with patch.object(main_win, "cmd_FileAssoc") as mock_cmd:
        main_win.cmd_OptionsFileAssociations()
        mock_cmd.assert_called_once()


def test_close_disconnects_app_state_and_skips_unused_vfs_manager(main_win, monkeypatch):
    from PySide6.QtCore import Qt, QCoreApplication
    from PySide6.QtGui import QCloseEvent
    from atbcmder.vfs import vfs_manager

    # When no VFSManager singleton exists, closing must not instantiate one.
    monkeypatch.setattr(vfs_manager.VFSManager, "_instance", None)
    get_instance_mock = MagicMock(side_effect=AssertionError("VFSManager.get_instance() should not be called"))
    monkeypatch.setattr(vfs_manager.VFSManager, "get_instance", get_instance_mock)

    left_model = main_win.left_panel.current_model()
    right_model = main_win.right_panel.current_model()
    with patch.object(left_model, "set_app_active") as mock_left, \
         patch.object(right_model, "set_app_active") as mock_right:
        main_win.closeEvent(QCloseEvent())
        get_instance_mock.assert_not_called()

        QCoreApplication.instance().applicationStateChanged.emit(Qt.ApplicationState.ApplicationInactive)
        mock_left.assert_not_called()
        mock_right.assert_not_called()
        assert left_model._watcher.directories() == []
        assert right_model._watcher.directories() == []

    # When a VFSManager singleton already exists, closing clears its cache.
    existing_vm = MagicMock()
    monkeypatch.setattr(vfs_manager.VFSManager, "_instance", existing_vm)
    main_win.closeEvent(QCloseEvent())
    existing_vm.clear_cache.assert_called_once()

