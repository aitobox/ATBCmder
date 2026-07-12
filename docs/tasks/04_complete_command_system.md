# Task: Complete Command System (~230 cm_* Commands)

## Overview

Implement the full command system — all ~230 `cm_*` internal commands used in Pascal Double Commander. Commands are the backbone for keyboard shortcuts, toolbar buttons, hotkeys, and the command line. Currently only a subset (<50) is registered.

## Status

🔴 HIGH Priority | Not Started

## Requirements

### Functional
1. **Command Registry** — centralized mapping of command `cm_XXX` → handler function, with metadata (name, description, category, default shortcut, icon)
2. **All Commands** — register all ~230 commands from Pascal's `uCommands.pas` / `uGlobs.pas`
3. **Dispatch** — routing from menu items, toolbar buttons, hotkeys, command line → handler call
4. **Stub Handlers** — commands that are not yet implemented should have a stub handler showing "Not implemented yet" message (to avoid crashes and indicate missing features)
5. **Command Categories** — File, Mark, Show, Sort, Network, Panel, Operation, Plugins, Help, Configuration
6. **Command History** — last 50 commands executed, accessible via command line dropdown
7. **Context-aware Enable/Disable** — commands greyed out when inapplicable (e.g. network commands disabled when no network panel active)

### Command Categories (examples)

| Category | Example Commands |
|----------|-----------------|
| File | `cm_Copy`, `cm_Move`, `cm_Delete`, `cm_Rename`, `cm_MkDir`, `cm_Edit`, `cm_View`, `cm_Pack`, `cm_Extract` |
| Panel | `cm_Refresh`, `cm_ChangeDir`, `cm_Drives`, `cm_GoToRoot`, `cm_GoToParent`, `cm_OpenDrive` |
| Mark | `cm_MarkPlus`, `cm_MarkMinus`, `cm_MarkCurrentExt`, `cm_MarkAll`, `cm_ClearAll` |
| Sort | `cm_SortByName`, `cm_SortByExt`, `cm_SortByDate`, `cm_SortBySize`, `cm_SortNone` |
| Show | `cm_BriefView`, `cm_ColumnsView`, `cm_ThumbnailsView`, `cm_TreeView`, `cm_QuickView` |
| Network | `cm_FTPconnect`, `cm_FTPdisconnect`, `cm_SFTPconnect`, `cm_SambaConnect` |
| Operation | `cm_Split`, `cm_Combine`, `cm_CalculateChecksum`, `cm_SyncDirs`, `cm_MultiRename` |
| Window | `cm_ToggleBetweenPanels`, `cm_CloseTab`, `cm_NewTab`, `cm_NextTab`, `cm_PrevTab` |
| Help | `cm_About`, `cm_HelpIndex`, `cm_Keyboard`, `cm_CheckForUpdate` |

## Architecture

### New Modules

```
src/atbcmder/core/
├── command_registry.py    # Central command registration & dispatch
└── commands/              # Grouped command handler modules
    ├── __init__.py        # Import all sub-modules, call register_all()
    ├── file_commands.py       # cm_Copy, cm_Move, cm_Delete, cm_Rename, cm_MkDir...
    ├── panel_commands.py      # cm_Refresh, cm_ChangeDir, cm_GoToRoot...
    ├── mark_commands.py       # cm_MarkPlus, cm_MarkAll, cm_ClearAll...
    ├── sort_commands.py       # cm_SortByName, cm_SortByExt...
    ├── view_commands.py       # cm_BriefView, cm_ColumnsView...
    ├── network_commands.py    # cm_FTPconnect, cm_FTPdisconnect...
    ├── operation_commands.py  # cm_Split, cm_Combine, cm_Checksum...
    ├── window_commands.py     # cm_ToggleBetweenPanels, cm_NewTab...
    ├── plugin_commands.py     # cm_PluginsSetup, cm_PackerConfig...
    ├── help_commands.py       # cm_About, cm_HelpIndex...
    └── stub_commands.py       # Stub handlers for unimplemented commands
```

### Command Record

```python
@dataclass
class Command:
    id: str               # e.g. "cm_Copy"
    handler: Callable      # async function
    description: str       # user-facing description
    category: str          # grouping category
    default_shortcut: Optional[str]  # e.g. "F5"
    icon_name: Optional[str]         # icon identifier
    enabled_when: Optional[Callable]  # context check function
    status: Literal["implemented", "stub", "partial"]
```

### Registration Flow

```python
# In commands/file_commands.py
registry.register(Command(
    id="cm_Copy",
    handler=partial(file_ops.copy_with_dialog, ...),
    description="Copy selected files",
    category="File",
    default_shortcut="F5",
    icon_name="edit-copy",
    enabled_when=lambda ctx: ctx.has_selection,
    status="implemented"
))
```

## Implementation Plan

### Phase 1: Registry & Dispatch (1 session)
1. Create `CommandRegistry` singleton class
2. Implement `register()`, `get()`, `execute()`, `list_by_category()`
3. Add `command_context` — pass current panel state, selection, focused widget to handler
4. Connect registry to menu/toolbar/hotkey dispatch points in `main_window.py`

### Phase 2: Migrate Existing (1 session)
5. Audit current main_window.py menu/toolbar actions — extract all existing handlers into proper commands
6. Register them in the appropriate `commands/*.py` module
7. Add stubs for all remaining commands from Pascal reference (~200 stubs)
8. Verify all menu items and toolbar buttons route through registry

### Phase 3: Command Line Integration (1 session)
9. Add `cm_*` autocomplete to command line (`ui/command_line.py`)
10. Add command history dropdown
11. Add `cm_Help` → show list of all commands with descriptions

### Phase 4: Context Awareness (1 session)
12. Implement `enabled_when` callbacks for commands that need it
13. Add command state update on panel selection change / tab switch
14. Wire into Qt's `QAction::setEnabled()` via signal

## Dependencies

No new dependencies. Pure Python.

## Files Affected

- `src/atbcmder/core/command_registry.py` — new file
- `src/atbcmder/core/commands/` — new directory with 10+ files
- `src/atbcmder/ui/main_window.py` — connect menu/toolbar to registry
- `src/atbcmder/ui/command_line.py` — command autocomplete
- `src/atbcmder/core/hotkey_manager.py` — future integration
- `src/atbcmder/core/shortcuts.py` — future integration

## Testing

- Unit test registry: register, get, execute, duplicate detection
- Unit test each command module: verify all expected commands are registered
- Unit test context: mock panel state, verify enabled_when works
- Integration test: execute cm_Refresh → verify panel refresh signal emitted
