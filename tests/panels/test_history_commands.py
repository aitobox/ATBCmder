import os
import tempfile
import shutil
from unittest.mock import patch
from atbcmder.ui.main_window import MainWindow

def test_history_commands(qtbot, monkeypatch):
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
            
            # Verify presence of all history and favorite tabs command methods
            assert hasattr(window, "cmd_DirHistory")
            assert hasattr(window, "cmd_DirHotList")
            assert hasattr(window, "cmd_WorkWithDirectoryHotlist")
            assert hasattr(window, "cmd_ViewHistory")
            assert hasattr(window, "cmd_ViewHistoryNext")
            assert hasattr(window, "cmd_ViewHistoryPrev")
            assert hasattr(window, "cmd_ViewSearches")
            assert hasattr(window, "cmd_DeleteSearches")
            assert hasattr(window, "cmd_AddNewSearch")
            assert hasattr(window, "cmd_LoadFavoriteTabs")
            assert hasattr(window, "cmd_SaveFavoriteTabs")
            assert hasattr(window, "cmd_NextFavoriteTabs")
            assert hasattr(window, "cmd_PreviousFavoriteTabs")
            assert hasattr(window, "cmd_ReloadFavoriteTabs")
            assert hasattr(window, "cmd_ResaveFavoriteTabs")

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)
