import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_language import LanguagePage
from atbcmder.core.config import Config

def test_language_page_auto_option(qtbot):
    # Setup isolated config
    Config._instance = None
    cfg = Config()
    cfg.set("language", "po_file", "auto")
    
    page = LanguagePage()
    qtbot.addWidget(page)
    
    # Auto should be selected
    assert page._lang_combo.currentData() == "auto"
    assert "System Language" in page._lang_combo.currentText()
    
    # Save should write "auto"
    page.save_settings()
    assert cfg.get("language", "po_file") == "auto"
