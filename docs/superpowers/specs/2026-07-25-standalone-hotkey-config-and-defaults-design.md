# Standalone Hotkey Configuration & Default Keybindings Alignment Design

## Goal
Decouple hotkey/shortcut settings from the main `atbcmder.xml` into a standalone configuration file (`atbcmder_hotkeys.xml`). Additionally, cross-check and align the default hotkeys against the original Pascal implementation (`.doublecmd/src/uglobs.pas`), completing any missing default shortcuts.

---

## 1. Standalone Hotkey Configuration File (`atbcmder_hotkeys.xml`)

### Location
The separate hotkey configuration file will reside in the same configuration directory as `atbcmder.xml`:
- **macOS**: `~/Library/Preferences/atbcmder/atbcmder_hotkeys.xml`
- **Linux/Unix**: `~/.config/atbcmder/atbcmder_hotkeys.xml`
- **Custom**: Overridden via environment variable `ATBCMDER_CONFIG_PATH`.

### XML Schema
`atbcmder_hotkeys.xml` will only store user overrides (diffs from built-in defaults):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<atbcmder_hotkeys version="1.0">
  <context name="Main">
    <shortcut key="Ctrl+N" command="cm_NewTab"/>
    <shortcut key="F5" command=""/> <!-- Empty command means unbinding the default shortcut -->
  </context>
  <context name="FilePanel">
    <shortcut key="Ctrl+A" command="cm_MarkMarkAll"/>
  </context>
</atbcmder_hotkeys>
```

---

## 2. Load & Save Architecture

1. **Default Initialization**:
   - `CommandRegistry` (`src/atbcmder/core/cmd_registry.py`) defines built-in commands along with their `default_shortcuts` and `hotkey_context`.
2. **Layered Loading (Option A - Overlay Pattern)**:
   - On application startup, `HotkeyManager` (`src/atbcmder/core/hotkeys.py`) initializes memory bindings from `CommandRegistry`.
   - `HotkeyManager` reads `atbcmder_hotkeys.xml` (if it exists) and overlays user-defined shortcut modifications.
   - If a shortcut is mapped to `""`, the built-in binding is removed.
3. **Saving User Overrides**:
   - When the user modifies hotkeys in `HotkeysPage` (Preferences dialog) or programmatically, only diffs relative to built-in defaults are saved to `atbcmder_hotkeys.xml`.
   - `atbcmder.xml` is kept clean without hotkey entries.
4. **Code Consolidation**:
   - Consolidate hotkey management in `src/atbcmder/core/hotkeys.py`.
   - Remove/deprecate unused redundant file `src/atbcmder/core/hotkey_manager.py`.

---

## 3. Default Hotkeys Alignment with Original Double Commander

Based on original Pascal source (`.doublecmd/src/uglobs.pas` `LoadDefaultHotkeyBindings`), the following default shortcuts are verified and completed in `CommandRegistry`:

### Main / FilePanel Context Shortcuts

| Category | Command (`cm_*`) | Default Shortcuts | Description |
| :--- | :--- | :--- | :--- |
| **File Operations** | `cm_RenameOnly` | `F2`, `Shift+F6` | Quick inline rename |
| | `cm_View` | `F3`, `Shift+F3` | View file / View with cursor |
| | `cm_Edit` / `cm_EditNew` | `F4` / `Shift+F4` | Edit file / Create & edit new file |
| | `cm_Copy` / `cm_CopySamePanel` | `F5` / `Shift+F5` | Copy to target / Copy in same panel |
| | `cm_Rename` | `F6` | Rename or move file |
| | `cm_MakeDir` | `F7` | Make directory |
| | `cm_Delete` | `F8`, `Shift+F8`, `Delete`, `Shift+Delete` | Delete to trash / Permanent delete |
| | `cm_Wipe` | `Alt+Del` | Secure wipe delete |
| | `cm_ShowCmdLineHistory` | `Alt+F8`, `Ctrl+Down` | Show command line history |
| | `cm_RunTerm` | `F9` | Open terminal in current dir |
| **View & Sort** | `cm_BriefView` | `Ctrl+F1` | Brief view mode |
| | `cm_ColumnsView` | `Ctrl+F2` | Columns / Details view mode |
| | `cm_SortByName` / `Ext` / `Date` / `Size` | `Ctrl+F3` / `Ctrl+F4` / `Ctrl+F5` / `Ctrl+F6` | Sort modes |
| | `cm_ThumbnailsView` | `Ctrl+Shift+F1` | Thumbnails view mode |
| | `cm_FlatView` / `FlatViewSel` | `Ctrl+B` / `Ctrl+Shift+B` | Flat file view |
| | `cm_ShowSysFiles` | `Ctrl+.` (macOS: `Shift+Cmd+.`) | Toggle hidden files |
| **Tabs & Navigation** | `cm_NewTab` / `CloseTab` | `Ctrl+T` / `Ctrl+W` | New / Close tab |
| | `cm_NextTab` / `PrevTab` | `Ctrl+Tab` / `Ctrl+Shift+Tab` | Next / Previous tab |
| | `cm_ShowTabsList` | `Ctrl+Shift+A` | Show tabs list popup |
| | `cm_OpenDirInNewTab` | `Ctrl+Up` | Open dir in new tab |
| | `cm_ChangeDirToParent` / `Root` | `Ctrl+PgUp` (macOS: `Cmd+Up`) / `Ctrl+\` | Go parent / root |
| | `cm_ViewHistoryPrev` / `Next` | `Alt+Left` (macOS: `Cmd+[`) / `Alt+Right` (macOS: `Cmd+]`) | Navigation history |
| **Selection & Clip** | `cm_MarkMarkAll` / `UnmarkAll` | `Ctrl+A`, `Ctrl+Num+` / `Ctrl+Num-` | Select all / Deselect all |
| | `cm_MarkPlus` / `Minus` / `Invert` | `Num+` / `Num-` / `Num*` | Mask select / deselect / invert |
| | `cm_MarkCurrentExtension` | `Shift+Num+` | Select same extension |
| | `cm_CopyToClipboard` / `Cut` / `Paste` | `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | Clipboard operations |
| | `cm_CopyFullNamesToClip` | `Ctrl+Shift+C` | Copy full paths |
| | `cm_CopyNamesToClip` | `Ctrl+Shift+X` | Copy file names |
| **Tools & Search** | `cm_Search` | `Alt+F7` | Search files dialog |
| | `cm_QuickSearch` / `QuickFilter` | `Ctrl+S` / `Ctrl+F` | Quick search / Quick filter |
| | `cm_MultiRename` | `Ctrl+M` | Multi-rename tool |
| | `cm_PackFiles` / `ExtractFiles` | `Alt+F5` / `Alt+F9` | Archive pack / unpack |
| | `cm_CalculateSpace` | `Ctrl+L` | Calculate selected dir space |
| | `cm_CountDirContent` | `Alt+Shift+Enter` | Calculate all dirs space |
| | `cm_DirHotList` / `ConfigDirHotList` | `Ctrl+D` / `Ctrl+Shift+D` | Favorite directories |
| | `cm_ActivateTabByIndex` | `Alt+1` ~ `Alt+9`, `Alt+0` | Jump to tab by index |
| | `cm_OpenDriveByIndex` | `Ctrl+1` ~ `Ctrl+9` | Drive selector shortcut |

---

## 4. Verification Plan

1. **Automated Unit Tests**:
   - Test `HotkeyManager` load/save operations targeting `atbcmder_hotkeys.xml`.
   - Test key resolution for macOS/Windows modifiers (`Cmd` vs `Ctrl`).
   - Run existing unit test suite: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
2. **Manual & Integration Verification**:
   - Launch application via `./scripts/ATBCmder_py.sh`.
   - Customize a shortcut in Options -> Hotkeys dialog and verify `atbcmder_hotkeys.xml` is updated while `atbcmder.xml` remains unmodified.
