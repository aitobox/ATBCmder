from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QEvent
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.config import Config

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

