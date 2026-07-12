# Task: File Properties & Archive Testing

## Overview

实现文件属性编辑/查看、权限时间戳修改、文件注释编辑、归档完整性测试。

## Status

- **Priority**: High (D 组)
- **Total**: 4 commands — 🟡 Stub 2 / 🔴 Not Implemented 2

## Requirements

| # | Command / Method | Pri | Cmplx | Description |
|---|------------------|-----|-------|-------------|
| 1 | `cm_FileProperties` / `cmd_FileProperties` | P0 | Low | 显示文件属性对话框 |
| 2 | `cm_SetFileProperties` / `cmd_SetFileProperties` | P0 | Med | 编辑文件属性 (权限/时间戳) |
| 3 | `cm_EditComment` / `cmd_EditComment` | P2 | Med | 编辑文件描述注释 |
| 4 | `cm_TestArchive` / `cmd_TestArchive` | P1 | Med | 测试归档文件完整性 |

## Architecture

### Delegation

```python
# cm_FileProperties: alias → delegates to existing PropertiesDialog
def cmd_FileProperties(self) -> None:
    self.cmd_Properties()  # Opens PropertiesDialog with entry details

# cm_SetFileProperties: alias → delegates but also opens edit dialog
def cmd_SetFileProperties(self) -> None:
    self.cmd_Properties()  # Also shows attribute editing capabilities
```

> Note: `cmd_FileProperties` and `cmd_SetFileProperties` currently both call `cmd_Properties()`.
> `SetFileProperties` should eventually open a dialog that allows **editing** attributes,
> while `FileProperties` is read-only display.

### SetAttributesDialog

```python
# src/atbcmder/ui/set_attributes_dlg.py (New File)

class SetAttributesDialog(QDialog):
    """Edit file permissions, owner, and timestamps."""
    def __init__(self, entries: list[FileEntry], parent=None):
        super().__init__(parent)
        self._entries = entries
        self.setWindowTitle("Change Attributes")
        self.setMinimumWidth(450)
        self._build_ui()
        self._load_current_values()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # File list
        self._file_label = QLabel()
        layout.addWidget(self._file_label)

        # Permissions (Unix-style)
        perm_group = QGroupBox("Permissions")
        perm_layout = QGridLayout(perm_group)

        # Owner: rwx  Group: rwx  Other: rwx
        self._owner_r = QCheckBox("Read")    # row 0, col 0
        self._owner_w = QCheckBox("Write")   # row 0, col 1
        self._owner_x = QCheckBox("Execute") # row 0, col 2
        ...
        layout.addWidget(perm_group)

        # Timestamps
        time_group = QGroupBox("Timestamps")
        time_layout = QFormLayout(time_group)
        self._modified_dt = QDateTimeEdit()
        self._accessed_dt = QDateTimeEdit()
        time_layout.addRow("Modified:", self._modified_dt)
        time_layout.addRow("Accessed:", self._accessed_dt)
        layout.addWidget(time_group)

        # Buttons
        btn_box = QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        btn_box.button(QDialogButtonBox.Apply).clicked.connect(self._apply)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def _apply(self) -> None:
        """Apply permission and timestamp changes to all entries."""
        mode = 0
        if self._owner_r.isChecked(): mode |= stat.S_IRUSR
        if self._owner_w.isChecked(): mode |= stat.S_IWUSR
        # ... (build mode from checkboxes)
        for entry in self._entries:
            os.chmod(entry.path, mode)
            if self._modified_dt.isModified():
                ts = self._modified_dt.dateTime().toSecsSinceEpoch()
                os.utime(entry.path, (ts, ts))
```

### EditComment Storage

```python
# src/atbcmder/core/file_comment.py (New File)

class FileCommentStorage:
    """Store per-file descriptions using descript.ion or xattr."""
    @staticmethod
    def get_comment(path: str) -> str:
        # Option A: descript.ion file in directory
        desc_file = Path(path).parent / "descript.ion"
        if desc_file.exists():
            for line in desc_file.read_text(errors='ignore').splitlines():
                if '\t' in line or '  ' in line:
                    # Format: "filename  description"
                    pass

        # Option B: xattr (macOS/Linux)
        try:
            return os.getxattr(path, "user.comment").decode("utf-8")
        except (OSError, AttributeError):
            return ""

    @staticmethod
    def set_comment(path: str, comment: str) -> None:
        try:
            os.setxattr(path, "user.comment", comment.encode("utf-8"))
        except (OSError, AttributeError):
            # Fallback: store in config
            cfg = Config()
            comments = cfg.get("comments", default={})
            comments[path] = comment
            cfg.set("comments", comments)
            cfg.save()
```

### TestArchive

```python
# main_window.py
def cmd_TestArchive(self) -> None:
    entries = self.active_panel.current_model().selected_entries()
    if not entries:
        return

    from ..core.archive_drivers import get_driver_for
    progress = FileOpProgressDialog(self, "Testing Archives", len(entries))

    results = []
    for i, entry in enumerate(entries):
        progress.setValue(i + 1)
        driver = get_driver_for(entry.path)
        if driver:
            ok, msg = driver.test(entry.path)
            results.append((entry.name, ok, msg))
        else:
            results.append((entry.name, False, "No driver for this format"))

    progress.close()

    # Show summary
    fail_count = sum(1 for _, ok, _ in results if not ok)
    text = f"Tested {len(results)} archives.\n"
    text += f"Success: {len(results) - fail_count}\nFailed: {fail_count}\n\n"
    for name, ok, msg in results:
        text += f"{'✅' if ok else '❌'} {name}: {msg}\n"
    QMessageBox.information(self, "Archive Test Results", text)
```

## Implementation Plan

### Phase 1 — FileProperties (1d)

- `cmd_FileProperties`: delegate to existing `PropertiesDialog`
- `cmd_SetFileProperties`: create `SetAttributesDialog` with permissions + timestamps
- Platform-adaptive: on Unix use `os.chmod` + `os.utime`; on Windows use `os.utime` only

### Phase 2 — TestArchive (1d)

- Add `test(path) -> (bool, str)` method to each `ArchiveDriver` subclass
- Call `7z t archive.zip` or equivalent for each format
- Show progress dialog + result summary

### Phase 3 — EditComment (1d)

- Implement `FileCommentStorage` (xattr + config fallback)
- Create `QInputDialog.getMultiLineText` for comment editing
- Store + retrieve per-file descriptions

## Dependencies

| 依赖 | 说明 |
|------|------|
| `ui/properties_dlg.py` | Existing PropertiesDialog (delegation) |
| `core/archive_drivers.py` | Needs `test()` method per driver |
| `os` / `stat` (stdlib) | File permission + timestamp manipulation |

## Files Affected

| File | Change | Phase |
|------|--------|-------|
| `src/atbcmder/ui/main_window.py` | Implement 4 cmd_* stubs | 1-3 |
| `src/atbcmder/ui/set_attributes_dlg.py` | New: permission/timestamp editor | 1 |
| `src/atbcmder/core/archive_drivers.py` | Add `test_archive()` per driver | 2 |
| `src/atbcmder/core/file_comment.py` | New: FileCommentStorage | 3 |
| `src/atbcmder/tests/test_file_props.py` | New: tests | 1-3 |
