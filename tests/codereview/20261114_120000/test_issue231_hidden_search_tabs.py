"""Issue #231: hidden search-result tabs are not re-checked on the GUI thread."""

import os

from atbcmder.core import fs_model
from atbcmder.ui.file_panel import FilePanel


def test_hidden_results_tab_defers_refresh_until_shown(qtbot, tmp_path, monkeypatch) -> None:
    files = []
    for i in range(3):
        f = tmp_path / f"f{i}.txt"
        f.write_text("x")
        files.append(str(f))
    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)
    panel.add_search_results_tab(files)
    results_tab = panel.current_tab()
    results_model = results_tab.model
    assert results_model.is_search_results

    panel.tab_widget.setCurrentIndex(panel.tabs.index(results_tab) - 1 if panel.tabs.index(results_tab) else 1)
    assert panel.tab_widget.currentWidget() is not results_tab

    calls: list[str] = []
    real_exists = os.path.exists
    monkeypatch.setattr(fs_model.os.path, "exists", lambda p: calls.append(p) or real_exists(p))
    os.remove(files[0])
    for model in panel.all_models():
        model.refresh()  # what the main window does after every file operation
    assert not any(p in files for p in calls)
    assert results_model.rowCount() == 3  # untouched while hidden

    panel.tab_widget.setCurrentWidget(results_tab)
    assert results_model.rowCount() == 2  # stale tab refreshed once it is shown


def test_tab_switch_runs_panel_update_once(qtbot, tmp_path) -> None:
    panel = FilePanel(str(tmp_path), side="left")
    qtbot.addWidget(panel)
    panel.add_search_results_tab([])
    panel.add_search_results_tab([])
    emitted: list[str] = []
    panel.path_changed.connect(emitted.append)
    panel.tab_widget.setCurrentIndex(0)
    assert len(emitted) == 1
