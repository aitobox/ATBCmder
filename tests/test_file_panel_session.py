import pytest
from atbcmder.ui.file_panel import FilePanel, FilePanelTab
from atbcmder.core.session_manager import TabState, PanelState
from PySide6.QtCore import Qt


def test_file_panel_state_collection(qtbot) -> None:
    panel = FilePanel("/tmp", None)
    qtbot.addWidget(panel)
    qtbot.wait(100)

    panel.add_tab("/var")
    panel.tabs[1].set_brief_view(True)
    panel.tab_widget.setCurrentIndex(1)

    state = panel.collect_state()
    assert state.active_tab == 1
    assert len(state.tabs) == 2
    assert state.tabs[1].view_mode == "brief"
    for tab in panel.tabs:
        tab.model.cleanup()


def test_file_panel_state_restore(qtbot) -> None:
    panel = FilePanel("/tmp", None)
    qtbot.addWidget(panel)
    qtbot.wait(100)

    state = PanelState(
        tabs=[
            TabState("/usr", "thumbnail", 0, "asc"),
            TabState("/etc", "normal", 1, "desc"),
        ],
        active_tab=1,
    )

    panel.restore_state(state)
    assert len(panel.tabs) == 2
    assert panel.tabs[0].model._thumbnail_mode is True
    assert panel.tabs[1].model._sort_col == 1
    assert panel.tab_widget.currentIndex() == 1
    for tab in panel.tabs:
        tab.model.cleanup()


def test_file_panel_tab_collect_and_restore(qtbot) -> None:
    tab = FilePanelTab("/tmp", None)
    qtbot.addWidget(tab)
    qtbot.wait(100)

    tab.set_flat_view(True)
    tab.set_tree_mode("split")
    state = tab.collect_tab_state()
    assert state.path == "/tmp"
    assert state.flat_view is True
    assert state.tree_mode == "split"
    tab.model.cleanup()

    tab2 = FilePanelTab("/var", None)
    qtbot.addWidget(tab2)
    qtbot.wait(100)
    tab2.restore_tab_state(
        TabState(path="/var", view_mode="brief", sort_col=2, sort_order="desc", flat_view=True, tree_mode="tree_only")
    )
    assert tab2.table_view.isColumnHidden(1) is True
    assert tab2.model.flat_view is True
    assert tab2.tree_mode == "tree_only"
    assert tab2.model._sort_col == 2
    assert tab2.model._sort_order == Qt.SortOrder.DescendingOrder
    tab2.model.cleanup()


def test_file_panel_restore_empty_tabs(qtbot) -> None:
    panel = FilePanel("/tmp", None)
    qtbot.addWidget(panel)
    qtbot.wait(100)
    panel.add_tab("/var")
    panel.add_tab("/usr")
    assert len(panel.tabs) == 3

    empty_state = PanelState(tabs=[], active_tab=0)
    panel.restore_state(empty_state)
    # When state has no tabs, it should keep 1 tab without erroring
    assert len(panel.tabs) == 1
    for tab in panel.tabs:
        tab.model.cleanup()
