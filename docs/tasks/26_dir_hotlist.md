# Task: Directory Hotlist & Bookmarks

## Overview

实现目录热列表弹出菜单 (Ctrl+D 快捷键)、热列表配置编辑器、Stash 临时文件存放面板。

## Status

- **Priority**: High (C 组)
- **Total**: 3 commands — 🟡 Stub 3

## Requirements

| # | Command / Method | Pri | Cmplx | Description |
|---|------------------|-----|-------|-------------|
| 1 | `cm_DirHotList` / `cmd_DirHotList` | P0 | Med | 弹出目录书签菜单，点击跳转 |
| 2 | `cm_ConfigDirHotList` / `cmd_ConfigDirHotList` | P1 | Med | 热列表编辑器 (增删改排序) |
| 3 | `cm_OpenStash` / `cmd_OpenStash` | P2 | Med | Stash 临时存放面板 |

## Architecture

### Data Storage

```python
# config.py — _DEFAULTS
"hotlist": {
    "items": [
        {"name": "Home", "path": "/Users/xxx"},
        {"name": "Downloads", "path": "/Users/xxx/Downloads"},
    ],
    "add_target": False,
    "full_expand": False,
}
```

### HotList Menu

```python
# src/atbcmder/ui/dir_hotlist.py (New File)

class DirHotListMenu(QMenu):
    """Popup menu showing bookmarked directories."""
    def __init__(self, main_window: "MainWindow", parent=None):
        super().__init__(parent)
        self._mw = main_window

    def popup_at_cursor(self) -> None:
        """Rebuild from config and show at mouse position."""
        self.clear()
        self._build_from_config()
        self.exec(QCursor.pos())

    def _build_from_config(self) -> None:
        cfg = Config()
        items = cfg.get("hotlist", "items", default=[])
        if not items:
            self.addAction("(No bookmarks)").setEnabled(False)
        else:
            for item in items:
                act = self.addAction(f"📁  {item['name']}")
                act.setToolTip(item["path"])
                act.triggered.connect(
                    lambda checked, p=item["path"]: self._navigate(p)
                )
        self.addSeparator()
        self.addAction("Add Current Directory...", self._add_current)
        target_act = self.addAction(
            "Add Current Directory to Target Panel...", self._add_target
        )
        self.addAction("Configure...", self._mw.cmd_ConfigDirHotList)

    def _navigate(self, path: str) -> None:
        self._mw.active_panel.navigate_to(path)

    def _add_current(self) -> None:
        path = self._mw.active_panel.current_model().current_path
        name = Path(path).name or path
        self._add_item(name, path)

    def _add_target(self) -> None:
        target = self._mw._opposite_panel()
        path = self._mw.active_panel.current_model().current_path
        name = Path(path).name or path
        self._add_item(name, path)

    def _add_item(self, name: str, path: str) -> None:
        cfg = Config()
        items = cfg.get("hotlist", "items", default=[])
        items.append({"name": name, "path": path})
        cfg.set("hotlist", "items", items)
        cfg.save()
```

### Config Editor

```python
# src/atbcmder/ui/dir_hotlist_editor.py (New File)

class DirHotListEditor(QDialog):
    """Edit directory hotlist entries."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Directory Hotlist Configuration")
        self.setMinimumSize(400, 300)
        self._build_ui()
        self._load()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self._list = QListWidget()
        layout.addWidget(self._list)

        btn_layout = QHBoxLayout()
        btn_add = QPushButton("Add...")
        btn_add.clicked.connect(self._add_entry)
        btn_remove = QPushButton("Remove")
        btn_remove.clicked.connect(self._remove_entry)
        btn_edit = QPushButton("Edit...")
        btn_edit.clicked.connect(self._edit_entry)
        btn_up = QPushButton("↑")
        btn_up.clicked.connect(self._move_up)
        btn_down = QPushButton("↓")
        btn_down.clicked.connect(self._move_down)
        for b in [btn_add, btn_remove, btn_edit, btn_up, btn_down]:
            btn_layout.addWidget(b)
        layout.addLayout(btn_layout)

        btn_box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(self._save_and_close)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)
```

## Implementation Plan

### Phase 1 — 热列表弹出菜单 (1 command, 1d)

- Create `ui/dir_hotlist.py` — `DirHotListMenu` class
- Register hotkey `Ctrl+D` → `cm_DirHotList`
- `cmd_DirHotList` → instantiate and show popup menu

### Phase 2 — 配置编辑器 (1 command, 1d)

- Create `ui/dir_hotlist_editor.py` — `DirHotListEditor` dialog
- Add/remove/edit/reorder bookmarks
- Integrate with existing `options/page_hotlist.py` settings

### Phase 3 — Stash 面板 (1 command, 2d)

- Create `OpenStashDialog` — dockable panel listing stashed files
- Drag-drop from file panels to stash area
- Right-click context menu: Open, Paste, Remove
- Store stash list in Config (temporary session or persistent)

## Dependencies

| 依赖 | 说明 |
|------|------|
| `core/config.py` | hotlist items + stash 存储 |
| `ui/options/page_hotlist.py` | 现有热列表 Options 页面框架 |

## Files Affected

| File | Change | Phase |
|------|--------|-------|
| `src/atbcmder/ui/dir_hotlist.py` | New: DirHotListMenu class | 1 |
| `src/atbcmder/ui/dir_hotlist_editor.py` | New: DirHotListEditor dialog | 2 |
| `src/atbcmder/ui/main_window.py` | Implement 3 cmd_* stubs | 1-3 |
| `src/atbcmder/core/config.py` | Add hotlist items + stash defaults | 1-3 |
| `src/atbcmder/tests/test_hotlist.py` | New: hotlist + stash tests | 1-3 |
