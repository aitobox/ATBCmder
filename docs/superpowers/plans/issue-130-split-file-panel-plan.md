# Plan: Issue #130 PR 3/4, split `ui/file_panel.py`

1. Baseline: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q` on `main`.
2. Slice the original file by class line ranges into the three new modules. Each module
   gets the original import header, pruned with `ruff --select F401 --fix`.
3. `file_table_view` ← `FileTableView`; `file_panel_tab` ← `FilePanelTab` (+ import
   `FileTableView`); `file_panel_tabbar` ← `ATBTabBar`, `DriveComboBox`,
   `DriveCornerContainer` (+ lazy `FilePanel` import in `_get_panel`).
4. `file_panel.py` keeps `FilePanel` and adds `# noqa: F401` re-exports. Remove only the
   imports the split orphaned (diff the ruff output before and after).
5. Verify the move is verbatim (compare non-blank lines with the original).
6. Add `tests/test_file_panel_split.py`. Run the full suite and compare with the baseline.
