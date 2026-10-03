# Spec: Color Label Indicator Column (Issue #22)
*Branch: agent/issue-22-color-label-column*

## Design Decisions

### Column Architecture
- Add `"color_tag": (7, "Tag")` to `COLUMNS` dict in `fs_model.py`.
- `NUM_COLS` → 8. All existing col indices (0-6) unchanged.
- Column header: `tr("Tag")` (i18n-wrapped).

### Data Flow (Non-blocking)
```
FileSystemModel._color_tag_cache: dict[str, list[str]]
    ↑ populated by
ColorTagLoader(QThread)
    → scans self._entries paths
    → calls get_color_tags(path) for each
    → emits tags_ready(dict[str, list[str]])
    → model.on_tags_ready() → updates cache → dataChanged
```

`data(index, DisplayRole)` for col 7 → reads from `_color_tag_cache[path]` (never calls NSWorkspace directly from model/paint thread).

### Cache Invalidation
- On `navigate_to()` / directory change: clear cache, re-launch `ColorTagLoader`.
- On `_entries` update (refresh): re-launch `ColorTagLoader`.
- Loader cancelled on new directory load (via `QThread.requestInterruption()`).

### Delegate: `ColorTagDelegate`
- In `src/atbcmder/ui/delegates.py`
- `paint()`: draws filled `QColor` circles (10px dia.) for each tag in list.
- Max 3 circles shown; circles spaced 13px apart, vertically centered.
- Uses `MACOS_FINDER_TAGS` RGB tuples (from `macos_color_tags` module).
- Anti-aliased via `QPainter.setRenderHint(Antialiasing)`.

### Platform Guard
- Column 7 is added to model on all platforms (simpler architecture).
- `FileTableView.__init__()`: `if sys.platform != "darwin": setColumnHidden(7, True)`.
- `ColorTagLoader` early-returns `{}` on non-darwin.

### Column Width & Config
- Default width: 44px.
- `_FALLBACK_WIDTHS[7] = 44`.
- Persisted in config like other columns via `_col_name_for(7)` → `"color_tag"`.

## Files to Create / Modify

| File | Action |
|------|--------|
| `src/atbcmder/core/fs_model.py` | Add col 7 to COLUMNS, NUM_COLS, data(), headerData(), add ColorTagLoader, add _color_tag_cache, add on_tags_ready(), trigger loader on navigate/refresh |
| `src/atbcmder/ui/delegates.py` | Add ColorTagDelegate |
| `src/atbcmder/ui/file_panel.py` | Register ColorTagDelegate for col 7, hide on non-darwin, add fallback width |
| `tests/test_color_label_column.py` | New test file |

## Edge Cases

| Scenario | Behavior |
|----------|----------|
| Non-darwin platform | Column hidden, loader no-op |
| VFS path | `get_color_tags` returns [] (handled upstream) |
| File deleted during load | `get_color_tags` returns [] — no crash |
| Large directory (1000+ files) | Loader runs in QThread, processes in batches, UI stays responsive |
| Rapid directory changes | Previous loader cancelled before new one starts |
| File with 4+ tags | Only first 3 shown, no overflow crash |
| Tag not in MACOS_FINDER_TAGS (custom tag) | Skipped in paint (no color mapping) |
