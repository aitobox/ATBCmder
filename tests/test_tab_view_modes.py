import os
import pytest
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication
from atbcmder.ui.file_panel import FilePanel, FilePanelTab
from atbcmder.core.session_manager import TabState, PanelState, SessionManager, SessionState
from atbcmder.ui.main_window import MainWindow

def test_file_panel_tab_independent_view_modes(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)
    tab1 = panel.current_tab()
    assert tab1 is not None

    # tab1 starts in default columns view
    assert tab1.is_columns_view() is True
    assert tab1.is_brief_view() is False
    assert tab1.is_thumbnail_view() is False
    assert tab1.is_flat_view() is False
    assert tab1.get_tree_mode() == "none"

    # Set tab1 to brief view
    tab1.set_view_mode("brief")
    assert tab1.is_brief_view() is True
    assert tab1.is_columns_view() is False
    assert tab1.is_thumbnail_view() is False

    # Add new tab without tab_state -> should default to columns view
    panel.add_tab(str(tmp_path))
    assert len(panel.tabs) == 2
    tab2 = panel.tabs[1]
    assert tab2.is_columns_view() is True
    assert tab2.is_brief_view() is False
    assert tab2.is_thumbnail_view() is False

    # Setting tab2 to thumbnail view shouldn't affect tab1
    tab2.set_view_mode("thumbnail")
    assert tab2.is_thumbnail_view() is True
    assert tab2.is_columns_view() is False
    assert tab1.is_brief_view() is True
    assert tab1.is_thumbnail_view() is False

    # Flat view and tree mode independence
    tab1.set_flat_view(True)
    tab2.set_flat_view(False)
    assert tab1.is_flat_view() is True
    assert tab2.is_flat_view() is False

    tab1.set_tree_mode("split")
    assert tab1.get_tree_mode() == "split"
    assert tab2.get_tree_mode() == "none"

    # TabState collection from each tab
    s1 = tab1.collect_tab_state()
    s2 = tab2.collect_tab_state()

    assert s1.view_mode == "brief"
    assert s1.flat_view is True
    assert s1.tree_mode == "split"

    assert s2.view_mode == "thumbnail"
    assert s2.flat_view is False
    assert s2.tree_mode == "none"


def test_main_window_view_actions_state_sync_on_tab_change(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *args, **kwargs: None)
    win = MainWindow()
    qtbot.addWidget(win)

    win.left_panel.restore_state(PanelState(
        tabs=[
            TabState(path=str(tmp_path), view_mode="brief", sort_col=0, sort_order="asc", flat_view=True, tree_mode="split"),
            TabState(path=str(tmp_path), view_mode="thumbnail", sort_col=0, sort_order="asc", flat_view=False, tree_mode="none"),
        ],
        active_tab=0
    ))
    
    # Left panel tab 0 is active
    win._set_active_panel(win.left_panel)
    win._update_view_actions_state()
    
    def is_act_checked(cmd_id: str) -> bool:
        actions = win._cmd_actions.get(cmd_id, [])
        return any(a.isChecked() for a in actions if a.isCheckable())

    assert is_act_checked("cm_BriefView") is True
    assert is_act_checked("cm_ColumnsView") is False
    assert is_act_checked("cm_ThumbnailsView") is False
    assert is_act_checked("cm_FlatView") is True
    assert is_act_checked("cm_TreeViewSplit") is True

    # Switch to tab 1
    win.left_panel.tab_widget.setCurrentIndex(1)
    win._update_view_actions_state()

    assert is_act_checked("cm_BriefView") is False
    assert is_act_checked("cm_ColumnsView") is False
    assert is_act_checked("cm_ThumbnailsView") is True
    assert is_act_checked("cm_FlatView") is False
    assert is_act_checked("cm_TreeViewSplit") is False
    assert is_act_checked("cm_TreeView") is False

    # Switch view mode on active tab via command
    win.cmd_ColumnsView()
    assert is_act_checked("cm_ColumnsView") is True
    assert is_act_checked("cm_ThumbnailsView") is False
    assert is_act_checked("cm_BriefView") is False

    # Tab 0 should still be brief view
    assert win.left_panel.tabs[0].is_brief_view() is True

    win.close()


def test_session_save_and_restore_independent_tabs(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *args, **kwargs: None)
    session_file = tmp_path / "atbcmder_session.xml"
    monkeypatch.setattr(SessionManager, "SESSION_FILE", session_file)

    p1 = str(tmp_path / "d1")
    p2 = str(tmp_path / "d2")
    p3 = str(tmp_path / "d3")
    for p in (p1, p2, p3):
        os.makedirs(p, exist_ok=True)

    win = MainWindow()
    qtbot.addWidget(win)

    # Configure left panel with 2 tabs
    win.left_panel.restore_state(PanelState(
        tabs=[
            TabState(path=p1, view_mode="brief", sort_col=1, sort_order="desc", flat_view=True, tree_mode="split"),
            TabState(path=p2, view_mode="thumbnail", sort_col=0, sort_order="asc", flat_view=False, tree_mode="none"),
        ],
        active_tab=1
    ))
    # Configure right panel with 1 tab
    win.right_panel.restore_state(PanelState(
        tabs=[
            TabState(path=p3, view_mode="columns", sort_col=2, sort_order="asc", flat_view=False, tree_mode="tree_only"),
        ],
        active_tab=0
    ))

    # Save session via cmd_ConfigSavePos
    win.cmd_ConfigSavePos()
    assert session_file.exists()

    # Load session and verify data in SessionState
    loaded = SessionManager.load()
    assert loaded is not None
    assert len(loaded.left.tabs) == 2
    assert loaded.left.tabs[0].view_mode == "brief"
    assert loaded.left.tabs[0].flat_view is True
    assert loaded.left.tabs[0].tree_mode == "split"
    assert loaded.left.tabs[1].view_mode == "thumbnail"
    assert loaded.left.tabs[1].flat_view is False

    assert len(loaded.right.tabs) == 1
    assert loaded.right.tabs[0].view_mode in ("columns", "normal")
    assert loaded.right.tabs[0].tree_mode == "tree_only"

    # Create new window and restore
    win2 = MainWindow()
    qtbot.addWidget(win2)
    win2.left_panel.restore_state(loaded.left)
    win2.right_panel.restore_state(loaded.right)

    assert win2.left_panel.tabs[0].is_brief_view() is True
    assert win2.left_panel.tabs[0].is_flat_view() is True
    assert win2.left_panel.tabs[0].get_tree_mode() == "split"
    assert win2.left_panel.tabs[1].is_thumbnail_view() is True
    assert win2.left_panel.tabs[1].is_flat_view() is False

    assert win2.right_panel.tabs[0].is_columns_view() is True
    assert win2.right_panel.tabs[0].get_tree_mode() == "tree_only"

    win.close()
    win2.close()
