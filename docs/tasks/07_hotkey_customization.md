# Task: Hotkey Customization Dialog

## Overview

Implement a GUI for viewing and customizing keyboard shortcuts. Currently shortcuts may be hardcoded or configured only via config file editing — power users need a visual way to browse, change, and reset hotkey bindings.

## Status

🟡 MEDIUM Priority | Not Started

## Requirements

### Functional
1. **Hotkey Browser** — list all available commands with their current shortcut, grouped by category, with filter/search box
2. **Change Shortcut** — click a shortcut → press the new key combination → confirm/validate
3. **Conflict Detection** — when assigning a shortcut that's already in use, show warning: "Ctrl+X is already assigned to [Command]. Reassign?"
4. **Reset to Defaults** — per-command reset, category reset, or full reset
5. **Import/Export** — save/load shortcut profiles (JSON format)
6. **Multi-key Shortcuts** — support for chords (Ctrl+K then Ctrl+B) like Pascal
7. **Mouse Shortcuts** — assign commands to mouse buttons (extra mouse buttons, double-click in panel)
8. **Global Hotkeys** — shortcuts that work even when DC is in background (Windows/Linux via platform APIs)

### Non-Functional
- Instant apply — no restart needed
- Searchable — filter by command name, shortcut, category

## Architecture

```
src/atbcmder/
├── core/
│   ├── hotkey_manager.py      # Load/save/validate shortcuts, conflict detection
│   └── shortcuts.py           # Default shortcut definitions (for each command)
└── ui/
    └── hotkey_editor_dialog.py # Qt dialog for browsing/editing
```

### Data Model

```python
@dataclass
class ShortcutBinding:
    command_id: str
    keys: List[str]              # e.g. ["Ctrl+C"] or ["Ctrl+K", "Ctrl+B"]
    context: str                 # "global" | "panel" | "editor" | "viewer"
    source: Literal["default", "user", "imported"]

class HotkeyManager:
    _bindings: Dict[str, ShortcutBinding]  # command_id → binding
    _reverse_index: Dict[str, str]         # keys → command_id

    def load(): ...
    def save(): ...
    def assign(command_id, keys): ...
    def detect_conflict(keys) -> Optional[str]: ...
    def reset(command_id=None, category=None): ...
    def export(path): ...
    def import_(path): ...
```

## Implementation Plan

### Phase 1: Shortcut Manager (1 session)
1. Create `ShortcutBinding` dataclass
2. Implement `HotkeyManager` — load from YAML/JSON config, save on change, conflict detection
3. Define default shortcuts for all registered commands
4. Wire manager into application startup: after loading config, apply all bindings via `QShortcut` / `QAction::setShortcut()`

### Phase 2: Editor Dialog (1-2 sessions)
5. Create `HotkeyEditorDialog`:
   - QTreeView with grouped commands (category headers, expandable)
   - Columns: Command, Current Shortcut, Context, Reset button
   - Filter text box at top
   - "Change Shortcut" action → modal key sequence input dialog
6. Implement key sequence input widget: press keys, show captured sequence, confirm/cancel
7. Implement conflict warning dialog
8. Add import/export buttons

### Phase 3: Integration (1 session)
9. Add menu item: Configuration → Keyboard Shortcuts
10. Add command: `cm_HotkeyConfig`
11. Wire changes in real-time: when user changes a shortcut, update the `QAction` immediately

## Dependencies

No new dependencies. Uses `PySide6.QtGui.QShortcut`, `QKeySequence`.

## Files Affected

- `src/atbcmder/core/hotkey_manager.py` — new file
- `src/atbcmder/core/shortcuts.py` — new file
- `src/atbcmder/ui/hotkey_editor_dialog.py` — new file
- `src/atbcmder/ui/main_window.py` — add menu entry, wire at startup
- `src/atbcmder/core/command_registry.py` — provide list of commands for binding

## Testing

- Unit test `HotkeyManager`: assign, detect conflict, reset, import/export roundtrip
- Unit test default shortcuts: verify no conflicts in defaults
- Integration test: open dialog, change a shortcut, verify the action fires with new key
