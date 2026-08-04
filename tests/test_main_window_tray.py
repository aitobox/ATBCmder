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
    assert hasattr(win, "action_tray_hide")
    assert hasattr(win, "action_tray_exit")

def test_main_window_tray_visibility_toggle(qtbot):
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    qtbot.addWidget(win)
    
    Config().set("ui", "minimize_to_tray", True)
    win._update_tray_visibility()
    
    Config().set("ui", "minimize_to_tray", False)
    win._update_tray_visibility()
