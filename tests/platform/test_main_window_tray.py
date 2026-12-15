import sys
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QEvent
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.config import Config


@pytest.fixture(autouse=True)
def clean_tray_and_hotkeys():
    Config().set("ui", "minimize_to_tray", False)
    yield
    Config().set("ui", "minimize_to_tray", False)
    app = QApplication.instance()
    if app:
        for widget in list(app.topLevelWidgets()):
            if isinstance(widget, MainWindow):
                widget._skip_app_quit = True
                if getattr(widget, "tray_menu", None):
                    try:
                        widget.tray_menu.close()
                    except Exception:
                        pass
                if getattr(widget, "hotkey_worker", None):
                    try:
                        widget.hotkey_worker.stop()
                    except Exception:
                        pass
                    widget.hotkey_worker = None
                widget.close()
        app.processEvents()

def test_main_window_tray_initialization(qtbot):
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)
    
    assert hasattr(win, "tray_icon")
    assert win.tray_icon is not None
    assert win.tray_menu is not None
    assert hasattr(win, "action_tray_restore")
    assert hasattr(win, "action_tray_exit")

def test_main_window_tray_visibility_toggle(qtbot, monkeypatch):
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)

    _tray_visible = [False]
    def dummy_show():
        _tray_visible[0] = True
    def dummy_hide():
        _tray_visible[0] = False
    def dummy_is_visible():
        return _tray_visible[0]
        
    monkeypatch.setattr(win.tray_icon, "show", dummy_show)
    monkeypatch.setattr(win.tray_icon, "hide", dummy_hide)
    monkeypatch.setattr(win.tray_icon, "isVisible", dummy_is_visible)
    
    from PySide6.QtWidgets import QSystemTrayIcon
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    
    Config().set("ui", "minimize_to_tray", True)
    win._minimize_to_tray_enabled = True
    win.show()
    win._update_tray_visibility(is_visible=True)
    assert win.tray_icon.isVisible() is False

    win._hide_to_tray()
    win._update_tray_visibility(is_visible=False)
    assert win.isVisible() is False
    assert win.tray_icon.isVisible() is True

    win.restore_or_activate_window()
    win._update_tray_visibility(is_visible=True)
    assert win.isVisible() is True
    assert win.tray_icon.isVisible() is False


def test_main_window_dock_restore_on_app_state_change(qtbot):
    from PySide6.QtCore import Qt
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)

    Config().set("ui", "minimize_to_tray", True)
    win._minimize_to_tray_enabled = True
    win.show()

    win._hide_to_tray()
    assert win.isVisible() is False

    # Simulate macOS Dock icon click (ApplicationActive state)
    win._on_app_state_changed(Qt.ApplicationState.ApplicationActive)
    assert win.isVisible() is True


def test_main_window_tray_restores_remembered_geometry(qtbot):
    from PySide6.QtCore import QRect
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)

    Config().set("ui", "minimize_to_tray", True)
    win._minimize_to_tray_enabled = True
    win.show()

    custom_rect = QRect(200, 150, 900, 600)
    win.setGeometry(custom_rect)
    # Simulate move/resize tracking
    if hasattr(win, "_update_tracked_geometry"):
        win._update_tracked_geometry()

    win._hide_to_tray()
    assert win.isVisible() is False

    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.platformName() == "offscreen":
        # In QPA offscreen mode, top-level window geometry is fixed to the virtual screen
        # and cannot be dynamically moved/resized by window managers.
        assert win._last_normal_geometry is not None
        win.restore_or_activate_window()
        assert win.isVisible() is True
        return

    win.restore_or_activate_window()
    assert win.isVisible() is True
    # The restored window geometry should match the remembered position and size
    assert win.geometry().width() == custom_rect.width()
    assert win.geometry().height() == custom_rect.height()
    assert win.geometry().x() == custom_rect.x()
    assert win.geometry().y() == custom_rect.y()


def test_main_window_tray_restores_maximized_state(qtbot):
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)

    Config().set("ui", "minimize_to_tray", True)
    win._minimize_to_tray_enabled = True
    win.show()
    win.showMaximized()

    if hasattr(win, "_update_tracked_geometry"):
        win._update_tracked_geometry()

    win._hide_to_tray()
    assert win.isVisible() is False

    win.restore_or_activate_window()
    assert win.isVisible() is True
    assert win.isMaximized() is True


def test_main_window_collect_session_state_while_hidden_in_tray(qtbot):
    from PySide6.QtCore import QRect
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)

    Config().set("ui", "minimize_to_tray", True)
    win._minimize_to_tray_enabled = True
    win.show()

    custom_rect = QRect(180, 120, 880, 580)
    win.setGeometry(custom_rect)
    if hasattr(win, "_update_tracked_geometry"):
        win._update_tracked_geometry()

    win._hide_to_tray()
    assert win.isVisible() is False

    state = win._collect_session_state()
    assert state.window_width == custom_rect.width()
    assert state.window_height == custom_rect.height()
    assert state.window_x == custom_rect.x()
    assert state.window_y == custom_rect.y()
    assert state.maximized is False


def test_main_window_tray_right_click_does_not_show_main_window(qtbot):
    from PySide6.QtWidgets import QSystemTrayIcon
    from PySide6.QtCore import Qt
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)

    Config().set("ui", "minimize_to_tray", True)
    win._minimize_to_tray_enabled = True
    win.show()

    win._hide_to_tray()
    assert win.isVisible() is False

    # Simulate right click (Context) on tray icon
    win._on_tray_icon_activated(QSystemTrayIcon.ActivationReason.Context)
    # Simulate application activation triggered by activate_app()
    win._on_app_state_changed(Qt.ApplicationState.ApplicationActive)
    # The main window MUST remain hidden, not brought to foreground
    assert win.isVisible() is False
    if hasattr(win, "tray_menu") and win.tray_menu:
        win.tray_menu.close()


def test_qt_key_to_pynput_mapping():
    from atbcmder.ui.main_window import _qt_key_to_pynput
    import sys

    if sys.platform == "darwin":
        assert _qt_key_to_pynput("Ctrl+Alt+H") == "<cmd>+<alt>+h"
        assert _qt_key_to_pynput("Option+Cmd+H") == "<alt>+<cmd>+h"
        assert _qt_key_to_pynput("Meta+Shift+A") == "<ctrl>+<shift>+a"
    else:
        assert _qt_key_to_pynput("Ctrl+Alt+H") == "<ctrl>+<alt>+h"

    assert _qt_key_to_pynput("") == ""
    assert _qt_key_to_pynput("Ctrl+A,Ctrl+B") == ""


def test_platform_global_hotkeys_darwin_canonical(monkeypatch):
    import sys
    from atbcmder.ui.main_window_hotkeys import _load_pynput_hotkeys

    # pynput needs an X display on Linux; headless CI has none.
    keyboard = pytest.importorskip("pynput.keyboard", exc_type=ImportError)
    Key, KeyCode = keyboard.Key, keyboard.KeyCode

    # On a real Wayland desktop with XWayland (DISPLAY set), clear Wayland env
    # temporarily so we can instantiate the pynput listener class and test canonical().
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
    _load_pynput_hotkeys.cache_clear()
    try:
        listener_cls = _load_pynput_hotkeys()
        if listener_cls is None:
            pytest.skip("pynput hotkey listener unavailable in this session")

        listener = listener_cls.__new__(listener_cls)
        # Non-KeyCode keys pass through unchanged
        assert listener.canonical(Key.cmd) == Key.cmd
        assert listener.canonical(Key.alt) == Key.alt

        if sys.platform == "darwin":
            # On macOS, Option+H produces KeyCode with char='˙' (dot above) and vk=4
            dead_key = KeyCode(char="˙", vk=4)
            canonical_key = listener.canonical(dead_key)
            assert canonical_key == KeyCode.from_char("h")
        else:
            normal_key = KeyCode(char="H")
            assert listener.canonical(normal_key) == KeyCode.from_char("h")
    finally:
        _load_pynput_hotkeys.cache_clear()


def test_linux_global_hotkeys_disabled_on_wayland(monkeypatch):
    from atbcmder.ui.main_window_hotkeys import _load_pynput_hotkeys

    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    _load_pynput_hotkeys.cache_clear()
    try:
        assert _load_pynput_hotkeys() is None
    finally:
        _load_pynput_hotkeys.cache_clear()


def test_main_window_global_hotkey_toggle_and_debounce(qtbot):
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)

    Config().set("ui", "minimize_to_tray", True)
    win._minimize_to_tray_enabled = True
    win.show()

    # 1. Start hidden in tray
    win._hide_to_tray()
    assert win.isVisible() is False

    # 2. Trigger global hotkey -> window should be restored
    win._last_hotkey_time = 0.0
    win._on_global_hotkey()
    assert win.isVisible() is True

    # 3. Trigger immediately within debounce window -> should be ignored (remain visible)
    import time
    win._last_hotkey_time = time.monotonic()
    win._on_global_hotkey()
    assert win.isVisible() is True

    # 4. Trigger after debounce interval with active window -> should hide to tray
    import time
    win._last_hotkey_time = time.monotonic() - 1.0
    # On offscreen/headless platform, activateWindow() has no effect and
    # isActiveWindow() always returns False. Monkeypatch it so the hide branch
    # is exercised correctly regardless of platform.
    win.isActiveWindow = lambda: True  # type: ignore[method-assign]
    win._on_global_hotkey()
    win.isActiveWindow = MainWindow.isActiveWindow.__get__(win)  # type: ignore[method-assign]
    assert win.isVisible() is False

    win._skip_app_quit = True
    if getattr(win, "hotkey_worker", None):
        win.hotkey_worker.stop()
        win.hotkey_worker = None
    win.close()
    app.processEvents()


def test_options_change_updates_minimize_to_tray_runtime(qtbot):
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)

    # Initially disabled
    Config().set("ui", "minimize_to_tray", False)
    win._minimize_to_tray_enabled = False
    if win.hotkey_worker and win.hotkey_worker.isRunning():
        win.hotkey_worker.stop()
        win.hotkey_worker.wait(500)
    win.hotkey_worker = None

    # User enables it in Options dialog
    Config().set("ui", "minimize_to_tray", True)
    win._apply_options_changes()

    assert win._minimize_to_tray_enabled is True
    assert win.hotkey_worker is not None
    assert win.hotkey_worker.isRunning() is True

    # Cleanup worker thread and window
    win._skip_app_quit = True
    if getattr(win, "hotkey_worker", None):
        win.hotkey_worker.stop()
        win.hotkey_worker = None
    win.close()


def test_macos_dock_icon_and_headless_helpers_without_name_error(monkeypatch):
    """Ensure _is_headless_or_testing, set_dock_icon_visible, and activate_app

    do not raise NameError even when 'pytest' is simulated as absent from sys.modules.
    """
    from atbcmder.platform import macos

    # Simulate running outside pytest without raising NameError for missing 'os'
    saved_pytest = sys.modules.get("pytest")
    try:
        sys.modules.pop("pytest", None)
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        # Calling helper functions should run without NameError
        assert isinstance(macos._is_headless_or_testing(), bool)
        macos.set_dock_icon_visible(True)
        macos.set_dock_icon_visible(False)
        macos.activate_app()
    finally:
        if saved_pytest is not None:
            sys.modules["pytest"] = saved_pytest


def test_qt_key_to_pynput_normalizes_macos_option_diacritics():
    from atbcmder.ui.main_window import _qt_key_to_pynput
    import sys

    if sys.platform == "darwin":
        assert _qt_key_to_pynput("Alt+˙") == "<alt>+h"
        assert _qt_key_to_pynput("Ctrl+Alt+˙") == "<cmd>+<alt>+h"
        assert _qt_key_to_pynput("Meta+Alt+å") == "<ctrl>+<alt>+a"


def test_parse_pynput_to_carbon():
    from atbcmder.ui.main_window import _parse_pynput_to_carbon

    # cmdKey=256, shiftKey=512, optionKey=2048, controlKey=4096
    assert _parse_pynput_to_carbon("<cmd>+<alt>+h") == (4, 256 | 2048)
    assert _parse_pynput_to_carbon("<ctrl>+<shift>+a") == (0, 4096 | 512)
    assert _parse_pynput_to_carbon("<alt>+<space>") == (49, 2048)
    assert _parse_pynput_to_carbon("<cmd>+<f12>") == (111, 256)
    assert _parse_pynput_to_carbon("") is None


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS Carbon hotkey test")
def test_carbon_global_hotkey_listener_lifecycle():
    from atbcmder.ui.main_window import _CarbonGlobalHotkeyListener

    triggered = []
    listener = _CarbonGlobalHotkeyListener("<cmd>+<alt>+h", lambda: triggered.append(True))
    assert listener.start() is True
    assert listener.is_alive() is True
    # Simulate Carbon hotkey callback directly
    listener._on_carbon_event(None, None, None)
    assert triggered == [True]
    listener.stop()
    assert listener.is_alive() is False


