# Issue #269 Spec: Column Header Right-Click Menu for File Views Column Configuration

## Summary
Add a right-click context menu on the horizontal column header of `FileTableView` (covering both left and right file panels and all tabs) with a localized `"Configure Columns..."` entry that opens **Preferences → File Views**.

## Design
1. **Header Context Menu (`src/atbcmder/ui/file_table_view.py`)**:
   - Add signal `configure_columns_requested = Signal()` on `FileTableView`.
   - Set `header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)` and connect `header.customContextMenuRequested.connect(self._on_header_context_menu)`.
   - `_open_column_configuration(self) -> None`: emits `self.configure_columns_requested.emit()` and invokes `window.cmd_Options("File Views")` if `hasattr(self.window(), "cmd_Options")`.
   - `_on_header_context_menu(self, pos: QPoint) -> None`: creates a `QMenu(header)` with `Qt.WidgetAttribute.WA_DeleteOnClose`, adds action `tr("Configure Columns...")` with `get_app_icon_by_name("opt-fileview", 16)`, connects it to `self._open_column_configuration`, executes at `header.mapToGlobal(pos)`, and schedules `_safe_delete_later(menu)` in `finally`.
2. **Internationalization**:
   - Wrap `"Configure Columns..."` in `tr(...)`.
   - Sync `atbcmder.pot` and all 31 `.po` catalogs via `scripts.sync_catalogs`, add idiomatic translations (including `zh_CN`: `"配置列..."`), and recompile `.mo` catalogs.

## Implementation Task List
- [x] Task 1: Write TDD tests in `tests/panels/test_header_context_menu.py`
- [x] Task 2: Add header `CustomContextMenu` and `"Configure Columns..."` handler in `FileTableView`
- [x] Task 3: Sync, translate, and compile all 31 i18n catalogs for `"Configure Columns..."`
- [x] Task 4: Verify `ruff`, panel/i18n tests, and complete `grill-me` audit
