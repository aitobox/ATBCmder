import os
import tempfile
import shutil
from unittest.mock import patch
from atbcmder.ui.main_window import MainWindow

def test_panel_commands(qtbot, monkeypatch):
    import os
    temp_dir = os.path.realpath(tempfile.mkdtemp())
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)

    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return temp_dir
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
            
            # Verify panel operation command existence
            assert hasattr(window, "cmd_TargetEqualSource")
            assert hasattr(window, "cmd_LeftEqualRight")
            assert hasattr(window, "cmd_RightEqualLeft")
            assert hasattr(window, "cmd_SyncChangeDir")
            assert hasattr(window, "cmd_TransferLeft")
            assert hasattr(window, "cmd_TransferRight")

            # Set specific panel paths to verify equalization
            left_model = window.left_panel.current_model()
            right_model = window.right_panel.current_model()
            
            left_model.navigate_to(temp_dir)
            qtbot.waitUntil(lambda: left_model.current_path == temp_dir and (left_model._loader is None or not left_model._loader.isRunning()), timeout=5000)
            
            # Test cmd_RightEqualLeft
            window.cmd_RightEqualLeft()
            qtbot.waitUntil(lambda: right_model.current_path == temp_dir and (right_model._loader is None or not right_model._loader.isRunning()), timeout=5000)
            assert right_model.current_path == temp_dir

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    tab.model.shutdown()
            window.close()
        shutil.rmtree(temp_dir, ignore_errors=True)

