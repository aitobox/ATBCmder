# Implementation Plan: Issue #32 — Auto-deduplicate Hotkey Settings in Options, Registry, and XML Storage

## Phase 1: Test-Driven Development (TDD) Test Suite
- **File**: `tests/test_hotkey_deduplication.py`
- **Actions**:
  1. Test CommandRegistry deduplication:
     - Register command with redundant duplicate shortcuts (e.g. `['Ctrl+T', 'Cmd+T']`, `['Ctrl+C', 'Meta+C', 'Cmd+C']`).
     - Verify `info.default_shortcuts` contains only unique normalized shortcuts preserving order (`['Ctrl+T']`, `['Ctrl+C', 'Meta+C']`).
     - Verify `get_command_by_shortcut` works accurately.
     - Verify `register_command` alias works.
  2. Test HotkeyManager XML deduplication and no-op purge:
     - Load XML with duplicate `<shortcut>` nodes under the same context (e.g. earlier `key="Ctrl+T" command="cm_Old"`, later `key="Cmd+T" command="cm_NewTab"`).
     - Verify `command_for_key("Ctrl+T", "Main") == "cm_NewTab"`.
     - Save user hotkeys when override matches default registry shortcut (no-op override). Verify that the saved XML does NOT include redundant no-op `<shortcut>` tags.
     - Verify XML output is sorted by context and key.
  3. Test HotkeysPage UI deduplication:
     - Verify `cmd_to_keys` maps distinct primary and secondary shortcuts.
     - Verify setting duplicate primary and secondary in edit dialog normalizes and deduplicates.
- **Verification Command**:
  `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_hotkey_deduplication.py -v`
  *(Must fail initially on un-implemented features / Red state)*

---

## Phase 2: Implement CommandRegistry Deduplication & Aliases
- **File**: `src/atbcmder/core/cmd_registry.py`
- **Actions**:
  1. Implement `_normalize_and_deduplicate_shortcuts(shortcuts: list[str] | str | None) -> list[str]`:
     - Normalizes keys via `HotkeyManager._normalize_key`.
     - Preserves insertion order while filtering out normalized duplicates (case-insensitive).
  2. Update `register()` and `register_stub()`:
     - Apply `_normalize_and_deduplicate_shortcuts`.
  3. Update `register_info()`:
     - Apply `_normalize_and_deduplicate_shortcuts` to `info.default_shortcuts`.
  4. Add `register_command = register` alias.

---

## Phase 3: Core Commands Cleanup
- **Files**:
  - `src/atbcmder/core/commands/window_commands.py`:
    - `cm_NewTab`: `['Ctrl+T']` (instead of `['Ctrl+T', 'Cmd+T']`)
    - `cm_CloseTab`: `['Ctrl+W']` (instead of `['Ctrl+W', 'Cmd+W']`)
- **Verification**:
  - Verify all 436 registered commands in registry have zero duplicates.

---

## Phase 4: Implement HotkeyManager Persistence Sanitization
- **File**: `src/atbcmder/core/hotkeys.py`
- **Actions**:
  1. In `load_user_hotkeys()`:
     - Ensure normalized keys are used as dictionary keys so duplicate keys under the same context overwrite cleanly.
     - Tolerate multiple `<context>` nodes with the same name.
  2. In `save_user_hotkeys()`:
     - Inspect defaults from `CommandRegistry`.
     - Purge no-op overrides (where user override command equals default command for that key).
     - Purge redundant empty unbind overrides (where key was not in defaults anyway).
     - Sort contexts by name, sort shortcuts by key.
     - Pretty-print using `ET.indent(root, space="  ")`.

---

## Phase 5: Enhance HotkeysPage Options Dialog
- **File**: `src/atbcmder/ui/options/page_hotkeys.py`
- **Actions**:
  1. In `_on_context_changed()`:
     - Deduplicate `cmd_to_keys[cmd]` preserving order before indexing `keys[0]` and `keys[1]`.
  2. In `_on_edit()`:
     - If `new_sec` after normalization equals `new_pri` after normalization, set `new_sec = ""` to prevent duplicate column bindings.
  3. In `save_settings()`:
     - Purge no-op overrides matching defaults.

---

## Phase 6: Verification & Grill-Me Audit
- **Verification Commands**:
  1. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_hotkey_deduplication.py tests/test_hotkeys.py tests/test_cmd_registry.py -v`
  2. Full test suite: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`
  3. Stress-test audit via `grill-me`.
