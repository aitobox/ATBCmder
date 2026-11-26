# Issue #265 Spec: Filter Unimplemented Stubs, Unify Stub Feedback, and Wire Command Aliases

## Summary
Clean up unimplemented `cm_*` stub exposure in Preferences UI editors, unify runtime stub execution feedback, implement high-frequency lightweight commands, and bind legacy Double Commander command aliases to existing `MainWindow` handlers.

## Design
1. **Unified Stub Feedback (`cmd_registry.py`, `main_window.py`)**:
   - Add `stub_executed = Signal(str)` to `CommandRegistry`.
   - Emit `stub_executed` in `CommandRegistry.execute()` when `info.handler is None` or `info.status == "stub"` (skipping emission if `getattr(info.handler, "_is_stub_command", False)` is `True` to avoid duplicating `@stub_command` status bar messages).
   - Connect `command_registry.stub_executed` to `MainWindow._on_stub_command_executed`, displaying `safe_tr("%s is not yet implemented.", cmd_name)` in `self.statusBar()` for 4000ms.
   - Update `MainWindow.execute_command()` so unbound stub commands call `self.command_registry.execute(cmd)` instead of silently returning.
2. **UI Editor Filtering (`page_hotkeys.py`, `page_toolbar.py`)**:
   - `HotkeysPage._on_context_changed`: populate table from `sorted(set(reg.list_implemented()) | set(cmd_to_keys.keys()))` so unimplemented stubs are hidden while existing/imported XML bindings remain visible and editable without data loss. Use `reg.list_implemented() or reg.list_all()` in `_on_reset` and `save_settings`.
   - `ToolbarEditorBase.__init__`: populate `command_id_int` and `QCompleter` from `reg.list_implemented()` while keeping `setEditable(True)` so legacy XML buttons still load and round-trip.
3. **Lightweight Commands & Legacy Aliases**:
   - Implement `cmd_VisCmdLine`, `cmd_VisStatusBar`, `cmd_VisTabHeader` (`main_window_toolbar.py`), `cmd_AddDirToHotlist` (`main_window_navigation.py`), and `cmd_DuplicateTab`, `cmd_CloseOtherTabs`, `cmd_CopyTabToOtherPanel`, `cmd_MoveTabToOtherPanel`, `cmd_NewTabLeft`, `cmd_NewTabRight`, `cmd_MaximizeWindow`, `cmd_MinimizeWindow`, `cmd_RestoreWindow`, `cmd_SortReverse` (`main_window_panel_commands.py`).
   - Bind all 75 target legacy aliases and new commands in `MainWindow.__init__` so `CommandRegistry` marks them `implemented`.
   - Update runtime command counts in `AGENTS.md`.

## Implementation Task List
- [x] Task 1: Add `stub_executed` signal to `CommandRegistry` and wire `_on_stub_command_executed` in `MainWindow`
- [x] Task 2: Filter unimplemented stubs in `HotkeysPage` and `ToolbarEditorBase` while preserving legacy bindings
- [x] Task 3: Implement missing handlers (`Vis*`, `AddDirToHotlist`, tab/window/sort helpers) and bind all legacy command aliases
- [x] Task 4: Add comprehensive unit tests and verify `ruff` + full `pytest` pass
- [x] Task 5: Update `AGENTS.md` counts and complete `grill-me` audit
