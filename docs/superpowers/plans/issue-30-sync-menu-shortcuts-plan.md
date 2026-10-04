# Implementation Plan: Sync Menu Item Shortcuts Across Contexts & Resolve Command ID Mismatches (Issue #30)

## Overview
Implement multi-context shortcut lookup, canonical command ID unification with backward-compatible aliases, and single-subscription signal protection in `MainWindow`.

---

## Tasks

### Task 1: Write Automated Tests (TDD Red)
- File: `tests/test_menu_shortcuts.py`
- Test cases:
  1. `test_menu_shortcuts_multi_context`: Verify that actions registered under `FilePanel` context (e.g. `cm_Wipe`, `cm_CountDirContent`, `cm_MarkInvert`) have non-empty `shortcut()` / `shortcuts()` matching their hotkey definitions.
  2. `test_canonical_command_menu_shortcuts`: Verify that `cm_MkDir` action displays `F7`, `cm_ShowHiddenFiles` displays `Ctrl+H` (or Cmd+H), and checksum actions display their shortcuts.
  3. `test_hotkeys_changed_signal_single_connection`: Verify that calling `retranslate_ui()` multiple times does not attach duplicate slots to `HotkeySignals().hotkeys_changed`.
  4. `test_hotkeys_changed_signal_live_update`: Verify that dynamically updating a shortcut via `HotkeyManager` and emitting `hotkeys_changed` updates the menu action's shortcut.
- Command: `PYTHONPATH=src pytest tests/test_menu_shortcuts.py -v` (verify failure / coverage).

### Task 2: Implement Fixes in `src/atbcmder/ui/main_window.py` (TDD Green)
- Add `CMD_ALIASES = {"cm_MakeDir": "cm_MkDir", "cm_ShowSysFiles": "cm_ShowHiddenFiles", "cm_CheckSumCalc": "cm_CalculateChecksum", "cm_CheckSumVerify": "cm_VerifyChecksum"}`.
- In `_init_menu()`:
  - Standardize `add_act()` calls for `cm_MkDir`, `cm_ShowHiddenFiles`, `cm_CalculateChecksum`, `cm_VerifyChecksum`.
  - Maintain backward compatibility in `_cmd_actions` by registering aliases.
  - Guard `HotkeySignals().hotkeys_changed.connect(self._sync_menu_shortcuts)` with `_hotkeys_connected`.
- In `_sync_menu_shortcuts()`:
  - Query `CommandRegistry` for `info.hotkey_context`.
  - Query `mgr.keys_for_command(canonical_cmd, ctx)`.
  - Fallback to `Main` and `FilePanel` contexts if keys are empty.
  - Correctly assign `setShortcuts(qkeys)` on `actions[0]`.
- Add command handler methods:
  - `cmd_MkDir`, `cmd_ShowHiddenFiles`, `cmd_CalculateChecksum`, `cmd_VerifyChecksum`.
- Enhance `_toggle_show_hidden(checked: bool | None = None)`.
- Register bindings in `_init_command_bindings()`.

### Task 3: Verify Test Pass & Full Test Suite (Green & Refactor)
- Run `PYTHONPATH=src pytest tests/test_menu_shortcuts.py tests/test_hotkeys.py -v`.
- Run `PYTHONPATH=src pytest tests/` for full repository regression testing.
