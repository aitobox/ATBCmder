# Issue 41 Design Specification: Unify Toolbar Tooltips with Translucent Frosted Cards and Dynamic Fallback

## 1. Overview & Objective

Unify all toolbar buttons and actions in ATBCmder to use the modern, Apple HIG-compliant `InteractiveToolTip` (80% translucent frosted card with dual-platform shortcut badge, adaptive light/dark theme styling, and hover grace periods). 
Eliminate legacy standard Qt tooltips (solid white/yellow rectangle with black text) across the main toolbar and middle toolbar by:
1. Adding complete, structured `TooltipData` definitions for primary toolbar commands in `src/atbcmder/ui/tooltip_registry.py`.
2. Providing an automatic dynamic fallback mechanism in `tooltip_registry.py` and `MainWindow.populate_toolbar` for any unregistered or custom commands by querying `CommandRegistry` and `HotkeyManager`.
3. Explicitly suppressing native Qt tooltips by setting `action.setToolTip("")` and `widget.setToolTip("")` on all toolbar actions.
4. Ensuring full 31-language translation coverage via `scripts/glossary_data.py`.

---

## 2. Requirements & Acceptance Criteria

### 2.1 Scope & Functional Requirements
1. **Core Command Metadata Registration**:
   - Add explicit `TooltipData` in `src/atbcmder/ui/tooltip_registry.py`:
     - `cm_Exchange`: Exchange left and right panels (`⌘U / Ctrl+U`).
     - `cm_Refresh`: Refresh panel list and stats (`⌘R / Ctrl+R`).
     - `cm_FlatView`: Flat branch view (`⌘B / Ctrl+B`).
     - `cm_SyncDirs`: Synchronize directories (`⇧F12 / Shift+F12`).
     - `cm_TargetEqualSource`: Target equal to source (`=`).
     - `cm_ChangeDirToParent`: Parent directory (`⌫ / Backspace`).
     - `cm_RunTerm`: Open terminal (`⌘J / Ctrl+J`).
     - `cm_Copy`: Copy files (`F5`).
     - `cm_Move`: Move files (`F6`).
     - `cm_Delete`: Delete files (`F8`).
     - `cm_Rename`: Rename files (`⇧F6 / Shift+F6`).
     - `cm_MkDir`: Create directory (`F7`).
     - `cm_View`: View file (`F3`).
     - `cm_Edit`: Edit file (`F4`).
     - `cm_FileProperties`: File properties (`⌥↩ / Alt+Enter`).
   - Add aliases mapping to canonical definitions (e.g. `cm_SetFileProperties` -> `cm_FileProperties`, `cm_RenameOnly` -> `cm_Rename`, `mid_swap` -> `cm_Exchange`, `mid_equal` -> `cm_TargetEqualSource`).

2. **Dynamic Fallback Mechanism**:
   - In `get_tooltip_data(key: str, fallback: bool = True) -> Optional[TooltipData]`:
     - If key is not in static definitions or aliases, and `fallback=True`, check if `key` is registered in `CommandRegistry`.
     - If found in `CommandRegistry`, construct dynamic `TooltipData`:
       - `title`: `tr(info.description)` if non-empty, otherwise command ID.
       - `description`: `tr(info.description)`.
       - `shortcut`: Retrieve shortcut keys from `HotkeyManager().keys_for_command(key, info.hotkey_context or "Main")`. Format using dual-platform badge format (e.g. `⌘K / Ctrl+K`).
       - `doc_url`: `https://cmder.aitobox.com/docs`.
   - In `MainWindow.populate_toolbar`:
     - For every action and tool button, attach rich tooltip using `attach_rich_tooltip`.
     - Explicitly set `action.setToolTip("")` and `widget.setToolTip("")` to suppress native Qt tooltips.
     - For custom items with an explicit `tooltip` attribute but no `command_id`, construct a fallback `TooltipData(title=tr(item.tooltip), description="", shortcut="", doc_url="https://cmder.aitobox.com/docs")`.

3. **Visual & Styling Compliance**:
   - 80% opacity translucent frosted card styling:
     - Dark: `rgba(30, 30, 32, 0.80)`, border `rgba(255, 255, 255, 0.18)`
     - Light: `rgba(250, 250, 252, 0.80)`, border `rgba(0, 0, 0, 0.15)`
   - Dual-platform shortcut badges (`⌘U / Ctrl+U`, `F5`, `⌥↩ / Alt+Enter`).
   - 400ms hover delay, 250ms grace leave period, screen boundary auto-adjustment.

4. **Multi-language Support (i18n)**:
   - Synchronize glossary data across 31 languages in `scripts/glossary_data.py`.
   - Compile `.mo` catalogs.
   - Support dynamic language switching with `retranslate_ui()`.

### 2.2 Acceptance Criteria
- [ ] Hovering over `cm_Exchange` or any toolbar button displays the 80% translucent frosted `InteractiveToolTip`.
- [ ] No native Qt tooltips appear for any toolbar action or button.
- [ ] Dynamic fallback generates rich cards with description and shortcut badges for unlisted commands.
- [ ] Adaptive light and dark styling adheres to 80% opacity specification.
- [ ] Multilingual translation dynamically updates upon language switch.
- [ ] All unit and regression tests pass cleanly.

---

## 3. Architecture & Technical Design

### 3.1 Registry & Fallback Architecture
```
Toolbar Item Hover Event
         │
         ▼
  attach_rich_tooltip(widget, key_or_data)
         │
         ▼
  get_tooltip_data(key, fallback=True)
         ├── 1. Static TOOLTIP_DEFINITIONS (explicit metadata)
         ├── 2. Command Aliases (e.g. mid_swap -> cm_Exchange)
         └── 3. Dynamic Fallback:
                 - CommandRegistry.get_info(key)
                 - HotkeyManager.keys_for_command(key)
                 - format_dual_badge_shortcut(...)
```

### 3.2 Native Tooltip Suppression
- When building `QAction` in `_create_toolbar_action`: set `action.setToolTip("")`.
- When populating toolbar in `populate_toolbar`: set `action.setToolTip("")` and `widget.setToolTip("")`.
- In `RichToolTipManager.eventFilter`: intercept `QEvent.Type.ToolTip` and call `QToolTip.hideText()` and accept event if target has `_rich_tooltip_data`.

---

## 4. Test Strategy

1. `tests/test_toolbars_rich_tooltip.py`:
   - Test `cm_Exchange`, `cm_Refresh`, `cm_FlatView`, `cm_TargetEqualSource`, `cm_SyncDirs` rich tooltips attached.
   - Test dynamic fallback on unregistered commands.
   - Test that `action.toolTip()` and `widget.toolTip()` are empty strings to confirm suppression of native tooltips.
2. `tests/test_tooltip_registry.py`:
   - Test `get_tooltip_data` for all registered commands.
   - Test dynamic fallback retrieval from `CommandRegistry`.
3. `tests/test_tooltip_i18n.py`:
   - Test translation consistency across `zh_CN`, `zh_TW`, `de`, `ja`, etc.
