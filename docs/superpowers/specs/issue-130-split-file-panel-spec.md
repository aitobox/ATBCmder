# Issue #130: Split `ui/file_panel.py` (PR 3 of 4)

PR 1/4 (#152) split `core/fs_model.py` and PR 2/4 (#153) split `ui/sync_dirs_dlg.py`.
This PR covers only `ui/file_panel.py` (3485 lines). `main_window.py` follows in
the last PR, so #130 stays open.

## Design
Split along the existing class boundaries. No logic changes: the class bodies are
moved verbatim. This was checked by comparing the concatenated non-blank lines with `main`.

| New module | Contents |
|---|---|
| `ui/file_table_view.py` | `FileTableView` (selection, keys, drag & drop, column sizing) |
| `ui/file_panel_tab.py` | `FilePanelTab` (one tab: list/thumbnail/tree views around a model) |
| `ui/file_panel_tabbar.py` | `ATBTabBar`, `DriveComboBox`, `DriveCornerContainer` alias |
| `ui/file_panel.py` | `FilePanel`, plus re-exports of every moved name |

## Decisions
- **Re-export instead of rewriting imports.** About 60 import sites in `src/` and
  `tests/` use `from ..file_panel import FileTableView/FilePanelTab/DriveComboBox/...`.
  Because the re-exports are the same objects, all of these keep working.
- **Monkeypatch compatibility.** Tests patch `file_panel.QMenu`,
  `file_panel.get_cloud_drives` and `file_panel.get_drive_icon`. All three are used only by
  `FilePanel`, which stays in `file_panel.py`, so no patch target had to move.
- **Circular import.** `ATBTabBar._get_panel` uses `isinstance(p, FilePanel)`. It
  now imports `FilePanel` lazily inside the method, and the annotations use a
  `TYPE_CHECKING` import. This is the only non-verbatim line.
- **Only orphaned imports removed.** Imports the split left unused in `file_panel.py` were
  removed. Imports that were already unused before the split (`Path`,
  `ThumbnailView`, ...) are left alone, as in PR 2/4. Ruff `F` output for
  `file_panel.py` is the same as before the split.
- **i18n.** No UI strings were added or changed. The `tr()`/`safe_tr()` calls moved
  verbatim, so the msgids are unchanged. The `.po` source locations are left alone.

## Task list
- [x] Run the baseline full suite on `main`
- [x] Move classes into `file_table_view` / `file_panel_tab` / `file_panel_tabbar` (verbatim)
- [x] Write minimal import headers; resolve the `FilePanel` back-reference lazily
- [x] Add re-exports in `file_panel`; remove only the imports the split orphaned
- [x] Add `tests/test_file_panel_split.py` (re-export identity, ownership, patch namespace)
- [x] Full suite: same results as the baseline
