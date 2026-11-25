import os
import tempfile
import shutil
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog
from atbcmder.ui.main_window import MainWindow

def test_misc_commands(qtbot, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    temp_dir = os.path.realpath(tempfile.mkdtemp())

    def mock_get(*keys, default=None):
        key = "/".join(keys)
        if "left_path" in key or "right_path" in key:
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

            # Verify presence of misc commands
            assert hasattr(window, "cmd_Benchmark")
            assert hasattr(window, "cmd_DoAnyCmCommand")
            assert hasattr(window, "cmd_Keyboard")
            assert hasattr(window, "cmd_ConfigHotKeys")

            # Test cmd_DoAnyCmCommand — auto-close any modal dialog that pops up
            QTimer.singleShot(0, lambda: _close_all_dialogs(window))
            window.cmd_DoAnyCmCommand("cm_Keyboard")

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)

def _close_all_dialogs(window):
    """Find and close any open modal dialogs."""
    from PySide6.QtWidgets import QApplication
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, QDialog) and widget.isModal():
            widget.reject()
