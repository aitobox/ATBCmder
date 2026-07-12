# Task: File Associations ("Open With" Custom Actions)

## Overview

Implement a file associations system — users can define custom commands to open specific file types, accessed via "Open With" submenu or double-click behavior. In Pascal, this is configured in the Options dialog.

## Status

🟡 MEDIUM Priority | Not Started

## Requirements

### Functional
1. **Association Definitions** — map file extensions to a list of actions:
   - `*.txt` → `["Open in DC Editor (internal)", "Open in VS Code (code %f)"]`
   - `*.py` → `["Edit in DC Editor", "Run (python3 %f)", "Open in VS Code"]`
2. **Default Action** — which action runs on double-click / Enter
3. **Open With Submenu** — right-click → "Open With" → list of non-default actions
4. **Internal Commands** — can associate with internal DC commands (cm_Edit, cm_View)
5. **External Commands** — custom shell commands with tokens:
   - `%f` = full path, `%d` = directory, `%n` = filename only, `%e` = extension
6. **Association Priority** — most specific first (e.g. `*.py` before `*.txt` via fallback to `text/*`)
7. **MIME Type Detection** — optional, fall back to extension matching
8. **UI Editor** — dialog to add/edit/remove associations, with command builder

## Architecture

```
src/atbcmder/
├── core/
│   └── file_associations.py    # Association model, load/save, matching
└── ui/
    └── association_editor_dialog.py  # Options page for editing associations
```

### Data Model

```python
@dataclass
class FileAction:
    label: str
    command: str                 # Internal cm_XXX or external shell command
    is_internal: bool = False
    icon: Optional[str] = None

@dataclass
class FileAssociation:
    pattern: str                 # "*.py", "*.txt", or "text/plain"
    actions: List[FileAction]
    default_action_index: int = 0
```

## Implementation Plan

### Phase 1: Core (1 session)
1. Create `FileAssociation` and `FileAction` models
2. Create `AssociationManager` — load from YAML/JSON config, match file by extension/MIME
3. Implement token substitution (`%f` → full path, `%d` → dir, etc.)
4. Wire into file panel: when user double-clicks or presses Enter, look up association → execute

### Phase 2: UI + Right-click (1 session)
5. Implement right-click → "Open With" submenu dynamically built from matching associations
6. Implement `AssociationEditorDialog` as an Options page:
   - Extension pattern input
   - Action list (add, edit, delete, reorder)
   - Command builder with token help
   - Default action selector

### Phase 3: Integration (1 session)
7. Add to Options dialog
8. Add menu: Configuration → File Associations
9. Register `cm_FileAssociations` command

## Dependencies

No new dependencies.

## Files Affected

- `src/atbcmder/core/file_associations.py` — new file
- `src/atbcmder/ui/association_editor_dialog.py` — new file
- `src/atbcmder/ui/file_panel.py` — hook double-click and context menu
