# Implementation Plan: Issue #105 — Editor Toolbar Icon+Tooltip Layout

**Spec:** `docs/superpowers/specs/issue-105-editor-toolbar-icons-spec.md`  
**Branch:** `agent/issue-105-editor-toolbar-icons`  

---

## Task 1: Write Tests First (TDD Red Phase)

**File:** `tests/test_editor_toolbar_icons.py`

Write a new dedicated test file covering all acceptance criteria:
1. `test_editor_toolbar_icon_size_and_actions`:
   - Checks `win.toolbar.iconSize() == QSize(20, 20)`.
   - Checks that 12 toolbar actions exist and each action has an icon (`not action.icon().isNull()`).
   - Checks that toolbar action text does NOT contain `&` characters.
2. `test_editor_toolbar_tooltips_enhanced`:
   - Checks tooltips for actions include enhanced shortcut formatting (e.g. `⌘S` / `Ctrl+S`).
3. `test_editor_toolbar_actions_trigger_handlers`:
   - Checks triggering toolbar actions (Save, Undo, Redo, Find, Replace, Zoom In/Out/Reset) triggers underlying editor behaviors.
4. `test_editor_toolbar_checkable_actions_sync`:
   - Checks toggling Word Wrap and Line Numbers synchronizes both menu action and toolbar action check states.
5. `test_editor_toolbar_retranslate_ui`:
   - Checks language change via `retranslate_ui()` updates toolbar action texts and tooltips.

**Run command:** `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_editor_toolbar_icons.py -v`  
**Expected:** Tests FAIL initially because the toolbar has not yet been upgraded with icons or dedicated actions.

---

## Task 2: Create Missing SVG Icons

**Files:**
- `src/atbcmder/resources/icons/lucide/editor-replace.svg`
- `src/atbcmder/resources/icons/lucide/editor-zoom-reset.svg`
- `src/atbcmder/resources/icons/monochrome/editor-replace.svg`
- `src/atbcmder/resources/icons/monochrome/editor-zoom-reset.svg`

Create squircle SVG icons following project styling:
- `editor-replace.svg`: blue-purple gradient background (`#6366F1` to `#4F46E5`), crisp white Lucide replace glyph.
- `editor-zoom-reset.svg`: neutral grey gradient background (`#8E8E93` to `#636366`), crisp white magnifying glass with reset loop glyph.
- Monochrome variants with `stroke="currentColor"`.

**Verification:** Test icon loading via `get_app_icon_by_name`.

---

## Task 3: Implement Editor Toolbar & Retranslate in `EditorWindow`

**File:** `src/atbcmder/ui/editor/window.py`

1. Imports:
   - Import `get_app_icon_by_name` from `..utils`.
   - Import `enhance_tooltip_with_dual_shortcuts` from `...utils.shortcut_formatter`.
2. Update `_build_toolbar()`:
   - Set icon size: `self.toolbar.setIconSize(QSize(20, 20))`.
   - Build dedicated toolbar actions:
     - `self._tb_action_save`
     - `self._tb_action_save_as`
     - `self._tb_action_reload`
     - `self._tb_action_undo`
     - `self._tb_action_redo`
     - `self._tb_action_find`
     - `self._tb_action_replace`
     - `self._tb_action_wrap`
     - `self._tb_action_line_nums`
     - `self._tb_action_zoom_in`
     - `self._tb_action_zoom_out`
     - `self._tb_action_zoom_reset`
   - Set labels, icons, tooltips, checkable states, and connections.
   - Insert logical separators between groups.
3. Update `toggle_word_wrap` and `toggle_line_numbers`:
   - Keep `_tb_action_wrap` and `_tb_action_line_nums` checked state in sync.
4. Update `retranslate_ui()`:
   - Update texts, icons, and tooltips for all toolbar actions during language switch.

---

## Task 4: Run Tests & Verification (TDD Green Phase)

1. Run `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_editor_toolbar_icons.py -v`.
2. Run existing editor tests:
   `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_editor_window.py tests/test_i18n_editor_viewer.py -v`.
3. Run full test suite:
   `PYTHONPATH=src conda run -n ATBCmder pytest tests/`.
4. Transition state to `reviewing` and invoke `atb-github-code-reviewer`.
