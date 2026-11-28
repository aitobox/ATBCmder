"""Main window text must not clip, and every toolbar action must be labelled."""
from __future__ import annotations

import datetime

import pytest

from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QWidgetAction

from atbcmder.core.fs_model import COL_IDX, FileSystemModel
from atbcmder.ui.file_panel_tabbar import DriveComboBox
from atbcmder.ui.file_table_view import FileTableView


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

@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    """Fresh config, hotkeys, hotlist, toolbar and command registry in *tmp_path*."""
    import atbcmder.core.config as cfg_mod
    import atbcmder.core.hotkeys as hk_mod
    from atbcmder.core.cmd_registry import reset_registry
    from atbcmder.core.config import Config
    from atbcmder.core.hotkeys import HotkeyManager
    from atbcmder.core.hotlist_config import HotlistConfig
    from atbcmder.core.toolbar_manager import ToolbarManager

    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    monkeypatch.setattr(hk_mod, "hotkey_config_path", lambda: tmp_path / "atbcmder_hotkeys.xml")
    monkeypatch.setattr(HotlistConfig, "_get_file_path", lambda self: tmp_path / "atbhotlist.xml")

    def _reset() -> None:
        Config._instance = None
        HotlistConfig._instance = None
        HotkeyManager._reset_instance()
        ToolbarManager._instance = None
        reset_registry()

    _reset()
    yield tmp_path
    _reset()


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


def test_very_narrow_panel_gives_name_its_old_share(qtbot, tmp_path) -> None:
    """Too narrow for the full timestamp: Name keeps the share it had before the date floor."""
    table, model = _make_table(qtbot, tmp_path, 300)
    try:
        base = {0: 400, 1: 60, 2: 90, 4: 100, 5: 100}
        old = table._clamp_columns_to_viewport({**base, 3: 140}, 254)
        new = table._clamp_columns_to_viewport({**base, 3: table._date_column_width() + 40}, 254)
        assert new == old
        assert sum(new.values()) <= 254
    finally:
        model.shutdown()
