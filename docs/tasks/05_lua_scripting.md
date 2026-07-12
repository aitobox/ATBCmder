# Task: Lua Scripting Engine

## Overview

Implement a Lua scripting engine that allows users to write and run automation scripts. In Pascal Double Commander, Lua is used for custom file operations, tool creation, and plugins. The Python port needs an equivalent scripting/extension layer.

## Status

🟡 MEDIUM Priority | Not Started

## Requirements

### Functional
1. **Lua Runtime** — embedded Lua interpreter using `lupa` (Python binding for LuaJIT/Lua)
2. **Script Execution** — run `.lua` files from command line, toolbar buttons, hotkeys, or context menu
3. **Script Editor** — reuse existing text editor widget with syntax highlighting for Lua
4. **Double Commander API** — expose DC functions to Lua:
   - `DC.GetCurrentPath()`, `DC.GetSelectedFiles()`
   - `DC.CopyFiles()`, `DC.MoveFiles()`, `DC.DeleteFiles()`
   - `DC.RunCommand(cmd)`, `DC.ShowMessage(msg)`
   - `DC.SetPanel(dir)`, `DC.Refresh()`
   - `DC.FileExists()`, `DC.DirectoryExists()`
   - `DC.ExecuteOnTerminal(command)`
5. **WX Lua equivalent** — port Pascal's `uWxScript.pas` bindings for UI access
6. **Script Manager** — dialog to browse, run, edit, delete user scripts
7. **Argument Passing** — pass selected files, current path, or custom args to scripts
8. **Error Reporting** — syntax errors, runtime errors shown in a dialog with line numbers

### Non-Functional
- Sandboxed — restrict filesystem access to DC-controlled paths (opt-in per script)
- Timeout — kill scripts that run longer than N seconds (configurable, default 30s)
- Security — warn when running scripts from untrusted sources

## Architecture

```
src/atbcmder/
├── scripting/
│   ├── __init__.py
│   ├── lua_engine.py          # Lua runtime wrapper (lupa)
│   ├── dc_api.py              # DC API bindings exposed to Lua
│   ├── script_manager.py      # Find, list, manage scripts
│   ├── sandbox.py             # Execution restrictions
│   └── types.lua              # Type definitions for autocomplete
└── ui/
    └── script_manager_dialog.py  # Qt dialog for managing scripts
```

### Lua API Design

```lua
-- Example user script: batch rename with custom logic
function Main()
    files = DC.GetSelectedFiles()
    for _, f in ipairs(files) do
        local newname = string.gsub(f, "%s+", "_")
        DC.RenameFile(f, newname)
    end
    DC.ShowMessage("Renamed " .. #files .. " files")
end
```

## Implementation Plan

### Phase 1: Core Engine (1-2 sessions)
1. Add `lupa` to project dependencies
2. Implement `LuaEngine` — create Lua runtime, load DC API table, execute scripts
3. Implement `DCApi` — Python class that maps to Lua table, implement 10-15 core API functions
4. Add sandbox: disable `os.execute`, `io.*`, `dofile` etc. in Lua globals
5. Add execution timeout using `signal.alarm` (Unix) or thread timer (cross-platform)

### Phase 2: Script Manager (1 session)
6. Implement `ScriptManager` — scan `~/.config/doublecmd/scripts/*.lua`, cache metadata
7. Create `ScriptManagerDialog` — list scripts, run, edit, delete, create new
8. Add "Run Script" command to toolbar and command system

### Phase 3: Integration (1 session)
9. Add context menu: "Scripts" submenu listing available scripts
10. Add script execution to command system (`cm_RunScript`)
11. Allow assigning hotkeys to specific scripts
12. Add "Run on selection change" option for auto-trigger scripts

## Dependencies

- `lupa` — Lua runtime binding (pip install lupa)
- LuaJIT or Lua 5.1+ (bundled with lupa)

## Files Affected

- `src/atbcmder/scripting/` — new directory
- `src/atbcmder/ui/script_manager_dialog.py` — new file
- `src/atbcmder/ui/main_window.py` — add script menu
- `src/atbcmder/core/command_registry.py` — register cm_RunScript

## Testing

- Unit test `LuaEngine.execute()` with trivial Lua scripts
- Unit test `DCApi` bindings — call each API function from Lua, verify Python side received correct args
- Unit test sandbox — verify dangerous functions raise errors
- Integration test: run script that copies files, verify result
- Timeout test: run infinite loop script, verify it gets killed
