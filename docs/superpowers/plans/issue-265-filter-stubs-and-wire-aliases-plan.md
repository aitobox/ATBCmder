# Issue #265 Implementation Plan

## Chunk 1: TDD Tests (`tests/panels/test_command_aliases_and_stubs.py`)
1. Test `CommandRegistry.stub_executed` emission for unbound stubs, `handler is None`, and non-duplication for `@stub_command` handlers.
2. Test `MainWindow.execute_command` stub feedback in `statusBar()`.
3. Test `HotkeysPage` and `ToolbarOptionsPage` expose 0 unimplemented stubs after `MainWindow()` init while preserving pre-existing stub bindings/toolbar items.
4. Test all 75 mapped aliases and new lightweight commands (`cm_CloseOtherTabs`, `cm_CopyTabToOtherPanel`, `cm_MoveTabToOtherPanel`, `cm_NewTabLeft`, `cm_NewTabRight`, `cm_MaximizeWindow`, `cm_MinimizeWindow`, `cm_RestoreWindow`, `cm_SortReverse`, `cm_TabsList`, `cm_TabsPopup`, `cm_AddDirToHotlist`, `cm_Vis*`, etc.), including locked-tab, single-tab, and VFS edge cases.

## Chunk 2: Core & UI Implementation
1. Edit `src/atbcmder/core/cmd_registry.py` (`stub_executed` signal and `execute()` logic).
2. Edit `src/atbcmder/ui/main_window.py` (`_on_stub_command_executed`, `execute_command` fallback, and alias bindings).
3. Edit `src/atbcmder/ui/options/page_hotkeys.py` and `src/atbcmder/ui/options/page_toolbar.py`.
4. Edit `src/atbcmder/ui/main_window_toolbar.py`, `src/atbcmder/ui/main_window_navigation.py`, and `src/atbcmder/ui/main_window_panel_commands.py`.

## Chunk 3: Verification & Docs
1. Run `conda run -n ATBCmder ruff check src`.
2. Run `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/panels/test_command_aliases_and_stubs.py -v`.
3. Run `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/ -q`.
4. Measure exact `implemented` / `stub` counts after `MainWindow()` init and update `AGENTS.md`.
