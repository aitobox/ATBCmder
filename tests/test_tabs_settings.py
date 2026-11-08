import os
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QTabWidget, QMessageBox

from atbcmder.core.config import Config
from atbcmder.ui.file_panel import FilePanel


@pytest.fixture(autouse=True)
def setup_tabs_test(monkeypatch):
    """Disable session restore and release notes popup for tab tests."""
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.save", lambda state: None)
    yield
    # Reset tabs config to defaults
    cfg = Config()
    cfg.set("tabs", "always_visible", True)
    cfg.set("tabs", "position", "top")
    cfg.set("tabs", "limit", 30)
    cfg.set("tabs", "show_asterisk_for_locked", True)
    cfg.set("tabs", "reuse_tab_when_possible", False)
    cfg.set("tabs", "confirm_close_locked", True)
    cfg.set("tabs", "confirm_close_all", True)
    cfg.set("tabs", "close_on_doubleclick", False)
    cfg.set("tabs", "open_new_near_current", True)


def test_tab_bar_always_visible(qtbot, tmp_path):
    """Test always_visible setting controls single-tab bar visibility."""
    cfg = Config()
    cfg.set("tabs", "always_visible", True)

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()

    # With always_visible=True and 1 tab, tab bar is visible
    assert panel.tab_widget.tabBar().isVisible() is True

    # With always_visible=False and 1 tab, tab bar is hidden
    cfg.set("tabs", "always_visible", False)
    panel.apply_tab_settings()
    assert panel.tab_widget.tabBar().isVisible() is False

    # Adding a second tab makes it visible even if always_visible=False
    dir2 = tmp_path / "sub2"
    dir2.mkdir()
    panel.add_tab(str(dir2))
    assert panel.tab_widget.tabBar().isVisible() is True

    # Closing the second tab hides it again
    panel.close_tab(1, skip_confirm=True)
    assert panel.tab_widget.tabBar().isVisible() is False


def test_tab_position_setting(qtbot, tmp_path):
    """Test tabs/position setting applies Top vs Bottom position."""
    cfg = Config()
    cfg.set("tabs", "position", "top")

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    assert panel.tab_widget.tabPosition() == QTabWidget.TabPosition.North

    cfg.set("tabs", "position", "bottom")
    panel.apply_tab_settings()
    assert panel.tab_widget.tabPosition() == QTabWidget.TabPosition.South

    cfg.set("tabs", "position", "top")
    panel.apply_tab_settings()
    assert panel.tab_widget.tabPosition() == QTabWidget.TabPosition.North


def test_tab_limit_setting(qtbot, tmp_path):
    """Test tabs/limit truncates long tab names."""
    cfg = Config()
    cfg.set("tabs", "limit", 8)

    long_dir = tmp_path / "very_long_directory_name_here"
    long_dir.mkdir()

    panel = FilePanel(str(long_dir))
    qtbot.addWidget(panel)

    # Initial title should be truncated to 8 chars + '..'
    title = panel.tab_widget.tabText(0)
    assert len(title) == 10
    assert title.endswith("..")
    assert title.startswith("very_lon")


def test_tab_locked_asterisk_setting(qtbot, tmp_path):
    """Test tabs/show_asterisk_for_locked setting."""
    cfg = Config()
    cfg.set("tabs", "show_asterisk_for_locked", True)

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    tab = panel.tabs[0]
    tab.lock_mode = "locked"
    panel.update_tab_titles()

    title = panel.tab_widget.tabText(0)
    assert title.startswith("*")

    cfg.set("tabs", "show_asterisk_for_locked", False)
    panel.update_tab_titles()
    title = panel.tab_widget.tabText(0)
    assert not title.startswith("*")


def test_tab_reuse_when_possible(qtbot, tmp_path):
    """Test tabs/reuse_tab_when_possible setting."""
    cfg = Config()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    dir1 = tmp_path / "dir1"
    dir1.mkdir()
    panel.add_tab(str(dir1))
    assert len(panel.tabs) == 2
    assert panel.tab_widget.currentIndex() == 1

    # Switch back to first tab
    panel.tab_widget.setCurrentIndex(0)

    # When reuse_tab_when_possible=True, adding dir1 again focuses tab 1 without adding a 3rd tab
    cfg.set("tabs", "reuse_tab_when_possible", True)
    panel.add_tab(str(dir1), reuse_existing=True)
    assert len(panel.tabs) == 2
    assert panel.tab_widget.currentIndex() == 1

    # When reuse_tab_when_possible=False, adding dir1 creates a 3rd tab
    cfg.set("tabs", "reuse_tab_when_possible", False)
    panel.add_tab(str(dir1), reuse_existing=True)
    assert len(panel.tabs) == 3


def test_confirm_close_locked_tab(qtbot, tmp_path):
    """Test tabs/confirm_close_locked setting."""
    cfg = Config()
    cfg.set("tabs", "confirm_close_locked", True)

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    dir2 = tmp_path / "sub2"
    dir2.mkdir()
    panel.add_tab(str(dir2))
    assert len(panel.tabs) == 2

    # Lock the second tab
    panel.tabs[1].lock_mode = "locked"

    # User cancels dialog -> not closed
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as mock_q:
        closed = panel.close_tab(1)
        assert closed is False
        assert len(panel.tabs) == 2
        mock_q.assert_called_once()

    # User confirms dialog -> closed
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as mock_q:
        closed = panel.close_tab(1)
        assert closed is True
        assert len(panel.tabs) == 1
        mock_q.assert_called_once()


def test_confirm_close_all_tabs(qtbot, tmp_path):
    """Test tabs/confirm_close_all setting in MainWindow."""
    from atbcmder.ui.main_window import MainWindow

    cfg = Config()
    cfg.set("tabs", "confirm_close_all", True)

    win = MainWindow()
    qtbot.addWidget(win)

    panel = win.active_panel
    while len(panel.tabs) > 1:
        panel.close_tab(len(panel.tabs) - 1, skip_confirm=True)

    dir2 = tmp_path / "sub2"
    dir2.mkdir()
    panel.add_tab(str(dir2))
    assert len(panel.tabs) == 2

    # User cancels dialog -> tabs remain
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as mock_q:
        win.cmd_CloseAllTabs()
        assert len(panel.tabs) == 2
        mock_q.assert_called_once()

    # User confirms dialog -> all extra tabs closed
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as mock_q:
        win.cmd_CloseAllTabs()
        assert len(panel.tabs) == 1
        mock_q.assert_called_once()

    win.close()


def test_double_click_close_tab(qtbot, tmp_path):
    """Test tabs/close_on_doubleclick closes the tab."""
    cfg = Config()
    cfg.set("tabs", "close_on_doubleclick", True)

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    dir2 = tmp_path / "sub2"
    dir2.mkdir()
    panel.add_tab(str(dir2))
    assert len(panel.tabs) == 2

    # Simulate double click on tab 1
    tab_rect = panel.tab_bar.tabRect(1)
    event = MagicMock()
    event.button.return_value = Qt.MouseButton.LeftButton
    event.position.return_value = MagicMock(toPoint=lambda: tab_rect.center())
    event.pos.return_value = tab_rect.center()

    panel.tab_bar.mouseDoubleClickEvent(event)
    assert len(panel.tabs) == 1


def _make_dirs(tmp_path, names):
    paths = []
    for name in names:
        d = tmp_path / name
        d.mkdir()
        paths.append(str(d))
    return paths


def _tab_paths(panel):
    return [os.path.basename(t.initial_path) for t in panel.tabs]


def _assert_synced(panel):
    assert panel.tab_widget.count() == len(panel.tabs)
    for i, tab in enumerate(panel.tabs):
        assert panel.tab_widget.widget(i) is tab


def test_open_new_near_current_default_true():
    from atbcmder.core.config import _DEFAULTS as DEFAULTS
    assert DEFAULTS["tabs"]["open_new_near_current"] is True


def test_new_tab_inserted_after_active_tab(qtbot, tmp_path):
    """Issue #177: new tabs open right after the active tab."""
    Config().set("tabs", "open_new_near_current", True)
    a, b, c, new = _make_dirs(tmp_path, ["a", "b", "c", "new"])
    panel = FilePanel(a)
    qtbot.addWidget(panel)
    panel.add_tab(b)
    panel.add_tab(c)
    assert _tab_paths(panel) == ["a", "b", "c"]

    panel.tab_widget.setCurrentIndex(0)
    panel.add_tab(new)

    assert _tab_paths(panel) == ["a", "new", "b", "c"]
    assert panel.tab_widget.currentIndex() == 1
    assert panel.current_tab() is panel.tabs[1]
    _assert_synced(panel)


def test_new_tab_appended_when_option_disabled(qtbot, tmp_path):
    Config().set("tabs", "open_new_near_current", False)
    a, b, c, new = _make_dirs(tmp_path, ["a", "b", "c", "new"])
    panel = FilePanel(a)
    qtbot.addWidget(panel)
    panel.add_tab(b)
    panel.add_tab(c)

    panel.tab_widget.setCurrentIndex(0)
    panel.add_tab(new)

    assert _tab_paths(panel) == ["a", "b", "c", "new"]
    assert panel.tab_widget.currentIndex() == 3
    _assert_synced(panel)


def test_new_tab_after_last_active_tab_appends(qtbot, tmp_path):
    Config().set("tabs", "open_new_near_current", True)
    a, b, new = _make_dirs(tmp_path, ["a", "b", "new"])
    panel = FilePanel(a)
    qtbot.addWidget(panel)
    panel.add_tab(b)
    panel.add_tab(new)
    assert _tab_paths(panel) == ["a", "b", "new"]
    _assert_synced(panel)


def test_explicit_index_overrides_near_current(qtbot, tmp_path):
    Config().set("tabs", "open_new_near_current", True)
    a, b, c, new = _make_dirs(tmp_path, ["a", "b", "c", "new"])
    panel = FilePanel(a)
    qtbot.addWidget(panel)
    panel.add_tab(b)
    panel.add_tab(c)
    panel.tab_widget.setCurrentIndex(2)
    panel.add_tab(new, index=0)
    assert _tab_paths(panel) == ["new", "a", "b", "c"]
    _assert_synced(panel)


def test_restore_state_preserves_order_with_near_current(qtbot, tmp_path):
    """Bulk restore must not reverse the saved tab order."""
    from atbcmder.core.session_manager import PanelState, TabState
    Config().set("tabs", "open_new_near_current", True)
    a, b, c, d = _make_dirs(tmp_path, ["a", "b", "c", "d"])
    panel = FilePanel(a)
    qtbot.addWidget(panel)
    state = PanelState(
        tabs=[TabState(path=p, view_mode="full", sort_col=0, sort_order="asc") for p in (a, b, c, d)],
        active_tab=1,
    )
    panel.restore_state(state)
    assert len(panel.tabs) == 4
    assert _tab_paths(panel) == ["a", "b", "c", "d"]
    assert panel.tab_widget.currentIndex() == 1
    _assert_synced(panel)


def test_search_results_tab_opens_near_current(qtbot, tmp_path):
    Config().set("tabs", "open_new_near_current", True)
    a, b = _make_dirs(tmp_path, ["a", "b"])
    panel = FilePanel(a)
    qtbot.addWidget(panel)
    panel.add_tab(b)
    panel.tab_widget.setCurrentIndex(0)
    panel.add_search_results_tab([], title="Search Results")
    assert len(panel.tabs) == 3
    assert panel.tabs[1].initial_path.startswith("search://")
    assert panel.tab_widget.currentIndex() == 1
    _assert_synced(panel)
