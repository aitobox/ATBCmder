"""
Tests for the i18n module.
"""

import pytest

from atbcmder.core.i18n import (
    tr,
    ntr,
    setup,
    current_language,
    list_available_languages,
    change_language,
    on_language_changed,
)


class TestI18n:
    def test_tr_returns_original(self):
        """Without translations, tr() returns the original string."""
        setup(language="en")
        assert tr("Hello") == "Hello"

    def test_tr_with_chinese(self):
        """With zh_CN and no .mo file, falls back to original."""
        setup(language="zh_CN")
        assert tr("Hello") == "Hello"  # no .mo → fallback

    def test_ntr_singular(self):
        setup(language="en")
        result = ntr("file", "files", 1)
        assert result == "file"

    def test_ntr_plural(self):
        setup(language="en")
        result = ntr("file", "files", 5)
        assert result == "files"

    def test_current_language(self):
        setup(language="de")
        assert current_language() == "de"

    def test_current_language_default(self):
        setup(language=None)
        # Should be some language
        assert isinstance(current_language(), str)

    def test_list_available_languages(self):
        langs = list_available_languages()
        assert "en" in langs

    def test_list_with_nonexistent_dir(self):
        langs = list_available_languages("/nonexistent/path")
        assert "en" in langs

    def test_detect_system_language(self, monkeypatch):
        from atbcmder.core.i18n import detect_system_language
        import locale
        import sys

        # Mock sys.platform to bypass darwin specific logic for the generic getlocale test
        monkeypatch.setattr(sys, "platform", "linux")

        # Test valid locale
        monkeypatch.setattr(locale, "getlocale", lambda: ("zh_CN", "UTF-8"))
        assert detect_system_language() == "zh_CN"
    
        # Test None fallback (e.g. LANG not set)
        monkeypatch.setattr(locale, "getlocale", lambda: (None, None))
        assert detect_system_language() == "en"
        
        # Test exception fallback
        def raise_err():
            raise ValueError("Unknown locale")
        monkeypatch.setattr(locale, "getlocale", raise_err)
        assert detect_system_language() == "en"


def test_change_language_swaps_translation():
    from atbcmder.core import i18n

    setup(language="en")
    called = []
    prior_translation = i18n._translation
    off = on_language_changed(lambda lang: called.append(lang))
    try:
        change_language("de")
    finally:
        off()
    assert current_language() == "de"
    assert called == ["de"]
    assert i18n._translation is not prior_translation


def test_change_language_isolates_failing_subscriber(capfd):
    setup(language="en")
    fired = []
    off_a = on_language_changed(lambda lang: (_ for _ in ()).throw(RuntimeError("boom")))
    off_b = on_language_changed(lambda lang: fired.append(lang))
    try:
        change_language("fr")
    finally:
        off_a()
        off_b()
    assert current_language() == "fr"
    assert fired == ["fr"]
    captured = capfd.readouterr()
    assert "i18n: subscriber" in captured.err and "boom" in captured.err


def test_change_language_same_lang_no_op():
    setup(language="en")
    called = []
    off = on_language_changed(lambda lang: called.append(lang))
    try:
        change_language("en")  # same language
    finally:
        off()
    assert called == []  # no signal


def test_on_language_changed_unsubscribe():
    setup(language="en")
    called = []
    off = on_language_changed(lambda lang: called.append(lang))
    off()
    off()  # idempotent second unsubscribe
    setup(language="en")
    change_language("fr")
    assert called == []  # subscriber should not fire post-unsubscribe


def test_zh_cn_close_tab_translation():
    setup(language="zh_CN")
    translated = tr("Close Tab")
    assert "～|～" not in translated
    assert "~|~" not in translated
    assert translated in ("关闭选项卡", "关闭标签页")

    setup(language="zh_TW")
    translated_tw = tr("Close Tab")
    assert "～|～" not in translated_tw
    assert "~|~" not in translated_tw
    assert translated_tw in ("關閉選項卡", "關閉標籤頁", "關閉標籤页")
    assert "～|～" not in tr("Add...")
    assert "～|～" not in tr("Block indent:")
    assert "～|～" not in tr("By plugin")