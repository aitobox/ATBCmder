# Spec: Quick Search "Only show matching files/directories" (Issue #178)

## Goal
Add an opt-in setting so that starting quick search opens the overlay directly in
**Filter** mode, hiding non-matching entries so batch operations (Select All, Copy,
Move, Pack) act only on the matching subset.

## Design
- Config key `quick_search.filter_only` (bool, default `False`) added to built-in
  defaults (`core/config.py`), `default_config.xml` and `test_config.xml`.
- `QuickSearchPage`: new checkbox in the **Options** group, with tooltip; loaded,
  saved and wired to dirty tracking; `retranslate_ui` covers text and tooltip.
- `FilePanel._initial_quick_mode()` returns `"filter"` when the option is on, else
  `"search"`. Used by both entry points:
  - typing in the panel (`_on_quick_search_triggered`)
  - `cm_QuickSearch` (`show_quick_search`)
- In filter mode the background-filter memory used by search mode is not
  captured (same as `show_quick_filter`), so Esc/clear restores the full listing.
- `cm_QuickFilter` and the overlay's Filter toggle are unchanged; the user can still
  toggle back to search mode inside the overlay for the current session.
- No Pascal counterpart exists (Double Commander only has the overlay toggle);
  this is an ATBCmder extension.

## Edge cases
- Option off: behavior byte-for-byte identical to today.
- Empty matches: model shows no rows (only `..`), existing behavior of filter mode.
- Filter auto-hidden on focus loss then user types again: the new text replaces the
  filter, mirroring search-mode behavior.
- Selection of hidden rows is parked/restored by `FileSystemModel.set_filter`.
- Select All only selects visible (`_entries`) rows — verified by test.

## Task list
- [ ] Task 1: Add `quick_search.filter_only` config default (code + XML defaults)
- [ ] Task 2: Add checkbox + tooltip to QuickSearchPage (load/save/dirty/retranslate)
- [ ] Task 3: Start quick search in filter mode when option enabled (typing + cm_QuickSearch)
- [ ] Task 4: Tests: persistence, filter activation, select-all on filtered subset, disabled path
- [ ] Task 5: Translations for all locales + recompile .mo
- [ ] Task 6: Full test suite pass + grill-me audit
