from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.core.config import Config

def test_general_page_tray_checkbox(qtbot):
    app = QApplication.instance() or QApplication([])
    page = GeneralPage()
    qtbot.addWidget(page)
    
    assert hasattr(page, "minimize_to_tray_cb")
    assert page.minimize_to_tray_cb.text() != ""
    
    page.minimize_to_tray_cb.setChecked(True)
    page.save_settings()
    assert Config().get("ui", "minimize_to_tray") is True
    
    page.minimize_to_tray_cb.setChecked(False)
    page.save_settings()
    assert Config().get("ui", "minimize_to_tray") is False


def test_general_page_global_hotkey_macos_option_dead_key_normalization(qtbot):
    import sys
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent, Qt

    app = QApplication.instance() or QApplication([])
    page = GeneralPage()
    qtbot.addWidget(page)

    if sys.platform == "darwin":
        # Simulate macOS Option+H where Cocoa sends key=0x02d9 ('˙') and nativeVirtualKey=4 ('h')
        ev = QKeyEvent(
            QEvent.Type.KeyPress,
            0x02D9,
            Qt.KeyboardModifier.AltModifier,
            0,
            4,
            0,
            "˙",
        )
        page.global_hotkey_edit.keyPressEvent(ev)
        assert page.global_hotkey_edit.keySequence().toString() == "Alt+H"

