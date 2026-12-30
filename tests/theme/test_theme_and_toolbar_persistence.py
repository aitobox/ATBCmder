"""Behavioral regressions found by the final whole-branch review."""
from types import SimpleNamespace
from unittest.mock import Mock, patch
import sys

import pytest
import shiboken6
from PySide6.QtCore import Qt

from atbcmder.core.config import Config
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import AppearanceState
from atbcmder.core.toolbar_manager import ToolbarItem
from atbcmder.platform.appearance import AppearanceProvider
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.typography import font_for
from atbcmder.ui.utils import get_action_icon


def test_classic_theme_tokens_survive_native_notification(qapp, fake_appearance_provider):
    manager = ThemeManager(appearance_provider=fake_appearance_provider)
    manager.apply("classic")
    before = manager.tokens()
    fake_appearance_provider.set_state(AppearanceState(dark=True, accent="#8844BB"))
    assert manager.tokens() == before


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_forced_appearance_survives_native_notification(qapp, fake_appearance_provider, mode):
    """A forced Light/Dark keeps its appearance when macOS flips, but follows the accent."""
    manager = ThemeManager(appearance_provider=fake_appearance_provider)
    manager.apply("stylish", mode)
    before = manager.tokens()
    fake_appearance_provider.set_state(AppearanceState(dark=mode != "dark", accent="#8844BB"))
    assert manager.is_dark() is (mode == "dark")
    assert manager.get_appearance_mode() == mode
    assert manager.tokens().surface == before.surface
    assert manager.tokens().window == before.window


@pytest.mark.parametrize("part", ["hud", "status_icon"])
def test_persistent_controls_refresh_with_appearance(qapp, qtbot, monkeypatch, fake_appearance_provider, part):
    manager = ThemeManager(appearance_provider=fake_appearance_provider)
    monkeypatch.setattr(ThemeManager, "_instance", manager)
    manager.apply("stylish")
    window = MainWindow()
    qtbot.addWidget(window)
    fake_appearance_provider.set_state(AppearanceState(dark=True))
    if part == "hud":
        assert manager.tokens().secondary in window.status_bar_widget.cpu_tag.styleSheet()
    else:
        widget, symbol = window.status_bar_widget.compact_button, "opt-general"
        assert widget.icon().pixmap(18, 18).toImage() == get_action_icon(None, symbol, 18).pixmap(18, 18).toImage()


@pytest.mark.parametrize("operation", ["load", "import"])
def test_numeric_explicit_toolbar_size_survives_xml(tmp_path, operation):
    from atbcmder.core import config as module
    from atbcmder.core.version_manager import get_current_version
    path = module._CONFIG_FILE if operation == "load" else tmp_path / "explicit.xml"
    Config.write_xml(path, {"toolbar": {"icon_size": 38, "bar_size": 42, "custom_size_set": 1}},
                     with_meta=False, app_version=get_current_version())
    config = Config()
    config.load() if operation == "load" else config.import_from(path)
    assert config.get("toolbar", "icon_size") == 38
    assert config.get("toolbar", "bar_size") == 42
    assert config.get("toolbar", "custom_size_set") is True


@pytest.mark.parametrize("mode", ["classic", "quick_view"])
def test_moving_drive_selector_releases_left_corner(qtbot, tmp_path, mode):
    ThemeManager.instance().apply("stylish")
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    # In Stylish Scheme 1, drive_combo lives inside _navigation_row and TopLeftCorner is empty.
    assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is None
    assert panel.drive_combo.parentWidget() is panel._navigation_row
    if mode == "classic":
        ThemeManager.instance().apply("classic")
        assert panel.drive_combo.parentWidget() is panel.drive_container
    else:
        panel.set_quick_view_mode(True)
        assert panel.drive_combo.parentWidget() is panel._navigation_row
    assert panel.tab_widget.cornerWidget(Qt.Corner.TopLeftCorner) is None


@pytest.mark.parametrize("template", ["%d", '"%d"'])
def test_external_macro_expansion_preserves_filename_quotes(qtbot, monkeypatch, template):
    window = MainWindow()
    qtbot.addWidget(window)
    model = SimpleNamespace(current_path="/tmp", is_semantic_results=False,
                            selected_entries=lambda: [SimpleNamespace(name="O'Reilly.txt")])
    monkeypatch.setattr(window.active_panel, "current_model", lambda: model)
    with patch("atbcmder.ui.main_window.QProcess.startDetached", return_value=True) as launch, patch("atbcmder.ui.main_window.QMessageBox.warning"):
        window._execute_external(ToolbarItem(item_type="external", command_id="tool", command_args=template))
    launch.assert_called_once_with("tool", ["/tmp/O'Reilly.txt"])


def test_external_windows_arguments_keep_backslashes(qtbot, monkeypatch):
    window = MainWindow()
    qtbot.addWidget(window)
    arguments = r'--output "C:\Users\Jane Doe\report.txt" C:\temp\input.txt'
    with patch("atbcmder.ui.main_window.QProcess.startDetached", return_value=True) as launch:
        with monkeypatch.context() as context:
            context.setattr(sys, "platform", "win32")
            window._execute_external(ToolbarItem(item_type="external", command_id="tool", command_args=arguments))
    launch.assert_called_once_with("tool", ["--output", r"C:\Users\Jane Doe\report.txt", r"C:\temp\input.txt"])


def test_native_observers_removed_when_provider_destroyed(qapp, monkeypatch):
    center = SimpleNamespace(addObserverForName_object_queue_usingBlock_=Mock(side_effect=lambda *args: args[-1]), removeObserver_=Mock())
    appkit = SimpleNamespace(
        NSNotificationCenter=SimpleNamespace(defaultCenter=lambda: center), NSSystemColorsDidChangeNotification="colors",
        NSWorkspace=SimpleNamespace(sharedWorkspace=lambda: SimpleNamespace(notificationCenter=lambda: center)),
        NSWorkspaceAccessibilityDisplayOptionsDidChangeNotification="accessibility",
    )
    monkeypatch.setitem(sys.modules, "AppKit", appkit)
    monkeypatch.setattr(sys, "platform", "darwin")
    provider = AppearanceProvider()
    provider.start()
    callbacks = [call.args[-1] for call in center.addObserverForName_object_queue_usingBlock_.call_args_list]
    assert len(callbacks) == 2
    shiboken6.delete(provider)
    assert center.removeObserver_.call_count == 2
    for callback in callbacks:
        callback(None)


def test_large_chinese_footer_labels_fit_actual_button_width(qapp, qtbot):
    from atbcmder.core.i18n import change_language
    original = qapp.font()
    change_language("zh_CN")
    Config().set("ui", "font_size", 28)
    qapp.setFont(font_for("body", 28))
    ThemeManager.instance().apply("stylish")
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1000, 700)
    window.show()
    qtbot.wait(50)
    try:
        for _, button in window._fkey_buttons:
            assert button.fontMetrics().horizontalAdvance(button.text()) + 16 <= button.width()
    finally:
        qapp.setFont(original)
        Config().set("ui", "font_size", 14)
        change_language("en")
