"""Main window text must not clip, and every toolbar action must be labelled."""
from __future__ import annotations

import datetime

from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QWidgetAction

from atbcmder.core.fs_model import COL_IDX, FileSystemModel
from atbcmder.ui.file_panel_tabbar import DriveComboBox
from atbcmder.ui.file_table_view import FileTableView

from tests.panels.test_command_aliases_and_stubs import isolated_env  # noqa: F401  (fixture)


# --- Drive combo -------------------------------------------------------------

def test_drive_combo_widens_to_fit_the_current_name(qtbot) -> None:
    combo = DriveComboBox()
    qtbot.addWidget(combo)
    combo.setMinimumWidth(150)
    combo.setMaximumWidth(260)
    combo.addItem("Macintosh HD", "/")
    combo.addItem("Very Long External Backup Volume Name", "/Volumes/x")

    combo.setCurrentIndex(0)
    short_w = combo.sizeHint().width()
    text_w = combo.fontMetrics().horizontalAdvance("Macintosh HD")
    assert short_w >= text_w + DriveComboBox._CHROME_W

    combo.setCurrentIndex(1)
    assert combo.sizeHint().width() == 260  # capped; the label is elided instead


def test_drive_combo_tooltip_carries_the_full_name(qtbot) -> None:
    combo = DriveComboBox()
    qtbot.addWidget(combo)
    combo.addItem("NASPool", "smb://nas")
    combo.setItemData(0, "NASPool (smb://nas/pool)", 0x0100 + 2)  # Qt.UserRole + 2

    combo.setCurrentIndex(0)
    combo.show()
    combo.grab()  # force a real paint

    assert combo.toolTip() == "NASPool (smb://nas/pool)"
    assert combo.accessibleName() == "NASPool (smb://nas/pool)"


def test_drive_combo_syncs_tooltip_even_with_signals_blocked(qtbot) -> None:
    combo = DriveComboBox()
    qtbot.addWidget(combo)
    combo.show()
    combo.blockSignals(True)
    combo.addItem("Data", "/Volumes/Data")
    combo.setCurrentIndex(0)
    combo.blockSignals(False)
    combo.grab()  # force a real paint

    assert combo.toolTip() == "Data"


# --- Modified column ---------------------------------------------------------

def _make_table(qtbot, tmp_path, width: int) -> tuple[FileTableView, FileSystemModel]:
    for i in range(6):
        (tmp_path / f"a_rather_long_file_name_for_column_fitting_{i}.txt").write_text("x")
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model.rowCount() >= 6, timeout=2000)
    table = FileTableView(model)
    qtbot.addWidget(table)
    table.resize(width, 320)
    table.show()
    qtbot.waitUntil(lambda: table.viewport().width() > 0, timeout=1000)
    return table, model


def test_date_column_width_fits_the_configured_format(qtbot, tmp_path) -> None:
    table, model = _make_table(qtbot, tmp_path, 700)
    try:
        fm = QFontMetrics(table.font())
        sample = datetime.datetime(2026, 9, 28, 23, 58, 58).strftime("%Y-%m-%d %H:%M")
        assert table._date_column_width(fm) >= fm.horizontalAdvance(sample) + 20
    finally:
        model.shutdown()


def test_narrow_panel_squeezes_name_before_modified(qtbot, tmp_path) -> None:
    table, model = _make_table(qtbot, tmp_path, 560)
    try:
        table._auto_fit_columns("average")
        QApplication.processEvents()
        date_col = COL_IDX.get("modified", 3)
        if not table.isColumnHidden(date_col):
            assert table.columnWidth(date_col) >= table._date_column_width()
        vis_sum = sum(table.columnWidth(c) for c in range(model.columnCount()) if not table.isColumnHidden(c))
        assert vis_sum <= table.viewport().width()
    finally:
        model.shutdown()


def test_restored_default_width_fits_the_date(qtbot, tmp_path) -> None:
    table, model = _make_table(qtbot, tmp_path, 900)
    try:
        table._restore_fixed_widths()
        date_col = COL_IDX.get("modified", 3)
        if not table.isColumnHidden(date_col):
            assert table.columnWidth(date_col) >= table._date_column_width()
    finally:
        model.shutdown()


# --- Toolbar labels ----------------------------------------------------------

def test_every_main_toolbar_action_has_a_label_and_tooltip(qtbot, isolated_env) -> None:
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)

    unlabeled = []
    for action in win.main_toolbar.actions():
        if action.isSeparator() or action.property("toolbar_spacer"):
            continue
        if not action.text().strip() or not action.toolTip().strip():
            widget = action.defaultWidget() if isinstance(action, QWidgetAction) else None
            unlabeled.append((action.text(), action.toolTip(), type(widget).__name__))
    assert unlabeled == []

    chevron = win._toolbar_overflow.chevron_action
    assert chevron.text() == win._toolbar_overflow.overflow_button.accessibleName()
    assert chevron.toolTip() == win._toolbar_overflow.overflow_button.toolTip()
