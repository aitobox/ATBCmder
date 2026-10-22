"""Tests for interactive rich tooltips on bottom function key bar (Fx Bar)."""
from __future__ import annotations

import sys
import pytest
from PySide6.QtWidgets import QWidget

from atbcmder.core import i18n
from atbcmder.ui.main_window import MainWindow


def test_fkeys_have_rich_tooltips(qapp, monkeypatch):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    window = MainWindow()
    try:
        assert hasattr(window, "_fkey_buttons")
        assert len(window._fkey_buttons) == 8
        for item in window._fkey_buttons:
            key_id, btn = item[0], item[-1]
            data = getattr(btn, "_rich_tooltip_data", None)
            assert data is not None, f"Button {btn.text()} has no rich tooltip data"
            assert len(data.title) > 0
            assert len(data.description) > 0
            assert data.doc_url.startswith("https://cmder.aitobox.com")
            expected_shortcuts = [
                f"{k} / Fn+{k}" if sys.platform == "darwin" else k
                for k in ["F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10"]
            ]
            assert data.shortcut in expected_shortcuts
            assert btn.toolTip() == "", "Native tooltip must be empty to avoid duplicate popup"
    finally:
        if hasattr(window, "_i18n_unsub") and callable(window._i18n_unsub):
            window._i18n_unsub()
        window.close()


def test_fkeys_rich_tooltip_dynamic_retranslation(qapp, monkeypatch):
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    i18n.setup(language="en")
    window = MainWindow()
    try:
        f3_item = window._fkey_buttons[0]
        f3_btn = f3_item[-1]
        data_en = getattr(f3_btn, "_rich_tooltip_data", None)
        assert data_en is not None
        assert data_en.title == "View File"

        # Change language to zh_CN
        i18n.change_language("zh_CN")
        data_zh = getattr(f3_btn, "_rich_tooltip_data", None)
        assert data_zh is not None
        assert data_zh.title == "查看文件"
    finally:
        i18n.change_language("en")
        if hasattr(window, "_i18n_unsub") and callable(window._i18n_unsub):
            window._i18n_unsub()
        window.close()
