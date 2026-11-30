"""Regression tests for issue #165: post-split standards & polish."""
from __future__ import annotations

import logging
from types import SimpleNamespace

from PySide6.QtGui import QCloseEvent

from atbcmder.core import i18n
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.file_table_view import FileTableView
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.main_window_support import TrashUnavailableDialog


def test_trash_dialog_shows_error_message(qtbot):
    dlg = TrashUnavailableDialog("/vol/test.txt", "  Operation not supported  ")
    qtbot.add_widget(dlg)
    assert dlg.lbl_detail.text() == "Operation not supported"
    assert not dlg.lbl_detail.isHidden()
    assert "test.txt" in dlg.lbl_message.text()


def test_trash_dialog_hides_empty_error_message(qtbot):
    dlg = TrashUnavailableDialog("/vol/test.txt")
    qtbot.add_widget(dlg)
    assert dlg.lbl_detail.isHidden()


def test_trash_dialog_retranslate_ui(qtbot):
    try:
        i18n.setup(language="en")
        dlg = TrashUnavailableDialog("/vol/test.txt", "boom")
        qtbot.add_widget(dlg)
        en = (dlg.windowTitle(), dlg.btn_delete.text(), dlg.checkbox_apply_all.text())
        assert all(en)

        i18n.setup(language="zh_CN")
        dlg.retranslate_ui()
        zh = (dlg.windowTitle(), dlg.btn_delete.text(), dlg.checkbox_apply_all.text())
        assert all(zh)
        assert zh != en
        assert "test.txt" in dlg.lbl_message.text()
        assert dlg.lbl_detail.text() == "boom"
    finally:
        i18n.setup(language="en")


def test_file_panel_close_cleans_up_quick_view(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.add_widget(panel)
    calls: list[str] = []
    panel._quick_view_container = SimpleNamespace(cleanup=lambda: calls.append("cleanup"))
    panel.closeEvent(QCloseEvent())
    assert calls == ["cleanup"]
    panel._quick_view_container = None


def test_file_panel_close_without_quick_view(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.add_widget(panel)
    assert panel._quick_view_container is None
    panel.closeEvent(QCloseEvent())  # must not raise


def test_file_table_view_close_has_no_quick_view_cleanup():
    import inspect
    assert "_quick_view_container" not in inspect.getsource(FileTableView.closeEvent)


def test_execute_command_logs_unknown_command(caplog):
    fake = SimpleNamespace(
        command_registry=SimpleNamespace(get_info=lambda cmd: None),
        command_executed=SimpleNamespace(emit=lambda cmd: None),
    )
    with caplog.at_level(logging.WARNING, logger="atbcmder.ui.main_window"):
        MainWindow.execute_command(fake, "cm_DoesNotExist")
    assert "Unknown command: cm_DoesNotExist" in caplog.text
