"""Tests for file panel auto-fit column width behaviour."""
import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics

from atbcmder.core.config import Config
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.ui.file_panel import FileTableView


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    """Isolate config to a temp file so tests don't pollute the real config."""
    import atbcmder.core.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    Config._instance = None
    yield
    Config._instance = None


def _make_model_with_files(qtbot, tmp_path, names):
    for n in names:
        (tmp_path / n).touch()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= len(names), timeout=2000)
    return model


def test_auto_fit_width_matches_average_times_padding(qtbot, tmp_path):
    from atbcmder.core.i18n import tr
    names = ["aaa.txt", "bbbbbb.txt", "cccccccccc.txt"]
    model = _make_model_with_files(qtbot, tmp_path, names)
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)

    # Auto-fit is the default; force a recalculation.
    Config().set("view", "auto_fit_mode", "average")
    Config().set("view", "auto_fit_padding", 3.0)
    view._apply_column_widths()

    name_col = 0
    fm = QFontMetrics(view.font())
    header_w = fm.horizontalAdvance(tr("Name"))
    min_header_w = header_w + 35
    # Model excludes the ".." parent entry and header from file width sample.
    cell_ws = [fm.horizontalAdvance(n) for n in names]
    avg = int(sum(cell_ws) / len(cell_ws))
    calc_w = int(avg * 3.0) + 40
    expected = max(min_header_w, max(cell_ws) + 40, calc_w, 200)
    assert view.columnWidth(name_col) == expected


def test_auto_fit_width_matches_max_plus_50(qtbot, tmp_path):
    from atbcmder.core.i18n import tr
    names = ["aaa.txt", "bbbbbb.txt", "cccccccccc.txt"]
    model = _make_model_with_files(qtbot, tmp_path, names)
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)

    # Force recalculation for max mode.
    Config().set("view", "auto_fit_mode", "max")
    view._apply_column_widths()

    name_col = 0
    fm = QFontMetrics(view.font())
    header_w = fm.horizontalAdvance(tr("Name"))
    min_header_w = header_w + 35
    cell_ws = [fm.horizontalAdvance(n) for n in names]
    max_w = max(cell_ws)
    expected = max(min_header_w, max_w + 50, 200)
    assert view.columnWidth(name_col) == expected


def test_auto_fit_does_not_disable_on_programmatic_resize(qtbot, tmp_path):
    model = _make_model_with_files(qtbot, tmp_path, ["x.txt", "yy.txt"])
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "max")
    view._auto_fit_columns("max")
    assert Config().get("view", "auto_fit_mode", default="max") == "max"


def test_user_drag_does_not_modify_global_auto_fit_mode(qtbot, tmp_path):
    """User manually adjusting column widths is a temporary action and must not alter global auto_fit_mode."""
    model = _make_model_with_files(qtbot, tmp_path, ["a.txt", "bb.txt"])
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "average")

    new_width = 333
    view._auto_fitting = False
    view._simulating_user_drag = True
    view._on_section_resized(0, view.columnWidth(0), new_width)

    # Global auto_fit_mode MUST remain "average" - not flipped to "fixed"
    assert Config().get("view", "auto_fit_mode") == "average"


def test_user_drag_persists_widths_only_in_fixed_mode(qtbot, tmp_path):
    """When global mode is explicitly 'fixed', dragging columns updates fixed width config."""
    model = _make_model_with_files(qtbot, tmp_path, ["a.txt", "bb.txt"])
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "fixed")

    new_width = 333
    view.setColumnWidth(0, new_width)
    view._auto_fitting = False
    view._simulating_user_drag = True
    view._on_section_resized(0, 100, new_width)

    assert Config().get("view", "auto_fit_mode") == "fixed"
    view._persist_widths()
    saved = Config().get("view", "column_widths_left", default={})
    assert saved.get("name") == new_width
    if hasattr(view, "_persist_timer"):
        view._persist_timer.stop()
    Config().set("view", "auto_fit_mode", "average")


def test_programmatic_or_layout_resizes_do_not_disable_auto_fit(qtbot, tmp_path):
    model = _make_model_with_files(qtbot, tmp_path, ["a.txt", "bb.txt"])
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "average")

    # 1. Direct _on_section_resized call without user drag flag should be ignored
    view._on_section_resized(0, view.columnWidth(0), 400)
    assert Config().get("view", "auto_fit_mode") == "average"

    # 2. Hiding a column (section size drops to 0) should be ignored
    view.setColumnHidden(1, True)
    assert Config().get("view", "auto_fit_mode") == "average"

    # 3. Viewport/widget resize should be ignored
    view.resize(1000, 600)
    assert Config().get("view", "auto_fit_mode") == "average"


def test_restore_fixed_widths_from_config(qtbot, tmp_path):
    model = _make_model_with_files(qtbot, tmp_path, ["a.txt"])
    view = FileTableView(model, side="right")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "fixed")
    Config().set("view", "column_widths_right", {"name": 421})
    view._apply_column_widths()
    assert view.columnWidth(0) == 421
    Config().set("view", "auto_fit_mode", "average")


def test_default_auto_fit_mode_is_average():
    cfg = Config()
    assert cfg.get("view", "auto_fit_mode") == "average"
    assert cfg.get("view", "auto_fit_padding") == 1.0


def test_tab_activation_applies_and_refreshes_column_widths(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel

    dir1 = tmp_path / "dir1"
    dir1.mkdir()
    (dir1 / "a.txt").touch()

    dir2 = tmp_path / "dir2"
    dir2.mkdir()
    (dir2 / "this_is_a_very_long_file_name_for_testing_purposes_123456789.txt").touch()

    panel = FilePanel(str(dir1))
    qtbot.addWidget(panel)
    tab1 = panel.tabs[0]
    qtbot.waitUntil(lambda: tab1.model.rowCount() >= 1, timeout=2000)

    panel.add_tab(str(dir2))
    tab2 = panel.tabs[1]
    qtbot.waitUntil(lambda: tab2.model.rowCount() >= 1, timeout=2000)

    # When tab2 was added, it was activated and its widths applied
    tab2_name_width = tab2.table_view.columnWidth(0)

    # Switch back to tab1
    panel.tab_widget.setCurrentIndex(0)
    tab1_name_width = tab1.table_view.columnWidth(0)

    # The directory with much longer filenames should produce a wider column in average mode
    assert tab2_name_width > tab1_name_width

    # Now change auto_fit_mode to "fixed" and set a specific fixed width
    Config().set("view", "auto_fit_mode", "fixed")
    Config().set("view", "column_widths_left", {"name": 444})

    # Switch back to tab2; activating tab2 should automatically apply the current mode and refresh
    panel.tab_widget.setCurrentIndex(1)
    assert tab2.table_view.columnWidth(0) == 444

    Config().set("view", "auto_fit_mode", "average")

    # Cleanup models to stop background watcher threads
    for tab in panel.tabs:
        tab.model.shutdown()


def test_auto_fit_single_folder_directory(qtbot, tmp_path):
    sub = tmp_path / "Contents"
    sub.mkdir()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 1, timeout=2000)

    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "average")
    Config().set("view", "auto_fit_padding", 1.0)
    view._apply_column_widths()

    name_col = 0
    fm = QFontMetrics(view.font())
    contents_w = fm.horizontalAdvance("Contents")
    expected = max(200, int(contents_w * 1.0) + 40)
    assert view.columnWidth(name_col) == expected
    # Ensure it is sufficiently wide and not dragged down to <100px by '..'
    assert view.columnWidth(name_col) >= 200
    model.shutdown()


def test_real_mouse_drag_persists_widths_in_fixed_mode(qtbot, tmp_path):
    """Real viewport mouse drag on header boundary persists tab and side widths immediately on release."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from atbcmder.core.session_manager import TabState

    model = _make_model_with_files(qtbot, tmp_path, ["a.txt", "bb.txt"])
    view = FileTableView(model, side="left")
    view.resize(1200, 300)
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "fixed")
    Config().set("view", "column_widths_left", {"name": 220})
    view._apply_column_widths()
    view.show()
    qtbot.waitExposed(view)

    header = view.horizontalHeader()
    viewport = header.viewport()
    old_w = header.sectionSize(0)
    assert old_w == 220
    boundary = header.sectionViewportPosition(0) + old_w
    start = QPoint(boundary, 5)
    end = start + QPoint(65, 0)

    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)

    expected = old_w + 65
    assert view.columnWidth(0) == expected
    assert view.tab_column_widths().get("name") == expected
    assert Config().get("view", "column_widths_left", default={}).get("name") == expected
    assert not view._persist_timer.isActive()

    # Restoring a fresh view from TabState recovers the exact dragged width.
    restored_model = _make_model_with_files(qtbot, tmp_path, ["a.txt"])
    restored_view = FileTableView(restored_model, side="left")
    qtbot.addWidget(restored_view)
    saved_state = TabState(str(tmp_path), "normal", 0, "asc", column_widths=view.tab_column_widths())
    restored_view.set_tab_column_widths(saved_state.column_widths)
    restored_view._apply_column_widths()
    assert restored_view.columnWidth(0) == expected

    model.shutdown()
    restored_model.shutdown()


def test_real_mouse_drag_in_average_mode_sets_user_flag_without_persisting(qtbot, tmp_path):
    """Real mouse drag in average mode flags local override without changing mode or saved widths."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    Config().set("view", "auto_fit_mode", "average")
    Config().set("view", "column_widths_left", {"name": 210})
    model = _make_model_with_files(qtbot, tmp_path, ["a.txt", "bb.txt"])
    view = FileTableView(model, side="left")
    view.resize(1200, 300)
    qtbot.addWidget(view)
    view._apply_column_widths()
    view.show()
    qtbot.waitExposed(view)

    header = view.horizontalHeader()
    viewport = header.viewport()
    old_w = header.sectionSize(0)
    boundary = header.sectionViewportPosition(0) + old_w
    start = QPoint(boundary, 5)
    end = start + QPoint(55, 0)

    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)

    assert view.columnWidth(0) == old_w + 55
    assert view._user_resized_cols is True
    assert Config().get("view", "auto_fit_mode") == "average"
    assert Config().get("view", "column_widths_left", default={}).get("name") == 210
    assert view.tab_column_widths() == {}

    model.shutdown()


def test_per_tab_fixed_width_isolation_new_tab_inheritance_and_restore(qtbot, tmp_path):
    """Dragging one tab isolates already-open siblings, updates default for new tabs, and survives session restore."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from atbcmder.ui.file_panel import FilePanel

    dir1 = tmp_path / "d1"
    dir2 = tmp_path / "d2"
    dir3 = tmp_path / "d3"
    for d in (dir1, dir2, dir3):
        d.mkdir()
        (d / "sample.txt").touch()

    Config().set("view", "auto_fit_mode", "fixed")
    Config().set("view", "column_widths_left", {"name": 240})

    panel = FilePanel(str(dir1), side="left")
    panel.resize(1200, 400)
    qtbot.addWidget(panel)
    tab1 = panel.tabs[0]
    qtbot.waitUntil(lambda: tab1.model.rowCount() >= 1, timeout=2000)

    panel.add_tab(str(dir2))
    tab2 = panel.tabs[1]
    qtbot.waitUntil(lambda: tab2.model.rowCount() >= 1, timeout=2000)

    panel.tab_widget.setCurrentIndex(0)
    panel.show()
    qtbot.waitExposed(panel)
    assert tab1.table_view.columnWidth(0) == 240
    assert tab2.table_view.columnWidth(0) == 240

    # Real mouse drag on Tab 1's name column border: 240 -> 330
    header = tab1.table_view.horizontalHeader()
    viewport = header.viewport()
    boundary = header.sectionViewportPosition(0) + header.sectionSize(0)
    start = QPoint(boundary, 5)
    end = start + QPoint(90, 0)

    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)

    assert tab1.table_view.columnWidth(0) == 330
    assert Config().get("view", "column_widths_left", default={}).get("name") == 330

    # Already-open Tab 2 keeps its frozen width (240)
    panel.tab_widget.setCurrentIndex(1)
    assert tab2.table_view.columnWidth(0) == 240

    # Switching back to Tab 1 restores 330
    panel.tab_widget.setCurrentIndex(0)
    assert tab1.table_view.columnWidth(0) == 330

    # Newly created Tab 3 inherits the updated side default (330).
    # Note: open_new_near_current inserts Tab 3 right after active Tab 1 (index 1).
    panel.add_tab(str(dir3))
    tab3 = panel.current_tab()
    assert tab3 is not tab1 and tab3 is not tab2
    qtbot.waitUntil(lambda: tab3.model.rowCount() >= 1, timeout=2000)
    assert tab3.table_view.columnWidth(0) == 330

    # Session collect & restore into a brand new FilePanel preserves distinct widths
    panel_state = panel.collect_state()
    idx_tab1 = panel.tabs.index(tab1)
    idx_tab2 = panel.tabs.index(tab2)
    idx_tab3 = panel.tabs.index(tab3)
    assert panel_state.tabs[idx_tab1].column_widths.get("name") == 330
    assert panel_state.tabs[idx_tab2].column_widths.get("name") == 240
    assert panel_state.tabs[idx_tab3].column_widths == {}

    # Change side default to prove restored tabs use their own TabState widths
    Config().set("view", "column_widths_left", {"name": 180})
    restored_panel = FilePanel(str(dir1), side="left")
    restored_panel.resize(1200, 400)
    qtbot.addWidget(restored_panel)
    restored_panel.restore_state(panel_state)
    restored_panel.tab_widget.setCurrentIndex(idx_tab1)
    assert restored_panel.tabs[idx_tab1].table_view.columnWidth(0) == 330
    restored_panel.tab_widget.setCurrentIndex(idx_tab2)
    assert restored_panel.tabs[idx_tab2].table_view.columnWidth(0) == 240
    restored_panel.tab_widget.setCurrentIndex(idx_tab3)
    assert restored_panel.tabs[idx_tab3].table_view.columnWidth(0) == 180

    for p in (panel, restored_panel):
        for tab in p.tabs:
            tab.model.shutdown()