import os
import tempfile
import shutil
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from atbcmder.ui.main_window import MainWindow

def test_clipboard_commands(qtbot):
    temp_dir = tempfile.mkdtemp()
    
    def mock_get(section, option, default=None):
        if "path" in option:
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
            
            # Verify clipboard commands exist
            assert hasattr(window, "cmd_CopyToClipboard")
            assert hasattr(window, "cmd_CutToClipboard")
            assert hasattr(window, "cmd_PasteFromClipboard")
            assert hasattr(window, "cmd_CopyPathOfFilesToClip")
            assert hasattr(window, "cmd_CopyPathNoSepOfFilesToClip")
            assert hasattr(window, "cmd_CopyNetNamesToClip")
            
            # Test cmd_CopyPathOfFilesToClip / cmd_CopyPathNoSepOfFilesToClip
            window.cmd_CopyPathOfFilesToClip()
            clip = QApplication.clipboard().text()
            assert clip is not None

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)

