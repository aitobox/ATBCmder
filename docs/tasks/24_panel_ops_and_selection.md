# Task: Panel Operations & Selection Management

## Overview

实现 Commands/Show/Mark 菜单中的面板操作和文件选择管理命令。
覆盖面板交换、目录视图切换、文件选择持久化、剪贴板复制等 18 个命令。

## Status

- **Priority**: High (A 组)
- **Total**: 18 commands — 🟡 Stub 12 / 🔴 Not Implemented 1 / 🔄 Alias 1
- 部分命令（cm_RegisterCommand、cm_DoAnyCmCommand 等）已有基础框架，需要填充具体逻辑。

## Requirements

### Part 1 — 面板操作 (Commands/Show, 8 commands)

| # | Command / Method | Menu | Pri | Cmplx | Description |
|---|------------------|------|-----|-------|-------------|
| 1 | `cm_Exchange` / `cmd_Exchange` | Commands | P0 | Low | 交换左右面板路径 |
| 2 | `cm_TargetEqualSource` / `cmd_TargetEqualSource` | Commands | P0 | Low | 目标面板路径 = 源面板路径 |
| 3 | `cm_HorizontalFilePanels` / `cmd_HorizontalFilePanels` | Show | P1 | Low | 切换水平/垂直面板布局 |
| 4 | `cm_QuickView` / `cmd_QuickView` | Show | P1 | Low | 快速查看面板 (预览选中文件) |
| 5 | `cm_CountDirContent` / `cmd_CountDirContent` | Commands | P1 | Low | 递归计算目录占用空间 |
| 6 | `cm_ColumnsView` / `cmd_ColumnsView` | Show | P1 | Med | 完整列视图 (详细列模式) |
| 7 | `cm_OpenVirtualFileSystemList` / `cmd_OpenVirtualFileSystemList` | Commands | P1 | High | VFS 挂载列表面板 |
| 8 | `cm_FlatView` / `cmd_FlatView` | Commands | P0 | Low→Med | 扁平视图 (展开所有子目录) |

### Part 2 — 选择管理 (Mark, 6 commands)

| # | Command / Method | Pri | Cmplx | Description |
|---|------------------|-----|-------|-------------|
| 1 | `cm_SaveSelection` / `cmd_SaveSelection` | P1 | Low | 内存中保存当前文件选择集 |
| 2 | `cm_RestoreSelection` / `cmd_RestoreSelection` | P1 | Low | 恢复上次保存的选择集 |
| 3 | `cm_SaveSelectionToFile` / `cmd_SaveSelectionToFile` | P2 | Low | 将选中文件名写入文本文件 |
| 4 | `cm_LoadSelectionFromFile` / `cmd_LoadSelectionFromFile` | P2 | Low | 从文本文件读取文件名并标记 |
| 5 | `cm_LoadSelectionFromClip` / `cmd_LoadSelectionFromClip` | P2 | Low | 从剪贴板读取文件名并标记 |
| 6 | `cm_CopyFileDetailsToClip` / `cmd_CopyFileDetailsToClip` | P1 | Med | 复制所有可见列到剪贴板 (TSV) |

## Architecture

### Data Model — Selection Persistence

```python
# In MainWindow
class MainWindow:
    _saved_selection: list[str]  = []  # filenames for Save/RestoreSelection
```

### Panel Operations — Architecture Diagram

```
MainWindow
├── Exchange:              swap left_panel.current_path ↔ right_panel.current_path
├── TargetEqualSource:     copy active_panel.current_path → opposite_panel
├── HorizontalFilePanels:  self.splitter.setOrientation(Qt.Vertical/Horizontal)
├── QuickView:             self._quick_view_panel.show() / hide()
├── CountDirContent:       self._recursive_size_calc(paths) → status bar + dialog
├── ColumnsView:           fs_model.set_columns(SortColumn.*) / toggle
├── FlatView:              fs_model.set_flat_view(True) + refresh
├── OpenVFSList:           VFSListDialog (references existing VFS mounts)
```

### FilePanel — QuickView Support

```
FilePanel
├── _quick_view_panel: QWidget (QTextEdit + QLabel for image preview)
├── toggle_quick_view(visible: bool) → None
├── _update_quick_view(entry: FileEntry) → None  (connected to selectionModel)
```

### fs_model — FlatView Support

```python
class FileSystemModel:
    _flat_view: bool = False
    _flat_entries: list[FileEntry] = []

    def set_flat_view(self, enabled: bool) -> None:
        self._flat_view = enabled
        if enabled:
            self._flat_entries = self._collect_all_entries_recursive(self._root_path)
        self.refresh()
```

## Implementation Plan

### Phase 1 — Low Complexity P0/P1 (~7 commands, 3d)

**1. cm_Exchange** (`main_window.py`):
```python
def cmd_Exchange(self) -> None:
    left_path = self.left_panel.current_model().current_path
    right_path = self.right_panel.current_model().current_path
    self.left_panel.navigate_to(right_path)
    self.right_panel.navigate_to(left_path)
```

**2. cm_TargetEqualSource** (`main_window.py`):
```python
def cmd_TargetEqualSource(self) -> None:
    target = self._opposite_panel()
    source_path = self.active_panel.current_model().current_path
    target.navigate_to(source_path)
```

**3. cm_HorizontalFilePanels** (`main_window.py`):
```python
def cmd_HorizontalFilePanels(self, checked: bool) -> None:
    if checked:
        self.splitter.setOrientation(Qt.Orientation.Horizontal)
    else:
        self.splitter.setOrientation(Qt.Orientation.Vertical)
```

**4. cm_CountDirContent** (`main_window.py`):
```python
def cmd_CountDirContent(self) -> None:
    entries = self.active_panel.current_model().selected_entries()
    if not entries:
        entries = [self.active_panel.current_model().current_entry()]
    total_size = 0
    file_count = 0
    dir_count = 0
    for entry in entries:
        if entry.is_dir:
            s, fc, dc = self._dir_size_worker(entry.path)
            total_size += s
            file_count += fc
            dir_count += dc
        else:
            total_size += entry.size
            file_count += 1
    QMessageBox.information(self, "Occupied Space",
        f"Total size: {format_size(total_size)}\nFiles: {file_count}\nDirs: {dir_count}")
```

**5/6. cm_SaveSelection / cm_RestoreSelection** (`main_window.py`):
```python
def cmd_SaveSelection(self) -> None:
    model = self.active_panel.current_model()
    self._saved_selection = [e.name for e in model.entries if model.is_selected(e)]

def cmd_RestoreSelection(self) -> None:
    model = self.active_panel.current_model()
    saved = set(self._saved_selection)
    for e in model.entries:
        if e.name in saved:
            model.set_selected(e, True)
```

**7. cm_SaveSelectionToFile / cm_LoadSelectionFromFile** (`main_window.py`):
```python
def cmd_SaveSelectionToFile(self) -> None:
    path, _ = QFileDialog.getSaveFileName(self, "Save Selection", "", "Text Files (*.txt)")
    if path:
        names = [e.name for e in self.active_panel.current_model().selected_entries()]
        with open(path, 'w') as f:
            f.write('\n'.join(names))

def cmd_LoadSelectionFromFile(self) -> None:
    path, _ = QFileDialog.getOpenFileName(self, "Load Selection", "", "Text Files (*.txt)")
    if path:
        with open(path) as f:
            names = set(f.read().splitlines())
        model = self.active_panel.current_model()
        model.deselect_all()
        for e in model.entries:
            if e.name in names:
                model.set_selected(e, True)
```

### Phase 2 — Medium Complexity P1 (~5 commands, 3d)

**8. cm_QuickView** (`file_panel.py`):
- 在 FilePanel 中添加 `QWidget` 分区 (QSplitter 下半部分)
- 显示文本文件预览 (QTextEdit, 前 200 行)
- 图片文件预览 (QLabel + QPixmap)
- 其他文件: 显示基本信息 (大小/日期/MIME)
- 通过 `selectionModel().selectionChanged` 信号更新

**9. cm_ColumnsView** (`fs_model.py`):
- 为 FileSystemModel 添加列配置: Name, Ext, Size, Date, Attr, Owner, Permissions
- `set_columns(config: ColumnConfig)` 添加/移除列
- 持久化列配置到 `config.py`

**10. cm_CopyFileDetailsToClip** (`main_window.py`):
```python
def cmd_CopyFileDetailsToClip(self) -> None:
    model = self.active_panel.current_model()
    entries = model.selected_entries() or [model.current_entry()]
    headers = ["Name", "Ext", "Size", "Date", "Attributes"]
    lines = ['\t'.join(headers)]
    for e in entries:
        row = [e.name, e.ext, format_size(e.size), e.modified_str,
               e.permissions_str or ""]
        lines.append('\t'.join(row))
    QApplication.clipboard().setText('\n'.join(lines))
```

**11. cm_LoadSelectionFromClip** (`main_window.py`):
```python
def cmd_LoadSelectionFromClip(self) -> None:
    text = QApplication.clipboard().text()
    names = set(line.strip() for line in text.splitlines() if line.strip()
                and not line.startswith('\t'))  # skip TSV headers
    model = self.active_panel.current_model()
    model.deselect_all()
    for e in model.entries:
        if e.name in names:
            model.set_selected(e, True)
```

**12. cm_FlatView — Flat View Implementation** (`fs_model.py` + `main_window.py`):
- 在 `FileSystemModel` 中添加 `set_flat_view(enabled, only_selected=False)`
- 递归扫描目录树，收集所有文件/子目录到一个扁平列表
- 实现 `_collect_all_entries_recursive(root_path)` → `list[FileEntry]`
- 带 `..` 虚拟条目 (parent path) 支持
- 支持"仅选中文件"模式 (`FlatViewSel`)

### Phase 3 — High Complexity P1 (~1 command, 2d)

**13. cm_OpenVirtualFileSystemList** (`ui/vfs_list.py`):
- 创建 `VFSListDialog(QDialog)`
- 显示所有已挂载的 VFS 连接: protocol, mount_point, status
- 操作: 刷新列表、断开连接、导航到挂载点
- 依赖 VFS 系统的 mount registry (task 01)

## Dependencies

| 依赖 | 说明 |
|------|------|
| `fs_model.py` | 需要扩展列配置系统、FlatView 支持 |
| `file_panel.py` | QuickView 面板集成、选中状态查询 API |
| VFS 系统 (task 01) | OpenVFSList 需访问 VFS mount registry |
| `archive_drivers.py` | (无直接依赖, FlatView 独立实现) |

## Files Affected

| File | Change | Phase |
|------|--------|-------|
| `src/atbcmder/ui/main_window.py` | 实现 ~12 cmd_* stubs | 1-3 |
| `src/atbcmder/ui/file_panel.py` | 添加 quick_view_panel, 选中状态方法 | 2 |
| `src/atbcmder/core/fs_model.py` | 列配置系统, FlatView 支持 | 2 |
| `src/atbcmder/ui/vfs_list.py` | New: VFS 列表对话框 | 3 |
| `src/atbcmder/tests/test_panel_ops.py` | New: 面板操作测试 | 1-3 |
