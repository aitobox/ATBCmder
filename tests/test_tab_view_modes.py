import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from atbcmder.ui.file_panel import FilePanel, FilePanelTab
from atbcmder.core.session_manager import TabState, PanelState, SessionManager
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
