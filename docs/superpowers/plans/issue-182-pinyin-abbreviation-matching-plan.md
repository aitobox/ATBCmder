# Plan: Issue #182 Pinyin abbreviation matching

1. Tests first: `tests/test_quick_search_pinyin.py` covering `gz` vs
   `工作总结.docx`, `工资明细.xlsx`, `2024工作总结.docx`, `【公司】工资表.xlsx`,
   `部门工资条.xlsx`; full pinyin `gongzuo`/`gongzi`; non-matches; toggle off;
   filter-model integration; options page save/load. Run -> fail.
2. `core/quick_search.py`: add `pinyin_search` option, cached
   `pinyin_candidates()`, use in `matches_prepared_patterns`. Run tests -> pass.
3. `core/fs_model.py` `_apply_filter` and `ui/file_panel.py`
   `_execute_quick_match`: drop eager pinyin args.
4. `core/config.py`, `resources/default_config.xml`, `resources/test_config.xml`:
   `pinyin_search` default true.
5. `ui/options/page_quicksearch.py`: checkbox + tooltip, load/save, retranslate.
   `scripts/update_issue182_i18n.py` -> .pot + 31 .po/.mo.
6. `pytest tests/ -q` full run.
