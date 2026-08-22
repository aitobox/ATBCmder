import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from atbcmder.ui.file_panel import FilePanel, FilePanelTab
from atbcmder.core.session_manager import TabState, PanelState, SessionManager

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
