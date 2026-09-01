import os
import tempfile
import shutil
from unittest.mock import patch
from PySide6.QtCore import Qt
from atbcmder.ui.main_window import MainWindow

def test_sorting_commands(qtbot, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    temp_dir = os.path.realpath(tempfile.mkdtemp())
    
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
            
            # Test cmd_SortByName
            window.cmd_SortByName()
            model = window.active_panel.current_model()
            assert model._sort_col == 0
            
            # Test cmd_SortByExt
            window.cmd_SortByExt()
            assert model._sort_col == 1
            
            # Test cmd_SortBySize
            window.cmd_SortBySize()
            assert model._sort_col == 2
            
            # Test cmd_SortByDate
            window.cmd_SortByDate()
            assert model._sort_col == 3
            
            # Test cmd_SortByAttr
            window.cmd_SortByAttr()
            assert model._sort_col == 4
            
            # Test cmd_ReverseOrder
            window.cmd_SortByName()
            assert model._sort_order == Qt.SortOrder.AscendingOrder
            window.cmd_ReverseOrder()
            assert model._sort_order == Qt.SortOrder.DescendingOrder
            
            # Test cmd_LeftSortByName / cmd_RightSortByName
            window.cmd_LeftSortByName()
            assert window.left_panel.current_model()._sort_col == 0
            window.cmd_RightSortByName()
            assert window.right_panel.current_model()._sort_col == 0

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)

