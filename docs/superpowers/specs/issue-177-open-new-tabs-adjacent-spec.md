# Spec: Issue #177 — Open new tabs adjacent to the active tab

## Problem
`FilePanel.add_tab` always appends new tabs to the end of the tab bar, losing spatial context.
Double Commander's `TFileViewNotebook.NewEmptyPage` inserts at `PageIndex + 1` when
`tb_open_new_near_current` is set.

## Design decisions
1. New config key `tabs.open_new_near_current` (default `True`, per the issue; DC defaults it off).
2. `FilePanel._new_tab_index()` returns `currentIndex() + 1` when the option is on and a tab is
   active, else `len(self.tabs)`. Used by `add_tab` (when no explicit `index` is passed) and by
   `add_search_results_tab`. An explicit `index` (locked-tab redirect) still wins.
3. `self.tabs` and `QTabWidget` are always inserted at the same index (`insert`/`insertTab`).
4. Bulk loads (session restore, Load Tabs, tab-set restore) add tabs sequentially and each new tab
   becomes current, so the next one lands right after it — saved order is preserved.
5. Options → Folder Tabs gets a "Open new tabs next to the current tab" checkbox, with translations
   for every locale via `scripts/update_issue177_i18n.py`.

## Task list
- [ ] Task 1: Config default + XML defaults
- [ ] Task 2: Tests for insertion position, option off, sync, session order
- [ ] Task 3: Implement `_new_tab_index` in `add_tab` / `add_search_results_tab`
- [ ] Task 4: Options page checkbox + i18n for all locales
- [ ] Task 5: Full test suite + grill-me audit
