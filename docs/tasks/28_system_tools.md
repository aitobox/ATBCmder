# Task: System Tools — Terminal, Commands & Search

## Overview

实现系统终端启动、内部命令执行对话框、搜索多实例管理、后台操作队列查看器。

## Status

- **Priority**: Medium (E 组)
- **Total**: 6 commands — 🟡 Stub 1 / 🔴 Not Implemented 5

## Requirements

| # | Command / Method | Pri | Cmplx | Description |
|---|------------------|-----|-------|-------------|
| 1 | `cm_RunTerm` / `cmd_RunTerm` | P0 | Low | 在当前目录打开系统终端 |
| 2 | `cm_DoAnyCmCommand` / `cmd_DoAnyCmCommand` | P2 | Med | 输入命令名执行内部命令 |
| 3 | `cm_OperationsViewer` / `cmd_OperationsViewer` | P2 | Med | 后台文件操作队列/历史 |
| 4 | `cm_AddNewSearch` / `cmd_AddNewSearch` | P1 | Low | 打开新搜索对话框实例 |
| 5 | `cm_ViewSearches` / `cmd_ViewSearches` | P2 | Med | 管理活跃搜索实例 |
| 6 | `cm_DeleteSearches` / `cmd_DeleteSearches` | P2 | Low | 关闭所有搜索实例 |

## Architecture

### RunTerm

```python
# main_window.py

import os, sys, subprocess

def cmd_RunTerm(self) -> None:
    path = self.active_panel.current_model().current_path

    if sys.platform == "darwin":
        # macOS: open Terminal.app at current directory
        subprocess.Popen(["open", "-a", "Terminal", path])
    elif sys.platform == "linux":
        # Linux: try common terminal emulators
        for term in ["x-terminal-emulator", "gnome-terminal", "konsole",
                      "xfce4-terminal", "lxterminal", "xterm"]:
            try:
                subprocess.Popen([term], cwd=path, stderr=subprocess.DEVNULL)
                break
            except FileNotFoundError:
                continue
    elif sys.platform == "win32":
        subprocess.Popen(["cmd"], cwd=path)
```

### DoAnyCmCommand

```python
def cmd_DoAnyCmCommand(self, cmd_name: str = "", *args) -> None:
    """Execute an internal command by name, with optional input dialog."""
    if not cmd_name:
        # Show autocomplete dialog listing all available commands
        all_cmds = sorted(
            name for name, _ in self.command_registry.list_commands()
        )
        text, ok = QInputDialog.getItem(
            self, "Execute Internal Command",
            "Command:", all_cmds, 0, True  # editable
        )
        if not ok: return
        cmd_name = text

    # Resolve and execute
    if cmd_name.startswith("cmd_") or cmd_name.startswith("cm_"):
        self.command_registry.execute(cmd_name, *args)
    else:
        self.command_registry.execute(f"cm_{cmd_name}", *args)
```

### Multi-instance Search

```python
# main_window.py

class MainWindow:
    _active_searches: list[SearchDialog] = []

def cmd_AddNewSearch(self) -> None:
    """Open a new non-modal search dialog."""
    dlg = SearchDialog(self)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dlg.destroyed.connect(lambda: self._active_searches.remove(dlg))
    self._active_searches.append(dlg)
    dlg.show()  # Show non-modally

def cmd_ViewSearches(self) -> None:
    """Show popup menu of active search instances."""
    self._active_searches = [d for d in self._active_searches if d.isVisible()]
    if not self._active_searches:
        QMessageBox.information(self, "Searches", "No active search instances.")
        return

    menu = QMenu(self)
    for i, dlg in enumerate(self._active_searches):
        title = dlg.windowTitle() or f"Search {i+1}"
        act = menu.addAction(title)
        act.triggered.connect(lambda checked, d=dlg: d.raise_())
    menu.addSeparator()
    menu.addAction("Close All", self._close_all_searches)
    menu.exec(QCursor.pos())

def _close_all_searches(self) -> None:
    for dlg in self._active_searches:
        dlg.close()
    self._active_searches.clear()

def cmd_DeleteSearches(self) -> None:
    self._close_all_searches()
```

### OperationsViewer

```python
# src/atbcmder/ui/operations_viewer.py (New File)

class OperationsViewerDialog(QDialog):
    """Show queue and history of file operations."""

    operation_added = Signal(str, str, str)  # source, dest, status

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Operations Viewer")
        self.setMinimumSize(500, 300)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["#", "Source", "Destination", "Status", "Progress"]
        )
        self._table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self._table)

        btn_layout = QHBoxLayout()
        btn_layout.addWidget(QPushButton("Clear Finished", clicked=self._clear_finished))
        btn_layout.addWidget(QPushButton("Close", clicked=self.close))
        layout.addLayout(btn_layout)

    def add_operation(self, source: str, dest: str, status: str = "Pending") -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
        self._table.setItem(row, 1, QTableWidgetItem(source))
        self._table.setItem(row, 2, QTableWidgetItem(dest))
        self._table.setItem(row, 3, QTableWidgetItem(status))
        self._table.setItem(row, 4, QTableWidgetItem(""))

    def update_progress(self, row: int, percent: int) -> None:
        if 0 <= row < self._table.rowCount():
            self._table.setItem(row, 4, QTableWidgetItem(f"{percent}%"))
            self._table.setItem(row, 3, QTableWidgetItem("In Progress"))
```

> Note: `cmd_OperationsViewer` 已在 main_window.py 中定义为 `pass` stub。
> 实现时需要连接 `CopyMoveWorker` / `DeleteWorker` 的信号到 `OperationsViewerDialog.add_operation()`。

## Implementation Plan

### Phase 1 — RunTerm + AddNewSearch (2 commands, 0.5d)

- Platform-adaptive terminal launch
- Make SearchDialog non-modal capable
- `SearchDialog.setAttribute(Qt.WA_DeleteOnClose)` for cleanup

### Phase 2 — DoAnyCmCommand + ViewSearches (3 commands, 1.5d)

- `DoAnyCmCommand`: QInputDialog with autocomplete, delegates to CommandRegistry
- `ViewSearches`: popup menu listing active search instances
- `DeleteSearches`: close all search instances

### Phase 3 — OperationsViewer (1 command, 1d)

- Create `OperationsViewerDialog` with QTableWidget
- Connect `CopyMoveWorker.progress` / `finished` signals
- Show operation queue/history in real-time

## Dependencies

| 依赖 | 说明 |
|------|------|
| `ui/search_dlg.py` | 需支持非模态打开 + WA_DeleteOnClose |
| `core/commands.py` | CommandRegistry 需提供 `list_commands()` 方法 |
| `core/file_ops.py` | CopyMoveWorker/DeleteWorker progress signals |

## Files Affected

| File | Change | Phase |
|------|--------|-------|
| `src/atbcmder/ui/main_window.py` | Implement 6 cmd_* stubs | 1-3 |
| `src/atbcmder/ui/search_dlg.py` | Non-modal support | 1 |
| `src/atbcmder/ui/operations_viewer.py` | New: operations queue dialog | 3 |
| `src/atbcmder/core/commands.py` | Add `list_commands()` | 2 |
| `src/atbcmder/tests/test_system_tools.py` | New: tests | 1-3 |
