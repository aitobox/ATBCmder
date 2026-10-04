# Specification: Wire Missing Command Handlers & Resolve Shortcut Collisions

- **Issue**: [#31](https://github.com/aitobox/ATBCmder/issues/31)
- **Status**: Draft / Brainstorming
- **Date**: 2026-10-04

---

## 1. Problem Statement

Two key issues prevent hotkeys and commands from functioning correctly in ATBCmder:

1. **Missing or Broken Command Handlers**:
   - `MainWindow.execute_command(cmd)` maps `cm_<Name>` to `cmd_<Name>` as a fallback for stub commands.
   - When a command name does not match the method name or when the method does not exist:
     - `cm_MkDir` (F7) calls `cmd_MkDir` (only `cmd_MakeDir` exists).
     - `cm_ShowHiddenFiles` (Ctrl+H) has no `cmd_ShowHiddenFiles`.
     - `cm_CalculateChecksum` has no `cmd_CalculateChecksum` (`cmd_ChecksumCalc` exists).
     - `cm_ClearAll` (Ctrl+L), `cm_Drives` (Alt+D), `cm_FTPConnect` (Ctrl+S), `cm_FullScreen` (F11), `cm_HelpContents` (F1), `cm_FileDiff` (Meta+Shift+F12), `cm_NextTabCtrl`, `cm_PrevTabCtrl`, `cm_GoToFirst`, `cm_GoToLast`, `cm_GoToHome`, `cm_GoToRoot` lack handlers, resulting in silent no-ops when invoked.

2. **Default Shortcut Collisions (1-to-Many Mappings in Same Context)**:
   - Multiple commands in the `Main` context share identical default shortcut sequences, causing unpredictable shadowing:
     - `Ctrl+X`: `cm_CutToClipboard` vs `cm_CalculateChecksum`
     - `Ctrl+L`: `cm_CalculateSpace` vs `cm_ClearAll`
     - `Ctrl+Shift+C`: `cm_CleanSystem` vs `cm_CopyFullNamesToClip`
     - `Ctrl+Shift+D` / `Cmd+Shift+D`: `cm_DiskUsageAnalyzer` vs `cm_SaveFavoriteTabs`
     - `Ctrl+S`: `cm_FTPConnect` vs `cm_QuickSearch`
     - `Ctrl+F` / `Meta+F`: `cm_FileSearch` vs `cm_Search`
     - `Tab`: `cm_FocusSwap` vs `cm_SwitchPanel` vs `cm_ToggleBetweenPanels`
     - `F1`: `cm_HelpContents` vs `cm_HelpIndex`
     - `Meta+Shift+F12`: `cm_CompareByContent` vs `cm_CompareFiles` vs `cm_FileDiff`
     - `Alt+F8` & `Ctrl+Down`: `cm_DirHistory` vs `cm_ShowCmdLineHistory` vs `cm_Open` (`Cmd+Down`)
     - `Ctrl+Tab`: `cm_NextTab` vs `cm_NextTabCtrl`
     - `Ctrl+Shift+Tab`: `cm_PrevTab` vs `cm_PrevTabCtrl`

---

## 2. Requirements & Acceptance Criteria

### 2.1 Acceptance Criteria
- [x] Pressing `F7` successfully triggers directory creation (`cmd_MakeDir`).
- [x] Pressing `Ctrl+H` toggles hidden/system files (`_toggle_show_hidden`).
- [x] Pressing `Ctrl+X` performs Cut to Clipboard without colliding with checksum calculation.
- [x] Pressing `F11` toggles full screen mode.
- [x] Pressing `Alt+D` opens active panel drives list.
- [x] Pressing `F1` opens help contents / index.
- [x] No two commands share the same default shortcut sequence within the same context in `CommandRegistry`.
- [x] Automated regression test verifies that every command with a default shortcut resolves to a callable handler without raising exceptions or silent no-ops.

---

## 3. Architecture & Design Decisions (90% Confidence)

### 3.1 Resolving Shortcut Collisions
For each collision pair/set, establish a canonical command with the shortcut and remove the colliding binding from redundant or secondary commands:

| Collision Shortcut | Canonical Command (Keeps Shortcut) | Colliding Command(s) (Shortcut Removed) | Module Modified |
|---|---|---|---|
| `Ctrl+X` | `cm_CutToClipboard` | `cm_CalculateChecksum` | `operation_commands.py` |
| `Ctrl+L` | `cm_CalculateSpace` | `cm_ClearAll` | `mark_commands.py` |
| `Ctrl+Shift+C` | `cm_CopyFullNamesToClip` | `cm_CleanSystem` | `window_commands.py` |
| `Ctrl+Shift+D`, `Cmd+Shift+D` | `cm_SaveFavoriteTabs` | `cm_DiskUsageAnalyzer` | `window_commands.py` |
| `Ctrl+S` | `cm_QuickSearch` | `cm_FTPConnect` | `network_commands.py` |
| `Ctrl+F`, `Meta+F` | `cm_Search` | `cm_FileSearch` | `operation_commands.py` |
| `Tab` | `cm_SwitchPanel` | `cm_FocusSwap`, `cm_ToggleBetweenPanels` | `panel_commands.py`, `window_commands.py` |
| `F1` | `cm_HelpContents` | `cm_HelpIndex` | `help_commands.py` |
| `Meta+Shift+F12` | `cm_FileDiff` | `cm_CompareByContent`, `cm_CompareFiles` | `operation_commands.py` |
| `Alt+F8` | `cm_ShowCmdLineHistory` | `cm_DirHistory` (keep `['Alt+Down', 'Ctrl+Down']`) | `panel_commands.py` |
| `Ctrl+Down` | `cm_DirHistory` | `cm_ShowCmdLineHistory` (keep `['Alt+F8']`), `cm_Open` (keep `['Enter']`) | `panel_commands.py`, `file_commands.py` |
| `Ctrl+Tab` | `cm_NextTab` | `cm_NextTabCtrl` | `window_commands.py` |
| `Ctrl+Shift+Tab` | `cm_PrevTab` | `cm_PrevTabCtrl` | `window_commands.py` |

### 3.2 Cleaning Up Redundant / Non-standard Key Strings
In `mark_commands.py`, clean up redundant arrays that had invalid `Cmd+` prefixes alongside Qt portable text:
- `cm_CopyToClipboard`: `['Ctrl+C', 'Meta+C']`
- `cm_CutToClipboard`: `['Ctrl+X', 'Meta+X']`
- `cm_PasteFromClipboard`: `['Ctrl+V', 'Meta+V']`
- `cm_PasteAsMove`: `['Meta+Alt+V', 'Ctrl+Alt+V']`

### 3.3 Wiring Handlers in `MainWindow`
Implement the missing methods on `MainWindow` and register them via `_bind` in `MainWindow._init_command_bindings`:

1. `cmd_MkDir`:
   ```python
   def cmd_MkDir(self, *args, **kwargs) -> None:
       return self.cmd_MakeDir(*args, **kwargs)
   ```
2. `cmd_ShowHiddenFiles`:
   ```python
   def cmd_ShowHiddenFiles(self, *args, **kwargs) -> None:
       self._toggle_show_hidden()
   ```
3. `cmd_ShowSysFiles`:
   ```python
   def cmd_ShowSysFiles(self, *args, **kwargs) -> None:
       self._toggle_show_hidden()
   ```
4. `cmd_CalculateChecksum` & `cmd_VerifyChecksum`:
   Already alias to `cmd_ChecksumCalc` / `cmd_ChecksumVerify`.
5. `cmd_FullScreen`:
   ```python
   def cmd_FullScreen(self) -> None:
       if self.isFullScreen():
           self.showNormal()
       else:
           self.showFullScreen()
   ```
6. `cmd_Drives`:
   ```python
   def cmd_Drives(self) -> None:
       self.cmd_SrcOpenDrives()
   ```
7. `cmd_ClearAll`:
   ```python
   def cmd_ClearAll(self) -> None:
       self.cmd_MarkUnmarkAll()
   ```
8. `cmd_HelpContents`:
   ```python
   def cmd_HelpContents(self) -> None:
       self.cmd_HelpIndex()
   ```
9. `cmd_FTPConnect`:
   ```python
   def cmd_FTPConnect(self) -> None:
       self.cmd_NetworkConnect()
   ```
10. `cmd_FileDiff`, `cmd_CompareFiles`, `cmd_CompareByContent`:
    ```python
    def cmd_FileDiff(self) -> None:
        self.cmd_CompareContents()
    def cmd_CompareFiles(self) -> None:
        self.cmd_CompareContents()
    def cmd_CompareByContent(self) -> None:
        self.cmd_CompareContents()
    ```
11. `cmd_NextTabCtrl` & `cmd_PrevTabCtrl`:
    ```python
    def cmd_NextTabCtrl(self) -> None:
        self.cmd_NextTab()
    def cmd_PrevTabCtrl(self) -> None:
        self.cmd_PrevTab()
    ```
12. `cmd_GoToFirst`, `cmd_GoToLast`, `cmd_GoToHome`, `cmd_GoToRoot`, `cmd_GoToParent`:
    ```python
    def cmd_GoToFirst(self) -> None:
        self.cmd_GoToFirstEntry()
    def cmd_GoToLast(self) -> None:
        self.cmd_GoToLastEntry()
    def cmd_GoToHome(self) -> None:
        self.cmd_ChangeDirToHome()
    def cmd_GoToRoot(self) -> None:
        self.cmd_ChangeDirToRoot()
    def cmd_GoToParent(self) -> None:
        self.cmd_ChangeDirToParent()
    ```
13. `cmd_ToggleBetweenPanels`:
    ```python
    def cmd_ToggleBetweenPanels(self) -> None:
        self.toggle_panel_focus()
    ```

In `_init_command_bindings`:
Bind all of the above so `self.command_registry.execute(cmd)` and `execute_command(cmd)` both invoke the concrete handler.

---

## 4. Verification Plan

1. **Collision Test (`test_no_default_shortcut_collisions`)**:
   - Query `CommandRegistry` and `HotkeyManager` for all default shortcuts in each context.
   - Assert zero collisions (1-to-1 mapping) per context.
2. **Callable Handler Test (`test_all_default_shortcut_commands_executable`)**:
   - For every command registered with a default shortcut in `CommandRegistry`:
     - Assert that `MainWindow` binds a valid, callable handler or defines an executable `cmd_*` method.
     - Call each command handler in a safe headless test environment without raising exceptions or silent no-ops.
3. **Full Suite**:
   - Run `tests/test_command_execution.py`, `tests/test_hotkeys.py`, and `tests/test_menu_shortcuts.py`.
