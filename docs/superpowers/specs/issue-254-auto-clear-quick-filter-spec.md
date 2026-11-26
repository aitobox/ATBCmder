# Spec: Auto-clear quick filter on directory change and panel refresh (#254)

## Problem
With quick filter active (e.g. `quick_search.filter_only`), the filter keyword
(`FileSystemModel._filter_text`), overlay text and `(FILTER: ...)` indicator
survive directory changes and manual refreshes, hiding entries of the new listing.

## Reference behavior (Double Commander)
`TOrderedFileView.AfterChangePath` (`uorderedfileview.pas`): when the view is
filtered or quick search is visible, it empties `FFileFilter` and calls
`quickSearch.Finalize`. The port matches this and, per the issue, also clears
on a user-initiated refresh.

## Design
1. **Model (`core/fs_model.py`)**
   - New signal `directory_entered(str)`.
   - `_on_isdir_result()`: when the committed path differs from the current one,
     drop `_filter_text` before `_load_directory()` so the new listing loads
     unfiltered, then emit `directory_entered`. Same-path commits (flat-view
     toggles) keep the filter. `_file_mask` is untouched.
   - `_rollback_navigation()`: if the failed navigation cleared a quick filter
     while the old listing is still displayed, re-run the filters so the old
     listing is shown unfiltered (consistent with the reset UI).
   - `refresh()` is unchanged: it also serves the directory watcher, which must
     not disturb a filter the user is typing.
2. **Panel (`ui/file_panel.py`)**
   - New `clear_quick_filter()`: drops model quick filter, `_background_filter`,
     clears + hides the overlay (both modes), hides `quick_status_label`, and
     returns focus to the view if the overlay had it.
   - Tabs' `model.directory_entered` → `clear_quick_filter()` for the current tab.
3. **Manual refresh (`ui/main_window_file_commands.py`)**
   - `cmd_Refresh()` (Ctrl+R / F9 / menus / toolbar / context menus all route
     here) calls `active_panel.clear_quick_filter()` before refreshing.

## Edge cases
- Watcher auto-refresh while typing: not cleared (uses `model.refresh()` only).
- Navigation vetoed by lock guard / not-a-directory: path never commits, filter kept.
- Load failure after commit: filter already cleared; old listing re-shown unfiltered.
- Custom file mask (`cm_ShowCustom`) preserved across navigation and refresh.
- Search results / semantic results already reset `_filter_text`.

## Tasks
- [x] Task 1: Tests for navigation clearing (model + panel UI state, mask preserved)
- [x] Task 2: Tests for manual refresh clearing and watcher refresh not clearing
- [x] Task 3: Model changes (`directory_entered`, clear on commit, rollback reapply)
- [x] Task 4: Panel `clear_quick_filter()` + signal wiring; `cmd_Refresh` hook
- [x] Task 5: Full test suite + ruff pass
- [x] Task 6: grill-me audit
