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


@pytest.mark.parametrize("width", [559, 560, 800])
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
        assert panel.drive_combo.parentWidget() is panel.tab_widget
        assert panel.btn_navigation.isVisible() is (width < 560)
        assert panel.btn_home.isVisible() is (width >= 560)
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
        assert panel.drive_combo.parentWidget() is panel.tab_widget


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
