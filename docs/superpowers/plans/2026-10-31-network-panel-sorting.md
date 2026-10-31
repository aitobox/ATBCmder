# Network Panel Sorting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix unresponsive column header click sorting in file panels, establish bi-directional sync between hotkeys/menu sorting and header sort indicators, and fix network VFS directory size/metadata sorting integrity.

**Architecture:** 
1. Enable `setSectionsClickable(True)` on `DividerHeaderView` inside `FileTableView` so header mouse clicks trigger column sort while preserving `HeaderResizeCursorController` boundary drag resizing.
2. Synchronize `table_view.horizontalHeader().setSortIndicator()` in `MainWindow._sort_active_panel` so keyboard shortcuts (`Ctrl+F3` ~ `Ctrl+F6`) and menu clicks update the visual sort arrow alongside model sorting.
3. Fix directory size mapping (`size = -1`) in `DirectoryLoader._load_network_vfs` so remote folders (SFTP, FTP, SMB, WebDAV) display `<DIR>` and sort correctly before files.
4. Add native `sort()` implementation to `VfsTableModel` to guarantee model interface consistency.

**Tech Stack:** Python 3.12+, PySide6 (Qt6), pytest, pytest-qt

**Spec:** `docs/superpowers/specs/2026-10-31-network-panel-sorting-design.md`

## Global Constraints
- Python 3.12+ with type hints everywhere (`-> None`, etc.).
- Cross-platform Qt (macOS, Linux, Windows), preserving macOS native menu bar and Fusion look.
- All tests must pass using `PYTHONPATH=src conda run -n ATBCmder pytest`.
- Zero new runtime third-party dependencies.
- All user-facing strings must use `tr()`/`safe_tr()`.

## Review Focus
1. Header column resize boundary click: clicking within 8px of a column separator must resize the column, not sort.
2. Header column body click: clicking outside the 8px separator must sort the column and toggle ascending/descending on repeated clicks.
3. Keyboard shortcut sorting visual sync: pressing `Ctrl+F6` (sort by size) must update both the file order and the header's sort indicator arrow to the Size column.
4. Remote directory size sorting: SFTP/FTP directories must have `size = -1` and stay grouped at top in `folders_first` mode, rather than mixing with 0-byte files.
5. Reverse sorting with `..`: the parent directory `..` entry must always stay at row 0 regardless of sort column or ascending/descending order.

---

### Task 1: Enable Header Clicking in `FileTableView`

**Files:**
- Modify: `src/atbcmder/ui/file_panel.py:98-105`
- Test: `tests/test_file_panel_sorting.py`

**Interfaces:**
- Consumes: `FileTableView`, `DividerHeaderView`
- Produces: `header.sectionsClickable() == True`, clicks on header sections emit `sortIndicatorChanged` and invoke `model.sort()`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_file_panel_sorting.py
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QPoint
from atbcmder.ui.file_panel import FileTableView
from atbcmder.core.fs_model import FileSystemModel, FileEntry

def test_file_table_view_header_sections_clickable(qtbot):
    model = FileSystemModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("b.txt", is_dir=False, size=200, mtime=100.0),
        FileEntry.virtual("a.txt", is_dir=False, size=500, mtime=200.0),
    ]
    view = FileTableView(model)
    qtbot.addWidget(view)
    header = view.horizontalHeader()
    
    assert header.sectionsClickable() is True

def test_file_table_view_header_click_triggers_sorting(qtbot):
    model = FileSystemModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("b.txt", is_dir=False, size=200, mtime=100.0),
        FileEntry.virtual("a.txt", is_dir=False, size=500, mtime=200.0),
    ]
    view = FileTableView(model)
    qtbot.addWidget(view)
    header = view.horizontalHeader()
    header.resizeSection(0, 100)
    header.resizeSection(1, 100)
    header.resizeSection(2, 100)

    # Click section 2 (Size column) body (pos 250 is inside section 2 [200, 300])
    pos = QPoint(header.sectionViewportPosition(2) + 50, 10)
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)

    assert model._sort_col == 2
    assert [e.name for e in model.entries] == ["..", "b.txt", "a.txt"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel_sorting.py -v`
Expected: FAIL with `assert header.sectionsClickable() is True` (assertion `assert False is True`).

- [ ] **Step 3: Implement `header.setSectionsClickable(True)` in `src/atbcmder/ui/file_panel.py`**

In `FileTableView.__init__`, immediately after `header = self.horizontalHeader()`:
```python
        self.setHorizontalHeader(DividerHeaderView(Qt.Orientation.Horizontal, self))
        header = self.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSectionsMovable(True)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel_sorting.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/file_panel.py tests/test_file_panel_sorting.py
git commit -m "fix(ui): enable sectionsClickable on DividerHeaderView in FileTableView"
```

---

### Task 2: Sync Shortcut & Menu Sorting with Header Sort Indicators

**Files:**
- Modify: `src/atbcmder/ui/main_window.py:4092-4140`
- Test: `tests/test_file_panel_sorting.py`

**Interfaces:**
- Consumes: `MainWindow._sort_active_panel`, `table_view.horizontalHeader().setSortIndicator`
- Produces: Visual sort indicator on header matches model sort column and order across all sorting actions

- [ ] **Step 1: Write the failing test**

```python
# Append to tests/test_file_panel_sorting.py
from atbcmder.ui.main_window import MainWindow

def test_main_window_sort_shortcuts_update_header_indicator(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    
    (tmp_path / "b.txt").write_text("bbb")
    (tmp_path / "a.txt").write_text("a")

    window = MainWindow()
    qtbot.addWidget(window)
    tab = window.active_panel.current_tab()
    tab.model.navigate_to(str(tmp_path))
    if tab.model._loader:
        tab.model._loader.wait(2000)

    header = tab.table_view.horizontalHeader()

    # Sort by Size via command
    window.cmd_SortBySize()
    assert tab.model._sort_col == 2
    assert header.sortIndicatorSection() == 2
    assert header.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder

    # Sort by Name via command
    window.cmd_SortByName()
    assert tab.model._sort_col == 0
    assert header.sortIndicatorSection() == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel_sorting.py::test_main_window_sort_shortcuts_update_header_indicator -v`
Expected: FAIL with `assert header.sortIndicatorSection() == 2` (was still 0).

- [ ] **Step 3: Update `_sort_active_panel` and panel-specific sort commands in `src/atbcmder/ui/main_window.py`**

In `MainWindow._sort_active_panel`:
```python
    def _sort_active_panel(self, col_index: int) -> None:
        panel = self.active_panel
        model = panel.current_model() if panel else None
        if model:
            order = Qt.SortOrder.AscendingOrder
            if model._sort_col == col_index:
                order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            tab = panel.current_tab() if panel else None
            if tab and hasattr(tab, "table_view") and tab.table_view:
                tab.table_view.horizontalHeader().setSortIndicator(col_index, order)
            model.sort(col_index, order)
```
Also update `cmd_ReverseOrder`, `cmd_LeftSortBy*`, and `cmd_RightSortBy*` to call `setSortIndicator(col, order)` on the corresponding panel tab's `horizontalHeader()`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel_sorting.py -v`
Expected: PASS (all tests pass).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/main_window.py tests/test_file_panel_sorting.py
git commit -m "fix(ui): synchronize header sort indicator with menu and hotkey sort commands"
```

---

### Task 3: Fix Network VFS Directory Entry Size and Metadata in `fs_model.py`

**Files:**
- Modify: `src/atbcmder/core/fs_model.py:598-610`
- Test: `tests/test_vfs_sorting.py`

**Interfaces:**
- Consumes: `DirectoryLoader._load_network_vfs`, `RemoteEntry`
- Produces: `FileEntry.virtual` for network dirs with `size = -1`, `is_dir = True`, preserving `mode`, `owner`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_vfs_sorting.py
from unittest.mock import MagicMock, patch
from PySide6.QtCore import Qt
from atbcmder.core.fs_model import DirectoryLoader, FileSystemModel, FileEntry
from atbcmder.vfs.base_network import RemoteEntry
from atbcmder.vfs.session_cache import VFSSessionCache

def test_load_network_vfs_directory_size_and_metadata():
    mock_driver = MagicMock()
    mock_driver.listdir.return_value = [
        RemoteEntry(name="sub_dir", path="/sub_dir", is_dir=True, size=-1, mtime=100.0, mode=0o755),
        RemoteEntry(name="zero.txt", path="/zero.txt", is_dir=False, size=0, mtime=200.0, mode=0o644),
        RemoteEntry(name="big.dat", path="/big.dat", is_dir=False, size=4096, mtime=300.0, mode=0o644),
    ]

    with patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance") as mock_vm:
        mock_vm.return_value.get_fs.side_effect = Exception("Force fallback driver")
        with patch.object(VFSSessionCache, "get_or_connect", return_value=mock_driver):
            loader = DirectoryLoader("vfs://sftp://test@host/remote", show_hidden=False)
            entries = loader._load_network_vfs()

            dir_entry = next(e for e in entries if e.name == "sub_dir")
            assert dir_entry.is_dir is True
            assert dir_entry.size == -1
            assert dir_entry.size_str == "<DIR>"
            assert dir_entry.mode == 0o755

def test_network_vfs_sort_by_size_folders_first():
    model = FileSystemModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("zero.txt", is_dir=False, size=0, mtime=200.0),
        FileEntry.virtual("sub_dir", is_dir=True, size=-1, mtime=100.0),
        FileEntry.virtual("big.dat", is_dir=False, size=4096, mtime=300.0),
    ]
    model.sort(2, Qt.SortOrder.AscendingOrder)
    names = [e.name for e in model.entries]
    # In folders_first mode, sub_dir should be grouped with dirs (after ..) before files zero.txt and big.dat
    assert names == ["..", "sub_dir", "zero.txt", "big.dat"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_vfs_sorting.py::test_load_network_vfs_directory_size_and_metadata -v`
Expected: FAIL with `assert dir_entry.size == -1` (was 0).

- [ ] **Step 3: Fix `size` and metadata assignment in `src/atbcmder/core/fs_model.py`**

In `src/atbcmder/core/fs_model.py` (around line 598):
```python
            size = -1 if rentry.is_dir else (rentry.size if rentry.size >= 0 else 0)
            fe = FileEntry.virtual(
                name=entry_name,
                path=full_path,
                is_dir=rentry.is_dir,
                size=size,
                mtime=rentry.mtime or 0.0,
            )
            fe.mode = getattr(rentry, "mode", 0) or 0
            fe.is_link = getattr(rentry, "is_link", False)
            entries.append(fe)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_vfs_sorting.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/fs_model.py tests/test_vfs_sorting.py
git commit -m "fix(vfs): preserve directory size as -1 and retain mode in network VFS loader"
```

---

### Task 4: Implement `sort()` in `VfsTableModel`

**Files:**
- Modify: `src/atbcmder/core/vfs_table_model.py`
- Test: `tests/test_vfs_sorting.py`

**Interfaces:**
- Consumes: `VfsTableModel.sort(column: int, order: Qt.SortOrder)`
- Produces: In-place sorting of `VfsTableModel._entries` with `layoutAboutToBeChanged` / `layoutChanged`

- [ ] **Step 1: Write the failing test**

```python
# Append to tests/test_vfs_sorting.py
from atbcmder.core.vfs_table_model import VfsTableModel

def test_vfs_table_model_sort():
    model = VfsTableModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("zeta.txt", is_dir=False, size=100, mtime=1000.0),
        FileEntry.virtual("alpha.txt", is_dir=False, size=5000, mtime=500.0),
        FileEntry.virtual("folder", is_dir=True, size=-1, mtime=2000.0),
    ]

    # Sort by Name (col 0)
    model.sort(0, Qt.SortOrder.AscendingOrder)
    assert [e.name for e in model.entries] == ["..", "folder", "alpha.txt", "zeta.txt"]

    # Sort by Size (col 1 in VfsTableModel: Name=0, Size=1, Ext=2, Date=3)
    model.sort(1, Qt.SortOrder.AscendingOrder)
    assert [e.name for e in model.entries] == ["..", "folder", "zeta.txt", "alpha.txt"]

    # Sort by Date (col 3 in VfsTableModel)
    model.sort(3, Qt.SortOrder.DescendingOrder)
    assert [e.name for e in model.entries] == ["..", "folder", "zeta.txt", "alpha.txt"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_vfs_sorting.py::test_vfs_table_model_sort -v`
Expected: FAIL with `AttributeError: 'VfsTableModel' object has no attribute 'sort'`.

- [ ] **Step 3: Implement `sort` in `src/atbcmder/core/vfs_table_model.py`**

In `VfsTableModel`:
- Add `_sort_col: int = 0` and `_sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder`.
- Implement `def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:`
  - Emit `self.layoutAboutToBeChanged`
  - Sort `self._entries`: keep `..` at index 0, group dirs first (or by config), sort by `column` (0=Name, 1=Size, 2=Ext, 3=Date)
  - Emit `self.layoutChanged`

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_vfs_sorting.py -v`
Expected: PASS (all tests pass).

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/core/vfs_table_model.py tests/test_vfs_sorting.py
git commit -m "feat(vfs): implement sort() method in VfsTableModel"
```

---

### Task 5: End-to-End Integration Test & Full Regression Verification

**Files:**
- Test: `tests/test_file_panel_sorting.py`

**Interfaces:**
- Consumes: All components from Tasks 1-4
- Produces: Automated proof that clicking header columns in an SFTP tab sorts files and updates indicators

- [ ] **Step 1: Write comprehensive end-to-end test**

```python
# Append to tests/test_file_panel_sorting.py
def test_network_vfs_panel_mouse_click_sorting_e2e(qtbot):
    mock_driver = MagicMock()
    mock_driver.listdir.return_value = [
        RemoteEntry(name="zeta.txt", path="/remote/zeta.txt", is_dir=False, size=100, mtime=1000.0),
        RemoteEntry(name="alpha.txt", path="/remote/alpha.txt", is_dir=False, size=5000, mtime=500.0),
        RemoteEntry(name="beta_dir", path="/remote/beta_dir", is_dir=True, size=-1, mtime=2000.0),
    ]

    with patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance") as mock_vm:
        mock_vm.return_value.get_fs.side_effect = Exception("Force fallback")
        with patch.object(VFSSessionCache, "get_or_connect", return_value=mock_driver):
            panel = FilePanel("/tmp")
            qtbot.addWidget(panel)
            tab = panel.current_tab()
            tab.model.navigate_to("vfs://sftp://user@host/remote")
            if tab.model._loader:
                tab.model._loader.wait(3000)

            header = tab.table_view.horizontalHeader()
            assert header.sectionsClickable() is True

            # Click Size column header body
            pos_size = QPoint(header.sectionViewportPosition(2) + 50, 10)
            QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos_size)

            assert tab.model._sort_col == 2
            assert [e.name for e in tab.model.entries] == ["..", "beta_dir", "zeta.txt", "alpha.txt"]
            assert header.sortIndicatorSection() == 2
```

- [ ] **Step 2: Run all sorting tests**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_file_panel_sorting.py tests/test_vfs_sorting.py -v`
Expected: PASS (all tests pass).

- [ ] **Step 3: Run existing sorting and VFS test suites to ensure zero regressions**

Run: `PYTHONPATH=src conda run -n ATBCmder pytest tests/test_sorting_commands.py tests/test_sort_natural_case.py tests/test_sort_folder_mode.py tests/test_vfs_panel_integration.py -v`
Expected: PASS (all tests pass).

- [ ] **Step 4: Commit**

```bash
git add tests/test_file_panel_sorting.py
git commit -m "test(vfs): add end-to-end integration test for network VFS header click sorting"
```
