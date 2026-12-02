"""Only each panel's current tab counts as visible for background polling (#397)."""

from __future__ import annotations


def test_only_current_tab_is_visible(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.add_tab(str(tmp_path / "a"))
    panel.add_tab(str(tmp_path / "b"))

    visible = [tab.model._results_visible for tab in panel.tabs]
    assert visible.count(True) == 1
    assert panel.tabs[panel.tab_widget.currentIndex()].model._results_visible

    panel.tab_widget.setCurrentIndex(0)
    assert [tab.model._results_visible for tab in panel.tabs] == [True, False, False]


def test_both_panels_current_tabs_stay_visible(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    left = FilePanel(str(tmp_path))
    right = FilePanel(str(tmp_path))
    qtbot.addWidget(left)
    qtbot.addWidget(right)
    assert left.current_tab().model._results_visible
    assert right.current_tab().model._results_visible
