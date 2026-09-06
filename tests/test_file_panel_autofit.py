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