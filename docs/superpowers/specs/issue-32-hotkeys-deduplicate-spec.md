# Specification: Issue #32 — Auto-deduplicate Hotkey Settings in Options, Registry, and XML Storage

## 1. Overview
In ATBCmder, keyboard shortcuts are defined at multiple levels: built-in command registrations (`CommandRegistry`), interactive configuration (`HotkeysPage` in Options), and file persistence (`atbcmder_hotkeys.xml` via `HotkeyManager`).

Currently:
1. Some commands declare duplicate shortcuts after platform normalization (e.g. `['Ctrl+T', 'Cmd+T']` where `_normalize_key` maps `Cmd+` -> `Ctrl+`).
2. In `CommandRegistry`, registering duplicate shortcuts creates redundant mappings in `default_shortcuts` and `_shortcut_map`.
3. In `HotkeysPage`, populating `cmd_to_keys` can display duplicate shortcuts in the table, and editing can set duplicate primary/secondary shortcuts.
4. In `HotkeyManager`, XML loading does not sanitize duplicate XML nodes, and saving does not purge no-op overrides (where the override matches the default registry binding) or sort/deduplicate `<shortcut>` entries.

This specification defines the architectural rules and implementation details to automatically deduplicate, normalize, and sanitize hotkey definitions across all three layers.

---

## 2. Requirements & Acceptance Criteria

### Requirements
1. **CommandRegistry Auto-Deduplication**:
   - `register`, `register_stub`, and `register_info` in `CommandRegistry` must automatically normalize shortcut keys (via `HotkeyManager._normalize_key`) and deduplicate `default_shortcuts` preserving insertion order.
   - Clean up initial definitions in `core/commands/*.py` so they do not specify redundant `Cmd+` / `Ctrl+` pairs.
   - Provide `register_command = register` alias on `CommandRegistry`.
2. **HotkeyManager XML Sanitization & Deduplication**:
   - In `load_user_hotkeys()`: sanitize duplicate XML `<context>` and `<shortcut>` entries, normalizing keys and retaining only the latest definition per `(context, normalized_key)`.
   - In `save_user_hotkeys()`: write clean, sorted, unique `<shortcut>` elements per context, purging empty or no-op overrides (where user override matches default registry command).
3. **HotkeysPage UI Deduplication**:
   - In `_on_context_changed()`: ensure `cmd_to_keys` deduplicates keys per command so primary and secondary shortcuts are distinct and clean.
   - In `_on_edit()`: prevent duplicate primary and secondary shortcuts (normalize and ensure `new_sec != new_pri`).
   - In `save_settings()`: auto-strip redundant overrides where user binding matches default binding.
4. **Testing & Regressions**:
   - Comprehensive TDD suite in `tests/test_hotkey_deduplication.py`.
   - Zero regressions across existing tests (`tests/test_hotkeys.py`, `tests/test_cmd_registry.py`, etc.).

---

## 3. Architecture & Design

### 3.1 Shortcut Normalization & Deduplication Helper
In `src/atbcmder/core/cmd_registry.py`:
```python
def _normalize_and_deduplicate_shortcuts(shortcuts: list[str] | str | None) -> list[str]:
    """Normalize and deduplicate shortcuts, preserving order."""
    if not shortcuts:
        return []
    if isinstance(shortcuts, str):
        shortcuts = [shortcuts]

    from atbcmder.core.hotkeys import HotkeyManager

    seen: set[str] = set()
    result: list[str] = []
    for sc in shortcuts:
        if not sc or not sc.strip():
            continue
        cleaned = sc.strip()
        norm = HotkeyManager._normalize_key(cleaned)
        norm_lower = norm.lower()
        if norm_lower not in seen:
            seen.add(norm_lower)
            result.append(norm)
    return result
```

### 3.2 CommandRegistry Integration
In `CommandRegistry.register` and `CommandRegistry.register_stub`:
- Compute `default_shortcuts = _normalize_and_deduplicate_shortcuts(default_shortcuts)`
- Store deduplicated `default_shortcuts` in `CommandInfo`.
- Populate `_shortcut_map[sc.strip().lower()] = name`.

### 3.3 Core Command Cleanup
- `window_commands.py`: `cm_NewTab` -> `['Ctrl+T']`, `cm_CloseTab` -> `['Ctrl+W']`.
- Any redundant duplicate shortcuts in `core/commands/*.py` are removed.

### 3.4 HotkeyManager Persistence Sanitization
In `HotkeyManager.save_user_hotkeys()`:
1. Determine default bindings from `CommandRegistry`.
2. For each context, clean up user overrides:
   - Normalize keys.
   - Purge no-op overrides: if `override_cmd == default_cmd`, skip.
   - Purge redundant unbinds: if `override_cmd == ""` and key is not in defaults, skip.
   - Filter out duplicate normalized keys (last override wins).
3. If context has no remaining overrides, omit context or skip empty contexts.
4. Sort contexts by name, sort shortcuts by normalized key.
5. Use `ET.indent(root, space="  ")` and atomic temporary file replace.

In `HotkeyManager.load_user_hotkeys()`:
- Normalize keys on read.
- If duplicate keys exist in XML for the same context, later entry cleanly overrides earlier entry.

### 3.5 HotkeysPage UI Polish
- In `_on_context_changed`: deduplicate keys for each command before assigning to primary and secondary columns.
- In `_on_edit`: check `HotkeyManager._normalize_key(new_sec) != HotkeyManager._normalize_key(new_pri)`; if same, clear secondary.

---

## 4. Implementation Task List

- [x] Task 1: Add shortcut normalization & deduplication in `src/atbcmder/core/cmd_registry.py`
- [x] Task 2: Clean up redundant shortcut definitions in `src/atbcmder/core/commands/*.py`
- [x] Task 3: Implement XML load/save sanitization, sorting, and no-op purge in `src/atbcmder/core/hotkeys.py`
- [x] Task 4: Enhance `src/atbcmder/ui/options/page_hotkeys.py` to prevent duplicate primary/secondary shortcuts and purge redundant overrides
- [x] Task 5: Add comprehensive unit tests in `tests/test_hotkey_deduplication.py`
- [x] Task 6: Run full test suite and verify 0 regressions
- [x] Task 7: Conduct grill-me stress-test audit
