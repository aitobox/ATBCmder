# Tab Context Menu Shortcuts & Command+K Lock/Unlock Tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show native menu-bar-style keyboard shortcuts on the tab bar context menu and add `Command+K` (`Ctrl+K`) default shortcut support to lock/unlock the current tab.

**Architecture:** Register `cm_ToggleLockTab` (`Ctrl+K`) and `cm_SetTabOption*` commands in `window_commands.py` + `HotkeysPage`, implement `MainWindow.cmd_ToggleLockTab()` for two-state toggling, enable `setShortcutVisibleInContextMenu(True)` and complete command wiring in `FilePanel._show_tab_bar_context_menu`, and mirror lock actions in the top `Tabs` menu.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest, ruff, gettext (`scripts.sync_catalogs`).

**Spec:** [2026-11-22-tab-context-menu-shortcuts-design.md](../specs/2026-11-22-tab-context-menu-shortcuts-design.md)

## Global Constraints
- Shortcuts in `FilePanel._show_tab_bar_context_menu` must use `Qt.ShortcutContext.WidgetShortcut` and `setShortcutVisibleInContextMenu(True)` so they render on macOS (`AA_DontShowShortcutsInContextMenus=True`) without hijacking global menu bar shortcuts.
- `Ctrl+K` is stored in `CommandRegistry` / `HotkeyManager` (`⌘K` rendered natively on macOS) and has no duplicate or conflicting default bindings.
- All new UI strings must use `tr()` and be synced via `scripts.sync_catalogs`.
- CI lint gate (`ruff check src`) must pass cleanly.

## Review Focus
- **macOS `AA_DontShowShortcutsInContextMenus=True`:** Explicit test verifying `isShortcutVisibleInContextMenu()` is `True` even when `QApplication` sets `AA_DontShowShortcutsInContextMenus=True`.
- **Right-click on empty tab bar space (`has_tab=False`):** Lock items are disabled and must NOT show the dynamic `cm_ToggleLockTab` shortcut.
- **Explicit user override vs. dynamic `cm_ToggleLockTab` fallback:** Binding a key to `cm_SetTabOptionLock` or `cm_SetTabOptionNormal` must display on that item instead of `cm_ToggleLockTab`.
- **Unlocking from non-default lock modes (`locked_with_subdirs`, `locked_no_nav`):** `cmd_ToggleLockTab` must unlock back to `normal`, and context menu must place `⌘K` on `Unlock tab`.
- **Repeated `⌘K` without opening top `Tabs` menu:** `act_toggle_lock_tab` stays wired to `cmd_ToggleLockTab` so consecutive presses lock then unlock immediately after startup.

---

## Tasks

- [x] **Task 1: Persist Design Doc & Implementation Plan**
  - Create `docs/superpowers/specs/2026-11-22-tab-context-menu-shortcuts-design.md` and `docs/superpowers/plans/2026-11-22-tab-context-menu-shortcuts.md`.

- [x] **Task 2: Register Commands & Implement `cmd_ToggleLockTab`**
  - Files: `src/atbcmder/core/commands/window_commands.py`, `src/atbcmder/ui/main_window_panel_commands.py`, `src/atbcmder/ui/options/page_hotkeys.py`.
  - Add `cm_ToggleLockTab` (`['Ctrl+K']`) and `cm_SetTabOptionNormal` / `cm_SetTabOptionLock` / `cm_SetTabOptionLockWithSubdirs` / `cm_SetTabOptionLockNoNavigation` to `_COMMANDS`.
  - Implement `PanelCommandsMixin.cmd_ToggleLockTab()`.
  - Add descriptions in `HotkeysPage` `_DESC`.

- [x] **Task 3: Fix Context Menu Shortcut Visibility, Wire Remaining Actions & Dynamic `⌘K`**
  - Files: `src/atbcmder/ui/file_panel.py`.
  - Update `_apply_shortcut` to query `"FilePanel"` fallback too, call `action.setShortcutVisibleInContextMenu(True)`, and return `bool`.
  - Wire `_apply_shortcut` to `cm_OpenDirInNewTab`, `cm_RenameTab`, `cm_CloseDuplicateTabs`, `cm_SaveTabs`, `cm_LoadTabs`, `cm_ConfigFolderTabs`, `cm_ConfigFavoriteTabs`.
  - Show `cm_ToggleLockTab` shortcut dynamically on `Lock this tab` (when `current_lock == LOCK_NORMAL` and `has_tab`) or `Unlock tab` (when `current_lock != LOCK_NORMAL` and `has_tab`) unless explicit `cm_SetTabOption*` shortcut is bound.

- [x] **Task 4: Sync Top Menu Bar `Tabs` Menu**
  - Files: `src/atbcmder/ui/main_window_menus.py`.
  - Add `self.act_toggle_lock_tab` (`cm_ToggleLockTab`) and `self.act_lock_tab_subdirs` (`cm_SetTabOptionLockWithSubdirs`, checkable) to `Tabs` menu and update via `tabs_menu.aboutToShow` -> `_update_tabs_menu_state`.

- [x] **Task 5: Sync i18n Catalogs & Idiomatic Translations**
  - Run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`.
  - Populate translations for new msgids across catalogs (`zh_CN`, `zh_TW`, `ja`, `ko`, `de`, `fr`, `es`, `ru`) and re-run `scripts.sync_catalogs` to compile `.mo` files.

- [x] **Task 6: Unit Tests & Full Verification**
  - Add unit tests covering registry, `cmd_ToggleLockTab`, context menu shortcut visibility (`AA_DontShowShortcutsInContextMenus=True`), dynamic `⌘K`, custom overrides, empty tab bar click, and top `Tabs` menu sync.
  - Run targeted pytest suite, `ruff check src`, real `cocoa` platform check, and full `pytest tests/ -q`.
