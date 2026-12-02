"""Startup does each toolbar build, drive enumeration and tab activation once (#398)."""

from __future__ import annotations

from unittest.mock import patch

from atbcmder.core.session_manager import PanelState, TabState


def test_session_restore_activates_only_the_saved_tab(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    dirs = []
    for name in ("a", "b", "c", "d"):
        (tmp_path / name).mkdir()
        dirs.append(str(tmp_path / name))
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    state = PanelState(tabs=[TabState(d, "normal", 0, "asc") for d in dirs], active_tab=2)
    with patch.object(FilePanel, "_on_tab_changed", autospec=True,
                      side_effect=FilePanel._on_tab_changed) as synced:
        panel.restore_state(state)
    assert synced.call_count == 1
    # Order and per-tab navigation are intact (navigation resolves asynchronously).
    qtbot.waitUntil(lambda: [t.model.current_path for t in panel.tabs] == dirs, timeout=5000)
    assert panel.tab_widget.currentIndex() == 2
    assert [t.model._results_visible for t in panel.tabs] == [False, False, True, False]


def test_session_restore_syncs_once_when_first_tab_stays_active(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    (tmp_path / "x").mkdir()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    state = PanelState(tabs=[TabState(str(tmp_path), "normal", 0, "asc"),
                             TabState(str(tmp_path / "x"), "normal", 0, "asc")], active_tab=0)
    with patch.object(FilePanel, "_on_tab_changed", autospec=True,
                      side_effect=FilePanel._on_tab_changed) as synced:
        panel.restore_state(state)
    assert synced.call_count == 1
    assert panel.tab_widget.currentIndex() == 0
    assert [t.model._results_visible for t in panel.tabs] == [True, False]


def test_add_tab_without_activation_keeps_current(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.add_tab(str(tmp_path), activate=False)
    assert panel.tab_widget.currentIndex() == 0
    assert not panel.tabs[1].model._results_visible
    panel.add_tab(str(tmp_path))  # default still activates
    assert panel.tab_widget.currentIndex() == 1  # new tab opens right after the active one


def test_main_window_startup_builds_toolbars_and_drives_once(qtbot):
    from atbcmder.core import toolbar_manager
    from atbcmder.ui import file_panel, main_window

    loads: list[int] = []
    real_load = toolbar_manager.ToolbarManager.load

    def count_load(self, *args, **kwargs):
        loads.append(1)
        return real_load(self, *args, **kwargs)

    builds: list[int] = []
    real_populate = main_window.MainWindow.populate_toolbar

    def count_populate(self):
        builds.append(1)
        return real_populate(self)

    snapshots: list[int] = []
    real_collect = file_panel.collect_drive_snapshot

    def count_collect():
        snapshots.append(1)
        return real_collect()

    with patch.object(toolbar_manager.ToolbarManager, "load", count_load), \
         patch.object(main_window.MainWindow, "populate_toolbar", count_populate), \
         patch.object(main_window, "collect_drive_snapshot", count_collect), \
         patch.object(file_panel, "collect_drive_snapshot", count_collect):
        win = main_window.MainWindow()
        qtbot.addWidget(win)
        assert len(loads) == 1
        assert len(builds) == 1
        assert len(snapshots) == 1

        # Runtime callers still reload the definition and rebuild.
        win.apply_toolbar_appearance()
        assert len(loads) == 2 and len(builds) == 2
        win._refresh_drive_lists()
        assert len(snapshots) == 2
