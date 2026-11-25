"""Tests for tooltip internationalization and translation catalog syncing."""
from collections.abc import Generator

import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.core.i18n import change_language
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

        # Check dialog controls
        search_start = get_tooltip_data("dlg_search_start")
        assert search_start is not None
        assert search_start.title == "开始搜索"

        mrename_start = get_tooltip_data("dlg_mrename_start")
        assert mrename_start is not None
        assert mrename_start.title == "开始重命名"

        archive_start = get_tooltip_data("dlg_archive_start")
        assert archive_start is not None
        assert archive_start.title == "开始归档操作"

        sync_compare = get_tooltip_data("dlg_sync_compare")
        assert sync_compare is not None
        assert sync_compare.title == "比较目录"

        sync_sync = get_tooltip_data("dlg_sync_sync")
        assert sync_sync is not None
        assert sync_sync.title == "同步文件"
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


@pytest.mark.parametrize("lang,expected_search_start", [
    ("zh_CN", "开始搜索"),
    ("zh_TW", "開始搜尋"),
    ("ja", "検索を開始"),
    ("de", "Suche starten"),
    ("fr", "Démarrer la recherche"),
    ("es", "Iniciar búsqueda"),
    ("ru", "Начать поиск"),
    ("ko", "검색 시작"),
])
def test_dialog_tooltips_tier1_languages(qapp: QApplication, lang: str, expected_search_start: str) -> None:
    change_language(lang)
    try:
        data = get_tooltip_data("dlg_search_start")
        assert data is not None
        assert data.title == expected_search_start
        assert data.description != ""
    finally:
        change_language("en")


def test_directory_history_tooltip_i18n(qapp: QApplication) -> None:
    from atbcmder.core.i18n import tr
    from atbcmder.locale.tooltips_text import TooltipsFilePanel
    from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts

    # English
    change_language("en")
    tip_en = enhance_tooltip_with_dual_shortcuts(tr(TooltipsFilePanel.BTN_HISTORY))
    assert "Shortcut: Alt+Down / ⌥↓ (Option+Down)" in tip_en
    assert "Back: Alt+Left / ⌥← (Option+Left)" in tip_en
    assert "Forward: Alt+Right / ⌥→ (Option+Right)" in tip_en

    # Chinese
    change_language("zh_CN")
    tip_zh = enhance_tooltip_with_dual_shortcuts(tr(TooltipsFilePanel.BTN_HISTORY))
    assert "快捷键: Alt+Down / ⌥↓ (Option+Down)" in tip_zh
    assert "后退: Alt+Left / ⌥← (Option+Left)" in tip_zh
    assert "前进: Alt+Right / ⌥→ (Option+Right)" in tip_zh



