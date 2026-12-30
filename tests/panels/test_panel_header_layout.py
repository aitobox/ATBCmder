"""Panel headers adapt without replacing tabs or losing navigation widgets."""
import pytest
import shiboken6
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QTabBar
from atbcmder.core.config import Config
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.breadcrumb_bar import SegmentButton
from atbcmder.ui.typography import font_for


@pytest.mark.parametrize("width", [300, 560, 1400])
@pytest.mark.parametrize("size,rtl", [(14, False), (28, True)])
def test_compact_panel_header_long_path_rtl_and_large_font(qapp, qtbot, tmp_path, width, size, rtl):
    path = tmp_path / "中文目录 مع ملفات طويلة"
    path.mkdir()
    original = qapp.font()
    Config().set("ui", "font_size", size)
    qapp.setFont(font_for("body", size))
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(path))
    qtbot.addWidget(panel)
    panel.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
    panel.resize(width, 600)
    panel.show()
    qtbot.waitUntil(lambda: not panel.current_model().is_loading and any(
        button.is_last and button.isVisible() for button in panel.breadcrumb_bar.findChildren(SegmentButton)
    ))
    try:
        assert panel.breadcrumb_bar.current_path == str(path)
        assert panel.btn_up.width() >= 28
        assert panel._navigation_row.parentWidget() is panel.current_tab()
        assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is None
        assert panel.drive_combo.parentWidget() is panel._navigation_row
        assert panel._navigation_row.layout().indexOf(panel.drive_combo) == 0
        assert panel.new_tab_button.objectName() == "TabBarNewTabButton"
        assert panel.new_tab_button.isVisible()
        overflow = panel._nav_overflow
        overflow.update()
        hidden = [item.widget for item in overflow.hidden_items()]
        assert overflow.overflow_button.isVisible() is bool(hidden)
        if width == 300:
            assert hidden and panel.btn_equal in hidden
        if width == 1400:
            assert not hidden
        assert all(not w.isVisible() for w in hidden)
        assert panel._navigation_row.width() <= panel.width()
        tails = [b for b in panel.breadcrumb_bar.findChildren(SegmentButton) if b.is_last and b.isVisible()]
        assert len(tails) == 1
        assert tails[0].accessibleName()
        assert tails[0].height() >= tails[0].fontMetrics().height()
        position = tails[0].mapTo(panel.breadcrumb_bar, QPoint())
        assert position.x() >= 0
        assert position.x() + tails[0].width() <= panel.breadcrumb_bar.width()
        assert panel.tab_bar.tabButton(0, QTabBar.ButtonPosition.RightSide).width() >= 20
        assert panel.tab_bar.elideMode() == Qt.TextElideMode.ElideRight
    finally:
        qapp.setFont(original)
        Config().set("ui", "font_size", 14)


def test_tab_switch_and_theme_switch_preserve_path_and_focus(qtbot, tmp_path):
    ThemeManager.instance().apply("stylish")
    second = tmp_path / "second"
    second.mkdir()
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.add_tab(str(second))
    navigation = panel._navigation_row
    panel.close_tab(1)
    qtbot.wait(10)
    assert shiboken6.isValid(navigation)
    assert navigation.parentWidget() is panel.current_tab()
    for theme in ("classic", "stylish"):
        ThemeManager.instance().apply(theme)
        assert panel.current_model().current_path == str(tmp_path)
        assert shiboken6.isValid(navigation)
    panel.set_quick_view_mode(True)
    panel.show()
    assert panel.breadcrumb_bar.isVisible()
    panel.set_quick_view_mode(False)
    assert navigation.parentWidget() is panel.current_tab()


def test_header_keeps_uri_and_tab_position_semantics(qtbot, tmp_path):
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    for position in ("top", "bottom"):
        Config().set("tabs", "position", position)
        panel.apply_tab_settings()
        for path in ("/", "vfs:///tmp/archive.zip/folder", "vfs://connection/目录"):
            panel.breadcrumb_bar.set_path(path)
            assert panel.breadcrumb_bar.current_path == path
        assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is None
        assert panel.drive_combo.parentWidget() is panel._navigation_row


def test_large_breadcrumb_buttons_fit_vertical_bounds(qapp, qtbot, tmp_path):
    original = qapp.font()
    Config().set("ui", "font_size", 28)
    qapp.setFont(font_for("body", 28))
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(500, 600)
    panel.show()
    qtbot.wait(20)
    try:
        bar = panel.breadcrumb_bar
        for button in bar.findChildren(SegmentButton):
            if button.isVisible():
                top = button.mapTo(bar, QPoint()).y()
                assert top >= 0
                assert top + button.height() <= bar.height()
    finally:
        qapp.setFont(original)
        Config().set("ui", "font_size", 14)


def _menu_entries(overflow):
    menu = overflow.overflow_button.menu()
    menu.aboutToShow.emit()
    return [a for a in menu.actions() if not a.isSeparator()]


def _header_buttons(panel):
    return [panel.btn_edit_path, panel.btn_up, panel.btn_home, panel.btn_root,
            panel.btn_hotlist, panel.btn_history, panel.btn_equal]


@pytest.mark.parametrize("theme,attr", [("classic", "_drive_overflow"), ("stylish", "_nav_overflow")])
def test_header_buttons_collapse_progressively_and_restore(qtbot, tmp_path, theme, attr):
    ThemeManager.instance().apply(theme)
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    overflow = getattr(panel, attr)
    panel.resize(1400, 600)
    panel.show()
    qtbot.waitExposed(panel)
    try:
        overflow.update()
        assert not overflow.hidden_items() and not overflow.overflow_button.isVisible()
        counts = []
        for width in (1400, 520, 420, 330, 260):
            panel.resize(width, 600)
            qtbot.wait(20)
            overflow.update()
            hidden = [item.widget for item in overflow.hidden_items()]
            buttons = _header_buttons(panel)
            # Buttons vanish strictly from the right and only behind a visible chevron.
            assert hidden == buttons[len(buttons) - len(hidden):]
            assert overflow.overflow_button.isVisible() is bool(hidden)
            counts.append(len(hidden))
        assert counts == sorted(counts) and counts[-1] > 0
        layout = overflow.container.layout()
        assert layout.indexOf(overflow.overflow_button) == layout.count() - 1
        labels = [a.text() for a in _menu_entries(overflow)]
        assert labels == [b.accessibleName() for b in hidden]
        assert all(label and "\n" not in label for label in labels)
        panel.resize(1400, 600)
        qtbot.wait(20)
        overflow.update()
        assert not overflow.hidden_items()
        assert all(b.isVisible() for b in _header_buttons(panel))
    finally:
        ThemeManager.instance().apply("stylish")


def test_overflow_entry_runs_button_and_popup_anchors_to_chevron(qtbot, tmp_path, monkeypatch):
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(260, 600)
    panel.show()
    qtbot.waitExposed(panel)
    overflow = panel._nav_overflow
    overflow.update()
    assert not panel.btn_hotlist.isVisible()
    anchors = []
    from atbcmder.ui import hotlist_popup
    monkeypatch.setattr(hotlist_popup.HotlistPopup, "show_below",
                        lambda self, anchor, owner: anchors.append(anchor))
    entry = next(a for a in _menu_entries(overflow) if a.text() == panel.btn_hotlist.accessibleName())
    entry.trigger()
    assert anchors == [overflow.overflow_button]
    panel.btn_equal.setEnabled(False)
    entry = next(a for a in _menu_entries(overflow) if a.text() == panel.btn_equal.accessibleName())
    assert not entry.isEnabled()


def test_theme_switch_never_strands_collapsed_buttons(qtbot, tmp_path):
    ThemeManager.instance().apply("classic")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(260, 600)
    panel.show()
    qtbot.waitExposed(panel)
    try:
        panel._drive_overflow.update()
        assert panel._drive_overflow.hidden_items()
        panel.resize(1400, 600)
        ThemeManager.instance().apply("stylish")
        qtbot.wait(20)
        panel._nav_overflow.update()
        assert all(b.isVisible() for b in _header_buttons(panel))
        panel.resize(260, 600)
        qtbot.wait(20)
        panel._nav_overflow.update()
        ThemeManager.instance().apply("classic")
        panel.resize(1400, 600)
        qtbot.wait(20)
        panel._drive_overflow.update()
        assert all(b.isVisible() for b in _header_buttons(panel))
    finally:
        ThemeManager.instance().apply("stylish")
