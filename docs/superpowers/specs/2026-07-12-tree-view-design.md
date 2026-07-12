# Tree View Design

## Overview
Implement a fully integrated Tree View for the Double Commander Python port, featuring three layout modes (Replace, Split, Dual Split), VFS support, and bidirectional synchronization with the file panel.

## Architecture

### 1. `DirTreeModel` (`QAbstractItemModel`)
A custom tree model is required because Qt's native `QFileSystemModel` only supports local paths and cannot interpret our `vfs://` paths (e.g., inside ZIP files or FTP).
- **Node Structure**: A `TreeNode` class holding `name`, `path`, `is_dir`, `parent`, and `children`.
- **Lazy Loading**: `hasChildren()` returns True for directories. `fetchMore()` populates `children` using `os.scandir` (for local) or `archive_drivers.get_driver().list_dir()` (for VFS).
- **Filtering**: A `show_files` boolean property. When toggled, the model will refresh and include non-directory `FileEntry` items in the tree.

### 2. `DirTreeView` (`QTreeView`)
- **UI & Interaction**: Single column, hide headers.
- **Context Menu**: Right-click menu containing a toggle action: "Show Files".
- **Signals/Slots**:
  - `path_selected(str)`: Emitted when a user clicks/activates a node.
  - `sync_to_path(str)`: Slot that takes a path (e.g., `/usr/local/bin`), splits it, and incrementally expands the tree down to that node, selecting it.

### 3. `FilePanelTab` Layout Changes
- Replace the current vertical layout (which holds the `QStackedWidget`) with a horizontal `QSplitter`.
- The `QSplitter` will contain:
  1. `DirTreeView` (Hidden by default)
  2. `QStackedWidget` (Contains Table and Thumbnail views)
- Add a `set_tree_mode(mode: str)` method supporting:
  - `"none"`: Tree hidden, Stack visible.
  - `"tree_only"`: Tree visible, Stack hidden (Mode A).
  - `"split"`: Tree visible, Stack visible (Mode B).
- **Synchronization**:
  - `self.model.path_changed` → `tree_view.sync_to_path(path)`
  - `tree_view.path_selected` → `self.model.navigate_to(path)`

### 4. `MainWindow` Menus & Commands
- Add commands to `Show` menu:
  - `cm_TreeView` (Tree View Replace - Mode A)
  - `cm_TreeViewSplit` (Tree View Separate - Mode B)
  - `cm_TreeViewBoth` (Tree View Both Panels - Mode C)
- Track the current mode globally or per-panel, applying the corresponding layout update to active tabs. Mode C iteratively sets Mode B on all tabs across both panels.

## Considerations
- **Recursion loop avoidance**: Ensure syncing tree → panel doesn't trigger panel → tree sync again.
- **Performance**: Expanding the tree programmatically to a deep path requires loading nodes asynchronously or synchronously. Since local `os.scandir` is fast, synchronous expansion is acceptable.
- **Memory**: Since Tree Models are per-tab, deep nested expansions might use memory, but `TreeNode` is lightweight.

## Open Questions / Ambiguities
- **Focus Transition**: Pressing `Tab` cycles focus between Left and Right panels. If a Tree View is active, `Tab` should likely step into the Tree View first, then to the other panel, or a distinct hotkey (like `Ctrl+Shift+Tab`) might be needed. For now, default `QSplitter` tab-ordering will be used.
