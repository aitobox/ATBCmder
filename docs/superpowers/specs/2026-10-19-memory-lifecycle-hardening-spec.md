# Specification: Memory Lifecycle Hardening & Window Resource Reclaim (Phase 1)

## 1. Background & Problem Statement
Live runtime diagnostics of the ATBCmder process (PID: 97065) revealed an excessive resident memory footprint of **2009 MB (~2.0 GB)**.
Inspection using macOS native profiling tools (`top`, `vmmap`, `heap`, `leaks`) confirmed:
- **`IOSurface` hardware graphic buffers consume 1.1 GB (55% of process memory)** across 191 `Qt Raster Backingstore` surfaces.
- 81 surfaces are `1600x1200 BGRA 7500K` (each 7.5 MB), exactly matching the default `800x600` size of `UniversalViewerDialog` on a 2x Retina display.
- **Root Cause**:
  1. `UniversalViewerDialog` and `EditorWindow` do not enable `Qt.WidgetAttribute.WA_DeleteOnClose`.
  2. In `main_window.py:3013` (`_show_viewer`) and `3049` (`_show_editor`), windows are instantiated with `parent=self` (`MainWindow`). When closed, Qt defaults to merely hiding them (`hide()`). They remain in `MainWindow.children()`, retaining their Cocoa `NSWindow`, `QCocoaBackingStore`, `IOSurface`, and full Python document/syntax tree buffers.
  3. Modal dialogs (`SyncDirsDialog`, `CopyDialog`, `DiffViewerDialog`, `DiskAnalyzePanel`, etc.) executed via `dlg.exec()` with `parent=self` are never deleted, accumulating indefinitely.

## 2. Goals & Success Criteria
1. **Zero Orphaned Windows**: Closing any `UniversalViewerDialog` or `EditorWindow` MUST completely destroy the C++ QWidget and trigger `QCocoaBackingStore` / `IOSurface` reclamation by macOS.
2. **Modal Dialog Destruction**: Every modal dialog executed via `dlg.exec()` MUST be systematically destroyed with `deleteLater()` or `WA_DeleteOnClose`.
3. **MainWindow Children Hygiene**: Repeatedly opening and closing viewers, editors, or dialogs MUST NOT monotonically increase `len(main_window.children())`.
4. **Memory Footprint**: Target a drop from ~2.0 GB to under ~200 MB in long sessions with frequent F3/F4 viewing, eliminating the ~1.1 GB `IOSurface` leak.
5. **Full Regression Safety**: All existing tests must continue to pass without crashes or dangling reference `RuntimeError`.

## 3. Technical Design

### 3.1 `UniversalViewerDialog` Hardening
- File: `src/atbcmder/ui/universal_viewer/dialog.py`
  - In `UniversalViewerDialog.__init__`:
    - Add `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`.
  - In `UniversalViewerDialog.closeEvent`:
    - Ensure all child panels in `self.stack` are cleaned up and `deleteLater()` is invoked.
    - Explicitly call `self.deleteLater()` if not already scheduled.
- File: `src/atbcmder/ui/main_window.py` (`_show_viewer`):
  - Ensure `viewer.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`.
  - In `_on_viewer_closed(v=viewer)`:
    - Avoid holding strong reference defaults in lambda/closure parameters.
    - Use `v.deleteLater()` safely.
    - Trigger `compact_memory()`.

### 3.2 `EditorWindow` Hardening
- File: `src/atbcmder/ui/editor/window.py`
  - In `EditorWindow.__init__`:
    - Add `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`.
- File: `src/atbcmder/ui/main_window.py` (`_show_editor`):
  - Ensure `editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`.
  - In `_on_editor_closed`:
    - Prune from `self._open_editors`.
    - Ensure `editor.deleteLater()` is called.

### 3.3 Modal Dialogs Lifecycle Management
- File: `src/atbcmder/ui/main_window.py`
  - Wrap modal dialog executions (`CopyDialog`, `SyncDirsDialog`, `MultiRenameDialog`, `PropertiesDialog`, `DiffViewerDialog`, `ChecksumDialog`, `DiskAnalyzePanel`, `SystemStatusPanel`, `CleanPanel`, `UninstallPanel`, `ExternalAppDialog`, `NoExternalAppDialog`, `ReleaseNotesDialog`) in deterministic lifecycle cleanup:
    - Set `dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)` or ensure `dlg.deleteLater()` in a `finally:` block after `dlg.exec()`.
- Standardize dialog base classes (`src/atbcmder/ui/system_tools/*.py`, `src/atbcmder/ui/dialogs.py`):
  - Set `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)` in `__init__` for all self-contained dialogs.

## 4. Testing & Verification
- Unit test in `tests/test_memory_lifecycle.py`:
  - Test opening and closing `UniversalViewerDialog`: verify `destroyed` signal emitted and `shiboken6.isValid(viewer)` becomes `False`.
  - Test opening and closing `EditorWindow`: verify proper destruction.
  - Test modal dialog execution helper: verify dialog is deleted from `parent.children()` after `exec()`.
- Regression check:
  - Run full test suite: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/`.
