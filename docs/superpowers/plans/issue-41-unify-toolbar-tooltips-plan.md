# Issue 41 Implementation Plan: Unify Toolbar Tooltips with Translucent Frosted Cards and Dynamic Fallback

## Plan Overview
Upgrade all toolbar buttons and actions to display Apple HIG-compliant `InteractiveToolTip` (80% translucent frosted card with dual-platform shortcut badges), add rich command definitions in `tooltip_registry.py`, implement dynamic fallback generation from `CommandRegistry` + `HotkeyManager`, and suppress native Qt tooltips across all toolbar items.

---

## Step 1: Core Command Definitions & Aliases in `tooltip_registry.py` [x]
File: `src/atbcmder/ui/tooltip_registry.py`
- [x] Add explicit entries to `_build_definitions()`:
  - `cm_Exchange`: "Exchange Panels", "Swap directories, tabs, and selection state between left and right panels.", "⌘U / Ctrl+U"
  - `cm_Refresh`: "Refresh Panel", "Reload current directory listing, file sizes, and storage information.", "⌘R / Ctrl+R"
  - `cm_FlatView`: "Flat View", "Display all files from the current folder and its subfolders in a single flat list.", "⌘B / Ctrl+B"
  - `cm_SyncDirs`: "Synchronize Directories", "Compare and synchronize files and subdirectories between left and right panels.", "⇧F12 / Shift+F12"
  - `cm_TargetEqualSource`: "Target Equal Source", "Synchronize the opposite panel directory to match the current active panel.", "="
  - `cm_RunTerm`: "Open Terminal", "Open system terminal emulator at current directory path.", "⌘J / Ctrl+J"
  - `cm_Copy`: "Copy Files", "Copy selected files and folders to destination panel.", "F5"
  - `cm_Move`: "Move Files", "Move selected files and folders to destination panel.", "F6"
  - `cm_Delete`: "Delete Files", "Delete selected files and folders.", "F8"
  - `cm_Rename`: "Rename File", "Rename selected file or folder in place.", "⇧F6 / Shift+F6"
  - `cm_MkDir`: "Create Directory", "Create a new directory at the current path.", "F7"
  - `cm_View`: "View File", "Open selected file in viewer.", "F3"
  - `cm_Edit`: "Edit File", "Open selected file in editor.", "F4"
  - `cm_FileProperties`: "File Properties", "Show detailed file attributes and permissions.", "⌥↩ / Alt+Enter"
- [x] Add alias resolution in `get_tooltip_data(key: str, fallback: bool = True)`:
  - `cm_FileSearch` -> `cm_Search`
  - `cm_SetFileProperties` -> `cm_FileProperties`
  - `cm_RenameOnly` -> `cm_Rename`
  - `mid_swap` -> `cm_Exchange`
  - `mid_equal` -> `cm_TargetEqualSource`

---

## Step 2: Dynamic Fallback Mechanism in `tooltip_registry.py` [x]
File: `src/atbcmder/ui/tooltip_registry.py`
- [x] In `get_tooltip_data(key: str, fallback: bool = True) -> Optional[TooltipData]`:
  - When `key` is not found in definitions or aliases, and `fallback` is True:
    - Attempt lookup via `atbcmder.core.cmd_registry.get_registry().get_info(key)`.
    - If found:
      - Title: `tr(info.description)` if present, else `key`.
      - Description: `tr(info.description)` if present, else "".
      - Shortcut: query `HotkeyManager().keys_for_command(key, info.hotkey_context or "Main")`. If shortcuts exist, format using dual-platform badge notation (e.g. `⌘K / Ctrl+K`).
      - Return `TooltipData(title, description, shortcut, doc_url="https://cmder.aitobox.com/docs")`.

---

## Step 3: Main Toolbar Tooltip Binding & Suppression in `main_window.py` [x]
File: `src/atbcmder/ui/main_window.py`
- [x] In `_create_toolbar_action`:
  - Set `action.setToolTip("")` (prevent native Qt tooltip from ever being initialized).
- [x] In `populate_toolbar`:
  - For regular actions:
    - `action.setToolTip("")`
    - `tb_widget = self.main_toolbar.widgetForAction(action)`
    - `if tb_widget: tb_widget.setToolTip("")`
    - Attach rich tooltip via `attach_rich_tooltip(tb_widget, cid)` (or custom data if `item.tooltip` is present).
  - For menu buttons:
    - `btn.setToolTip("")`
    - Attach rich tooltip via `attach_rich_tooltip(btn, cid)` (or custom data if `item.tooltip` is present).

---

## Step 4: Visual Polish & Native Tooltip Suppression in `rich_tooltip.py` [x]
File: `src/atbcmder/ui/rich_tooltip.py`
- [x] Ensure `attach_rich_tooltip` explicitly clears `target.setToolTip("")` and associated action tooltip.
- [x] Verify `InteractiveToolTip` colors and opacity match Apple HIG (80% frosted background).
- [x] Suppress native `QEvent.Type.ToolTip` in `RichToolTipManager.eventFilter`.

---

## Step 5: Unit & Integration Tests [x]
File: `tests/test_toolbars_rich_tooltip.py` and `tests/test_tooltip_registry.py`
- [x] Verify rich tooltips are attached to `cm_Exchange`, `cm_Refresh`, `cm_FlatView`, `cm_SyncDirs`, `cm_TargetEqualSource`.
- [x] Verify `action.toolTip() == ""` and `widget.toolTip() == ""` on all toolbar items.
- [x] Verify dynamic fallback generates rich tooltip for unregistered custom command registered in `CommandRegistry`.
- [x] Verify bilingual translation updates upon language switch.

---

## Step 6: i18n Glossary, Extraction, and Catalog Compilation [x]
- [x] Add new translations to `scripts/glossary_data.py`.
- [x] Run `extract_strings` and verify 0 warnings.
- [x] Run `sync_all_translations` across all 31 languages.
- [x] Run `compile_mo.py`.

---

## Step 7: Verification & Audit [x]
- [x] Run targeted pytest suite.
- [x] Run full regression test suite (2372 passed, 0 failures).
- [x] Perform code review and audit.
