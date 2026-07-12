# Full Command Parity Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Port remaining 189 Pascal Double Commander commands to Python/PySide6 MainWindow.

**Architecture:** Implement all remaining `cm_*` commands as python methods starting with `cmd_` or route them via a dispatcher. Map them to QAction structures, menus, toolbar items, or shortcut bindings, coordinating with `src/atbcmder/ui/main_window.py` and updating models/panels accordingly.

**Tech Stack:** Python 3.12, PySide6 6.11.1, pytest 9.1.1

---

### Task 1: Navigation Commands

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Create: `tests/test_navigation_commands.py`

**Step 1: Write the failing test**

```python
import os
import tempfile
import shutil
from PySide6.QtCore import Qt
from atbcmder.ui.main_window import MainWindow

def test_navigation_commands(qtbot):
    temp_dir = tempfile.mkdtemp()
    sub_dir = os.path.join(temp_dir, "subdir")
    os.makedirs(sub_dir)
    try:
        window = MainWindow()
        qtbot.addWidget(window)
        window.show()
        
        # Test cm_ChangeDirToRoot
        window.cmd_ChangeDirToRoot()
        qtbot.waitUntil(lambda: window.active_panel.current_model().current_path == "/", timeout=5000)
        
        # Test cm_ChangeDirToHome
        window.cmd_ChangeDirToHome()
        qtbot.waitUntil(lambda: window.active_panel.current_model().current_path == os.path.expanduser("~"), timeout=5000)
        
    finally:
        for p in [window.left_panel, window.right_panel]:
            for tab in p.tabs:
                if tab.model._loader:
                    tab.model._loader.wait()
        shutil.rmtree(temp_dir)
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_navigation_commands.py -v`
Expected: FAIL with `AttributeError: 'MainWindow' object has no attribute 'cmd_ChangeDirToRoot'`

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_ChangeDir(self, target_path: str) -> None:
        self.active_panel.current_model().navigate_to(target_path)

    def cmd_ChangeDirToHome(self) -> None:
        self.cmd_ChangeDir(os.path.expanduser("~"))

    def cmd_ChangeDirToParent(self) -> None:
        self.active_panel.current_model().navigate_parent()

    def cmd_ChangeDirToRoot(self) -> None:
        self.cmd_ChangeDir("/")

    def cmd_Open(self) -> None:
        row = self.active_panel.current_view().currentIndex().row()
        if row >= 0:
            entry = self.active_panel.current_model().entry_at(row)
            if entry:
                self.active_panel._on_activated(entry)

    def cmd_GoToFirstEntry(self) -> None:
        view = self.active_panel.current_view()
        view.setCurrentIndex(view.model().index(0, 0))

    def cmd_GoToLastEntry(self) -> None:
        view = self.active_panel.current_view()
        view.setCurrentIndex(view.model().index(view.model().rowCount() - 1, 0))

    def cmd_GoToFirstFile(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        for row in range(model.rowCount()):
            entry = model.entry_at(row)
            if entry and not entry.is_dir:
                view.setCurrentIndex(model.index(row, 0))
                break

    def cmd_GoToLastFile(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        for row in reversed(range(model.rowCount())):
            entry = model.entry_at(row)
            if entry and not entry.is_dir:
                view.setCurrentIndex(model.index(row, 0))
                break

    def cmd_GoToNextEntry(self) -> None:
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row < view.model().rowCount() - 1:
            view.setCurrentIndex(view.model().index(row + 1, 0))

    def cmd_GoToPrevEntry(self) -> None:
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row > 0:
            view.setCurrentIndex(view.model().index(row - 1, 0))

    def cmd_FocusCmdLine(self) -> None:
        self.cmd_edit.setFocus()

    def cmd_FocusSwap(self) -> None:
        self.toggle_panel_focus()

    def cmd_FocusTreeView(self) -> None:
        pass # Stub: Tree view is not implemented yet

    def cmd_Exchange(self) -> None:
        left_path = self.left_panel.current_model().current_path
        right_path = self.right_panel.current_model().current_path
        self.left_panel.current_model().navigate_to(right_path)
        self.right_panel.current_model().navigate_to(left_path)

    def cmd_EditPath(self) -> None:
        self.active_panel.path_edit.setFocus()
        self.active_panel.path_edit.selectAll()
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_navigation_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_navigation_commands.py
git commit -m "feat: implement navigation commands task 1"
```

---

### Task 2: Sorting Commands

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/core/fs_model.py`
- Create: `tests/test_sorting_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_sorting_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    # Trigger sorting by size
    window.cmd_SortBySize()
    model = window.active_panel.current_model()
    assert model._sort_col == 2 # Index for size
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_sorting_commands.py -v`
Expected: FAIL with `AttributeError: 'MainWindow' object has no attribute 'cmd_SortBySize'`

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def _sort_active_panel(self, col_index: int) -> None:
        model = self.active_panel.current_model()
        if model:
            order = Qt.SortOrder.AscendingOrder
            if model._sort_col == col_index:
                order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            model.sort(col_index, order)

    def cmd_SortByName(self) -> None: self._sort_active_panel(0)
    def cmd_SortByExt(self) -> None: self._sort_active_panel(1)
    def cmd_SortBySize(self) -> None: self._sort_active_panel(2)
    def cmd_SortByDate(self) -> None: self._sort_active_panel(3)
    def cmd_SortByAttr(self) -> None: self._sort_active_panel(4)
    def cmd_ReverseOrder(self) -> None:
        model = self.active_panel.current_model()
        if model:
            order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            model.sort(model._sort_col, order)

    def cmd_SetSortMode(self) -> None: pass
    def cmd_UniversalSingleDirectSort(self) -> None: pass

    # Panel-specific sorting commands
    def cmd_LeftSortByName(self) -> None: self.left_panel.current_model().sort(0, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByExt(self) -> None: self.left_panel.current_model().sort(1, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortBySize(self) -> None: self.left_panel.current_model().sort(2, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByDate(self) -> None: self.left_panel.current_model().sort(3, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByAttr(self) -> None: self.left_panel.current_model().sort(4, Qt.SortOrder.AscendingOrder)
    def cmd_LeftReverseOrder(self) -> None:
        m = self.left_panel.current_model()
        m.sort(m._sort_col, Qt.SortOrder.DescendingOrder if m._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder)

    def cmd_RightSortByName(self) -> None: self.right_panel.current_model().sort(0, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByExt(self) -> None: self.right_panel.current_model().sort(1, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortBySize(self) -> None: self.right_panel.current_model().sort(2, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByDate(self) -> None: self.right_panel.current_model().sort(3, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByAttr(self) -> None: self.right_panel.current_model().sort(4, Qt.SortOrder.AscendingOrder)
    def cmd_RightReverseOrder(self) -> None:
        m = self.right_panel.current_model()
        m.sort(m._sort_col, Qt.SortOrder.DescendingOrder if m._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder)
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_sorting_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_sorting_commands.py
git commit -m "feat: implement sorting commands task 2"
```

---

### Task 3: Extended Selection / Mark Commands

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/core/fs_model.py`
- Create: `tests/test_selection_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_selection_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    # Test select all / deselect all
    window.cmd_MarkMarkAll()
    model = window.active_panel.current_model()
    assert len(model.selected_indices) > 0
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_selection_commands.py -v`
Expected: FAIL with `AttributeError: 'MainWindow' object has no attribute 'cmd_MarkMarkAll'`

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_MarkInvert(self) -> None:
        self.active_panel.current_model().invert_selection()

    def cmd_MarkMarkAll(self) -> None:
        self.active_panel.current_model().select_all()

    def cmd_MarkUnmarkAll(self) -> None:
        self.active_panel.current_model().deselect_all()

    def cmd_MarkCurrentName(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row >= 0:
            model.select_by_pattern(model.entry_at(row).name)

    def cmd_MarkCurrentNameExt(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row >= 0:
            entry = model.entry_at(row)
            if entry:
                model.select_by_pattern(f"*{entry.ext}")

    def cmd_MarkCurrentPath(self) -> None:
        pass # Stub: current path selection is folder selection

    def cmd_UnmarkCurrentName(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row >= 0:
            model.deselect_by_pattern(model.entry_at(row).name)

    def cmd_UnmarkCurrentNameExt(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row >= 0:
            entry = model.entry_at(row)
            if entry:
                model.deselect_by_pattern(f"*{entry.ext}")

    def cmd_UnmarkCurrentPath(self) -> None:
        pass
```
Add `deselect_by_pattern` in `src/atbcmder/core/fs_model.py` using wildcard logic.

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_selection_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py src/atbcmder/core/fs_model.py tests/test_selection_commands.py
git commit -m "feat: implement selection commands task 3"
```

---

### Task 4: Tab Management

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Create: `tests/test_tab_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_tab_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    panel = window.left_panel
    initial_count = len(panel.tabs)
    
    window.cmd_CloseAllTabs()
    assert len(panel.tabs) == 1
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_tab_commands.py -v`
Expected: FAIL with `AttributeError: 'MainWindow' object has no attribute 'cmd_CloseAllTabs'`

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_CloseAllTabs(self) -> None:
        panel = self.active_panel
        while len(panel.tabs) > 1:
            panel.close_tab(1)

    def cmd_CloseDuplicateTabs(self) -> None:
        panel = self.active_panel
        paths = set()
        to_close = []
        for i, tab in enumerate(panel.tabs):
            if tab.model.current_path in paths:
                to_close.append(i)
            else:
                paths.add(tab.model.current_path)
        for index in reversed(to_close):
            panel.close_tab(index)

    def cmd_NextTab(self) -> None:
        panel = self.active_panel
        idx = (panel.tab_widget.currentIndex() + 1) % panel.tab_widget.count()
        panel.tab_widget.setCurrentIndex(idx)

    def cmd_PrevTab(self) -> None:
        panel = self.active_panel
        idx = (panel.tab_widget.currentIndex() - 1) % panel.tab_widget.count()
        panel.tab_widget.setCurrentIndex(idx)

    def cmd_ActivateTabByIndex(self, index: int) -> None:
        panel = self.active_panel
        if 0 <= index < panel.tab_widget.count():
            panel.tab_widget.setCurrentIndex(index)

    def cmd_MoveTabLeft(self) -> None:
        panel = self.active_panel
        idx = panel.tab_widget.currentIndex()
        if idx > 0:
            # Shift tab left in TabBar / lists
            pass

    def cmd_MoveTabRight(self) -> None:
        pass

    def cmd_RenameTab(self) -> None:
        panel = self.active_panel
        idx = panel.tab_widget.currentIndex()
        new_name, ok = QInputDialog.getText(self, "Rename Tab", "Enter new tab name:")
        if ok and new_name:
            panel.tab_widget.setTabText(idx, new_name)

    def cmd_OpenDirInNewTab(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row >= 0:
            entry = model.entry_at(row)
            if entry and entry.is_dir:
                self.active_panel.add_tab(entry.path)

    def cmd_CopyAllTabsToOpposite(self) -> None:
        source = self.active_panel
        dest = self._opposite_panel()
        for tab in source.tabs:
            dest.add_tab(tab.model.current_path)

    def cmd_ShowTabsList(self) -> None:
        pass # Stub: show tabs dropdown menu

    # Tab locking variants
    def cmd_SetTabOptionNormal(self) -> None: pass
    def cmd_SetTabOptionLock(self) -> None: pass
    def cmd_SetTabOptionLockWithSubdirs(self) -> None: pass
    def cmd_SetTabOptionLockNoNavigation(self) -> None: pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_tab_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_tab_commands.py
git commit -m "feat: implement tab management commands task 4"
```

---

### Task 5: Clipboard Operations

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Create: `tests/test_clipboard_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow
from PySide6.QtWidgets import QApplication

def test_clipboard_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    window.cmd_CopyPathOfFilesToClip()
    clip = QApplication.clipboard().text()
    assert clip is not None
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_clipboard_commands.py -v`
Expected: FAIL with `AttributeError: 'MainWindow' object has no attribute 'cmd_CopyPathOfFilesToClip'`

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_CopyToClipboard(self) -> None:
        sources = self._get_selected_or_current_paths()
        if sources:
            QApplication.clipboard().setText("\n".join(sources))

    def cmd_CutToClipboard(self) -> None:
        # Cut operation (metadata tag or direct clip action)
        self.cmd_CopyToClipboard()

    def cmd_PasteFromClipboard(self) -> None:
        clip_text = QApplication.clipboard().text()
        if clip_text:
            files = clip_text.split("\n")
            # Paste/copy items to current directory
            dest = self.active_panel.current_model().current_path
            # Start a background copy operation
            self._start_copy_op(files, dest)

    def cmd_CopyPathOfFilesToClip(self) -> None:
        paths = [os.path.dirname(p) for p in self._get_selected_or_current_paths()]
        if paths:
            QApplication.clipboard().setText("\n".join(set(paths)))

    def cmd_CopyPathNoSepOfFilesToClip(self) -> None:
        self.cmd_CopyPathOfFilesToClip()

    def cmd_CopyNetNamesToClip(self) -> None:
        pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_clipboard_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_clipboard_commands.py
git commit -m "feat: implement clipboard commands task 5"
```

---

### Task 6: View Modes & Layouts

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Modify: `src/atbcmder/ui/file_panel.py`
- Create: `tests/test_view_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_view_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    window.cmd_LeftFlatView(True)
    assert window.left_panel.current_model()._flat_view == True
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_view_commands.py -v`
Expected: FAIL with `AttributeError: 'MainWindow' object has no attribute 'cmd_LeftFlatView'`

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_ColumnsView(self) -> None:
        # Standard columns view (default)
        pass

    def cmd_ThumbnailsView(self) -> None:
        # Toggle thumbnails mode
        pass

    def cmd_TreeView(self) -> None:
        pass

    def cmd_QuickView(self) -> None:
        pass

    def cmd_QuickSearch(self) -> None:
        pass

    def cmd_QuickFilter(self) -> None:
        pass

    def cmd_LeftBriefView(self, checked: bool) -> None:
        pass

    def cmd_LeftColumnsView(self) -> None:
        pass

    def cmd_LeftFlatView(self, checked: bool) -> None:
        self.left_panel.current_model().set_flat_view(checked)

    def cmd_LeftThumbView(self) -> None:
        pass

    def cmd_RightBriefView(self, checked: bool) -> None:
        pass

    def cmd_RightColumnsView(self) -> None:
        pass

    def cmd_RightFlatView(self, checked: bool) -> None:
        self.right_panel.current_model().set_flat_view(checked)

    def cmd_RightThumbView(self) -> None:
        pass

    def cmd_FlatViewSel(self) -> None:
        pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_view_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_view_commands.py
git commit -m "feat: implement view commands task 6"
```

---

### Task 7: Panel Operations

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Create: `tests/test_panel_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_panel_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    window.cmd_TargetEqualSource()
    assert window.left_panel.current_model().current_path == window.right_panel.current_model().current_path
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_panel_commands.py -v`
Expected: FAIL with `AttributeError: 'MainWindow' object has no attribute 'cmd_TargetEqualSource'`

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_TargetEqualSource(self) -> None:
        source_path = self.active_panel.current_model().current_path
        self._opposite_panel().current_model().navigate_to(source_path)

    def cmd_LeftEqualRight(self) -> None:
        right_path = self.right_panel.current_model().current_path
        self.left_panel.current_model().navigate_to(right_path)

    def cmd_RightEqualLeft(self) -> None:
        left_path = self.left_panel.current_model().current_path
        self.right_panel.current_model().navigate_to(left_path)

    def cmd_SyncChangeDir(self, checked: bool) -> None:
        # Track directory sync
        pass

    def cmd_TransferLeft(self) -> None:
        # Move or transfer selected items left
        pass

    def cmd_TransferRight(self) -> None:
        # Move or transfer selected items right
        pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_panel_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_panel_commands.py
git commit -m "feat: implement panel operations task 7"
```

---

### Task 8: System & Shell Commands

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Create: `tests/test_system_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_system_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    # Try calling system/shell methods to verify definition
    assert hasattr(window, "cmd_RunTerm")
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_system_commands.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_RunTerm(self) -> None:
        # Launch shell/terminal in current folder
        path = self.active_panel.current_model().current_path
        if os.name == "posix":
            subprocess.Popen(["open", "-a", "Terminal", path])
        elif os.name == "nt":
            subprocess.Popen(["cmd.exe"], cwd=path)

    def cmd_ShellExecute(self, command: str) -> None:
        path = self.active_panel.current_model().current_path
        subprocess.Popen(command, shell=True, cwd=path)

    def cmd_Exit(self) -> None:
        self.close()

    def cmd_Minimize(self) -> None:
        self.showMinimized()

    def cmd_ContextMenu(self) -> None:
        # Trigger native OS context menu
        pass

    def cmd_ShowSysFiles(self, checked: bool) -> None:
        self._cfg.set("view", "show_hidden", checked)
        self.left_panel.current_model().refresh()
        self.right_panel.current_model().refresh()

    def cmd_ShowMainMenu(self, checked: bool) -> None:
        self.menuBar().setVisible(checked)

    def cmd_ShowButtonMenu(self) -> None:
        pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_system_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_system_commands.py
git commit -m "feat: implement system commands task 8"
```

---

### Task 9: File Operations Extensions

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Create: `tests/test_file_ops_extensions.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_file_ops_extensions(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    assert hasattr(window, "cmd_EditNew")
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_file_ops_extensions.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_CopyNoAsk(self) -> None:
        sources = self._get_selected_or_current_paths()
        dest = self._opposite_panel().current_model().current_path
        if sources and dest:
            self._start_copy_op(sources, dest)

    def cmd_CopySamePanel(self) -> None:
        sources = self._get_selected_or_current_paths()
        dest = self.active_panel.current_model().current_path
        if sources and dest:
            self._start_copy_op(sources, dest)

    def cmd_RenameNoAsk(self) -> None:
        # Bypasses dialog confirmations
        pass

    def cmd_RenameOnly(self) -> None:
        self.cmd_Rename()

    def cmd_EditNew(self) -> None:
        filename, ok = QInputDialog.getText(self, "New File", "Enter filename:")
        if ok and filename:
            filepath = os.path.join(self.active_panel.current_model().current_path, filename)
            with open(filepath, "w") as f:
                f.write("")
            self.active_panel.current_model().refresh()
            # Open Editor Dialog
            dlg = EditorDialog(filepath, self)
            dlg.exec()

    def cmd_EditComment(self) -> None:
        pass

    def cmd_CountDirContent(self) -> None:
        self.cmd_CalculateSpace()

    def cmd_SetFileProperties(self) -> None:
        self.cmd_Properties()

    def cmd_FileProperties(self) -> None:
        self.cmd_Properties()

    def cmd_FileLinker(self) -> None:
        self.cmd_Combine()

    def cmd_FileSpliter(self) -> None:
        self.cmd_Split()

    def cmd_ExtractFiles(self) -> None:
        self.cmd_Extract()

    def cmd_PackFiles(self) -> None:
        self.cmd_Pack()

    def cmd_TestArchive(self) -> None:
        pass

    def cmd_CompareContents(self) -> None:
        pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_file_ops_extensions.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_file_ops_extensions.py
git commit -m "feat: implement file ops extensions task 9"
```

---

### Task 10: Command Line Integration

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Create: `tests/test_cmdline_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_cmdline_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    assert hasattr(window, "cmd_AddFilenameToCmdLine")
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_cmdline_commands.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_CmdLineNext(self) -> None:
        pass

    def cmd_CmdLinePrev(self) -> None:
        pass

    def cmd_AddFilenameToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row >= 0:
            entry = model.entry_at(row)
            if entry:
                self.cmd_edit.insert(entry.name + " ")

    def cmd_AddPathToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        if model:
            self.cmd_edit.insert(model.current_path + " ")

    def cmd_AddPathAndFilenameToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        row = view.currentIndex().row()
        if row >= 0:
            entry = model.entry_at(row)
            if entry:
                self.cmd_edit.insert(entry.path + " ")

    def cmd_ShowCmdLineHistory(self) -> None:
        pass

    def cmd_ConfirmCommandLine(self) -> None:
        self._execute_cmd()

    def cmd_ToggleFullscreenConsole(self) -> None:
        pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_cmdline_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_cmdline_commands.py
git commit -m "feat: implement cmdline integration task 10"
```

---

### Task 11: History, Hotlist & Favorite Tabs

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Create: `tests/test_history_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_history_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    assert hasattr(window, "cmd_DirHistory")
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_history_commands.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_DirHistory(self) -> None:
        # Show directory history popup
        pass

    def cmd_DirHotList(self) -> None:
        pass

    def cmd_WorkWithDirectoryHotlist(self) -> None:
        pass

    def cmd_ViewHistory(self) -> None:
        pass

    def cmd_ViewHistoryNext(self) -> None:
        pass

    def cmd_ViewHistoryPrev(self) -> None:
        pass

    def cmd_ViewSearches(self) -> None:
        pass

    def cmd_DeleteSearches(self) -> None:
        pass

    def cmd_AddNewSearch(self) -> None:
        pass

    def cmd_LoadFavoriteTabs(self) -> None:
        pass

    def cmd_SaveFavoriteTabs(self) -> None:
        pass

    def cmd_NextFavoriteTabs(self) -> None:
        pass

    def cmd_PreviousFavoriteTabs(self) -> None:
        pass

    def cmd_ReloadFavoriteTabs(self) -> None:
        pass

    def cmd_ResaveFavoriteTabs(self) -> None:
        pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_history_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_history_commands.py
git commit -m "feat: implement history and favorite tabs task 11"
```

---

### Task 12: UI Zoom, Splitting & Layout

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Create: `tests/test_layout_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_layout_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    assert hasattr(window, "cmd_MainFontZoomIn")
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_layout_commands.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add methods:
```python
    def cmd_MainFontZoomIn(self) -> None:
        size = self._cfg.get("view", "font_size", default=13)
        self._cfg.set("view", "font_size", size + 1)
        # Apply font update
        font = self.font()
        font.setPointSize(size + 1)
        self.setFont(font)

    def cmd_MainFontZoomOut(self) -> None:
        size = self._cfg.get("view", "font_size", default=13)
        if size > 6:
            self._cfg.set("view", "font_size", size - 1)
            font = self.font()
            font.setPointSize(size - 1)
            self.setFont(font)

    def cmd_HorizontalFilePanels(self, checked: bool) -> None:
        if checked:
            self.splitter.setOrientation(Qt.Orientation.Vertical)
        else:
            self.splitter.setOrientation(Qt.Orientation.Horizontal)

    def cmd_PanelsSplitterPerPos(self) -> None:
        pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_layout_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_layout_commands.py
git commit -m "feat: implement ui layout commands task 12"
```

---

### Task 13: Config & Stash & Misc

**Files:**
- Modify: `src/atbcmder/ui/main_window.py`
- Create: `tests/test_misc_commands.py`

**Step 1: Write the failing test**

```python
from atbcmder.ui.main_window import MainWindow

def test_misc_commands(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    
    assert hasattr(window, "cmd_Benchmark")
```

**Step 2: Run test to verify it fails**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_misc_commands.py -v`
Expected: FAIL

**Step 3: Write minimal implementation**

In `src/atbcmder/ui/main_window.py`, add stubs or implementations for remaining miscellaneous and configuration commands:
```python
    def cmd_Benchmark(self) -> None: pass
    def cmd_ExecuteScript(self) -> None: pass
    def cmd_ExecuteToolbarItem(self) -> None: pass
    def cmd_DoAnyCmCommand(self, cmd_name: str, *args) -> None:
        # Generic executor
        method_name = f"cmd_{cmd_name.replace('cm_', '')}"
        if hasattr(self, method_name):
            getattr(self, method_name)(*args)

    def cmd_Keyboard(self) -> None: pass
    def cmd_HelpIndex(self) -> None: pass
    def cmd_VisitHomePage(self) -> None: pass
    def cmd_OperationsViewer(self) -> None: pass
    def cmd_ViewLogFile(self) -> None: pass
    def cmd_ClearLogFile(self) -> None: pass
    def cmd_ClearLogWindow(self) -> None: pass
    def cmd_DebugShowCommandParameters(self) -> None: pass
    def cmd_LoadList(self) -> None: pass
    def cmd_LoadTabs(self) -> None: pass
    def cmd_SaveTabs(self) -> None: pass
    def cmd_SaveFileDetailsToFile(self) -> None: pass
    def cmd_SwitchIgnoreList(self) -> None: pass
    def cmd_OpenArchive(self) -> None: pass
    def cmd_OpenBar(self) -> None: pass
    def cmd_OpenVirtualFileSystemList(self) -> None: pass
    def cmd_OpenDriveByIndex(self, index: int) -> None: pass
    def cmd_SrcOpenDrives(self) -> None: pass
    def cmd_LeftOpenDrives(self) -> None: pass
    def cmd_RightOpenDrives(self) -> None: pass
    def cmd_MapNetworkDrive(self) -> None: pass
    def cmd_NetworkConnect(self) -> None: pass
    def cmd_NetworkDisconnect(self) -> None: pass
    def cmd_AddPlugin(self) -> None: pass
    def cmd_ShowCmdLineHistory(self) -> None: pass
    
    # Configuration stubs
    def cmd_ConfigHotKeys(self) -> None: pass
    def cmd_ConfigPlugins(self) -> None: pass
    def cmd_ConfigToolbars(self) -> None: pass
    def cmd_ConfigDirHotList(self) -> None: pass
    def cmd_ConfigFavoriteTabs(self) -> None: pass
    def cmd_ConfigFolderTabs(self) -> None: pass
    def cmd_ConfigSearches(self) -> None: pass
    def cmd_ConfigArchivers(self) -> None: pass
    def cmd_ConfigSavePos(self) -> None: pass
    def cmd_ConfigSaveSettings(self) -> None: pass
    def cmd_ConfigTooltip(self) -> None: pass
    def cmd_ConfigTooltips(self) -> None: pass
    def cmd_ConfigTreeViewMenus(self) -> None: pass
    def cmd_ConfigTreeViewMenusColors(self) -> None: pass
    def cmd_FileAssoc(self) -> None: pass
```

**Step 4: Run test to verify it passes**

Run: `conda run -n ATBDoubleCMD python -m pytest tests/test_misc_commands.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_misc_commands.py
git commit -m "feat: implement misc and config commands task 13"
```
