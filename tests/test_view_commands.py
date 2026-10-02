import os
import tempfile
import shutil
from unittest.mock import patch
from PySide6.QtCore import Qt
from atbcmder.core.i18n import tr
from atbcmder.ui.main_window import MainWindow

def test_view_commands(qtbot, monkeypatch):
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *args, **kwargs: None)
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    temp_dir = tempfile.mkdtemp()
    
    def mock_get(section, option=None, default=None):
        if option and "path" in option:
            return temp_dir
        if isinstance(section, str) and "path" in section:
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
            
            # Test brief views
            window.cmd_LeftBriefView(True)
            assert window.left_panel.current_tab().is_brief_view() is True
            window.cmd_LeftBriefView(False)
            assert window.left_panel.current_tab().is_brief_view() is False
            
            window.cmd_RightBriefView(True)
            assert window.right_panel.current_tab().is_brief_view() is True
            
            # Test flat views
            window.cmd_LeftFlatView(True)
            assert window.left_panel.current_model().flat_view is True
            window.cmd_LeftFlatView(False)
            assert window.left_panel.current_model().flat_view is False
            
            window.cmd_RightFlatView(True)
            assert window.right_panel.current_model().flat_view is True
            
            # Test Tree Views
            window._set_active_panel(window.left_panel)
            window.cmd_TreeView(True)
            assert window.left_panel.current_tab().get_tree_mode() == "tree_only"
            assert not window.left_panel.current_tab().tree_view.isHidden()
            assert window.left_panel.current_tab().stacked.isHidden()
            window.cmd_TreeView(False)
            assert window.left_panel.current_tab().get_tree_mode() == "none"
            assert window.left_panel.current_tab().tree_view.isHidden()
            assert not window.left_panel.current_tab().stacked.isHidden()

            window.cmd_TreeViewSplit(True)
            assert window.left_panel.current_tab().get_tree_mode() == "split"
            assert not window.left_panel.current_tab().tree_view.isHidden()
            assert not window.left_panel.current_tab().stacked.isHidden()
            window.cmd_TreeViewSplit(False)
            assert window.left_panel.current_tab().get_tree_mode() == "none"
            assert window.left_panel.current_tab().tree_view.isHidden()
            assert not window.left_panel.current_tab().stacked.isHidden()
            
            window.cmd_TreeViewBoth(True)
            assert window.left_panel.current_tab().get_tree_mode() == "split"
            assert not window.left_panel.current_tab().tree_view.isHidden()
            assert not window.left_panel.current_tab().stacked.isHidden()
            assert window.right_panel.current_tab().get_tree_mode() == "split"
            assert not window.right_panel.current_tab().tree_view.isHidden()
            assert not window.right_panel.current_tab().stacked.isHidden()
            window.cmd_TreeViewBoth(False)
            assert window.left_panel.current_tab().get_tree_mode() == "none"
            assert window.left_panel.current_tab().tree_view.isHidden()
            assert not window.left_panel.current_tab().stacked.isHidden()
            assert window.right_panel.current_tab().get_tree_mode() == "none"
            assert window.right_panel.current_tab().tree_view.isHidden()
            assert not window.right_panel.current_tab().stacked.isHidden()

            # Verify existence of other view commands
            assert hasattr(window, "cmd_ColumnsView")
            assert hasattr(window, "cmd_ThumbnailsView")
            assert hasattr(window, "cmd_QuickView")
            assert hasattr(window, "cmd_QuickSearch")
            assert hasattr(window, "cmd_QuickFilter")
            assert hasattr(window, "cmd_LeftColumnsView")
            assert hasattr(window, "cmd_LeftThumbView")
            assert hasattr(window, "cmd_RightColumnsView")
            assert hasattr(window, "cmd_RightThumbView")
            assert hasattr(window, "cmd_FlatViewSel")

            window._set_active_panel(window.left_panel)
            window.execute_command("cm_QuickSearch")
            assert window.left_panel.quick_search_overlay.isVisible()
            assert not window.right_panel.quick_search_overlay.isVisible()
            qtbot.keyClicks(window.left_panel.quick_search_overlay.edit, "travel")
            expected_search = tr("SEARCH")
            assert window.left_panel.quick_status_label.text() in (f"({expected_search}: travel)", "(SEARCH: travel)")

            qtbot.keyClick(window.left_panel.quick_search_overlay.edit, Qt.Key.Key_Tab)
            qtbot.waitUntil(lambda: window.active_panel is window.right_panel, timeout=1000)
            qtbot.wait(50)
            assert window.active_panel is window.right_panel
            assert not window.left_panel.quick_search_overlay.isVisible()
            assert not window.left_panel.current_view().hasFocus()

            window.execute_command("cm_QuickFilter")
            assert window.right_panel.quick_search_overlay.isVisible()
            assert window.right_panel.quick_search_overlay.mode == "filter"
            assert not window.left_panel.quick_search_overlay.isVisible()

    finally:
        if 'window' in locals():
            for p in [window.left_panel, window.right_panel]:
                for tab in p.tabs:
                    if tab.model._loader:
                        tab.model._loader.wait()
        shutil.rmtree(temp_dir)
