# Design Spec: Tab Context Menu Shortcuts & Command+K Lock/Unlock Tab

**Date:** 2026-11-22
**Status:** Approved

## Intent & Background
Right-clicking a folder tab in `FilePanel` opens a context menu where keyboard shortcuts are currently invisible on macOS, even though `FilePanel._show_tab_bar_context_menu` already assigns shortcuts to several actions. In addition, several tab menu actions are not wired to `HotkeyManager`, and there is no dedicated toggle command or default shortcut for locking/unlocking the current tab (`Command+K` / `Ctrl+K`).

## Goals, Non-Goals & Anti-Goals

### Goals
1. Render keyboard shortcuts in the tab bar context menu using the exact same native right-aligned menu bar style (`⌘T`, `⌘W`, `⌘K`, `⇧⌘D`, etc.), reflecting both defaults and user-customized bindings from `HotkeyManager`.
2. Add `cm_ToggleLockTab` with default shortcut `Ctrl+K` (`⌘K` on macOS), toggling between `normal` and `locked` (unlocked → `"Lock this tab"`, any locked state → `"Unlock tab"`).
3. Keep the three mutually exclusive lock options in the tab context menu (`Unlock tab`, `Lock this tab`, `Locked, but directory changes allowed`) and dynamically display `cm_ToggleLockTab`'s shortcut on the action that will execute next (unless the user explicitly bound a dedicated shortcut to `cm_SetTabOptionNormal` / `cm_SetTabOptionLock`).
4. Register `cm_ToggleLockTab` and `cm_SetTabOption*` commands in `CommandRegistry` and `HotkeysPage`, and sync the top menu bar `Tabs` menu with `Lock this tab` / `Unlock tab` (`cm_ToggleLockTab`) and `Locked, but directory changes allowed` (`cm_SetTabOptionLockWithSubdirs`).
5. Ensure 100% i18n coverage (`tr()` + `scripts.sync_catalogs` + idiomatic translations).

### Non-Goals
- Do not change context menu shortcut visibility globally for unrelated menus (such as the file list context menu, which contains hardcoded shortcuts outside `HotkeyManager`).
- Do not invent new default shortcuts for unbound tab actions (`Rename Tab`, `Close Duplicate Tabs`, `Save Tabs to File`, etc.); simply display their shortcut whenever the user binds one.

### Anti-Goals
- No shortcut collisions (`Ctrl+K` is verified conflict-free across built-in commands).
- No broken global `⌘K` toggle when the top `Tabs` menu has never been opened.
- No global menu shortcut interception conflict from `WidgetShortcut` display actions in the popup context menu.

## Technical Constraints
- On macOS (`cocoa`), Qt sets `AA_DontShowShortcutsInContextMenus = True` by default; `QAction.setShortcutVisibleInContextMenu(True)` is required per action in the tab context menu so shortcuts appear.
- `HotkeyManager` normalizes `Cmd+` to `Ctrl+`, and `QKeySequence("Ctrl+K")` renders natively as `⌘K` on macOS.

## Approaches Considered & Chosen
- **Approach 1 (Chosen):** Explicitly call `action.setShortcutVisibleInContextMenu(True)` inside `FilePanel._show_tab_bar_context_menu`, wire all tab context menu actions, implement `cm_ToggleLockTab` (`Ctrl+K`) with dynamic next-state shortcut display, and synchronize the top `Tabs` menu. Surgical and avoids exposing stale hardcoded shortcuts in unrelated context menus.
- **Approach 2 (Not Chosen):** Clear `AA_DontShowShortcutsInContextMenus` globally in `main.py`. Rejected because unrelated menus (e.g., file panel context menu) use hardcoded shortcuts that do not track `HotkeyManager`.

## Key Decisions & Edge Cases
- **Command registration (`src/atbcmder/core/commands/window_commands.py`):** Register `cm_ToggleLockTab` (`['Ctrl+K']`), `cm_SetTabOptionNormal`, `cm_SetTabOptionLock`, `cm_SetTabOptionLockWithSubdirs`, `cm_SetTabOptionLockNoNavigation`.
- **Toggle behavior (`src/atbcmder/ui/main_window_panel_commands.py`):** `cmd_ToggleLockTab` sets `LOCK_DIRS_IN_NEW_TAB` if `tab.lock_mode == LOCK_NORMAL`, otherwise `LOCK_NORMAL` (unlocking `locked`, `locked_with_subdirs`, and `locked_no_nav`).
- **Context menu (`src/atbcmder/ui/file_panel.py`):**
  - `_apply_shortcut` queries `ctx`, `"Main"`, and `"FilePanel"`, sets `WidgetShortcut`, and calls `setShortcutVisibleInContextMenu(True)`.
  - Wire all previously unwired actions (`cm_OpenDirInNewTab`, `cm_RenameTab`, `cm_CloseDuplicateTabs`, `cm_SaveTabs`, `cm_LoadTabs`, `cm_ConfigFolderTabs`, `cm_ConfigFavoriteTabs`).
  - Dynamic lock hint: only when `has_tab` is True and the individual `cm_SetTabOption*` command has no explicit binding, show `cm_ToggleLockTab`'s shortcut on `Lock this tab` (when `current_lock == LOCK_NORMAL`) or `Unlock tab` (when `current_lock != LOCK_NORMAL`). When right-clicking empty tab bar space (`has_tab=False`), disabled lock items show no dynamic shortcut.
- **Top menu bar (`src/atbcmder/ui/main_window_menus.py`):** Add `self.act_toggle_lock_tab` (`cm_ToggleLockTab`) and `self.act_lock_tab_subdirs` (`cm_SetTabOptionLockWithSubdirs`, checkable), updated dynamically on `tabs_menu.aboutToShow`. `act_toggle_lock_tab` remains enabled at startup so `⌘K` works immediately before opening the menu.

## Left to Builder
- Complete implementation across the modules above, run `scripts.sync_catalogs` and translate new msgids, add automated tests covering context menu visibility, `⌘K` toggle semantics, overrides, and top menu bar sync, and verify on `offscreen`, `cocoa`, and `ruff`.
