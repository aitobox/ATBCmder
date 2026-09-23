import os
import tempfile
import shutil
from unittest.mock import patch
from PySide6.QtCore import Qt
from atbcmder.ui.main_window import MainWindow

def test_tab_commands(qtbot, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    temp_dir = os.path.realpath(tempfile.mkdtemp())
    os.makedirs(os.path.join(temp_dir, "sub"), exist_ok=True)
    
    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return temp_dir
        if "confirm_close_all" in keys:
            return False
        return default

    try:
        with patch('atbcmder.core.config.Config.get', side_effect=mock_get):
            window = MainWindow()
            qtbot.addWidget(window)
            window.show()
            
            # Wait for initial directory load to finish
            for panel in [window.left_panel, window.right_panel]:
                model = panel.current_model()
                qtbot.waitUntil(lambda: model.current_path == temp_dir and (model._loader is None or not model._loader.isRunning()), timeout=5000)
            
            panel = window.active_panel
            # Initially, there is 1 tab
            assert len(panel.tabs) == 1
            
            # Add a couple of tabs (one duplicate of temp_dir, one unique subdirectory)
            panel.add_tab(temp_dir)
            panel.add_tab(os.path.join(temp_dir, "sub"))
            assert len(panel.tabs) == 3
            
            # Test cmd_CloseDuplicateTabs
            window.cmd_CloseDuplicateTabs()
            assert len(panel.tabs) == 2 # The initial path + the unique sub tab
            
            # Test cmd_CloseAllTabs
            window.cmd_CloseAllTabs()
            assert len(panel.tabs) == 1
            
            # Test cmd_NextTab / cmd_PrevTab / cmd_ActivateTabByIndex
            panel.add_tab(temp_dir)
            assert panel.tab_widget.currentIndex() == 1
            window.cmd_PrevTab()
            from PySide6.QtWidgets import QApplication
            QApplication.processEvents()
            assert panel.tab_widget.currentIndex() == 0
            window.cmd_NextTab()
            assert panel.tab_widget.currentIndex() == 1
            window.cmd_ActivateTabByIndex(0)
            assert panel.tab_widget.currentIndex() == 0
            
            # Verify existence of other tab commands
            assert hasattr(window, "cmd_MoveTabLeft")
            assert hasattr(window, "cmd_MoveTabRight")
            assert hasattr(window, "cmd_RenameTab")
            assert hasattr(window, "cmd_OpenDirInNewTab")
            assert hasattr(window, "cmd_CopyAllTabsToOpposite")
            assert hasattr(window, "cmd_ShowTabsList")
            assert hasattr(window, "cmd_SetTabOptionNormal")
            assert hasattr(window, "cmd_SetTabOptionLock")
            assert hasattr(window, "cmd_SetTabOptionLockWithSubdirs")
            assert hasattr(window, "cmd_SetTabOptionLockNoNavigation")

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)

