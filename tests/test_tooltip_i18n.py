"""Tests for tooltip internationalization and translation catalog syncing."""
from collections.abc import Generator

import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.core.i18n import change_language, tr
from atbcmder.ui.tooltip_registry import _build_definitions, get_tooltip_data


@pytest.fixture(autouse=True)
def reset_locale() -> Generator[None, None, None]:
    yield
    change_language("en")


def test_tooltip_chinese_translation(qapp: QApplication) -> None:
    change_language("zh_CN")
    try:
        data = get_tooltip_data("fkey_F3")
        assert data is not None
        # Verify title is translated
        assert "查看" in data.title or "查看文件" in data.title
        assert "只读" in data.description or "查看器" in data.description or "浏览" in data.description

        f4 = get_tooltip_data("fkey_F4")
        assert f4 is not None
        assert "编辑" in f4.title

        f5 = get_tooltip_data("fkey_F5")
        assert f5 is not None
        assert "复制" in f5.title

        f8 = get_tooltip_data("fkey_F8")
        assert f8 is not None
        assert "删除" in f8.title

        search = get_tooltip_data("cm_Search")
        assert search is not None
        assert "搜索" in search.title

        # Check learn more translation
        learn_more = tr("Learn more ↗")
        assert "了解更多" in learn_more or "查看在线帮助" in learn_more
    finally:
        change_language("en")

    # Verify reset cleanly to en
    data_en = get_tooltip_data("fkey_F3")
    assert data_en is not None
    assert data_en.title == "View File"


def test_tooltip_all_keys_translated_in_chinese(qapp: QApplication) -> None:
    change_language("zh_CN")
    try:
        defs = _build_definitions()
        for key, data in defs.items():
            queried = get_tooltip_data(key)
            assert queried is not None
            assert queried.title, f"Missing title for {key}"
            assert queried.description, f"Missing description for {key}"
    finally:
        change_language("en")


@pytest.mark.parametrize("lang,expected_f3_title", [
    ("zh_TW", "檢視檔案"),
    ("ja", "ファイルを表示"),
    ("de", "Datei anzeigen"),
    ("fr", "Afficher le fichier"),
    ("es", "Ver archivo"),
    ("ru", "Просмотр файла"),
    ("ko", "파일 보기"),
])
def test_tooltip_tier1_languages(qapp: QApplication, lang: str, expected_f3_title: str) -> None:
    change_language(lang)
    try:
        data = get_tooltip_data("fkey_F3")
        assert data is not None
        assert data.title == expected_f3_title
        assert data.description != ""
    finally:
        change_language("en")
