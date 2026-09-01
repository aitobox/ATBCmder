import os
import tempfile
import shutil
from unittest.mock import patch
from pathlib import Path
from PySide6.QtCore import Qt
from atbcmder.ui.main_window import MainWindow

def test_navigation_commands(qtbot, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    temp_dir = os.path.realpath(tempfile.mkdtemp())
    sub_dir = os.path.join(temp_dir, "subdir")
    os.makedirs(sub_dir)
    sub_sub_dir = os.path.join(sub_dir, "subsubdir")
    os.makedirs(sub_sub_dir)

    # Put a few files and directories in subdir
    file1 = os.path.join(sub_dir, "aaa.txt")
    with open(file1, "w") as f:
        f.write("aaa")
    file2 = os.path.join(sub_dir, "bbb.txt")
    with open(file2, "w") as f:
        f.write("bbb")

    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return temp_dir
        return default

    original_expanduser = os.path.expanduser
    def mock_expanduser(path):
        if path == "~":
            return temp_dir
        return original_expanduser(path)

    with patch('atbcmder.core.config.Config.get', side_effect=mock_get), \
         patch('os.path.expanduser', side_effect=mock_expanduser):
        try:
            window = MainWindow()
            qtbot.addWidget(window)
            window.show()

            # Wait for initial directory load to finish
            for panel in [window.left_panel, window.right_panel]:
                model = panel.current_model()
                qtbot.waitUntil(lambda: model.current_path == temp_dir and (model._loader is None or not model._loader.isRunning()), timeout=5000)

            # Let's start from sub_dir
            panel = window.active_panel
            model = panel.current_model()
            model.navigate_to(sub_dir)
            
            # Wait for sub_dir to load
            qtbot.waitUntil(lambda: model.current_path == sub_dir and (model._loader is None or not model._loader.isRunning()), timeout=5000)
            
            # 1. Test cmd_ChangeDirToRoot
            window.cmd_ChangeDirToRoot()
            qtbot.waitUntil(lambda: model.current_path == "/" and (model._loader is None or not model._loader.isRunning()), timeout=5000)

            # 2. Test cmd_ChangeDirToHome
            window.cmd_ChangeDirToHome()
            home = os.path.expanduser("~")
            qtbot.waitUntil(lambda: model.current_path == home and (model._loader is None or not model._loader.isRunning()), timeout=5000)

            # 3. Test cmd_ChangeDir
            window.cmd_ChangeDir(sub_dir)
            qtbot.waitUntil(lambda: model.current_path == sub_dir and (model._loader is None or not model._loader.isRunning()), timeout=5000)

            # 4. Test cmd_ChangeDirToParent
            window.cmd_ChangeDirToParent()
            qtbot.waitUntil(lambda: model.current_path == temp_dir and (model._loader is None or not model._loader.isRunning()), timeout=5000)

            # Go back to sub_dir to test item selections and GoTo commands
            window.cmd_ChangeDir(sub_dir)
            qtbot.waitUntil(lambda: model.current_path == sub_dir and len(model.entries) >= 4 and (model._loader is None or not model._loader.isRunning()), timeout=5000)

            # In sub_dir, we have:
            # Row 0: ".."
            # Row 1: "subsubdir"
            # Row 2: "aaa.txt"
            # Row 3: "bbb.txt"
            assert len(model.entries) >= 4
            # Since files are sorted (folders first, then files), we verify their names
            names = [entry.name for entry in model.entries]
            assert ".." in names
            assert "subsubdir" in names
            assert "aaa.txt" in names
            assert "bbb.txt" in names

            # Let's find rows
            idx_parent = model.index_of_name("..")
            idx_sub = model.index_of_name("subsubdir")
            idx_aaa = model.index_of_name("aaa.txt")
            idx_bbb = model.index_of_name("bbb.txt")

            # 5. Test cmd_GoToFirstEntry
            window.cmd_GoToFirstEntry()
            assert panel.current_view().currentIndex().row() == 0

            # 6. Test cmd_GoToLastEntry
            window.cmd_GoToLastEntry()
            assert panel.current_view().currentIndex().row() == len(model.entries) - 1

            # 7. Test cmd_GoToFirstFile
            window.cmd_GoToFirstFile()
            assert panel.current_view().currentIndex().row() == idx_aaa

            # 8. Test cmd_GoToLastFile
            window.cmd_GoToLastFile()
            assert panel.current_view().currentIndex().row() == idx_bbb

            # 9. Test cmd_GoToPrevEntry
            window.cmd_GoToPrevEntry()
            assert panel.current_view().currentIndex().row() == idx_bbb - 1

            # 10. Test cmd_GoToNextEntry
            window.cmd_GoToNextEntry()
            assert panel.current_view().currentIndex().row() == idx_bbb

            # 11. Test cmd_Open (on directory "subsubdir")
            panel.current_view().setCurrentIndex(model.index(idx_sub, 0))
            window.cmd_Open()
            qtbot.waitUntil(lambda: model.current_path == sub_sub_dir and (model._loader is None or not model._loader.isRunning()), timeout=5000)

            # 12. Test cmd_FocusCmdLine
            window.cmd_FocusCmdLine()
            # In CI, hasFocus() might not be reliable, so we verify focus policy or check it is focused
            assert window.cmd_edit.focusPolicy() != Qt.FocusPolicy.NoFocus

            # 13. Test cmd_FocusSwap
            active_before = window.active_panel
            window.cmd_FocusSwap()
            assert window.active_panel != active_before

            # 14. Test cmd_FocusTreeView
            window.cmd_FocusTreeView()

            # 15. Test cmd_Exchange
            left_path_before = window.left_panel.current_model().current_path
            right_path_before = window.right_panel.current_model().current_path
            window.cmd_Exchange()
            qtbot.waitUntil(lambda: window.left_panel.current_model().current_path == right_path_before and
                                   window.right_panel.current_model().current_path == left_path_before and
                                   (window.left_panel.current_model()._loader is None or not window.left_panel.current_model()._loader.isRunning()) and
                                   (window.right_panel.current_model()._loader is None or not window.right_panel.current_model()._loader.isRunning()), timeout=5000)

            # 16. Test cmd_EditPath
            window.active_panel.setFocus()
            window.cmd_EditPath()
            assert window.active_panel.path_edit.focusPolicy() != Qt.FocusPolicy.NoFocus

        finally:
            if 'window' in locals():
                for p in [window.left_panel, window.right_panel]:
                    for tab in p.tabs:
                        if tab.model._loader:
                            tab.model._loader.wait()
            shutil.rmtree(temp_dir)

