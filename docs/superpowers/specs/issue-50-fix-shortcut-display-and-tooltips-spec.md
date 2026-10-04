# Design Specification: Fix Missing Menu Shortcuts and Mismatched Toolbar Tooltips

- **Issue**: [#50](https://github.com/aitobox/ATBCmder/issues/50)
- **Status**: Draft / In-Progress
- **Author**: Antigravity Agent
- **Target Branch**: `agent/issue-50-fix-shortcut-display-and-tooltips`

---

## 1. Problem Statement & Motivation

Users reported two related UX defects regarding keyboard shortcuts in ATBCmder:
1. **Menu Item Shortcut Omissions**:
   - In Menu **Show (显示) -> Flat view (平铺视图)**, no shortcut label is displayed on the right, even though `Ctrl+B` is assigned to `cm_FlatView`.
   - In Menu **Show (显示) -> Horizontal File Panels (水平双面板模式)**, no shortcut is displayed on the right, even though `Ctrl+Shift+H` is assigned to `cm_HorizontalFilePanels`.
   - In Menu **Mark (标记)**, commands like **Invert selection (反选)** (`*`), **Mark group (选择组)** (`+`), **Unmark group (取消选择组)** (`-`), and **Same extension (选择相同扩展名)** (`Shift++`) do not display their shortcuts.
   - In Menu **Favorites (收藏夹) -> Save current tabs (将当前所有标签页保存为新收藏组)**, no shortcut is displayed.

2. **Toolbar Tooltip Shortcut Mismatches**:
   - On the main toolbar, tooltips for view switching and navigation commands display incorrect, fabricated shortcuts:
     - `cm_BriefView` ("简要列表"): Tooltip shows `⌘1 / Ctrl+1`, but the real registered hotkey is `Ctrl+F1` (`⌘F1 / Ctrl+F1`).
     - `cm_ColumnsView` ("详细信息"): Tooltip shows `⌘2 / Ctrl+2`, but the real registered hotkey is `Ctrl+F2` (`⌘F2 / Ctrl+F2`).
     - `cm_ThumbnailsView` ("缩略图视图"): Tooltip shows `⌘3 / Ctrl+3`, but the real registered hotkey is `Ctrl+Shift+F1` (`⇧⌘F1 / Ctrl+Shift+F1`).
     - `cm_ChangeDirToHome` ("主目录"): Tooltip shows `⌘~ / Ctrl+Home`, but the real registered hotkey is `Ctrl+Shift+Home` (`⇧⌘Home / Ctrl+Shift+Home`).
     - `cm_TargetEqualSource` ("目标 = 源"): Tooltip shows `=`, but the real registered hotkey is `Ctrl+Left` (`⌘← / Ctrl+Left`).
     - `cm_FlatView` ("平铺视图"): Tooltip shows `Ctrl+B` without Mac symbol formatting (`⌘B / Ctrl+B`).

---

## 2. Root Cause Analysis

### A. Menu Item Shortcut Omission Root Causes
1. **Overly Broad Shortcut Clearing in `_sync_menu_shortcuts`**:
   In `MainWindow._sync_menu_shortcuts()`:
   ```python
   first_action.setShortcuts(qkeys)
   for action in valid_actions[1:]:
       action.setShortcuts([])
   ```
   `_cmd_actions[cmd]` stores all actions associated with `cmd`. For commands that appear in multiple menus (e.g. `cm_FlatView` in both `commands_menu` and `show_menu`, or `cm_SaveFavoriteTabs` in both `tabs_menu` and `_fav_menu`), the second menu's action was stripped of its shortcut.
2. **Alias Overwrite with Empty Keys**:
   `act_horiz` was registered under both `cm_HorizontalFilePanels` and `cm_HorizontalPanels`. `cm_HorizontalFilePanels` had `Ctrl+Shift+H`, but `cm_HorizontalPanels` had no shortcuts in `HotkeyManager`. When `_sync_menu_shortcuts` processed `cm_HorizontalPanels`, it overwrote `act_horiz.setShortcuts([])`.
3. **Flawed Key Normalization for Numpad Keys**:
   In `HotkeyManager._normalize_key`:
   ```python
   key.replace("Num+", "")
   ```
   This stripped `"Num+"` entirely, producing empty string for `"Num+"` and invalid `"Shift+"` for `"Shift+Num+"`. Furthermore, `"Num*"` and `"Num-"` were unhandled, resulting in string literals that `QKeySequence` could not parse, preventing shortcuts from being displayed in the `Mark` menu.

### B. Toolbar Tooltip Shortcut Mismatch Root Causes
1. **Hardcoded Inaccurate Definitions in `tooltip_registry._build_definitions()`**:
   Static entries in `_build_definitions()` were written with assumed hotkeys (`⌘1 / Ctrl+1`, etc.) rather than referencing actual definitions in `view_commands.py` (`Ctrl+F1`, `Ctrl+F2`, `Ctrl+Shift+F1`).
2. **Lack of Dynamic Synchronization with `HotkeyManager`**:
   `get_tooltip_data()` immediately returned the static `TooltipData` if found, ignoring any real or user-configured shortcuts in `HotkeyManager`.

---

## 3. Technical Design & Architecture

### 3.1 Numpad Key Normalization (`src/atbcmder/core/hotkeys.py`)
Update `HotkeyManager._normalize_key`:
- Map `Num+` to `+`
- Map `Num-` to `-`
- Map `Num*` to `*`
- Map `Num/` to `/`
This ensures `Num+` -> `+`, `Shift+Num+` -> `Shift++`, `Num-` -> `-`, and `Num*` -> `*`. Both `QKeySequence` parsing and key event resolution match Qt's numeric keypad events.

### 3.2 Menu Shortcut Synchronization (`src/atbcmder/ui/main_window.py`)
1. In `MainWindow._sync_menu_shortcuts()`:
   - Identify toolbar actions using `action.property("is_toolbar_action")`.
   - Set `action.setShortcuts([])` only on toolbar actions (toolbar actions use rich tooltip cards, not native menu shortcuts).
   - Set `action.setShortcuts(qkeys)` on **all** non-toolbar menu actions when `qkeys` is non-empty.
   - Never wipe an existing shortcut on a menu action if an alias yields an empty `qkeys`.
2. In `CMD_ALIASES`:
   - Add `"cm_HorizontalPanels": "cm_HorizontalFilePanels"`
   - Add `"cm_FileProperties": "cm_SetFileProperties"`
   - Add `"cm_Rename": "cm_RenameOnly"`
   - Add `"cm_CheckForUpdate": "cm_CheckForUpdates"`

### 3.3 Accurate Tooltip Definitions & Live Fallback (`src/atbcmder/ui/tooltip_registry.py`)
1. Correct static definitions in `_build_definitions()`:
   - `cm_BriefView`: `shortcut="⌘F1 / Ctrl+F1"`
   - `cm_ColumnsView`: `shortcut="⌘F2 / Ctrl+F2"`
   - `cm_ThumbnailsView`: `shortcut="⇧⌘F1 / Ctrl+Shift+F1"`
   - `cm_FlatView`: `shortcut="⌘B / Ctrl+B"`
   - `cm_ChangeDirToHome`: `shortcut="⇧⌘Home / Ctrl+Shift+Home"`
   - `cm_TargetEqualSource`: `shortcut="⌘← / Ctrl+Left"`
   - `cm_CompareDirs`: `shortcut=""`
   - `cm_Rename`: `shortcut="F2 / Shift+F6"`
2. Update `ALIASES`:
   - Include bidirectional / missing aliases (`cm_FileProperties` <-> `cm_SetFileProperties`, `cm_Rename` <-> `cm_RenameOnly`, `cm_CompareDirs` <-> `cm_CompareDirectories`).
3. Enhance `get_tooltip_data()`:
   - For any `cm_*` command, query `HotkeyManager` for the active shortcut context.
   - If a key sequence exists, format it with `format_badge_shortcut(keys[0])`.
   - Combine with `title` and `description` to dynamically return a `TooltipData` whose shortcut badge always reflects reality.

---

## 4. Implementation Task Checklist

- [ ] Task 1: Fix `HotkeyManager._normalize_key` for numpad symbols (`+`, `-`, `*`, `/`).
- [ ] Task 2: Standardize `CMD_ALIASES` in `main_window.py` and prevent empty alias overwriting.
- [ ] Task 3: Update `MainWindow._sync_menu_shortcuts` to assign shortcuts to all valid menu actions while clearing toolbar actions.
- [ ] Task 4: Fix static tooltip definitions in `tooltip_registry._build_definitions()` for view and navigation commands.
- [ ] Task 5: Enhance `get_tooltip_data()` to dynamically query `HotkeyManager` for active command shortcuts.
- [ ] Task 6: Add comprehensive unit tests in `tests/test_menu_shortcuts.py` and update `tests/test_tooltip_registry.py`.
- [ ] Task 7: Run full automated test suite to ensure zero regressions.
- [ ] Task 8: Conduct `grill-me` audit and stress-testing.
