import os
import tempfile
import shutil
from unittest.mock import patch
from atbcmder.ui.main_window import MainWindow

def test_cmdline_commands(qtbot, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    temp_dir = os.path.realpath(tempfile.mkdtemp())
    
    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return temp_dir
        return default

    try:
        # Patch Config.get to always return temp_dir for paths
        with patch('atbcmder.core.config.Config.get', side_effect=mock_get):
            window = MainWindow()
            qtbot.addWidget(window)
            window.show()
            
            # Wait for initial directory load to finish
            for panel in [window.left_panel, window.right_panel]:
                model = panel.current_model()
                qtbot.waitUntil(lambda: model.current_path == temp_dir and (model._loader is None or not model._loader.isRunning()), timeout=5000)
            
            # Verify presence of all command line integration command methods
            assert hasattr(window, "cmd_CmdLineNext")
            assert hasattr(window, "cmd_CmdLinePrev")
            assert hasattr(window, "cmd_AddFilenameToCmdLine")
            assert hasattr(window, "cmd_AddPathToCmdLine")
            assert hasattr(window, "cmd_AddPathAndFilenameToCmdLine")
            assert hasattr(window, "cmd_ShowCmdLineHistory")
            assert hasattr(window, "cmd_ConfirmCommandLine")
            assert hasattr(window, "cmd_ToggleFullscreenConsole")
            
            # Test cmd_AddPathToCmdLine
            window.cmd_AddPathToCmdLine()
            assert temp_dir in window.cmd_edit.text()

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)
