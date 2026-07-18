import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_language import LanguagePage
from atbcmder.core.config import Config
from atbcmder.core.i18n import tr

def test_language_page_auto_option(qtbot):
    # Setup isolated config
    Config._instance = None
    cfg = Config()
    cfg.set("language", "po_file", "auto")
    
    page = LanguagePage()
    qtbot.addWidget(page)
    page.show()
    
    # Auto should be selected
    assert page._lang_combo.currentData() == "auto"
    assert "System Language" in page._lang_combo.currentText() or tr("System Language") in page._lang_combo.currentText()
    
    # Label hint should be visible for "auto"
    assert page._lang_hint.isVisible()
    from atbcmder.core.i18n import detect_system_language
    sys_lang = detect_system_language()
    text = page._lang_hint.text()
    assert text == tr("Detected system language: %s") % sys_lang or text == tr("Your system language (%s) is not supported — displaying in English") % sys_lang
    
    # Save should write "auto"
    page.save_settings()
    assert cfg.get("language", "po_file") == "auto"

def test_language_page_hint_logic(qtbot, monkeypatch):
    Config._instance = None
    cfg = Config()
    
    # Mock system locale to English (en_US)
    monkeypatch.setattr("atbcmder.ui.options.page_language.detect_system_language", lambda: "en_US")
    monkeypatch.setattr("atbcmder.ui.options.page_language.list_available_languages", lambda: ["en", "zh_CN"])
    
    page = LanguagePage()
    qtbot.addWidget(page)
    page.show()
    
    # "auto" should be default
    assert page._lang_combo.currentData() == "auto"
    assert page._lang_hint.isVisible()
    # It should detect 'en' from 'en_US'
    assert page._lang_hint.text() == tr("Detected system language: %s") % "en_US"
    
    # Switch to non-auto
    idx = page._lang_combo.findData("en")
    page._lang_combo.setCurrentIndex(idx)
    assert not page._lang_hint.isVisible()
