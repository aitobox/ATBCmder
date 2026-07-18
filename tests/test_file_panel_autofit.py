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
    # Model includes the ".." parent entry in addition to the files.
    all_names = [".."] + names
    cell_ws = [fm.horizontalAdvance(n) for n in all_names]
    widths = cell_ws + [header_w]
    avg = int(sum(widths) / len(widths))
    expected = max(view._MIN_WIDTH, int(avg * 3.0))
    assert view.columnWidth(name_col) == expected


def test_auto_fit_width_matches_max_plus_50(qtbot, tmp_path):
    names = ["aaa.txt", "bbbbbb.txt", "cccccccccc.txt"]
    model = _make_model_with_files(qtbot, tmp_path, names)
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)

    # Force recalculation for max mode.
    Config().set("view", "auto_fit_mode", "max")
    view._apply_column_widths()

    name_col = 0
    fm = QFontMetrics(view.font())
    header_w = fm.horizontalAdvance("Name")
    # Model includes the ".." parent entry in addition to the files.
    all_names = [".."] + names
    cell_ws = [fm.horizontalAdvance(n) for n in all_names]
    widths = cell_ws + [header_w]
    max_w = max(widths)
    expected = max(view._MIN_WIDTH, max_w + 50)
    assert view.columnWidth(name_col) == expected


def test_auto_fit_does_not_disable_on_programmatic_resize(qtbot, tmp_path):
    model = _make_model_with_files(qtbot, tmp_path, ["x.txt", "yy.txt"])
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "max")
    view._auto_fit_columns("max")
    assert Config().get("view", "auto_fit_mode", default="max") == "max"


def test_user_drag_disables_auto_fit_and_persists(qtbot, tmp_path):
    model = _make_model_with_files(qtbot, tmp_path, ["a.txt", "bb.txt"])
    view = FileTableView(model, side="left")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "max")

    new_width = 333
    view._auto_fitting = False  # simulate a genuine user drag
    view._on_section_resized(0, view.columnWidth(0), new_width)
    # auto-fit should flip off immediately
    assert Config().get("view", "auto_fit_mode", default="max") == "fixed"
    # Trigger the debounced persist
    view._persist_widths()
    saved = Config().get("view", "column_widths_left", default={})
    assert saved.get("name") == view.columnWidth(0)


def test_restore_fixed_widths_from_config(qtbot, tmp_path):
    model = _make_model_with_files(qtbot, tmp_path, ["a.txt"])
    view = FileTableView(model, side="right")
    qtbot.addWidget(view)
    Config().set("view", "auto_fit_mode", "fixed")
    Config().set("view", "column_widths_right", {"name": 421})
    view._apply_column_widths()
    assert view.columnWidth(0) == 421