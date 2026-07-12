import os
import tempfile
import shutil
from unittest.mock import patch
from PySide6.QtCore import Qt
from atbcmder.ui.main_window import MainWindow

def test_layout_commands(qtbot):
    temp_dir = tempfile.mkdtemp()
    
    def mock_get(section, option, default=None):
        if "path" in option:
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
            
            # Verify presence of layout commands
            assert hasattr(window, "cmd_MainFontZoomIn")
            assert hasattr(window, "cmd_MainFontZoomOut")
            assert hasattr(window, "cmd_HorizontalFilePanels")
            assert hasattr(window, "cmd_PanelsSplitterPerPos")
            
            # Test cmd_HorizontalFilePanels toggle
            window.cmd_HorizontalFilePanels(True)
            assert window.splitter.orientation() == Qt.Orientation.Vertical
            window.cmd_HorizontalFilePanels(False)
            assert window.splitter.orientation() == Qt.Orientation.Horizontal

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)
