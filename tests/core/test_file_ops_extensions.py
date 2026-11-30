import os
import tempfile
import shutil
from unittest.mock import patch
from atbcmder.ui.main_window import MainWindow

def test_file_ops_extensions(qtbot, monkeypatch):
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
            
            # Verify presence of all file operations extensions command methods
            assert hasattr(window, "cmd_CopyNoAsk")
            assert hasattr(window, "cmd_CopySamePanel")
            # cm_RenameNoAsk aliases cm_MoveNoConfirm (Epic #318 follow-up #348).
            assert window.command_registry.get_info("cm_RenameNoAsk").status == "implemented"
            assert hasattr(window, "cmd_RenameOnly")
            assert hasattr(window, "cmd_EditNew")
            assert hasattr(window, "cmd_EditComment")
            assert hasattr(window, "cmd_CountDirContent")
            assert hasattr(window, "cmd_SetFileProperties")
            assert hasattr(window, "cmd_FileProperties")
            assert hasattr(window, "cmd_FileLinker")
            assert hasattr(window, "cmd_FileSpliter")
            assert hasattr(window, "cmd_ExtractFiles")
            assert hasattr(window, "cmd_PackFiles")
            assert hasattr(window, "cmd_TestArchive")
            assert hasattr(window, "cmd_CompareContents")

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)
