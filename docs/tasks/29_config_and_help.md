# Task: Configuration & Help System

## Overview

实现配置保存/持久化、文件关联编辑器、归档器配置页、快捷键参考、帮助系统。

## Status

- **Priority**: Medium (F 组)
- **Total**: 8 commands — 🟡 Stub 5 / 🔴 Not Implemented 3
- 部分命令引用已有 task: task 11 (FileAssoc), task 20 (HelpIndex)

## Requirements

| # | Command / Method | Pri | Cmplx | Description | Task Ref |
|---|------------------|-----|-------|-------------|----------|
| 1 | `cm_FileAssoc` / `cmd_FileAssoc` | P1 | Med | 文件关联编辑器 | 11 |
| 2 | `cm_ConfigArchivers` / `cmd_ConfigArchivers` | P2 | Med | 归档器配置参数页 | |
| 3 | `cm_ConfigSavePos` / `cmd_ConfigSavePos` | P2 | Low | 保存当前窗口位置 | |
| 4 | `cm_ConfigSaveSettings` / `cmd_ConfigSaveSettings` | P2 | Low | 保存所有设置到 XML | |
| 5 | `cm_HelpIndex` / `cmd_HelpIndex` | P2 | Med | 帮助内容索引 | 20 |
| 6 | `cm_Keyboard` / `cmd_Keyboard` | P2 | Low | 显示快捷键参考 | |
| 7 | `cm_VisitHomePage` / `cmd_VisitHomePage` | P2 | Low | 浏览器打开官网 | |
| 8 | `cm_DebugShowCommandParameters` / `cmd_DebugShowCommandParameters` | P2 | Low | 调试：显示命令参数 | |

## Architecture

### ConfigSavePos / ConfigSaveSettings

```python
# main_window.py

def cmd_ConfigSavePos(self) -> None:
    """Save current window geometry to config."""
    cfg = Config()
    cfg.set("window", "x", self.x())
    cfg.set("window", "y", self.y())
    cfg.set("window", "width", self.width())
    cfg.set("window", "height", self.height())
    cfg.save()
    self.statusBar().showMessage("Window position saved.", 3000)

def cmd_ConfigSaveSettings(self) -> None:
    """Persist all current settings to doublecmd.xml."""
    Config().save()
    self.statusBar().showMessage("Settings saved.", 3000)
```

### Keyboard Reference

```python
def cmd_Keyboard(self) -> None:
    """Show keyboard shortcuts reference dialog."""
    dlg = QDialog(self)
    dlg.setWindowTitle(tr("Keyboard Shortcuts"))
    dlg.setMinimumSize(600, 400)

    layout = QVBoxLayout(dlg)

    # Filter bar
    filter_edit = QLineEdit()
    filter_edit.setPlaceholderText(tr("Filter commands..."))
    layout.addWidget(filter_edit)

    # Table
    table = QTableWidget()
    table.setColumnCount(3)
    table.setHorizontalHeaderLabels([
        tr("Command"), tr("Description"), tr("Shortcut")
    ])
    table.horizontalHeader().setStretchLastSection(True)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSortingEnabled(True)
    layout.addWidget(table)

    # Load hotkeys
    hotkey_mgr = HotkeyManager()
    all_bindings = hotkey_mgr.get_all_context_bindings()

    for context, bindings in all_bindings.items():
        for cmd_name, key_seq in sorted(bindings.items()):
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(cmd_name))
            table.setItem(row, 1, QTableWidgetItem(context))
            table.setItem(row, 2, QTableWidgetItem(key_seq))

    # Filter functionality
    filter_edit.textChanged.connect(
        lambda text: [
            table.setRowHidden(i, text.lower() not in
                table.item(i, 0).text().lower())
            for i in range(table.rowCount())
        ]
    )

    # Close button
    btn_close = QPushButton(tr("Close"))
    btn_close.clicked.connect(dlg.close)
    layout.addWidget(btn_close)

    dlg.exec()
```

### VisitHomePage

```python
def cmd_VisitHomePage(self) -> None:
    """Open the official Double Commander website in the default browser."""
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtCore import QUrl
    QDesktopServices.openUrl(QUrl("https://doublecmd.sourceforge.io"))
```

### ConfigArchivers

```python
def cmd_ConfigArchivers(self) -> None:
    """Open Options dialog scrolled to the Packer (archiver) page."""
    dlg = OptionsDialog(self)
    # Find the Packer page index
    for i, page in enumerate(dlg._pages):
        if getattr(page, 'page_title', '') == "Packer":
            dlg._list.setCurrentRow(i)
            break
    dlg.exec()
```

### FileAssoc (delegates to task 11)

```python
def cmd_FileAssoc(self) -> None:
    """Open file associations configuration."""
    # Option A: Open a dedicated dialog
    # (deferred to task 11_file_associations.md)
    from ..ui.file_assoc_dlg import FileAssocDialog
    dlg = FileAssocDialog(self)
    dlg.exec()

    # Option B (interim): Open Options dialog
    # dlg = OptionsDialog(self)
    # Navigate to File Associations page
```

### HelpIndex (delegates to task 20)

```python
def cmd_HelpIndex(self) -> None:
    """Open help contents."""
    # Deferred to task 20_help_system.md
    QMessageBox.information(
        self, tr("Help"),
        tr("Help system is under development.\n"
           "Visit https://doublecmd.sourceforge.io for documentation.")
    )
```

### DebugShowParameters

```python
def cmd_DebugShowCommandParameters(self) -> None:
    """Debug tool: show parameters of the last executed command."""
    # Useful for development — show what args/cmd was last dispatched
    info = self.command_registry.get_last_executed()
    if info:
        text = f"Command: {info.name}\nArgs: {info.args}\nKwargs: {info.kwargs}"
    else:
        text = "No command executed yet."
    QMessageBox.information(self, "Command Parameters", text)
```

## Implementation Plan

### Phase 1 — Low Complexity (4 commands, 0.5d)

1. **ConfigSavePos**: save `x/y/width/height` to config
2. **ConfigSaveSettings**: call `Config().save()`, show status message
3. **VisitHomePage**: `QDesktopServices.openUrl`
4. **DebugShowCommandParameters**: read last command from registry

### Phase 2 — Keyboard Reference (1 command, 1d)

- Create `KeyboardDialog` with QTableWidget
- Read ALL bindings from HotkeyManager (with `get_all_context_bindings()` additions needed)
- Filter/search functionality
- Sortable columns

### Phase 3 — ConfigArchivers + FileAssoc + Help (3 commands, 2d)

- **ConfigArchivers**: navigate OptionsDialog to Packer page
- **FileAssoc** → task 11 (file association config dialog)
- **HelpIndex** → task 20 (help content viewer)

## Dependencies

| 依赖 | 说明 | 关联 |
|------|------|------|
| `core/hotkeys.py` | 需添加 `get_all_context_bindings()` | Phase 2 |
| `core/commands.py` | 需添加 `get_last_executed()` | Phase 1 |
| `ui/options/options_dialog.py` | 页面索引导航 | Phase 3 |
| `ui/file_assoc_dlg.py` | New (task 11) | Phase 3 |
| `ui/help_viewer.py` | New (task 20) | Phase 3 |

## Files Affected

| File | Change | Phase |
|------|--------|-------|
| `src/atbcmder/ui/main_window.py` | Implement 8 cmd_* stubs | 1-3 |
| `src/atbcmder/core/hotkeys.py` | Add `get_all_context_bindings()` | 2 |
| `src/atbcmder/core/commands.py` | Add `get_last_executed()`, `list_commands()` | 1-2 |
| `src/atbcmder/tests/test_config_help.py` | New: tests | 1-3 |
