import os
import tempfile
import shutil
import pytest
from unittest.mock import patch
from PySide6.QtCore import Qt
from atbcmder.ui.main_window import MainWindow

@pytest.fixture(autouse=True)
def mock_config_paths(tmp_path, monkeypatch):
    # Prevent session restore from overriding the test's temp directory
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    # Mock Config.get to always return the temporary test directory for paths
    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return str(tmp_path)
        return default
    with patch('atbcmder.core.config.Config.get', side_effect=mock_get):
        yield

def test_backspace_navigates_parent(qtbot, tmp_path):
    sub_dir = os.path.join(str(tmp_path), "subdir")
    os.makedirs(sub_dir)
    
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    # Navigate the active panel to the subdirectory
    active_panel = window.active_panel
    model = active_panel.current_model()
    model.navigate_to(sub_dir)
    
    # Wait for the subdirectory to load
    def check_subdir_loaded():
        assert model.current_path == sub_dir
        assert len(model.entries) > 0
    
    qtbot.waitUntil(check_subdir_loaded, timeout=5000)
    
    # Focus the active view
    view = active_panel.current_view()
    view.setFocus()
    
    # Send Backspace key trigger
    qtbot.keyClick(view, Qt.Key.Key_Backspace)
    
    # Wait for it to navigate to parent directory
    def check_parent_navigated():
        assert model.current_path == str(tmp_path)
    
    qtbot.waitUntil(check_parent_navigated, timeout=5000)
    
    for panel in [window.left_panel, window.right_panel]:
        for tab in panel.tabs:
            if tab.model._loader:
                tab.model._loader.wait()

def test_history_navigation_keys(qtbot, tmp_path):
    dir1 = os.path.join(str(tmp_path), "dir1")
    os.makedirs(dir1)
    dir2 = os.path.join(str(tmp_path), "dir2")
    os.makedirs(dir2)
    
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    panel = window.left_panel
    # Navigate: dir1 -> dir2
    model = panel.current_model()
    model.navigate_to(dir1)
    qtbot.waitUntil(lambda: model.current_path == dir1 and (model._loader is None or not model._loader.isRunning()), timeout=5000)
    model.navigate_to(dir2)
    qtbot.waitUntil(lambda: model.current_path == dir2 and (model._loader is None or not model._loader.isRunning()), timeout=5000)
    
    view = panel.current_view()
    view.setFocus()
    
    # Alt + Left -> goes back to dir1
    qtbot.keyClick(view, Qt.Key.Key_Left, modifier=Qt.KeyboardModifier.AltModifier)
    qtbot.waitUntil(lambda: panel.current_model().current_path == dir1 and (panel.current_model()._loader is None or not panel.current_model()._loader.isRunning()), timeout=5000)
    
    # Alt + Right -> goes forward to dir2
    qtbot.keyClick(view, Qt.Key.Key_Right, modifier=Qt.KeyboardModifier.AltModifier)
    qtbot.waitUntil(lambda: panel.current_model().current_path == dir2 and (panel.current_model()._loader is None or not panel.current_model()._loader.isRunning()), timeout=5000)
    
    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()

def test_cmd_arrow_history_navigation_keys(qtbot, tmp_path):
    dir1 = os.path.join(str(tmp_path), "dir1")
    os.makedirs(dir1)
    dir2 = os.path.join(str(tmp_path), "dir2")
    os.makedirs(dir2)

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    panel = window.left_panel
    model = panel.current_model()
    model.navigate_to(dir1)
    qtbot.waitUntil(lambda: model.current_path == dir1 and (model._loader is None or not model._loader.isRunning()), timeout=5000)
    model.navigate_to(dir2)
    qtbot.waitUntil(lambda: model.current_path == dir2 and (model._loader is None or not model._loader.isRunning()), timeout=5000)

    view = panel.current_view()
    view.setFocus()

    qtbot.keyClick(view, Qt.Key.Key_Left, modifier=Qt.KeyboardModifier.MetaModifier)
    qtbot.waitUntil(lambda: model.current_path == dir1 and (model._loader is None or not model._loader.isRunning()), timeout=5000)

    qtbot.keyClick(view, Qt.Key.Key_Right, modifier=Qt.KeyboardModifier.MetaModifier)
    qtbot.waitUntil(lambda: model.current_path == dir2 and (model._loader is None or not model._loader.isRunning()), timeout=5000)

    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()


def test_option_down_shows_history_popup(qtbot, tmp_path):
    dir1 = os.path.join(str(tmp_path), "dir1")
    os.makedirs(dir1)
    dir2 = os.path.join(str(tmp_path), "dir2")
    os.makedirs(dir2)

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    panel = window.left_panel
    model = panel.current_model()
    model.navigate_to(dir1)
    qtbot.waitUntil(lambda: model.current_path == dir1 and (model._loader is None or not model._loader.isRunning()), timeout=5000)
    model.navigate_to(dir2)
    qtbot.waitUntil(lambda: model.current_path == dir2 and (model._loader is None or not model._loader.isRunning()), timeout=5000)

    calls = []
    panel._show_history_popup = lambda: calls.append(True)
    view = panel.current_view()
    view.setFocus()

    qtbot.keyClick(view, Qt.Key.Key_Down, modifier=Qt.KeyboardModifier.AltModifier)

    assert calls == [True]

    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()


def test_history_popup_action_navigates_to_recent_path(qtbot, tmp_path, monkeypatch):
    dir1 = os.path.join(str(tmp_path), "dir1")
    os.makedirs(dir1)
    dir2 = os.path.join(str(tmp_path), "dir2")
    os.makedirs(dir2)

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    panel = window.left_panel
    model = panel.current_model()
    model.navigate_to(dir1)
    qtbot.waitUntil(lambda: model.current_path == dir1 and (model._loader is None or not model._loader.isRunning()), timeout=5000)
    model.navigate_to(dir2)
    qtbot.waitUntil(lambda: model.current_path == dir2 and (model._loader is None or not model._loader.isRunning()), timeout=5000)

    class FakeSignal:
        def __init__(self):
            self.callback = None

        def connect(self, callback):
            self.callback = callback

    class FakeAction:
        def __init__(self, text):
            self.text = text
            self.enabled = True
            self.triggered = FakeSignal()

        def setEnabled(self, enabled):
            self.enabled = enabled

        def setFont(self, font):
            pass

        def font(self):
            from PySide6.QtGui import QFont
            return QFont()

        def setToolTip(self, tip):
            pass

    class FakeMenu:
        def __init__(self, parent=None):
            self.actions = []

        def setTitle(self, title):
            pass

        def addAction(self, text):
            action = FakeAction(text)
            self.actions.append(action)
            return action

        def addSeparator(self):
            pass

        def exec(self, pos):
            for action in self.actions:
                if action.enabled and action.triggered.callback:
                    action.triggered.callback(False)
                    break

    monkeypatch.setattr("atbcmder.ui.file_panel.QMenu", FakeMenu)

    panel._show_history_popup()

    qtbot.waitUntil(lambda: model.current_path == dir1 and (model._loader is None or not model._loader.isRunning()), timeout=5000)

    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()


def test_tab_create_and_close_keys(qtbot):
    from PySide6.QtWidgets import QApplication
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    window.raise_()
    QApplication.processEvents()

    panel = window.left_panel
    initial_tab_count = len(panel.tabs)

    # Focus left panel table and trigger Ctrl+T
    view = panel.current_view()
    view.setFocus()
    QApplication.processEvents()
    qtbot.keyClick(view, Qt.Key.Key_T, modifier=Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()

    # Wait for the tab count to change
    qtbot.waitUntil(lambda: len(panel.tabs) == initial_tab_count + 1, timeout=5000)

    # Trigger Ctrl+W to close active tab
    # Update view reference in case it changed
    view = panel.current_view()
    view.setFocus()
    QApplication.processEvents()
    qtbot.keyClick(view, Qt.Key.Key_W, modifier=Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()

    # Wait for the tab count to go back
    qtbot.waitUntil(lambda: len(panel.tabs) == initial_tab_count, timeout=5000)

    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()

def test_rename_shortcuts_trigger_dialog(qtbot, tmp_path):
    from PySide6.QtWidgets import QApplication
    src_file = tmp_path / "test.txt"
    src_file.write_text("content")

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    window.raise_()
    QApplication.processEvents()

    panel = window.left_panel
    model = panel.current_model()
    # Navigate model to the directory containing our test file
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(
        lambda: model.current_path == str(tmp_path) and (model._loader is None or not model._loader.isRunning()),
        timeout=5000,
    )

    view = panel.current_view()
    view.setFocus()
    QApplication.processEvents()

    with patch.object(window, "cmd_Rename") as mock_rename:
        qtbot.keyClick(view, Qt.Key.Key_F2)
        QApplication.processEvents()
        qtbot.waitUntil(lambda: mock_rename.call_count == 1, timeout=5000)

        qtbot.keyClick(view, Qt.Key.Key_F6, modifier=Qt.KeyboardModifier.ShiftModifier)
        QApplication.processEvents()
        qtbot.waitUntil(lambda: mock_rename.call_count == 2, timeout=5000)

    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()

def test_shift_arrows_select_files(qtbot, tmp_path):
    for name in ["aaa.txt", "bbb.txt", "ccc.txt"]:
        (tmp_path / name).write_text("x")

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    panel = window.left_panel
    model = panel.current_model()
    model.refresh()
    qtbot.waitUntil(
        lambda: model.current_path == str(tmp_path)
        and not model.is_loading,
        timeout=5000,
    )
    view = panel.current_view()
    view.setFocus()

    # Position cursor on row 1 (first real file)
    view.setCurrentIndex(model.index(1, 0))
    qtbot.waitUntil(lambda: view.currentIndex().row() == 1, timeout=5000)

    # Shift+Down: should toggle selection on row 1 and move focus to row 2
    qtbot.keyClick(view, Qt.Key.Key_Down, modifier=Qt.KeyboardModifier.ShiftModifier)
    qtbot.waitUntil(lambda: 1 in model.selected_indices, timeout=5000)
    assert view.currentIndex().row() == 2, "Focus should move to row 2"

    # Shift+Down again: toggle selection on row 2, move focus to row 3
    qtbot.keyClick(view, Qt.Key.Key_Down, modifier=Qt.KeyboardModifier.ShiftModifier)
    qtbot.waitUntil(lambda: 2 in model.selected_indices, timeout=5000)
    assert view.currentIndex().row() == 3, "Focus should move to row 3"

    # Shift+Up: toggle selection on row 3, move focus back to row 2
    qtbot.keyClick(view, Qt.Key.Key_Up, modifier=Qt.KeyboardModifier.ShiftModifier)
    qtbot.waitUntil(lambda: 3 in model.selected_indices, timeout=5000)
    assert view.currentIndex().row() == 2, "Focus should move back to row 2"

    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()

def test_standard_key_navigation(qtbot, tmp_path):
    # Create test directory and files
    dir1 = tmp_path / "dir1"
    dir1.mkdir()
    file1 = tmp_path / "file1.txt"
    file1.write_text("content")

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    panel = window.left_panel
    model = panel.current_model()
    # Force a refresh to ensure dir1 and file1.txt are loaded
    model.refresh()
    qtbot.waitUntil(lambda: model.current_path == str(tmp_path) and (model._loader is None or not model._loader.isRunning()), timeout=5000)

    view = panel.current_view()
    view.setFocus()
    
    # Start at row 0 ("..")
    view.setCurrentIndex(model.index(0, 0))
    qtbot.waitUntil(lambda: view.currentIndex().row() == 0, timeout=5000)

    # Down arrow -> row 1 ("dir1")
    qtbot.keyClick(view, Qt.Key.Key_Down)
    qtbot.waitUntil(lambda: view.currentIndex().row() == 1, timeout=5000)

    # Space -> select row 1 (cursor does not move to row 2 based on user request)
    assert 1 not in model.selected_indices
    qtbot.keyClick(view, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: 1 in model.selected_indices, timeout=5000)
    assert view.currentIndex().row() == 1



    # Enter (Return) on row 1 -> navigates into dir1
    qtbot.keyClick(view, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: model.current_path == str(dir1) and (model._loader is None or not model._loader.isRunning()), timeout=5000)

    for p in [window.left_panel, window.right_panel]:
        for tab in p.tabs:
            if tab.model._loader:
                tab.model._loader.wait()
