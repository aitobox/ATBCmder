# tests/test_rich_tooltip.py
import pytest
from PySide6.QtCore import Qt, QPoint, QEvent
from PySide6.QtWidgets import QPushButton, QApplication, QWidget
from atbcmder.ui.rich_tooltip import (
    InteractiveToolTip,
    RichToolTipManager,
    attach_rich_tooltip,
    update_rich_tooltip,
    hide_rich_tooltip,
)
from atbcmder.ui.tooltip_registry import TooltipData


def test_interactive_tooltip_widget_content(qapp):
    data = TooltipData(
        title="Test Feature",
        description="A vivid test description for rich tooltip.",
        shortcut="⌘T",
        doc_url="https://cmder.aitobox.com/docs/test",
    )
    tip = InteractiveToolTip()
    tip.set_data(data)

    assert tip.title_label.text() == "Test Feature"
    assert tip.desc_label.text() == "A vivid test description for rich tooltip."
    assert "⌘T" in tip.shortcut_badge.text()
    assert "https://cmder.aitobox.com/docs/test" in tip.link_label.text()


def test_interactive_tooltip_without_shortcut_or_url(qapp):
    data = TooltipData(
        title="Simple Feature",
        description="Description without shortcut or URL.",
        shortcut="",
        doc_url="",
    )
    tip = InteractiveToolTip()
    tip.set_data(data)

    assert tip.title_label.text() == "Simple Feature"
    assert not tip.shortcut_badge.isVisible()
    assert not tip.link_label.isVisible()


def test_attach_and_update_rich_tooltip(qapp):
    btn = QPushButton("Test Button")
    attach_rich_tooltip(btn, "fkey_F3")

    # Verify fallback plain tooltip is set
    fallback = btn.toolTip()
    assert "View File" in fallback
    assert "F3" in fallback

    # Update tooltip
    update_rich_tooltip(btn, "fkey_F4")
    new_fallback = btn.toolTip()
    assert "Edit File" in new_fallback


def test_attach_with_direct_tooltip_data(qapp):
    btn = QPushButton("Custom Button")
    data = TooltipData(
        title="Custom Action",
        description="Custom action description",
        shortcut="Ctrl+X",
        doc_url="",
    )
    attach_rich_tooltip(btn, data)
    assert getattr(btn, "_rich_tooltip_data") == data
    assert "Custom Action" in btn.toolTip()


def test_attach_with_invalid_key_does_not_crash(qapp):
    btn = QPushButton("Invalid Key Button")
    attach_rich_tooltip(btn, "non_existent_key_xyz")
    assert not hasattr(btn, "_rich_tooltip_data")


def test_link_activation_opens_url(qapp, monkeypatch):
    data = TooltipData(
        title="Test",
        description="Desc",
        shortcut="",
        doc_url="https://cmder.aitobox.com/docs/test",
    )
    tip = InteractiveToolTip()
    tip.set_data(data)

    opened_urls = []
    from PySide6.QtGui import QDesktopServices
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened_urls.append(url.toString()))

    tip._on_link_activated("https://cmder.aitobox.com/docs/test")
    assert len(opened_urls) == 1
    assert opened_urls[0] == "https://cmder.aitobox.com/docs/test"


def test_manager_singleton_and_event_filter(qapp):
    mgr = RichToolTipManager.instance()
    assert mgr is RichToolTipManager.instance()

    btn = QPushButton("Filter Test")
    btn.show()
    attach_rich_tooltip(btn, "fkey_F5")

    # Test hide_rich_tooltip
    hide_rich_tooltip()
    tip = mgr.get_widget()
    assert not tip.isVisible()

    btn.close()


def test_manager_hover_and_delay_flow(qapp):
    mgr = RichToolTipManager.instance()
    hide_rich_tooltip()

    btn = QPushButton("Hover Test")
    btn.show()
    attach_rich_tooltip(btn, "fkey_F5")

    # Simulate Enter event on button
    enter_ev = QEvent(QEvent.Type.Enter)
    mgr.eventFilter(btn, enter_ev)
    assert mgr._show_timer.isActive()

    # Trigger show timeout
    mgr._do_show_tooltip()
    tip = mgr.get_widget()
    assert tip.isVisible()

    # Simulate Leave event on button -> hide timer starts
    leave_ev = QEvent(QEvent.Type.Leave)
    mgr.eventFilter(btn, leave_ev)
    assert mgr._hide_timer.isActive()

    # Mouse moves into tooltip card -> hide timer stops (grace window)
    mgr.eventFilter(tip, enter_ev)
    assert not mgr._hide_timer.isActive()

    # Mouse moves out of tooltip card -> hide timer starts
    mgr.eventFilter(tip, leave_ev)
    assert mgr._hide_timer.isActive()

    # Trigger hide
    mgr.hide_tooltip()
    assert not tip.isVisible()

    btn.close()


def test_manager_mouse_click_and_window_deactivate(qapp):
    mgr = RichToolTipManager.instance()
    btn = QPushButton("Click Test")
    btn.show()
    attach_rich_tooltip(btn, "fkey_F6")

    mgr.show_for_widget(btn, getattr(btn, "_rich_tooltip_data"))
    mgr._do_show_tooltip()
    tip = mgr.get_widget()
    assert tip.isVisible()

    # Mouse click event dismisses tooltip
    click_ev = QEvent(QEvent.Type.MouseButtonPress)
    mgr.eventFilter(btn, click_ev)
    assert not tip.isVisible()

    # Window deactivate dismisses tooltip
    mgr.show_for_widget(btn, getattr(btn, "_rich_tooltip_data"))
    mgr._do_show_tooltip()
    assert tip.isVisible()

    deactivate_ev = QEvent(QEvent.Type.WindowDeactivate)
    mgr.eventFilter(btn, deactivate_ev)
    assert not tip.isVisible()

    btn.close()


def test_manager_suppresses_native_tooltip(qapp):
    mgr = RichToolTipManager.instance()
    btn = QPushButton("Native Tooltip Test")
    attach_rich_tooltip(btn, "fkey_F7")

    tip_ev = QEvent(QEvent.Type.ToolTip)
    result = mgr.eventFilter(btn, tip_ev)
    assert result is True  # Event is consumed to avoid duplicate QToolTip

    btn_plain = QPushButton("Plain Button")
    result_plain = mgr.eventFilter(btn_plain, tip_ev)
    assert result_plain is False


def test_manager_handles_invisible_or_destroyed_target(qapp):
    mgr = RichToolTipManager.instance()
    btn = QPushButton("Temp Button")
    btn.hide()
    data = TooltipData("Hidden", "Desc", "", "")

    mgr.show_for_widget(btn, data)
    mgr._do_show_tooltip()
    tip = mgr.get_widget()
    assert not tip.isVisible()


def test_manager_screen_boundary_positioning(qapp):
    mgr = RichToolTipManager.instance()
    btn = QPushButton("Boundary Test")
    btn.resize(100, 30)
    from PySide6.QtGui import QGuiApplication
    screen = QGuiApplication.primaryScreen()
    if screen:
        geo = screen.availableGeometry()
        btn.move(geo.right() - 50, geo.bottom() - 20)
        btn.show()
        attach_rich_tooltip(btn, "fkey_F3")
        mgr.show_for_widget(btn, getattr(btn, "_rich_tooltip_data"))
        mgr._do_show_tooltip()
        tip = mgr.get_widget()
        assert tip.isVisible()
        assert tip.pos().x() + tip.width() <= geo.right() + 8
        assert tip.pos().y() <= geo.bottom()
        hide_rich_tooltip()
        btn.close()


def test_manager_auto_hide_and_keypress_dismissal(qapp):
    from PySide6.QtGui import QKeyEvent
    mgr = RichToolTipManager.instance()
    btn = QPushButton("Dismiss Test")
    btn.show()
    attach_rich_tooltip(btn, "fkey_F3")
    mgr.show_for_widget(btn, getattr(btn, "_rich_tooltip_data"))
    mgr._do_show_tooltip()
    tip = mgr.get_widget()
    assert tip.isVisible()
    assert mgr._auto_hide_timer.isActive()

    # KeyPress dismissal (e.g. Esc)
    key_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    mgr.eventFilter(btn, key_ev)
    assert not tip.isVisible()
    assert not mgr._auto_hide_timer.isActive()

    btn.close()


def test_interactive_tooltip_theme_adaptation(qapp):
    from PySide6.QtGui import QColor, QPalette
    tip = InteractiveToolTip()
    data = TooltipData("Theme Test", "Checking adaptive theme styling.", "⌘T", "https://cmder.aitobox.com")
    tip.set_data(data)
    assert tip.isVisible() is False
    assert tip.title_label.text() == "Theme Test"

    # Dark mode test
    pal = qapp.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(30, 30, 30))
    qapp.setPalette(pal)
    tip.apply_theme()
    assert "0.80" in tip.styleSheet()
    assert "rgba(30, 30, 32, 0.80)" in tip.styleSheet()
    tip.show()
    p_dark = tip.grab().toImage().pixel(20, 20)
    a_d = (p_dark >> 24) & 0xFF
    assert abs(a_d - 204) <= 2  # 80% opacity

    # Light mode test
    pal.setColor(QPalette.ColorRole.Window, QColor(240, 240, 240))
    qapp.setPalette(pal)
    tip.apply_theme()
    assert "0.80" in tip.styleSheet()
    assert "rgba(250, 250, 252, 0.80)" in tip.styleSheet()
    tip.show()
    p_light = tip.grab().toImage().pixel(20, 20)
    a_l = (p_light >> 24) & 0xFF
    assert abs(a_l - 204) <= 2  # 80% opacity

    # Corner rounded transparency check
    p_corner = tip.grab().toImage().pixel(0, 0)
    assert ((p_corner >> 24) & 0xFF) == 0

    tip.close()



