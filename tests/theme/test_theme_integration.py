"""Appearance refresh is visual: retain panels, selection and scroll context."""
from unittest.mock import Mock
from PySide6.QtCore import Qt
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import AppearanceState
from atbcmder.ui.main_window import MainWindow, CMD_ALIASES
from atbcmder.core.config import Config


def test_theme_refresh_preserves_panel_context_without_scan(qtbot, tmp_path, monkeypatch, fake_appearance_provider):
    for number in range(100):
        (tmp_path / f"File {number:03}.txt").write_text("demo")
    manager = ThemeManager(appearance_provider=fake_appearance_provider)
    monkeypatch.setattr(ThemeManager, "_instance", manager)
    manager.apply("stylish")
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    panel = window.left_panel
    model = panel.current_model()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model.is_loading and model.rowCount() >= 100)
    model.set_active_row(35)
    model.toggle_selection(36)
    # Finish Qt's queued model/layout updates before measuring a refresh.
    qtbot.wait(50)
    panel.current_view().verticalScrollBar().setValue(20)
    qtbot.wait(20)
    before = (model.current_path, model._active_row, set(model._selected), panel.current_view().verticalScrollBar().value())
    navigate = Mock(side_effect=AssertionError("appearance must not navigate"))
    scan = Mock(side_effect=AssertionError("appearance must not refresh directories"))
    monkeypatch.setattr(model, "navigate_to", navigate)
    monkeypatch.setattr(model, "refresh", scan)
    for dark in (True, False):
        fake_appearance_provider.set_state(AppearanceState(dark=dark, accent="#8D4ABD", high_contrast=True, reduce_motion=True))
        qtbot.wait(20)
        assert (model.current_path, model._active_row, set(model._selected), panel.current_view().verticalScrollBar().value()) == before
    navigate.assert_not_called()
    scan.assert_not_called()


def test_all_builtin_actions_have_menu_entry(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    for item in window.toolbar_mgr.get_toolbar("main").items:
        if item.command_id:
            canonical = CMD_ALIASES.get(item.command_id, item.command_id)
            assert any(not action.property("is_toolbar_action") for key, actions in window._cmd_actions.items()
                       if CMD_ALIASES.get(key, key) == canonical for action in actions), item.command_id


def test_explicit_dark_theme_uses_dark_widget_tokens(qapp):
    """The retired "dark" theme is the stylish theme with a forced dark appearance."""
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens
    manager = ThemeManager.instance()
    try:
        manager.apply("dark")
        assert manager.is_dark()
        assert manager.tokens().surface == resolve_tokens(AppearanceState(dark=True)).surface
    finally:
        manager.apply("stylish", "system")


def test_native_macos_color_snapshot_uses_real_objc_methods(qapp):
    import sys
    import pytest
    if sys.platform != "darwin":
        pytest.skip("AppKit only")
    from atbcmder.platform.appearance import AppearanceProvider
    state = AppearanceProvider()._read_macos(False)
    assert state.accent and state.system_colors.get("text")
    assert "surface" in state.system_colors


def test_navigation_row_does_not_consume_file_view_height(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.resize(600, 650)
    panel.show()
    qtbot.wait(20)
    assert panel._navigation_row.height() <= panel._navigation_row.sizeHint().height() + 4
    assert panel.current_view().height() >= panel.height() - 160


def test_default_toolbar_height_uses_single_padding_layer(qtbot):
    Config().set("ui", "font_size", 14)
    ThemeManager.instance().apply("stylish")
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)
    assert window.main_toolbar.height() == 50


def test_initial_active_panel_has_one_tab_accent(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.left_panel.is_active
    assert not window.right_panel.is_active


def test_monitor_labels_use_readable_caption_font(qtbot):
    Config().set("ui", "font_size", 14)
    ThemeManager.instance().apply("stylish")
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    for label in (window.status_bar_widget.cpu_tag, window.status_bar_widget.mem_tag, window.status_bar_widget.net_label):
        assert label.font().pointSize() >= 11


def test_long_command_prompt_does_not_force_window_wider(qapp, qtbot, tmp_path):
    original = qapp.font()
    Config().set("ui", "font_size", 28)
    from atbcmder.ui.typography import font_for
    qapp.setFont(font_for("body", 28))
    ThemeManager.instance().apply("stylish")
    path = tmp_path / ("长目录" * 12)
    path.mkdir()
    window = MainWindow()
    qtbot.addWidget(window)
    window.left_panel.current_model().navigate_to(str(path))
    window.resize(1000, 700)
    window.show()
    qtbot.wait(30)
    try:
        assert window.width() == 1000
        assert window.cmd_prompt.width() <= 600
    finally:
        qapp.setFont(original)
        Config().set("ui", "font_size", 14)
