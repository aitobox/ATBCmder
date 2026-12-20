"""Narrow panels hide Owner, Permissions and Ext before Name, Size and Date are cut (issue #450)."""
import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QStyleOptionViewItem

from atbcmder.core.config import Config
from atbcmder.core.fs_model import COL_IDX, FileSystemModel
from atbcmder.core.panel_columns import load_column_config
from atbcmder.ui.delegates import strip_seconds_format, strip_seconds_text
from atbcmder.ui.file_panel import FileTableView


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    Config._instance = None
    yield
    Config._instance = None


@pytest.fixture
def view(qtbot, tmp_path):
    files = tmp_path / "files"
    files.mkdir()
    for name in ("alpha.txt", "a-much-longer-file-name-for-testing.tar.gz", "beta.md"):
        (files / name).write_text("x" * 2048)
    Config().set("view", "auto_fit_mode", "average")
    model = FileSystemModel()
    model.navigate_to(str(files))
    qtbot.waitUntil(lambda: model.rowCount() >= 3, timeout=2000)
    v = FileTableView(model, side="left")
    qtbot.addWidget(v)
    v.apply_column_config()
    for key in ("ext", "size", "modified", "permissions", "owner"):
        v.setColumnHidden(COL_IDX[key], False)
    v.show()
    return v


def _fit(view, qtbot, width):
    view.resize(width, 300)
    qtbot.wait(20)
    view._invalidate_natural_widths_cache()
    view._auto_fit_columns("average")


def _hidden(view):
    return {key for key in ("ext", "permissions", "owner") if view.isColumnHidden(COL_IDX[key])}


def test_columns_hide_in_order_and_return(view, qtbot):
    _fit(view, qtbot, 2000)
    assert _hidden(view) == set()
    seen = []
    for width in range(1400, 250, -20):
        _fit(view, qtbot, width)
        hidden = _hidden(view)
        if hidden and hidden not in seen:
            seen.append(hidden)
    assert seen == [{"owner"}, {"owner", "permissions"}, {"owner", "permissions", "ext"}]
    _fit(view, qtbot, 2000)
    assert _hidden(view) == set()


def test_auto_hiding_does_not_change_saved_visibility(view, qtbot):
    before = load_column_config(Config())
    _fit(view, qtbot, 300)
    assert view.auto_hidden_columns()
    assert load_column_config(Config()) == before


def test_name_keeps_room_for_about_24_characters(view, qtbot):
    _fit(view, qtbot, 700)
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(view.font())
    assert view.columnWidth(COL_IDX["name"]) >= fm.averageCharWidth() * 24


def test_size_and_date_fit_once_secondary_columns_are_hidden(view, qtbot):
    _fit(view, qtbot, 620)
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(view.font())
    assert view.columnWidth(COL_IDX["size"]) >= fm.horizontalAdvance("999.9 MB")
    assert view.columnWidth(COL_IDX["modified"]) >= view._date_column_width(fm, drop_seconds=True) - 30


def test_user_dragged_widths_are_left_alone(view, qtbot):
    _fit(view, qtbot, 2000)
    view._user_resized_cols = True
    view.resize(400, 300)
    qtbot.wait(20)
    view._refit_if_viewport_changed()
    assert _hidden(view) == set()


def test_column_config_reset_clears_auto_hidden(view, qtbot):
    _fit(view, qtbot, 300)
    assert view.auto_hidden_columns()
    view.apply_column_config()
    assert view.auto_hidden_columns() == set()


@pytest.mark.parametrize(("fmt", "expected"), [
    ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"),
    ("%d.%m.%Y %H:%M", "%d.%m.%Y %H:%M"),
    ("%H.%M.%S", "%H.%M"),
])
def test_strip_seconds_format(fmt, expected):
    assert strip_seconds_format(fmt) == expected


@pytest.mark.parametrize(("text", "expected"), [
    ("2026-12-20 12:25:48", "2026-12-20 12:25"),
    ("20.12.2026 9:05:01", "20.12.2026 9:05"),
    ("2026-12-20 12:25", "2026-12-20 12:25"),
])
def test_strip_seconds_text(text, expected):
    assert strip_seconds_text(text) == expected


def test_long_names_are_shortened_in_the_middle(qtbot):
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.ui.delegates import MacFileItemDelegate
    ThemeManager.instance().apply("stylish")
    model = QStandardItemModel()
    model.appendRow(QStandardItem("beginning-" + "x" * 80 + "-ending.txt"))
    delegate = MacFileItemDelegate()
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 220, 28)
    option.textElideMode = Qt.TextElideMode.ElideRight
    drawn = []
    original = QPainter.drawText

    class Recorder(QPainter):
        def drawText(self, *args):  # noqa: N802 - Qt API
            drawn.append(args[-1])
            return original(self, *args)

    image = QImage(220, 28, QImage.Format.Format_ARGB32)
    painter = Recorder(image)
    delegate.paint(painter, option, model.index(0, 0))
    painter.end()
    assert any(isinstance(t, str) and t.endswith("ending.txt") and "…" in t for t in drawn)
