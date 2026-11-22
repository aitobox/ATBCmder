"""Tests for the panel path bar edit-and-jump button and workflow."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QToolButton, QVBoxLayout, QWidget

from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar
from atbcmder.ui.icons import clear_symbol_icon_cache, get_symbol_icon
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
