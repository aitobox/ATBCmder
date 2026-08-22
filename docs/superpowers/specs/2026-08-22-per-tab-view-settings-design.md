# Design Spec: Per-Tab Independent View Settings & Session Persistence

## 1. Overview
In ATBCmder, file display modes (Brief view, Full / Columns view, Thumbnails view), Flat view, and Tree view modes must be independent for each tab rather than shared across the entire panel or window.

When switching tabs or panels, the "Show" menu checkmark states and toolbar buttons must dynamically update to reflect the active tab's specific view configuration. When saving window position (`cm_ConfigSavePos`) or exiting the application (`closeEvent`), the view settings for all tabs across both panels must be saved independently to `atbcmder_session.xml` and restored upon next launch.

---

## 2. Requirements & Behavior

### 2.1 Tab-Level View Independence
1. **Base View Modes**:
   - `Columns View` (`cm_ColumnsView`): Detailed table view with columns (Name, Ext, Size, Date, Attr, etc.). This is the system default.
   - `Brief View` (`cm_BriefView`): Multi-column compact list view.
   - `Thumbnails View` (`cm_ThumbnailsView`): Icon grid preview view.
   - *Rule*: Each tab has exactly one active base view mode at any given time.
2. **Flat View Mode** (`cm_FlatView`):
   - Toggles flat directory listing (flattening all subdirectories into a single level) independently per tab.
3. **Tree View Modes**:
   - `Tree View (Replace)` (`cm_TreeView`): Current tab displays directory tree only.
   - `Tree View (Split)` (`cm_TreeViewSplit`): Current tab displays directory tree on the left and file list on the right.
   - `Tree View (Both Panels)` (`cm_TreeViewBoth`): Sets both left and right panel's active tabs to split tree view.
4. **Quick View Panel** (`cm_QuickView`):
   - Operates as a panel-level temporary preview mode (previews current active file on the opposite panel). It remains active across tab switches and is not stored as a tab-level property.
5. **New Tab Creation**:
   - Newly created tabs without explicit state (e.g. via `Ctrl+T` or tab bar context menu) will always initialize with standard **Full Columns View** (`view_mode="columns"`, `flat_view=False`, `tree_mode="none"`).

### 2.2 Menu & Toolbar Checkmark Synchronization
1. When switching tabs (`_on_tab_changed`):
   - `MainWindow._update_view_actions_state()` queries the active tab's properties and updates all checkable actions (`_cmd_actions`):
     - `cm_BriefView`: Checked if active tab is in Brief view.
     - `cm_ColumnsView`: Checked if active tab is in Columns view.
     - `cm_ThumbnailsView`: Checked if active tab is in Thumbnails view.
     - `cm_FlatView`: Checked if active tab has Flat view enabled.
     - `cm_TreeView`: Checked if active tab tree mode is `"tree_only"`.
     - `cm_TreeViewSplit`: Checked if active tab tree mode is `"split"`.
     - `cm_TreeViewBoth`: Checked if both left and right active tabs are in `"split"` mode.
     - `cm_QuickView`: Checked if opposite panel has quick view active.
2. When switching active panel (`_set_active_panel`):
   - Triggers `MainWindow._update_view_actions_state()` to synchronize menu checkmarks with the newly active panel's current tab.

### 2.3 Persistence & Session Restore
1. **Data Model (`TabState`)**:
   - `path`: str
   - `view_mode`: str (`"columns"` / `"brief"` / `"thumbnail"`)
   - `sort_col`: int
   - `sort_order`: str (`"asc"` / `"desc"`)
   - `flat_view`: bool
   - `tree_mode`: str (`"none"` / `"tree_only"` / `"split"`)
2. **Trigger Points**:
   - **Save Position (`cm_ConfigSavePos`)**: Serializes window geometry, splitter proportions, and all tab states on left and right panels to `atbcmder_session.xml`.
   - **Exit Application (`closeEvent`)**: Automatically collects all tab states and persists to `atbcmder_session.xml`.
   - **Startup (`MainWindow.__init__`)**: `SessionManager.load()` deserializes each tab's state and restores each tab accurately without panel-level override interference.

---

## 3. Architecture & Component Changes

### 3.1 `FilePanelTab` (`src/atbcmder/ui/file_panel.py`)
- Manages its own view attributes and helper query methods:
  - `set_view_mode(mode: str)` (`"columns"`, `"brief"`, `"thumbnail"`)
  - `set_flat_view(enabled: bool)`
  - `set_tree_mode(mode: str)` (`"none"`, `"tree_only"`, `"split"`)
  - `is_brief_view() -> bool`
  - `is_thumbnail_view() -> bool`
  - `is_columns_view() -> bool`
  - `is_flat_view() -> bool`
  - `get_tree_mode() -> str`
- `collect_tab_state() -> TabState`: Accurately returns the tab's current view settings.
- `restore_tab_state(state: TabState, load_path: bool = True)`: Restores view mode, flat view, and tree mode onto the tab.

### 3.2 `FilePanel` (`src/atbcmder/ui/file_panel.py`)
- Remove panel-level `_brief_view` and `_thumbnail_view` attributes.
- Modify `add_tab(path, tab_state=None)`:
  - If `tab_state` is supplied, restore view properties from `tab_state`.
  - If `tab_state` is None, initialize standard Columns view. Do not overwrite restored state with panel defaults.
- Delegate `FilePanel.set_brief_view`, `set_thumbnail_view`, `set_flat_view` to `current_tab()`.
- On tab switch (`_on_tab_changed`), invoke `self.window()._update_view_actions_state()`.

### 3.3 `MainWindow` (`src/atbcmder/ui/main_window.py`)
- Update View command triggers (`cmd_BriefView`, `cmd_ColumnsView`, `cmd_ThumbnailsView`, `cmd_FlatView`, `cmd_TreeView`, `cmd_TreeViewSplit`):
  - Directly invoke the corresponding method on `self.active_panel.current_tab()`.
  - Followed by `self._update_view_actions_state()`.
- Update `_update_view_actions_state()`:
  - Query `tab = self.active_panel.current_tab()`.
  - Update checkmarks for `cm_BriefView`, `cm_ColumnsView`, `cm_ThumbnailsView`, `cm_FlatView`, `cm_TreeView`, `cm_TreeViewSplit`, `cm_TreeViewBoth`, `cm_QuickView`.
- Maintain `_collect_session_state()` and session saving in `cmd_ConfigSavePos` and `closeEvent`.

---

## 4. Testing & Verification

1. **Unit Tests (`tests/test_tab_view_modes.py`)**:
   - Test creating multiple tabs and setting different view modes (Tab 1 = Brief, Tab 2 = Thumbnails, Tab 3 = Full). Verify each tab retains its own mode independently.
   - Test `collect_state` and `restore_state` on `FilePanel` to ensure `TabState` accurately preserves view modes for all tabs.
   - Test `MainWindow._update_view_actions_state` updates action checked states when switching between tabs of different view modes.
   - Test new tab creation defaults to Full Columns view without inheriting previous tab's custom mode.
2. **Regression Testing**:
   - Run full pytest suite (`PYTHONPATH=src pytest tests/`) to ensure no regressions in existing file panel or session management tests.
