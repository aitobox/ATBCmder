# Task: Toolbar Editor UI

## Overview

Implement a visual toolbar customization dialog. Users should be able to add, remove, reorder toolbar buttons, assign commands, change icons, and organize buttons into groups with separators.

## Status

🟡 MEDIUM Priority | Not Started

## Requirements

### Functional
1. **Toolbar List** — show all toolbars (main, middle, top, bottom, horizontal — Pascal has 5 toolbar areas)
2. **Add Button** — choose from command list or from recent commands, auto-assign icon
3. **Remove Button** — remove from toolbar (does not delete command)
4. **Reorder** — drag-and-drop reordering of toolbar items
5. **Add Separator** — insert vertical separator between button groups
6. **Change Icon** — pick from built-in icon set or load custom icon file (PNG/SVG)
7. **Change Text** — override button label text (show text + icon, or icon only)
8. **Toolbar Visibility** — toggle individual toolbars on/off
9. **Reset to Defaults** — restore the default toolbar layout

## Architecture

```
src/atbcmder/
├── core/
│   └── toolbar_manager.py    # Toolbar definition model, save/load config
└── ui/
    └── toolbar_editor_dialog.py  # Qt dialog
```

### Data Model

```python
@dataclass
class ToolbarItem:
    item_type: Literal["button", "separator", "spacer"]
    command_id: Optional[str]   # None for separator/spacer
    icon_path: Optional[str]
    label_override: Optional[str]
    show_mode: Literal["icon", "text", "both"] = "both"

@dataclass
class ToolbarDef:
    name: str                    # "main", "middle", "top", etc.
    visible: bool = True
    items: List[ToolbarItem] = field(default_factory=list)
```

## Implementation Plan

### Phase 1: Manager (1 session)
1. Create `ToolbarDef` and `ToolbarItem` models
2. Create `ToolbarManager` — load/save from config, default definitions
3. Integrate with application: on startup, build toolbars from config

### Phase 2: Editor Dialog (1 session)
4. Create `ToolbarEditorDialog` — list of toolbars on left, current items on right
5. Implement drag-and-drop reorder using `QListWidget` with internal drag-drop
6. Implement "Add Command" — opens command picker dialog (from command registry)
7. Implement config dialog for each button (icon, label, show mode)
8. Implement separator insertion

### Phase 3: Integration (1 session)
9. Add menu item: Configuration → Customize Toolbar
10. Wire changes: update toolbar in real-time when editor saves

## Dependencies

No new dependencies.

## Files Affected

- `src/atbcmder/core/toolbar_manager.py` — new file
- `src/atbcmder/ui/toolbar_editor_dialog.py` — new file
- `src/atbcmder/ui/main_window.py` — build toolbars from config
