# Implementation Plan: Demo Script Multi-View Modes and Tree View Showcase

- **Issue**: [#34](https://github.com/aitobox/ATBCmder/issues/34)
- **Status**: Planning
- **Date**: 2026-10-04

---

## Task 1: Create Unit / Regression Tests (`tests/test_demo_view_modes.py`)
- [ ] Create `tests/test_demo_view_modes.py`.
- [ ] Add `test_act_5_curriculum_structure`:
  - Build demo curriculum for Act 5 using `build_curriculum`.
  - Verify that actions for Thumbnails View, Brief View, Flat View, Columns View, Single Tree View, Dual Tree View, Asymmetric Combo, and Restoration are present in the queue.
- [ ] Add `test_act_5_execution_and_restoration`:
  - Instantiate `MainWindow` (offscreen).
  - Execute Act 5 actions sequentially.
  - Assert that at the conclusion of Act 5, both panels have:
    - `is_columns_view() is True`
    - `get_tree_mode() == "none"`
    - `is_flat_view() is False`
- [ ] Run pytest to confirm initial test failure (red state).

---

## Task 2: Enhance Act 5 in `scripts/record_demo.py`
- [ ] In `scripts/record_demo.py`:
  - Enhance `run_act_5` with:
    - Step 5.1: Enter `images/` directory in Left Panel.
    - Step 5.2: Thumbnail View Tutorial Step (`view_thumbnails`).
    - Step 5.3: Switch to Thumbnails View (`cm_ThumbnailsView`, `⌘⇧F1`).
    - Step 5.4: Switch to Brief View (`cm_BriefView`, `⌘F1`).
    - Step 5.5: Flat View Tutorial Step (`view_flat`).
    - Step 5.6: Switch to Flat View (`cm_FlatView`, `⌘B`).
    - Step 5.7: Detailed Columns View Step (`view_columns`).
    - Step 5.8: Switch to Columns View (`cm_ColumnsView`, `⌘F2`).
    - Step 5.9: Tree View Tutorial Step (`view_tree`).
    - Step 5.10: Single Panel Tree View (`cm_TreeView`, `⌘⇧F8`).
    - Step 5.11: Dual-Panel Split Tree View (`cm_TreeViewBoth`).
    - Step 5.12: Asymmetric Combo Layout (Left Tree `split` + Right Thumbnails `thumbnail`).
    - Step 5.13: Horizontal / Vertical Layout Step (`view_layout`).
    - Step 5.14: Split Horizontally (`cm_HorizontalPanels`).
    - Step 5.15: Restore Layout and Normal View (reset tree modes to `none`, reset view modes to `columns`, reset flat view to `False`, restore vertical split).
- [ ] Verify HUD banners display bilingual titles and accurate shortcuts.

---

## Task 3: Verification & Full Suite Pass
- [ ] Run `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_demo_view_modes.py -v`.
- [ ] Run demo script with Act 5:
  `PYTHONPATH=src conda run -n ATBCmder python scripts/record_demo.py --act 5 --no-countdown --speed 2.0 --auto-exit`
- [ ] Run targeted tests: `test_hotkeys.py`, `test_command_execution.py`, `test_menu_shortcuts.py`.
- [ ] Advance state to `reviewing` and invoke `atb-github-code-reviewer`.
