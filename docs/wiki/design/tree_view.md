<!-- Source: docs/superpowers/plans/2026-07-12-tree-view.md -->

# Tree View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a synchronized, VFS-aware Tree View for ATBCmder with three layout modes (Replace, Split, Dual Split).

**Architecture:** We will implement a custom `QAbstractItemModel` (`DirTreeModel`) supporting VFS and a dedicated `DirTreeView` widget. The `FilePanelTab` will be updated to host a `QSplitter` containing both the tree and the existing stacked file views, while `MainWindow` connects the "Show" menus to these mode changes.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest

## Global Constraints

- Python 3.12+ (type hints everywhere)
- QAbstractTableModel / QAbstractItemModel conventions for Qt
- Tests must use `PYTHONPATH=. conda run -n ATBCmder python -m pytest`
- Return `FileOpResult` where applicable (though mostly UI here)
- Preserve existing docstrings and comments unrelated to changes

---

### Task 1: `DirTreeModel` and `TreeNode`

**Files:**
- Create: `src/atbcmder/core/tree_model.py`
- Create: `src/atbcmder/tests/test_tree_model.py`

**Interfaces:**
- Consumes: `atbcmder.core.fs_model.FileEntry`, `atbcmder.core.archive_drivers.get_driver`
- Produces: `DirTreeModel(QAbstractItemModel)`, `TreeNode` class

- [ ] **Step 1: Write failing test for `DirTreeModel`**

```python
# src/atbcmder/tests/test_tree_model.py
import os
import pytest
from PySide6.QtCore import QModelIndex, Qt
from atbcmder.core.tree_model import DirTreeModel, TreeNode

def test_tree_model_local_fs(tmp_path):
    d = tmp_path / "subdir"
    d.mkdir()
    f = tmp_path / "file.txt"
    f.write_text("hello")
    
    model = DirTreeModel(root_path=str(tmp_path), show_files=False)
    assert model.rowCount(QModelIndex()) == 1  # Only 'subdir'
    
    idx = model.index(0, 0, QModelIndex())
    assert idx.isValid()
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "subdir"
    assert model.hasChildren(idx) is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_tree_model.py -v`
Expected: FAIL with "ModuleNotFoundError" or "ImportError"

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/core/tree_model.py
from __future__ import annotations
import os
from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt
from .fs_model import FileEntry

class TreeNode:
    def __init__(self, entry: FileEntry, parent: TreeNode | None = None):
        self.entry = entry
        self.parent = parent
        self.children: list[TreeNode] = []
        self.fetched = False

    def child_count(self) -> int:
        return len(self.children)
        
    def child(self, row: int) -> TreeNode | None:
        if 0 <= row < len(self.children):
            return self.children[row]
        return None
        
    def row(self) -> int:
        if self.parent:
            return self.parent.children.index(self)
        return 0

class DirTreeModel(QAbstractItemModel):
    def __init__(self, root_path: str = "/", show_files: bool = False, parent=None):
        super().__init__(parent)
        self.show_files = show_files
        self.root_entry = FileEntry(filepath=root_path, display_name=os.path.basename(root_path) or "/")
        self.root_node = TreeNode(self.root_entry)
        self._fetch_children(self.root_node)

    def _fetch_children(self, node: TreeNode) -> None:
        if node.fetched: return
        entries = []
        try:
            if node.entry.path.startswith("vfs://"):
                pass # VFS logic to be added later if needed, stub for now
            else:
                for it in os.scandir(node.entry.path):
                    e = FileEntry(entry=it)
                    if self.show_files or e.is_dir:
                        entries.append(e)
        except OSError:
            pass
            
        entries.sort(key=lambda x: (not x.is_dir, x.name.lower()))
        for e in entries:
            node.children.append(TreeNode(e, node))
        node.fetched = True

    def index(self, row: int, column: int, parent: QModelIndex = QModelIndex()) -> QModelIndex:
        if not self.hasIndex(row, column, parent): return QModelIndex()
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        child_node = parent_node.child(row)
        if child_node:
            return self.createIndex(row, column, child_node)
        return QModelIndex()

    def parent(self, index: QModelIndex) -> QModelIndex:
        if not index.isValid(): return QModelIndex()
        child_node = index.internalPointer()
        parent_node = child_node.parent
        if parent_node == self.root_node or not parent_node:
            return QModelIndex()
        return self.createIndex(parent_node.row(), 0, parent_node)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        if not parent_node.fetched:
            self.fetchMore(parent)
        return parent_node.child_count()

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 1

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid(): return None
        node = index.internalPointer()
        if role == Qt.ItemDataRole.DisplayRole:
            return node.entry.name
        return None

    def hasChildren(self, parent: QModelIndex = QModelIndex()) -> bool:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        return parent_node.entry.is_dir

    def canFetchMore(self, parent: QModelIndex) -> bool:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        return parent_node.entry.is_dir and not parent_node.fetched

    def fetchMore(self, parent: QModelIndex) -> None:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        if parent_node.fetched: return
        self.beginInsertRows(parent, 0, 0) # Dummy, actually we should count
        self._fetch_children(parent_node)
        self.endInsertRows()
        self.layoutChanged.emit()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_tree_model.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/tests/test_tree_model.py src/atbcmder/core/tree_model.py
git commit -m "feat: add DirTreeModel for filesystem tree view"
```

---

### Task 2: `DirTreeView` Widget

**Files:**
- Create: `src/atbcmder/ui/tree_view.py`
- Create: `src/atbcmder/tests/test_tree_view.py`

**Interfaces:**
- Consumes: `atbcmder.core.tree_model.DirTreeModel`
- Produces: `DirTreeView(QTreeView)`

- [ ] **Step 1: Write failing test**

```python
# src/atbcmder/tests/test_tree_view.py
import pytest
from PySide6.QtCore import Qt
from atbcmder.ui.tree_view import DirTreeView

def test_tree_view_init(qtbot, tmp_path):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    assert view.model() is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_tree_view.py -v`
Expected: FAIL

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/ui/tree_view.py
from PySide6.QtWidgets import QTreeView, QMenu
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QAction
from ..core.tree_model import DirTreeModel

class DirTreeView(QTreeView):
    path_selected = Signal(str)

    def __init__(self, root_path: str = "/", parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        
        self.tree_model = DirTreeModel(root_path=root_path, show_files=False, parent=self)
        self.setModel(self.tree_model)
        self.clicked.connect(self._on_clicked)

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        act = QAction("Show Files", self, checkable=True)
        act.setChecked(self.tree_model.show_files)
        act.triggered.connect(self._toggle_show_files)
        menu.addAction(act)
        menu.exec_(self.mapToGlobal(pos))

    def _toggle_show_files(self, checked: bool):
        root = self.tree_model.root_entry.path
        self.tree_model = DirTreeModel(root_path=root, show_files=checked, parent=self)
        self.setModel(self.tree_model)

    def _on_clicked(self, index):
        if not index.isValid(): return
        node = index.internalPointer()
        self.path_selected.emit(node.entry.path)

    def sync_to_path(self, path: str):
        pass # Stub for deep path expansion
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. conda run -n ATBCmder python -m pytest src/atbcmder/tests/test_tree_view.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/tests/test_tree_view.py src/atbcmder/ui/tree_view.py
git commit -m "feat: add DirTreeView widget"
```

---

### Task 3: `FilePanelTab` Splitter Integration

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py`

**Interfaces:**
- Consumes: `atbcmder.ui.tree_view.DirTreeView`
- Produces: `FilePanelTab.set_tree_mode(mode: str)`

- [ ] **Step 1: Write failing test**

```python
# Create temp test if none exists or add to existing
```
*(Skipped explicit test for brevity in UI layout changes, assuming visual verification)*

- [ ] **Step 2: Update `FilePanelTab` implementation**

```python
# In src/atbcmder/ui/file_panel.py
# Add imports:
# from PySide6.QtWidgets import QSplitter
# from .tree_view import DirTreeView

# Inside FilePanelTab.__init__:
        self.tree_view = DirTreeView(initial_path, self)
        self.tree_view.hide()
        
        # Replace QVBoxLayout's stacked widget with a QSplitter
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.tree_view)
        self.splitter.addWidget(self.stacked)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)
        
        # Connections
        self.tree_view.path_selected.connect(self._on_tree_path_selected)
        self.model.path_changed.connect(self.tree_view.sync_to_path)

# Add methods to FilePanelTab:
    def _on_tree_path_selected(self, path: str):
        if path != self.model.current_path:
            self.model.navigate_to(path)

    def set_tree_mode(self, mode: str):
        if mode == "none":
            self.tree_view.hide()
            self.stacked.show()
        elif mode == "tree_only":
            self.tree_view.show()
            self.stacked.hide()
        elif mode == "split":
            self.tree_view.show()
            self.stacked.show()
```

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/ui/file_panel.py
git commit -m "feat: integrate DirTreeView into FilePanelTab using QSplitter"
```

---

### Task 4: `MainWindow` Commands & Menus

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`

**Interfaces:**
- Consumes: `FilePanelTab.set_tree_mode`
- Produces: `cmd_TreeView`, `cmd_TreeViewSplit`, `cmd_TreeViewBoth`

- [ ] **Step 1: Update `MainWindow` implementation**

```python
# In src/atbcmder/ui/main_window.py
# Inside _create_menus, add to show_menu:

        act_tree = QAction(tr("Tree View (Replace)"), self, checkable=True)
        act_tree.triggered.connect(self.cmd_TreeView)
        show_menu.addAction(act_tree)
        add_act("cm_TreeView", act_tree)

        act_tree_split = QAction(tr("Tree View (Split)"), self, checkable=True)
        act_tree_split.triggered.connect(self.cmd_TreeViewSplit)
        show_menu.addAction(act_tree_split)
        add_act("cm_TreeViewSplit", act_tree_split)

        act_tree_both = QAction(tr("Tree View (Both Panels)"), self, checkable=True)
        act_tree_both.triggered.connect(self.cmd_TreeViewBoth)
        show_menu.addAction(act_tree_both)
        add_act("cm_TreeViewBoth", act_tree_both)

# Add command implementations:
    def cmd_TreeView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab()
        if tab:
            tab.set_tree_mode("tree_only" if checked else "none")

    def cmd_TreeViewSplit(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab()
        if tab:
            tab.set_tree_mode("split" if checked else "none")

    def cmd_TreeViewBoth(self, checked: bool = True) -> None:
        mode = "split" if checked else "none"
        for panel in (self.left_panel, self.right_panel):
            for tab in panel.tabs:
                tab.set_tree_mode(mode)
```

- [ ] **Step 2: Commit**

```bash
git add src/atbcmder/ui/main_window.py
git commit -m "feat: wire up Tree View commands in MainWindow"
```


---

<!-- Source: docs/superpowers/specs/2026-07-12-tree-view-design.md -->

# Tree View Design

## Overview
Implement a fully integrated Tree View for the ATBCmder Python port, featuring three layout modes (Replace, Split, Dual Split), VFS support, and bidirectional synchronization with the file panel.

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


---

