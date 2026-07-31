import os
import tempfile
import shutil
from unittest.mock import patch
from PySide6.QtCore import Qt
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.config import Config

def test_layout_commands(qtbot):
    temp_dir = tempfile.mkdtemp()
    
    real_get = Config.get
    def mock_get(self_cfg, section, option, *args, **kwargs):
        if "path" in option:
            return temp_dir
        return real_get(self_cfg, section, option, *args, **kwargs)

    try:
        with patch.object(Config, 'get', mock_get):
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
            assert window._horizontal_mode is True
            assert window._cfg.get("view", "horizontal_panels") is True

            window.cmd_HorizontalFilePanels(False)
            assert window.splitter.orientation() == Qt.Orientation.Horizontal
            assert window._horizontal_mode is False
            assert window._cfg.get("view", "horizontal_panels") is False

            # Test no-arg toggle
            window.cmd_HorizontalFilePanels()
            assert window.splitter.orientation() == Qt.Orientation.Vertical
            assert window._horizontal_mode is True
            assert window._cfg.get("view", "horizontal_panels") is True

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)


def test_horizontal_panels_middle_toolbar(qtbot):
    temp_dir = tempfile.mkdtemp()
    
    real_get = Config.get
    def mock_get(self_cfg, section, option, *args, **kwargs):
        if section == "middle_toolbar" and option == "use_classic_splitter":
            return False
        if "path" in option:
            return temp_dir
        return real_get(self_cfg, section, option, *args, **kwargs)

    try:
        with patch.object(Config, 'get', mock_get):
            window = MainWindow()
            qtbot.addWidget(window)
            window.show()

            from PySide6.QtWidgets import QBoxLayout
            assert window.panels_layout.direction() == QBoxLayout.Direction.LeftToRight
            
            window.cmd_HorizontalFilePanels(True)
            assert window.panels_layout.direction() == QBoxLayout.Direction.TopToBottom
            assert window.middle_toolbar_bar.layout.direction() == QBoxLayout.Direction.LeftToRight
            assert window._horizontal_mode is True
            assert window.middle_toolbar_bar._is_horizontal_panels is True

            window.cmd_HorizontalFilePanels(False)
            assert window.panels_layout.direction() == QBoxLayout.Direction.LeftToRight
            assert window.middle_toolbar_bar.layout.direction() == QBoxLayout.Direction.TopToBottom
            assert window._horizontal_mode is False
            assert window.middle_toolbar_bar._is_horizontal_panels is False
    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)
