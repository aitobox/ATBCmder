# Issue #269 Implementation Plan

## Chunk 1: TDD Tests (`tests/panels/test_header_context_menu.py`)
1. Test `FileTableView.horizontalHeader().contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu`.
2. Test `_on_header_context_menu` constructs a `QMenu` with localized `"Configure Columns..."` action, triggers `configure_columns_requested`, and calls `window().cmd_Options("File Views")`.
3. Test Brief View (`set_brief_view(True)`) still exposes the header context menu and preserves current sort column/order on right-click.
4. Test dynamic localization (`zh_CN` -> `"配置列..."`).

## Chunk 2: Implementation & i18n
1. Update `src/atbcmder/ui/file_table_view.py`.
2. Run `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs`, translate `"Configure Columns..."` across all 31 `.po` catalogs, and compile `.mo`.

## Chunk 3: Verification
1. Run `conda run -n ATBCmder ruff check src`.
2. Run `QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run --no-capture-output -n ATBCmder python -u -m pytest tests/panels/test_header_context_menu.py tests/panels/test_panel_columns.py tests/i18n/ -q`.
