import os
import tempfile
import shutil
from unittest.mock import patch
from atbcmder.ui.main_window import MainWindow

def test_system_commands(qtbot, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    temp_dir = os.path.realpath(tempfile.mkdtemp())
    
    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return temp_dir
        return default

    try:
        # Patch Config.get to return temp_dir for paths, and the default value for others
        with patch('atbcmder.core.config.Config.get', side_effect=mock_get):
            window = MainWindow()
            qtbot.addWidget(window)
            window.show()
            
            # Wait for initial directory load to finish
            for panel in [window.left_panel, window.right_panel]:
                model = panel.current_model()
                qtbot.waitUntil(lambda: model.current_path == temp_dir and (model._loader is None or not model._loader.isRunning()), timeout=5000)
            
            # Verify presence of system/shell command methods
            assert hasattr(window, "cmd_RunTerm")
            assert hasattr(window, "cmd_ShellExecute")
            assert hasattr(window, "cmd_Exit")
            assert hasattr(window, "cmd_Minimize")
            assert hasattr(window, "cmd_ContextMenu")
            assert hasattr(window, "cmd_ShowSysFiles")
            assert hasattr(window, "cmd_ShowMainMenu")
            assert hasattr(window, "cmd_ShowButtonMenu")
            
            # Test cmd_ShowSysFiles toggle
            with patch.object(window._cfg, "set") as mock_set:
                window.cmd_ShowSysFiles(True)
                mock_set.assert_any_call("view", "show_hidden", True)

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)
