# Task: Custom Columns

## Overview

Implement user-defined column configurations for the file list. Instead of the fixed name/size/date/ext columns, users can create presets that show WDX plugin metadata, file attributes, and computed values.

## Status

🟢 LOW Priority | Not Started

## Requirements

### Functional
1. **Column Presets** — save/load named column sets (e.g. "Music" with Title/Artist/Album/Length, "Code" with Name/Size/Date/Author/Revision)
2. **Column Types** — filename, extension, size, date (modified/created/accessed), attributes, owner/group, WDX plugin values
3. **Column Width** — fixed, auto-shrink, or percentage-based
4. **Sort by Column** — click column header to sort
5. **Column Reorder** — drag column headers to reorder
6. **Column Editor Dialog** — add/remove/reorder columns, choose type, set width
7. **Context Presets** — auto-switch based on current directory (e.g. music columns when browsing `/Music`)

## Architecture

```
src/atbcmder/
├── core/
│   └── column_manager.py      # Column preset model, load/save
└── ui/
    └── column_editor_dialog.py # Dialog for editing column presets
```

## Implementation Plan

1. Create `ColumnProfile` model (list of `ColumnDef`: type, title, width, sort_direction)
2. Create `ColumnManager` — load/save profiles from config
3. Create `ColumnEditorDialog` — preset list + column list + add/remove/up/down
4. Integrate with `FilePanel` header: load profile columns, handle sorting, redraw
5. Add "Columns" submenu: list presets + "Configure Columns..."
6. Add auto-switch by directory pattern

## Dependencies

No new dependencies.

## Files Affected

- `src/atbcmder/core/column_manager.py` — new file
- `src/atbcmder/ui/column_editor_dialog.py` — new file
- `src/atbcmder/ui/file_panel.py` — use column manager for header
- `src/atbcmder/core/config.py` — add column profiles config
