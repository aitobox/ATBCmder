"""
Tests for Tools menu bar item i18n across all 30 supported languages.
"""
from __future__ import annotations

import re

import pytest
from atbcmder.core import i18n

EXPECTED_TOOLS_MENU: dict[str, str] = {
    "be": "&Інструменты",
    "bg": "&Инструменти",
    "ca": "&Eines",
    "cs": "&Nástroje",
    "da": "&Værktøjer",
    "de": "&Werkzeuge",
    "el": "&Εργαλεία",
    "es": "&Herramientas",
    "fr": "&Outils",
    "hr": "&Alatke",
    "hu": "&Eszközök",
    "it": "&Strumenti",
    "ja": "ツール(&T)",
    "ko": "도구(&T)",
    "nb": "&Verktøy",
    "nl": "&Gereedschappen",
    "nn": "&Verktøy",
    "pl": "&Narzędzia",
    "pt": "&Ferramentas",
    "pt_BR": "&Ferramentas",
    "ro": "Unelte (&t)",
    "ru": "&Инструменты",
    "sk": "&Nástroje",
    "sl": "&Orodja",
    "sr": "&Алатке",
    "sr@latin": "&Alatke",
    "tr": "&Araçlar",
    "uk": "&Інструменти",
    "zh_CN": "工具(&T)",
    "zh_TW": "工具(&T)",
}


@pytest.fixture(autouse=True)
def _restore_language():
    """Reset application language to English after each test."""
    orig = i18n.current_language()
    yield
    i18n.set_language(orig if orig else "en")


def test_tools_menu_translations_all_30_languages():
    """tr('&Tools') falls back to the 'Tools' translation without the mnemonic.

    Menu titles carry no '&' mnemonics since #304, so the '&Tools' entries are
    obsolete and the lookup uses the plain 'Tools' msgid.
    """
    for lang, expected in EXPECTED_TOOLS_MENU.items():
        i18n.set_language(lang)
        assert i18n.current_language() == lang
        actual = i18n.tr("&Tools")
        expected = re.sub(r"\s*\(&\w\)|&", "", expected)  # "ツール(&T)" -> "ツール"
        assert actual == expected, f"Failed for {lang}: expected '{expected}', got '{actual}'"


def test_tools_raw_translation_all_30_languages():
    """Verify that tr('Tools') without accelerator also translates in all 30 languages."""
    for lang in EXPECTED_TOOLS_MENU.keys():
        i18n.set_language(lang)
        actual = i18n.tr("Tools")
        assert actual != "", f"Empty translation for {lang}"
        if lang != "en":
            assert actual != "Tools", f"Unlocalized string 'Tools' for {lang}"


def test_accelerator_fallback_in_tr():
    """Verify fallback when an accelerator string is queried but only base string exists."""
    i18n.set_language("zh_CN")
    # 'Tools' exists as '工具'. Even if queried with an unknown accelerator format like '&NonExistentAccelerator',
    # if base exists it falls back. If base doesn't exist, returns original.
    assert i18n.tr("&NonExistentString123") == "&NonExistentString123"


def test_main_window_tools_menu_live_retranslate(qapp):
    """Verify that MainWindow.tools_menu updates its title on live language change."""
    from atbcmder.ui.main_window import MainWindow

    i18n.setup(language="zh_CN")
    window = MainWindow()
    try:
        assert window.tools_menu is not None
        assert window.tools_menu.title() == "工具"

        i18n.change_language("fr")
        assert window.tools_menu.title() == "Outils"

        i18n.change_language("ru")
        assert window.tools_menu.title() == "Инструменты"

        i18n.change_language("en")
        assert window.tools_menu.title() == "Tools"
    finally:
        window._i18n_unsub()
        window.close()
        window.setParent(None)
        import shiboken6

        if shiboken6.isValid(window):
            shiboken6.delete(window)
        qapp.processEvents()
