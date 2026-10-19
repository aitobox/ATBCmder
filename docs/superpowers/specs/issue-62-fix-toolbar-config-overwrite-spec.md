# Specification: Issue #62 - Fix Toolbar Buttons Config Overwrite

## Background & Problem
In ATBCmder's Preferences dialog (`OptionsDialog`), modifying buttons in the "Toolbar" configuration page (`ToolbarOptionsPage`) and clicking "OK" or "Apply" resulted in changes not taking effect on the main window's toolbar, and changes were wiped out upon reopening the preferences dialog.

### Root Causes
1. **Cross-Page Overwrite in Multi-Page Settings**:
   `ToolbarOptionsPage` and `MiddleToolbarOptionsPage` both inherit from `ToolbarEditorBase`. Both instantiated their own private `ToolbarManager()` instances upon creation. During `OptionsDialog._save_pages()`, `ToolbarOptionsPage.save_settings()` writes the updated `main` toolbar to `Config()`, and immediately afterwards, `MiddleToolbarOptionsPage.save_settings()` calls `super().save_settings()`, which dumps its own in-memory `ToolbarManager` (holding stale `main` toolbar data from dialog initialization) into `Config()`, completely wiping out the user's modifications to `main`.
2. **Monolithic Save without Incremental/Targeted Merge**:
   `ToolbarManager.save()` dumped all known toolbars in memory to config, without ability to update a specific toolbar (`main` or `middle`) incrementally while preserving others.
3. **`ToolbarItem.children` Deserialization Inconsistency**:
   When serialized to/from XML, empty `<children/>` tags deserialize to `""` (empty string) rather than `[]` (empty list), violating typing and causing unexpected behavior if iterated or checked.
4. **Visual Fallback for Icon-less Commands**:
   When internal commands without pre-configured icons are placed on the toolbar, and the toolbar is in `ToolButtonIconOnly` mode, the button rendered as a blank invisible square without visual indication.
5. **Stub Implementation of `cmd_ConfigToolbars`**:
   `MainWindow.cmd_ConfigToolbars` was a placeholder that did not switch to the Toolbar options page or invoke `_apply_options_changes()`.

---

## Technical Architecture & Changes

### 1. `ToolbarManager` Singleton & Incremental Save
- Implement `ToolbarManager.instance()` class method to provide a shared singleton across UI components (with thread-safe initialization and `reset_instance()` for testing).
- Enhance `ToolbarManager.save(self, toolbar_name: Optional[str] = None) -> None`:
  - When `toolbar_name` is passed, read the current toolbars list from `Config()`, update or insert only the targeted toolbar entry, and save back to `Config()`.
  - When `toolbar_name` is None, persist all toolbars in `self._toolbars`.
  - In `ToolbarManager.load()`: ensure `load()` updates existing entries cleanly, and normalizes `children` for every item.

### 2. `ToolbarEditorBase` Shared Manager & Targeted Save
- In `ToolbarEditorBase.__init__`:
  Use `self.toolbar_mgr = toolbar_mgr or ToolbarManager.instance()`. Both `ToolbarOptionsPage` and `MiddleToolbarOptionsPage` share the same `ToolbarManager` instance by default.
- In `ToolbarEditorBase.save_settings()`:
  Extract tree nodes into `tb.items`, and call `self.toolbar_mgr.save(self.toolbar_name)`.
  This guarantees that saving one toolbar page will never overwrite another page's toolbar definitions.

### 3. Normalization of `ToolbarItem.children`
- In `ToolbarItem.__post_init__`:
  Check `isinstance(self.children, list)`. If not a list (e.g. `""`, `None`, or other non-list objects), set `self.children = []`.
  If a list, recursively ensure all child items are `ToolbarItem` instances with list `children`.

### 4. Visual Fallback Icon for Icon-less Commands
- In `src/atbcmder/ui/utils.py`:
  Add `generate_fallback_icon(text: str, size: int = 24) -> QIcon` which generates an Apple HIG compliant squircle badge with initials derived from the action/command text (e.g., `cm_About` -> `AB`).
  In `get_action_icon(command_id, icon_name, size)`:
  If no icon is found (empty `QIcon`) and `command_id` is provided, generate a fallback badge icon so that toolbar buttons in `ToolButtonIconOnly` mode are visibly identifiable with clean initials.

### 5. `MainWindow.cmd_ConfigToolbars` Implementation
- Update `cmd_ConfigToolbars`:
  ```python
  def cmd_ConfigToolbars(self) -> None:
      """Open options dialog on Toolbar page."""
      self.cmd_Options("Toolbar")
  ```
  This automatically opens the Preferences dialog focused on the "Toolbar" page and invokes `self._apply_options_changes()` upon acceptance.

---

## Acceptance Criteria
- [x] Adding, editing, moving, or removing buttons in `ToolbarOptionsPage` persists to `Config()` and disk without being overwritten by `MiddleToolbarOptionsPage`.
- [x] Changes to both `ToolbarOptionsPage` and `MiddleToolbarOptionsPage` in the same Preferences dialog session are both preserved.
- [x] `ToolbarItem(children="")` and XML deserialization results in `children` being `list`.
- [x] Internal commands without icons have a crisp fallback badge icon in `ToolButtonIconOnly` mode.
- [x] `MainWindow.cmd_ConfigToolbars` switches to the Toolbar options page and applies changes when accepted.
- [x] All unit and integration tests pass with zero regressions.
