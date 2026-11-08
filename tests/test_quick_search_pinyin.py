"""Tests for Chinese pinyin abbreviation matching in Quick Search/Filter (Issue #182)."""
from __future__ import annotations

import pytest

from atbcmder.core.fs_model import FileEntry, FileSystemModel
from atbcmder.core.quick_search import QuickSearchOptions, matches_name, pinyin_candidates

pytest.importorskip("pypinyin")

NAMES = [
    "工作总结.docx",
    "工资明细.xlsx",
    "2024工作总结.docx",
    "【公司】工资表.xlsx",
    "部门工资条.xlsx",
    "部门汇报.pdf",
    "readme.txt",
]


def _matching(text: str, options: QuickSearchOptions, *, filter_mode: bool = False) -> list[str]:
    return [n for n in NAMES if matches_name(n, text, options, filter_mode=filter_mode)]


@pytest.mark.parametrize("filter_mode", [False, True])
def test_initials_match_at_any_chinese_character(filter_mode: bool) -> None:
    assert _matching("gz", QuickSearchOptions(), filter_mode=filter_mode) == [
        "工作总结.docx",
        "工资明细.xlsx",
        "2024工作总结.docx",
        "【公司】工资表.xlsx",
        "部门工资条.xlsx",
    ]


def test_full_pinyin_matches_at_syllable_boundaries() -> None:
    opts = QuickSearchOptions()
    assert _matching("gongzuo", opts) == ["工作总结.docx", "2024工作总结.docx"]
    assert _matching("gongzi", opts) == ["工资明细.xlsx", "【公司】工资表.xlsx", "部门工资条.xlsx"]


def test_pinyin_does_not_match_mid_syllable() -> None:
    # "ongzuo" starts inside the syllable "gong" and must not match.
    assert _matching("ongzuo", QuickSearchOptions()) == []


def test_pinyin_with_extension_mask() -> None:
    expected = ["工作总结.docx", "2024工作总结.docx"]
    # "Match ending" on: the last typed char before the dot must end the stem.
    assert _matching("gzzj.docx", QuickSearchOptions()) == expected
    assert _matching("gz.docx", QuickSearchOptions()) == []
    assert _matching("gz.docx", QuickSearchOptions(match_ending=False)) == expected


def test_literal_prefix_rule_unchanged_for_ascii() -> None:
    opts = QuickSearchOptions()
    assert _matching("read", opts) == ["readme.txt"]
    assert _matching("eadme", opts) == []
    assert _matching("2024", opts) == ["2024工作总结.docx"]


def test_pinyin_search_disabled_matches_only_literal_names() -> None:
    opts = QuickSearchOptions(pinyin_search=False)
    assert _matching("gz", opts) == []
    assert _matching("gongzuo", opts) == []
    assert _matching("工作", opts) == ["工作总结.docx"]
    assert matches_name(
        "工作总结.docx", "gz", opts, pinyin_initials="gzzj.docx", pinyin_full="gongzuozongjie.docx"
    ) is False


def test_pinyin_candidates_cached_and_ascii_empty() -> None:
    assert pinyin_candidates("readme.txt") == ()
    first = pinyin_candidates("部门工资条")
    assert first is pinyin_candidates("部门工资条")
    assert "gzt" in first and "gongzitiao" in first
    assert "bmgzt" in first and "bumengongzitiao" in first


def test_polyphone_context_preserved() -> None:
    assert matches_name("重庆银行.pdf", "cq", QuickSearchOptions())
    assert matches_name("重庆银行.pdf", "chongqing", QuickSearchOptions())


def test_options_from_config_reads_pinyin_search() -> None:
    class _Cfg:
        def get(self, section: str, key: str, default: object = None) -> object:
            return False if key == "pinyin_search" else default

    assert QuickSearchOptions.from_config(_Cfg()).pinyin_search is False  # type: ignore[arg-type]
    assert QuickSearchOptions().pinyin_search is True


def test_quick_filter_model_uses_pinyin_rules(tmp_path) -> None:
    for name in NAMES:
        (tmp_path / name).write_text("")
    entries = [FileEntry(filepath=str(p)) for p in sorted(tmp_path.iterdir())]
    model = FileSystemModel()
    model._path = str(tmp_path)
    model.beginResetModel()
    model._entries = list(entries)
    model._all_entries = list(entries)
    model.endResetModel()

    model.set_filter("gz", QuickSearchOptions())
    assert sorted(e.name for e in model.entries) == sorted(NAMES[:5])

    model.set_filter("gz", QuickSearchOptions(pinyin_search=False))
    assert model.entries == []


def test_options_page_saves_and_loads_pinyin_search(qtbot, tmp_path, monkeypatch) -> None:
    import atbcmder.core.config as config_module
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_quicksearch import QuickSearchPage

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    Config._instance = None
    try:
        page = QuickSearchPage()
        qtbot.addWidget(page)
        assert page._pinyin_check.isChecked() is True
        assert page._pinyin_check.text()
        page._pinyin_check.setChecked(False)
        page.save_settings()
        assert Config().get("quick_search", "pinyin_search") is False
        assert QuickSearchOptions.from_config(Config()).pinyin_search is False

        page2 = QuickSearchPage()
        qtbot.addWidget(page2)
        assert page2._pinyin_check.isChecked() is False
    finally:
        Config._instance = None
