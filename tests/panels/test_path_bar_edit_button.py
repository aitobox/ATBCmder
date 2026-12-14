"""Tests for the panel path bar edit-and-jump button and workflow."""
from __future__ import annotations

import os
import sys
import time

from PySide6.QtCore import Qt, QMetaMethod
from PySide6.QtGui import QColor, QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton, QVBoxLayout, QWidget

from atbcmder.core.cmd_registry import get_registry
from atbcmder.core.i18n import set_language
from atbcmder.core.tab_lock import LOCK_DIRS_IN_NEW_TAB, LOCK_NO_NAVIGATION
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.icons import clear_symbol_icon_cache, get_symbol_icon
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.tooltip_registry import get_tooltip_data
from atbcmder.utils.path_utils import normalize_entered_path, real_home


def test_normalize_entered_path_quotes_whitespace_and_schemes(monkeypatch, tmp_path):
    assert normalize_entered_path("") == ""
    assert normalize_entered_path("   \t\n  ") == ""

    assert normalize_entered_path('"/tmp/my dir/"') == os.path.normpath("/tmp/my dir/")
    assert normalize_entered_path("  '/tmp/a dir/'  ") == os.path.normpath("/tmp/a dir/")
    assert normalize_entered_path('"/unclosed') == '"/unclosed'
    assert normalize_entered_path("'/unclosed", base_dir=str(tmp_path)) == "'/unclosed"

    assert normalize_entered_path("vfs://sftp/host/dir/") == "vfs://sftp/host/dir/"
    assert normalize_entered_path("  'vfs://conn/a b'  ") == "vfs://conn/a b"
    assert normalize_entered_path("search://query") == "search://query"

    assert normalize_entered_path("~/Downloads") == os.path.join(real_home(), "Downloads")

    monkeypatch.setenv("TEST_PATH_VAR", str(tmp_path))
    assert normalize_entered_path("$TEST_PATH_VAR/sub/") == str(tmp_path / "sub")
    assert normalize_entered_path("%TEST_PATH_VAR%/sub") == str(tmp_path / "sub")

    assert normalize_entered_path("sub/child/", base_dir=str(tmp_path)) == str(tmp_path / "sub" / "child")
    assert normalize_entered_path("sub", base_dir="vfs://conn/root") == "sub"


def test_edit_path_symbol_icon_renders_non_null(qapp):
    clear_symbol_icon_cache()
    fallback_icon = get_symbol_icon("__unknown_fallback_symbol__", size=32, color=QColor("#2C2C2E"))
    for name in ("edit_path", "pencil"):
        light_icon = get_symbol_icon(name, size=32, color=QColor("#2C2C2E"))
        dark_icon = get_symbol_icon(name, size=32, color=QColor("#E5E5EA"))
        assert not light_icon.isNull()
        assert not dark_icon.isNull()
        assert not light_icon.pixmap(18, 18).toImage().isNull()
        assert light_icon.pixmap(32, 32).toImage() != fallback_icon.pixmap(32, 32).toImage()


def test_breadcrumb_edit_mode_submit_stays_open_and_error_clears_on_edit(qtbot):
    bar = MacBreadcrumbBar("/tmp")
    qtbot.addWidget(bar)
    bar.show()

    submitted = []
    selected = []
    bar.path_submitted.connect(submitted.append)
    bar.path_selected.connect(selected.append)

    bar.enable_edit_mode()
    assert bar.is_editing is True
    assert bar._line_edit.selectedText() == "/tmp"

    bar._line_edit.setText("/nonexistent/path")
    QTest.keyClick(bar._line_edit, Qt.Key.Key_Return)

    assert submitted == ["/nonexistent/path"]
    assert selected == []
    assert bar.is_editing is True

    bar.set_input_error(True, "Path does not exist")
    assert bar.has_input_error is True
    assert bar.is_editing is True
    assert "#FF" in bar._line_edit.styleSheet()

    QTest.keyClick(bar._line_edit, Qt.Key.Key_A)
    assert bar.has_input_error is False
    assert "#FF" not in bar._line_edit.styleSheet()


def test_breadcrumb_focus_out_preserves_popup_and_window_switch_cancels_on_widget_click(qtbot):
    host = QWidget()
    layout = QVBoxLayout(host)
    bar = MacBreadcrumbBar("/tmp", host)
    other = QPushButton("Other", host)
    buddy = QToolButton(host)
    layout.addWidget(bar)
    layout.addWidget(other)
    layout.addWidget(buddy)
    qtbot.addWidget(host)
    host.show()

    bar.set_toggle_buddy(buddy)
    bar.enable_edit_mode()
    assert bar.is_editing is True

    bar._line_edit.focusOutEvent(QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.PopupFocusReason))
    assert bar.is_editing is True

    bar._line_edit.focusOutEvent(QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.ActiveWindowFocusReason))
    assert bar.is_editing is True

    other.setFocus()
    bar._line_edit.focusOutEvent(QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason))
    qtbot.waitUntil(lambda: not bar.is_editing)
    assert bar.consume_buddy_cancel() is False
    assert host.focusWidget() is other

    bar.enable_edit_mode()
    assert bar.is_editing is True
    other.setFocus()
    bar._line_edit.focusOutEvent(QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.OtherFocusReason))
    qtbot.waitUntil(lambda: not bar.is_editing)
    assert host.focusWidget() is other


def test_breadcrumb_escape_cancels_and_emits_escape_signal(qtbot):
    bar = MacBreadcrumbBar("/tmp")
    qtbot.addWidget(bar)
    bar.show()

    esc_calls = []
    bar.edit_cancelled_by_escape.connect(lambda: esc_calls.append(True))
    bar.enable_edit_mode()
    QTest.keyClick(bar._line_edit, Qt.Key.Key_Escape)

    assert esc_calls == [True]
    assert bar.is_editing is False


def test_breadcrumb_theme_switch_refreshes_line_edit_error_style(qtbot):
    ThemeManager.instance().apply("stylish")
    bar = MacBreadcrumbBar("/tmp")
    qtbot.addWidget(bar)
    bar.show()
    bar.enable_edit_mode()
    bar.set_input_error(True, "Missing")
    assert "#FF3B30" in bar._line_edit.styleSheet() or "#FF453A" in bar._line_edit.styleSheet()

    ThemeManager.instance().apply("classic")
    assert bar.has_input_error is True
    assert "#FF" in bar._line_edit.styleSheet()
    bar.disable_edit_mode()
    assert "#FF" not in bar._line_edit.styleSheet()
    ThemeManager.instance().apply("stylish")


def test_btn_edit_path_position_and_compact_visibility_across_themes(qtbot, tmp_path):
    for theme in ("stylish", "classic"):
        ThemeManager.instance().apply(theme)
        panel = FilePanel(str(tmp_path))
        qtbot.addWidget(panel)
        panel.resize(800, 600)
        panel.show()
        qtbot.waitUntil(lambda: not panel.current_model().is_loading)

        assert panel.path_edit.isHidden() is True
        assert panel.btn_edit_path.width() == 28
        assert panel.btn_edit_path.height() == 28

        if theme == "stylish":
            nav_layout = panel._navigation_row.layout()
            idx_edit = nav_layout.indexOf(panel.btn_edit_path)
            idx_up = nav_layout.indexOf(panel.btn_up)
            assert idx_edit >= 0 and idx_up == idx_edit + 1

            # Narrowing collapses buttons right-to-left into the overflow dropdown; the
            # edit-path button is first in the row, so it is the last one to go.
            panel.resize(500, 600)
            qtbot.wait(20)
            panel._nav_overflow.update()
            buttons = [panel.btn_edit_path, panel.btn_up, panel.btn_home, panel.btn_root,
                       panel.btn_hotlist, panel.btn_history, panel.btn_equal]
            hidden = [item.widget for item in panel._nav_overflow.hidden_items()]
            assert hidden == buttons[len(buttons) - len(hidden):]
            assert panel.btn_edit_path.isVisible() is True
            assert panel._nav_overflow.overflow_button.isVisible() is bool(hidden)
        else:
            drive_layout = panel.drive_layout
            idx_edit = drive_layout.indexOf(panel.btn_edit_path)
            idx_up = drive_layout.indexOf(panel.btn_up)
            assert idx_edit >= 0 and idx_up == idx_edit + 1
            assert panel.btn_edit_path.isVisible() is True

    ThemeManager.instance().apply("stylish")


def test_btn_edit_path_toggle_click_and_mouse_click_no_reopen_race(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(800, 600)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    QTest.mouseClick(panel.btn_edit_path, Qt.MouseButton.LeftButton)
    assert panel.breadcrumb_bar.is_editing is True

    # Simulate clicking btn_edit_path again while line_edit has focus
    panel.btn_edit_path.setFocus()
    panel.breadcrumb_bar._line_edit.focusOutEvent(
        QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason)
    )
    QTest.mouseClick(panel.btn_edit_path, Qt.MouseButton.LeftButton)
    assert panel.breadcrumb_bar.is_editing is False


def test_submit_quoted_directory_navigates_and_exits_edit_mode(qtbot, tmp_path):
    target = tmp_path / "target dir"
    target.mkdir()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(f'  "{target}/"  ')
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.current_model().current_path == str(target) and not panel.current_model().is_loading)
    assert panel.breadcrumb_bar.is_editing is False


def test_submit_file_path_in_other_dir_jumps_and_focuses_file(qtbot, tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    target_file = sub / "hello.txt"
    target_file.write_text("hi")

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target_file))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.current_model().current_path == str(sub) and not panel.current_model().is_loading)
    assert panel.breadcrumb_bar.is_editing is False
    active = panel.current_model().get_active_entry()
    assert active is not None and active.name == "hello.txt"


def test_submit_file_path_in_same_dir_focuses_file_and_exits_edit_mode(qtbot, tmp_path):
    target_file = tmp_path / "already_here.txt"
    target_file.write_text("hi")

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target_file))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: not panel.breadcrumb_bar.is_editing)
    idx = panel.current_view().currentIndex()
    assert panel.current_model().entry_at(idx.row()).name == "already_here.txt"
    active = panel.current_model().get_active_entry()
    assert active is not None and active.name == "already_here.txt"


def test_submit_missing_path_keeps_edit_open_with_red_error_and_recovers(qtbot, tmp_path):
    missing = str(tmp_path / "does-not-exist")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(missing)
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.breadcrumb_bar.has_input_error)
    assert panel.breadcrumb_bar.is_editing is True
    assert panel.breadcrumb_bar._line_edit.text() == missing
    assert not panel.status_notify_label.isHidden()

    # Fixing input clears error and succeeds
    panel.breadcrumb_bar._line_edit.setText(str(tmp_path))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not panel.breadcrumb_bar.is_editing)


def test_stale_async_classification_ignored_after_escape_or_tab_switch(qtbot, tmp_path, monkeypatch):
    import atbcmder.ui.file_panel as fp_mod

    other = tmp_path / "other"
    other.mkdir()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.add_tab(str(other))
    panel.tab_widget.setCurrentIndex(0)
    panel.show()
    panel.activateWindow()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    def slow_classify(path):
        time.sleep(0.25)
        return ("missing", path)

    monkeypatch.setattr(fp_mod, "_classify_local_path", slow_classify)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(tmp_path / "slow-missing"))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    # Switch tab immediately before slow_classify completes
    panel.tab_widget.setCurrentIndex(1)
    qtbot.wait(350)
    assert panel.breadcrumb_bar.has_input_error is False
    assert panel.breadcrumb_bar.is_editing is False
    assert panel.current_model().current_path == str(other)

    # Pressing Escape while slow_classify is in flight must discard stale error
    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(tmp_path / "slow-escape"))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Escape)
    qtbot.wait(350)
    assert panel.breadcrumb_bar.has_input_error is False
    assert panel.breadcrumb_bar.is_editing is False
    assert panel.current_model().current_path == str(other)

    # Focus-out cancellation while slow_classify is in flight must discard stale error and not steal focus
    outside = QPushButton("Outside", panel)
    panel.layout().addWidget(outside)
    outside.show()
    QApplication.processEvents()
    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(tmp_path / "slow-focusout"))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
    outside.setFocus()
    if panel.breadcrumb_bar.is_editing:
        panel.breadcrumb_bar._line_edit.focusOutEvent(
            QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason)
        )
    QApplication.processEvents()
    assert panel.breadcrumb_bar.is_editing is False
    assert panel.window().focusWidget() is outside
    qtbot.wait(350)
    assert panel.breadcrumb_bar.has_input_error is False
    assert panel.breadcrumb_bar.is_editing is False
    assert panel.window().focusWidget() is outside


def test_background_call_connected_before_start_no_toctou_race(qtbot, tmp_path, monkeypatch):
    import atbcmder.ui.file_panel as fp_mod
    from atbcmder.core.background_call import BackgroundCall

    target = tmp_path / "async_target"
    target.mkdir()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    connected_before_start = []

    class SpyBackgroundCall(BackgroundCall):
        def start(self, grace_ms: int = 150):
            sig = QMetaMethod.fromSignal(self.finished)
            connected_before_start.append(self.isSignalConnected(sig))
            return super().start(grace_ms=0)

    monkeypatch.setattr(fp_mod, "BackgroundCall", SpyBackgroundCall)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.current_model().current_path == str(target) and not panel.current_model().is_loading)
    assert connected_before_start == [True]
    assert panel.breadcrumb_bar.is_editing is False


def test_submit_vfs_failure_keeps_edit_open_with_error(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText("vfs:///nonexistent/archive.zip")
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)

    qtbot.waitUntil(lambda: panel.breadcrumb_bar.has_input_error)
    assert panel.breadcrumb_bar.is_editing is True
    assert panel.breadcrumb_bar._line_edit.text() == "vfs:///nonexistent/archive.zip"


def test_submit_path_on_locked_tabs_exits_edit_mode_cleanly(qtbot, tmp_path):
    target = tmp_path / "dest"
    target.mkdir()

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading)

    panel.set_tab_lock_mode(0, LOCK_DIRS_IN_NEW_TAB)
    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: len(panel.tabs) == 2 and not panel.breadcrumb_bar.is_editing)

    panel.tab_widget.setCurrentIndex(0)
    panel.set_tab_lock_mode(0, LOCK_NO_NAVIGATION)
    panel.start_edit_path()
    panel.breadcrumb_bar._line_edit.setText(str(target))
    QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not panel.breadcrumb_bar.is_editing)


def test_cm_edit_path_command_registration_tooltip_and_mainwindow_dispatch(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(
        lambda: not win.left_panel.current_model().is_loading
        and not win.right_panel.current_model().is_loading
    )

    info = get_registry().get_info("cm_EditPath")
    assert info is not None
    assert "Ctrl+Shift+G" in info.default_shortcuts
    assert info.status == "implemented"

    tip = get_tooltip_data("cm_EditPath")
    assert tip is not None
    assert tip.title == "Enter Full Path and Go"
    assert tip.shortcut == ("⌘⇧G" if sys.platform == "darwin" else "Ctrl+Shift+G")
    assert "cm_EditPath" in win._cmd_actions

    # Left panel active
    win._set_active_panel(win.left_panel)
    win.execute_command("cm_EditPath")
    assert win.left_panel.breadcrumb_bar.is_editing is True
    assert win.right_panel.breadcrumb_bar.is_editing is False
    assert win.left_panel.path_edit.focusPolicy() != Qt.FocusPolicy.NoFocus

    # Cancel left, switch active to right panel
    win.left_panel.cancel_edit_path()
    win._set_active_panel(win.right_panel)
    win.execute_command("cm_EditPath")
    assert win.right_panel.breadcrumb_bar.is_editing is True
    assert win.left_panel.breadcrumb_bar.is_editing is False
    QApplication.processEvents()
    win.close()


def test_double_click_inactive_panel_breadcrumb_keeps_edit_mode_in_mainwindow(qtbot, monkeypatch):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    win.activateWindow()
    qtbot.waitUntil(
        lambda: not win.left_panel.current_model().is_loading
        and not win.right_panel.current_model().is_loading
    )

    win._set_active_panel(win.left_panel)
    assert win.active_panel is win.left_panel

    win.right_panel.breadcrumb_bar._container.double_clicked.emit()
    QApplication.processEvents()
    assert win.active_panel is win.right_panel
    assert win.right_panel.breadcrumb_bar.is_editing is True
    assert win.focusWidget() is win.right_panel.breadcrumb_bar._line_edit
    win.close()


def test_btn_edit_path_i18n_retranslate_zh_cn(qtbot, tmp_path):
    try:
        set_language("zh_CN")
        panel = FilePanel(str(tmp_path))
        qtbot.addWidget(panel)
        panel.retranslate_ui()

        assert panel.btn_edit_path.accessibleName() == "输入完整路径并跳转"
        assert "输入完整路径并跳转" in panel.btn_edit_path.toolTip()
        assert "快捷键" in panel.btn_edit_path.toolTip()
        if sys.platform == "darwin":
            assert "⇧⌘G" in panel.btn_edit_path.toolTip()

        panel.start_edit_path()
        panel.breadcrumb_bar._line_edit.setText(str(tmp_path / "missing_zh"))
        QTest.keyClick(panel.breadcrumb_bar._line_edit, Qt.Key.Key_Return)
        qtbot.waitUntil(lambda: panel.breadcrumb_bar.has_input_error)
        assert "路径不存在：" in panel.status_notify_label.text()
    finally:
        set_language("en")
