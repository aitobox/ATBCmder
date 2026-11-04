# Spec: Issue #105 — Editor Toolbar: Replace Text-Only Buttons with Icon+Tooltip Layout

**Date:** 2026-11-04  
**Branch:** `agent/issue-105-editor-toolbar-icons`  
**Issue:** [#105](https://github.com/aitobox/ATBCmder/issues/105)  

---

## 1. Problem Statement

In `EditorWindow` (`src/atbcmder/ui/editor/window.py`), `_build_toolbar()` adds the existing icon-less menu actions (`self._action_save`, `self._action_save_as`, `self._action_undo`, etc.) directly to the toolbar. As a result:
- Every toolbar action button displays raw menu-ampersand text (e.g. `&Save`, `&Undo`) instead of a recognizable icon.
- No tooltips with keyboard shortcuts are provided on hover.
- The appearance conflicts with the macOS Apple Human Interface Guidelines (HIG) and is inconsistent with the Universal Viewer (`UniversalViewerDialog`), which uses a unified 20×20 squircle icon layout with dual-shortcut tooltips and clean labels.

---

## 2. Goal

Adopt the Universal Viewer toolbar design pattern for the Text Editor toolbar:
1. **Squircle SVG Icons**: Each button displays a dedicated 20×20 vector icon matching the viewer's visual identity.
2. **Short Label Text & Tooltips**: Provide clean label text (e.g. `Save (⌘S)` / `Save (Ctrl+S)`) and rich tooltips enhanced via `enhance_tooltip_with_dual_shortcuts()`.
3. **Dedicated Toolbar Actions**: Create toolbar-specific `QAction` instances connected to the existing editor methods, avoiding shortcut collision warnings with menu items while keeping check states (`Word Wrap`, `Line Numbers`) synchronized.
4. **Missing Icons**: Create new vector squircle SVG icons (`editor-replace` and `editor-zoom-reset`) in both `lucide/` and `monochrome/` resource directories.
5. **Full Internationalization (i18n)**: All toolbar labels and tooltips are refreshed during `retranslate_ui()` dynamically.

---

## 3. Architecture & Design

### 3.1 Toolbar Action Mapping

| Action | Icon Name | Menu Action | Toolbar Label (macOS / Win-Linux) | Tooltip Description | Trigger Handler |
|---|---|---|---|---|---|
| **Save** | `document-save` | `_action_save` | `Save (⌘S)` / `Save (Ctrl+S)` | `Save file (Ctrl+S)` | `self.save_file()` |
| **Save As** | `document-save-as` | `_action_save_as` | `Save As (⇧⌘S)` / `Save As (Ctrl+Shift+S)` | `Save file as (Ctrl+Shift+S)` | `self.save_file_as` |
| **Reload** | `view-refresh` | `_action_reload` | `Reload (⌘R)` / `Reload (Ctrl+R)` | `Reload / revert from disk (Ctrl+R)` | `lambda: self.reload_file()` |
| **Undo** | `edit-undo` | `_action_undo` | `Undo (⌘Z)` / `Undo (Ctrl+Z)` | `Undo last edit (Ctrl+Z)` | `self.code_editor.undo` |
| **Redo** | `edit-redo` | `_action_redo` | `Redo (⇧⌘Z)` / `Redo (Ctrl+Y)` | `Redo last edit (Ctrl+Y)` | `self.code_editor.redo` |
| **Find** | `edit-find` | `_action_find` | `Find (⌘F)` / `Find (Ctrl+F)` | `Find text (Ctrl+F)` | `self.show_find` |
| **Replace** | `editor-replace` | `_action_replace` | `Replace (⌥⌘F)` / `Replace (Ctrl+H)` | `Find and replace text (Ctrl+H)` | `self.show_replace` |
| **Word Wrap** | `viewer-wrap` | `_action_wrap` | `Wrap (⌥W)` / `Wrap (Alt+W)` | `Toggle Word Wrap (Alt+W)` | `self.toggle_word_wrap` |
| **Line Numbers** | `viewer-linenums` | `_action_line_nums` | `Line Numbers (⌥L)` / `Line Numbers (Alt+L)` | `Toggle Line Numbers (Alt+L)` | `self.toggle_line_numbers` |
| **Zoom In** | `viewer-zoom-in` | `_action_zoom_in` | `Zoom In (⌘+)` / `Zoom In (Ctrl++)` | `Increase font size (Ctrl++)` | `self.zoom_in` |
| **Zoom Out** | `viewer-zoom-out` | `_action_zoom_out` | `Zoom Out (⌘-)` / `Zoom Out (Ctrl+-)` | `Decrease font size (Ctrl+-)` | `self.zoom_out` |
| **Reset Zoom** | `editor-zoom-reset` | `_action_zoom_reset` | `Reset Zoom (⌘0)` / `Reset Zoom (Ctrl+0)` | `Reset font size to default (Ctrl+0)` | `self.zoom_reset` |

### 3.2 Separators & Grouping

Toolbar items are logically partitioned with separators:
1. `[Save, Save As, Reload]`
2. `[Undo, Redo]`
3. `[Find, Replace]`
4. `[Word Wrap, Line Numbers]`
5. `[Zoom In, Zoom Out, Reset Zoom]`

### 3.3 New SVG Vector Icons

1. `src/atbcmder/resources/icons/lucide/editor-replace.svg`:
   - 24×24 viewBox, squircle background with blue-purple linear gradient (`#6366F1` to `#4F46E5`).
   - White Lucide replace glyph (`stroke="#FFFFFF"`, width 2.2, round cap/join).
2. `src/atbcmder/resources/icons/lucide/editor-zoom-reset.svg`:
   - 24×24 viewBox, squircle background with neutral grey linear gradient (`#8E8E93` to `#636366`).
   - White magnifying glass with reset loop glyph.
3. `src/atbcmder/resources/icons/monochrome/editor-replace.svg`:
   - Monochrome variant, `stroke="currentColor"`, width 1.7.
4. `src/atbcmder/resources/icons/monochrome/editor-zoom-reset.svg`:
   - Monochrome variant, `stroke="currentColor"`, width 1.7.

### 3.4 State Synchronization & Shortcut Safety

- **No Shortcut Duplication**: Menu items retain their native `setShortcut(...)` assignments. Dedicated toolbar `QAction` objects do NOT set `setShortcut()` to prevent ambiguous shortcut conflicts in Qt.
- **Check State Sync**: When `toggle_word_wrap()` or `toggle_line_numbers()` is triggered (from either menu or toolbar), both `_action_wrap` and `_tb_action_wrap`, and `_action_line_nums` and `_tb_action_line_nums` are updated simultaneously.
- **Dynamic Translation**: `EditorWindow.retranslate_ui()` updates all toolbar action texts, icons, and tooltips alongside the existing menu and status bar updates.

---

## 4. Edge Cases & Risk Analysis

1. **Missing or Corrupted Icon Cache**:
   `get_app_icon_by_name()` falls back to `get_action_icon()`, ensuring no runtime crash occurs even if an SVG is missing.
2. **Non-Darwin Platforms**:
   Labels and tooltips branch cleanly using `sys.platform == "darwin"` to display `⌘` vs `Ctrl`, `⌥` vs `Alt`, and `⇧` vs `Shift`.
3. **Theme & Palette Change**:
   Icons are loaded via `get_app_icon_by_name(..., 20)` which respects dark/light theme switching.

---

## 5. Acceptance Criteria Verification

- [x] All 12 toolbar actions display icons with size 20×20.
- [x] No ampersands appear on toolbar buttons.
- [x] Dual-shortcut tooltips display correctly when hovering over each button.
- [x] Toggling Word Wrap or Line Numbers keeps both menu item and toolbar button checked state in sync.
- [x] Switching language via `retranslate_ui()` re-translates all toolbar buttons and tooltips.
- [x] Full test suite passes without regressions.
