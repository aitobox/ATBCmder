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
