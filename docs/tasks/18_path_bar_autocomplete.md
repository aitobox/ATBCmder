# Task: Path Bar / Target Selection Autocomplete

## Overview

Improve the path bar with intelligent autocomplete, directory history dropdown, and tab-completion — making it faster to navigate to directories by typing paths.

## Status

🟢 LOW Priority | Not Started

## Requirements

### Functional
1. **Path Autocomplete** — as user types, show a dropdown of matching subdirectories (fuzzy-match, case-insensitive)
2. **Tab Completion** — press Tab to cycle through autocomplete suggestions
3. **History Dropdown** — click the path bar to show recent directories (from navigation history)
4. **Quick Paths** — show user home, desktop, drives, and favourite directories in dropdown
5. **Path Validation** — highlight invalid paths in red; valid paths in green/blue
6. **`~` Expansion** — expand `~` to home directory, `~user` to user's home
7. **Drive Letters** — on Windows: `C:`, `D:` auto-complete
8. **Clipboard Paste** — if clipboard contains a valid path, offer to paste
9. **Shell Expansion** — support environment variables (`$HOME`, `$PROJECT_ROOT`)
10. **Keyboard Navigation** — up/down arrows in dropdown, Enter to select, Esc to close

## Architecture

```
src/atbcmder/ui/path_bar.py
```

Enhance the existing `PathBar` / path input widget.

### Implementation

- Subclass `QLineEdit` with `QCompleter`
- Use a custom `QAbstractListModel` for completions
- Completion source: `os.listdir()` for directory children (async via `QTimer` to avoid blocking)
- History source: `NavigationHistory` + saved favorites

## Implementation Plan

1. Create `PathBar(QLineEdit)` subclass with:
   - Override `keyPressEvent` for Tab completion
   - Override `focusInEvent` to show history dropdown
2. Implement `PathCompleterModel(QAbstractListModel)`:
   - `set_prefix(prefix)` → query filesystem for matching entries
   - Return ordered results: directories first, alphabetical
3. Implement auto-dropdown: show after 300ms of no typing (debounce)
4. Add history shortcut: click dropdown arrow button at right of path bar
5. Add quick-path section at top of dropdown: Home, Desktop, Drives, Favorites
6. Wire `~` expansion and env var expansion in `navigate_to()`

## Dependencies

No new dependencies.

## Files Affected

- `src/atbcmder/ui/path_bar.py` — new or significantly modified
- `src/atbcmder/ui/file_panel.py` — use new path bar
- `src/atbcmder/core/navigation_history.py` — feed history to path bar
