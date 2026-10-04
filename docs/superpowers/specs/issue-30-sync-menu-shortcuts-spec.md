# Specification: Sync Menu Item Shortcuts Across Contexts & Resolve Command ID Mismatches (Issue #30)

## 1. Problem Statement
When shortcuts are assigned to commands in ATBCmder, menu items in the main menu bar do not always display their corresponding shortcut key labels.

Investigation revealed three distinct root causes:
1. **Context Hardcoding in Menu Shortcut Sync**:
   `MainWindow._sync_menu_shortcuts()` queries `HotkeyManager.keys_for_command(cmd, "Main")`. Commands declared in non-`Main` contexts (specifically `FilePanel`, such as `cm_Wipe` -> `Alt+Delete`, `cm_CountDirContent` -> `Alt+Shift+Enter`, `cm_MarkInvert` -> `Num*`, `cm_MarkMinus` -> `Num-`, `cm_MarkPlus` -> `Num+`) return an empty shortcut list, preventing QMenuBar from displaying the assigned shortcuts.
2. **Command ID Mismatches in Menu Construction**:
   Several menu actions in `MainWindow._init_menu()` were registered using legacy or non-canonical command IDs rather than their registered canonical command IDs:
   - `add_act("cm_MakeDir", act_mkdir)` vs registered `cm_MkDir` (default shortcut: `F7`).
   - `add_act("cm_ShowSysFiles", act_show_hidden)` vs registered `cm_ShowHiddenFiles` (default shortcut: `Ctrl+H`).
   - `add_act("cm_CheckSumCalc", act_chk_calc)` vs registered `cm_CalculateChecksum` (default shortcut: `Ctrl+X`).
   - `add_act("cm_CheckSumVerify", act_chk_verify)` vs registered `cm_VerifyChecksum`.
3. **Repeated Signal Subscriptions**:
   `HotkeySignals().hotkeys_changed.connect(self._sync_menu_shortcuts)` was executed unconditionally in `_init_menu()`. When `retranslate_ui()` is invoked (e.g. upon language switch), `_init_menu()` re-runs, accumulating redundant signal connections.

---

## 2. Technical Architecture & Design Decisions

### 2.1 Multi-Context Shortcut Lookup in `_sync_menu_shortcuts()`
- Look up `hotkey_context` from `CommandRegistry`:
  - `info = reg.get_info(canonical_cmd) if reg.has_command(canonical_cmd) else None`
  - `ctx = info.hotkey_context if info else None`
- Primary search in `ctx`:
  - `keys = mgr.keys_for_command(canonical_cmd, ctx) if ctx else []`
- Fallback search:
  - If `keys` is empty and `ctx != "Main"`, search `mgr.keys_for_command(canonical_cmd, "Main")`.
  - If `keys` is still empty and `ctx != "FilePanel"`, search `mgr.keys_for_command(canonical_cmd, "FilePanel")`.
- Format and apply:
  - Assign `actions[0].setShortcuts([QKeySequence(k) for k in keys])`.
  - Clear duplicate actions (`action.setShortcut(QKeySequence())`).
  - Update toolbar action tooltips via `format_dual_shortcut(keys[0])`.

### 2.2 Canonical Command IDs and Backward-Compatible Aliases
- Define `CMD_ALIASES = {"cm_MakeDir": "cm_MkDir", "cm_ShowSysFiles": "cm_ShowHiddenFiles", "cm_CheckSumCalc": "cm_CalculateChecksum", "cm_CheckSumVerify": "cm_VerifyChecksum"}`.
- Standardize menu actions in `_init_menu()`:
  - Register `cm_MkDir` for `act_mkdir`, plus maintain alias `"cm_MakeDir"` in `_cmd_actions`.
  - Register `cm_ShowHiddenFiles` for `act_show_hidden`, plus maintain alias `"cm_ShowSysFiles"` in `_cmd_actions`.
  - Register `cm_CalculateChecksum` for `act_chk_calc`, plus alias `"cm_CheckSumCalc"`.
  - Register `cm_VerifyChecksum` for `act_chk_verify`, plus alias `"cm_CheckSumVerify"`.
- Wire corresponding methods on `MainWindow`:
  - `cmd_MkDir(*args, **kwargs)` delegating to `cmd_MakeDir(*args, **kwargs)`.
  - `cmd_CalculateChecksum(*args, **kwargs)` delegating to `cmd_CheckSumCalc(*args, **kwargs)`.
  - `cmd_VerifyChecksum(*args, **kwargs)` delegating to `cmd_CheckSumVerify(*args, **kwargs)`.
  - `cmd_ShowHiddenFiles(checked: bool | None = None)` delegating to `_toggle_show_hidden(checked)`.
  - Enhance `_toggle_show_hidden(checked: bool | None = None)` so if `checked is None`, it toggles the current state and synchronizes menu action checkable states.
- Wire handlers in `_init_command_bindings()` for both canonical and alias names.

### 2.3 Prevent Duplicate Signal Subscriptions
- In `MainWindow._init_menu()`:
  - Guard the signal connection with `if not getattr(self, "_hotkeys_connected", False): HotkeySignals().hotkeys_changed.connect(self._sync_menu_shortcuts); self._hotkeys_connected = True`.

---

## 3. Acceptance Criteria
1. Actions declared in `FilePanel` context (`cm_Wipe`, `cm_CountDirContent`, `cm_MarkInvert`, `cm_MarkMinus`, `cm_MarkPlus`) display their assigned shortcut key sequences in menu items.
2. "Create Directory" menu action displays shortcut `F7`.
3. "Show Hidden/System Files" menu action displays shortcut `Ctrl+H` (or Cmd+H on macOS).
4. Updating hotkeys via `HotkeyManager` and emitting `hotkeys_changed` dynamically refreshes menu shortcuts.
5. Invoking `retranslate_ui()` multiple times does not duplicate `hotkeys_changed` connections.
6. Full test suite passes without regressions.
