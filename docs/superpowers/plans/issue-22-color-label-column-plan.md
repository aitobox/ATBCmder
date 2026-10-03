# Plan: Color Label Indicator Column (Issue #22)

## Tasks

### Task 1: Write failing tests
File: `tests/test_color_label_column.py`
- Test COLUMNS has "color_tag" at index 7
- Test NUM_COLS == 8
- Test ColorTagLoader emits tags_ready with correct dict
- Test model._color_tag_cache populated after tags_ready signal
- Test ColorTagDelegate paints without crash (mock painter)

Run: expected FAIL

### Task 2: Add column to COLUMNS in fs_model.py
- Add `"color_tag": (7, "Tag")` to COLUMNS
- NUM_COLS auto-updates to 8
- Add "Tag" to headerData / _col_keys

### Task 3: Add ColorTagLoader QThread to fs_model.py
- Class before FileSystemModel
- Loads tags for list of (path, entry) pairs
- Interruptible via requestInterruption()
- Emits tags_ready(dict[str, list[str]])

### Task 4: Add cache + loader wiring to FileSystemModel
- `_color_tag_cache: dict[str, list[str]]` in __init__
- `_tag_loader: ColorTagLoader | None` in __init__
- `_start_tag_loader()`: cancel old, launch new with current entries
- `_on_tags_ready(tags)`: update cache, emit dataChanged for col 7
- Call `_start_tag_loader()` at end of `_on_loaded()`

### Task 5: Add col 7 to data() method in fs_model.py
- In `data()`, for `col == COL_IDX.get("color_tag", 7)`:
  - DisplayRole: return cache.get(entry.path, [])
  - UserRole: same (for delegate)

### Task 6: Add ColorTagDelegate to delegates.py
- `paint()`: draw colored filled AA circles for each tag in list
- Filter tags through MACOS_FINDER_TAGS; max 3 shown
- `sizeHint()`: return QSize(44, row_height)

### Task 7: Wire delegate + hide column in file_panel.py
- Register ColorTagDelegate for col 7 on FileTableView
- `if sys.platform != "darwin": setColumnHidden(7, True)`
- Add `7: 44` to `_FALLBACK_WIDTHS`

### Task 8: Run tests → all pass
### Task 9: Commit
