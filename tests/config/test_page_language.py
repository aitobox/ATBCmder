import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.options.page_language import LanguagePage
from atbcmder.core.config import Config
from atbcmder.core.i18n import (
    tr,
    detect_system_language,
    get_language_display_name,
    get_language_native_name,
)


def test_language_display_names():
    """Verify native and formatted display names for various language codes."""
    assert get_language_native_name("zh_CN") == "简体中文"
    assert get_language_native_name("zh_TW") == "繁體中文"
    assert get_language_native_name("en") == "English"
    assert get_language_native_name("de") == "Deutsch"
    assert get_language_native_name("ja") == "日本語"
    assert get_language_native_name("sr@latin") == "srpski"
    assert get_language_native_name("pt_BR") == "Português do Brasil"

    # Display name formatting: "code (native)"
    assert get_language_display_name("zh_CN") == "zh_CN (简体中文)"
    assert get_language_display_name("en") == "en (English)"
    assert get_language_display_name("ja") == "ja (日本語)"

    # Unknown code falls back to raw code or QLocale if available
    assert get_language_display_name("unknown_nonexistent") == "unknown_nonexistent"
    assert get_language_display_name("") == ""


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
    sys_lang = detect_system_language()
    display_sys_lang = get_language_display_name(sys_lang)
    text = page._lang_hint.text()
    assert (
        text == tr("Detected system language: %s") % display_sys_lang
        or text == tr("Your system language (%s) is not supported — displaying in English") % display_sys_lang
    )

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
    display_en_us = get_language_display_name("en_US")
    assert page._lang_hint.text() == tr("Detected system language: %s") % display_en_us

    # Switch to non-auto
    idx = page._lang_combo.findData("en")
    page._lang_combo.setCurrentIndex(idx)
    assert not page._lang_hint.isVisible()


def test_language_page_item_display_formatting(qtbot, monkeypatch):
    Config._instance = None
    cfg = Config()
    monkeypatch.setattr("atbcmder.ui.options.page_language.list_available_languages", lambda: ["en", "zh_CN"])

    page = LanguagePage()
    qtbot.addWidget(page)
    page.show()

    # Find zh_CN item
    idx = page._lang_combo.findData("zh_CN")
    assert idx >= 0
    # Text should include both the code and native description
    text = page._lang_combo.itemText(idx)
    assert text == "zh_CN (简体中文)"
    # Underlying data must still be "zh_CN"
    assert page._lang_combo.itemData(idx) == "zh_CN"

    # Selecting zh_CN and saving should store "zh_CN" into config
    page._lang_combo.setCurrentIndex(idx)
    page.save_settings()
    assert cfg.get("language", "po_file") == "zh_CN"

