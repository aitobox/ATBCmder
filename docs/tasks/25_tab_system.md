# Task: Tab System — Lifecycle, Options, Persistence & Favorites

## Overview

实现 Tabs + Favorites 菜单中完整的标签页管理系统。这是最大的功能模块，
覆盖标签页的完整生命周期：创建/关闭/重命名、锁定模式切换、标签配置持久化、
收藏标签集管理。

## Status

- **Priority**: High (B 组)
- **Total**: 24 commands — 🟡 Stub 20 / 🔴 Not Implemented 4
- 基础命令（NewTab/CloseTab/NextTab/PrevTab）✅ 已实现

## Requirements

### Part 1 — 基础操作 (4 commands, Tabs 菜单)

| # | Command / Method | Pri | Cmplx | Description |
|---|------------------|-----|-------|-------------|
| 1 | `cm_RenameTab` / `cmd_RenameTab` | P1 | Low | 标签重命名对话框 |
| 2 | `cm_OpenDirInNewTab` / `cmd_OpenDirInNewTab` | P0 | Low | 在新标签打开当前选中目录 |
| 3 | `cm_CloseAllTabs` / `cmd_CloseAllTabs` | P1 | Low | 关闭面板所有标签 (保留至少一个) |
| 4 | `cm_CloseDuplicateTabs` / `cmd_CloseDuplicateTabs` | P2 | Low | 关闭指向相同路径的重复标签 |

### Part 2 — 锁定模式 (8 commands, Tabs 菜单)

| # | Command (单个标签) | All-Tabs Variant | Pri | Cmplx |
|---|--------------------|------------------|-----|-------|
| 1 | `cm_SetTabOptionNormal` | `cm_SetAllTabsOptionNormal` | P1/P2 | Low |
| 2 | `cm_SetTabOptionPathLocked` | `cm_SetAllTabsOptionPathLocked` | P1/P2 | Low |
| 3 | `cm_SetTabOptionPathResets` | `cm_SetAllTabsOptionPathResets` | P2/P2 | Low |
| 4 | `cm_SetTabOptionDirsInNewTab` | `cm_SetAllTabsOptionDirsInNewTab` | P2/P2 | Low |

> Note: 当前方法名为 `cmd_SetTabOptionLock` / `LockWithSubdirs` / `LockNoNavigation`
> 映射关系: Locked → `cm_SetTabOptionPathLocked`, LockSubdirs → `cm_SetTabOptionPathResets`,
> LockNoNav → `cm_SetTabOptionDirsInNewTab`

### Part 3 — 持久化与收藏 (12 commands, Tabs + Favorites 菜单)

| # | Command / Method | Pri | Cmplx | Description |
|---|------------------|-----|-------|-------------|
| 1 | `cm_SaveTabs` / `cmd_SaveTabs` | P2 | Low | 保存左右面板的标签配置到文件 |
| 2 | `cm_LoadTabs` / `cmd_LoadTabs` | P2 | Low | 从文件加载标签配置 |
| 3 | `cm_SaveFavoriteTabs` / `cmd_SaveFavoriteTabs` | P1 | Med | 保存当前标签为命名收藏集 |
| 4 | `cm_LoadFavoriteTabs` / `cmd_LoadFavoriteTabs` | P1 | Med | 加载命名收藏标签集 |
| 5 | `cm_ResaveFavoriteTabs` / `cmd_ResaveFavoriteTabs` | P1 | Low | 覆盖更新上次加载的收藏集 |
| 6 | `cm_ReloadFavoriteTabs` / `cmd_ReloadFavoriteTabs` | P1 | Low | 重新加载上次使用的收藏集 |
| 7 | `cm_CopyAllTabsToOpposite` / `cmd_CopyAllTabsToOpposite` | P2 | Low | 复制所有标签到对面面板 |
| 8 | `cm_ConfigFolderTabs` / `cmd_ConfigFolderTabs` | P2 | Med | 标签行为配置对话框 |
| 9 | `cm_ConfigFavoriteTabs` / `cmd_ConfigFavoriteTabs` | P2 | Med | 收藏标签管理对话框 |

## Architecture

### Tab State Model

```python
# src/atbcmder/ui/file_panel.py
from enum import Enum
from dataclasses import dataclass, field

class TabOption(Enum):
    NORMAL = "normal"
    LOCKED = "locked"
    LOCKED_WITH_DIR_CHANGES = "locked_with_changes"
    LOCKED_WITH_NEW_TABS = "locked_with_new_tabs"

@dataclass
class TabInfo:
    """Persistent tab state for save/load."""
    path: str
    option: str = "normal"     # TabOption value
    original_path: str = ""     # For LOCKED_WITH_DIR_CHANGES
    title: str = ""

class FilePanel:
    # --- New attributes ---
    _tab_options: dict[int, TabOption]       # per-tab option
    _tab_original_paths: dict[int, str]      # for LOCKED_WITH_DIR_CHANGES
    _tab_titles: dict[int, str]              # custom titles

    # --- Tab state API ---
    def get_tab_info(self, index: int) -> TabInfo: ...
    def set_tab_option(self, index: int, option: TabOption) -> None: ...
    def set_all_tabs_option(self, option: TabOption) -> None: ...
    def get_all_tab_infos(self) -> list[TabInfo]: ...
    def load_tab_infos(self, infos: list[TabInfo]) -> None: ...
```

### Locked Mode Behavior

```
┌──────────────────────────────────────────────────────────────┐
│ Tab Option              │ Navigation Allowed  │ Dir Changed? │
├──────────────────────────┼────────────────────┼──────────────┤
│ NORMAL                  │ ✅ Yes              │ N/A          │
│ LOCKED                  │ ❌ No (ignore)       │ N/A          │
│ LOCKED_WITH_DIR_CHANGES │ ✅ Yes               │ Yes → reset │
│                          │                    │   on tab     │
│                          │                    │   deactivate │
│ LOCKED_WITH_NEW_TABS    │ ❌ No in same tab    │ Dir → new    │
│                          │    (dir → new tab)  │   tab only   │
└──────────────────────────────────────────────────────────────┘
```

Implementation: modify `FilePanel.navigate_to()` to check `_tab_options[self._current_tab]`,
and either block/reset/delegate to new-tab logic accordingly.

### Favorite Tabs Storage

```python
# src/atbcmder/core/config.py — _DEFAULTS addition
"favorite_tabs": {
    "My Work": [
        {"path": "/Users/xxx/projects", "option": "normal", "title": "Projects"},
        {"path": "/Users/xxx/Downloads", "option": "locked", "title": "DL"},
    ],
    "Logs": [
        {"path": "/var/log", "option": "normal"},
    ]
}
```

### MainWindow — State Tracking

```python
class MainWindow:
    _last_loaded_fav_name: str = ""       # for Resave/Reload
    _saved_tab_infos: dict[str, list] = {}  # cache
```

## Implementation Plan

### Phase 1 — 基础操作 + 锁定模式 (12 commands, 3d)

**Step 1.1: Tab State Model** (0.5d)
- Add `TabOption` enum and `TabInfo` dataclass to `file_panel.py`
- Add `_tab_options`, `_tab_original_paths`, `_tab_titles` dicts to `FilePanel`

**Step 1.2: CloseAllTabs / CloseDuplicateTabs** (0.5d)
```python
# file_panel.py
def close_all_tabs(self) -> None:
    """Close all tabs, keep at least one empty tab."""
    count = self.tab_widget.count()
    for i in range(count - 1, 0, -1):
        self.close_tab(i)

def close_duplicate_tabs(self) -> None:
    """Close tabs pointing to the same path."""
    seen = {}
    for i in range(self.tab_widget.count()):
        path = self.current_model(i).current_path if self.current_model(i) else ""
        if path in seen:
            self.close_tab(i)
        else:
            seen[path] = i
```

**Step 1.3: RenameTab / OpenDirInNewTab** (0.5d)
```python
# main_window.py
def cmd_RenameTab(self) -> None:
    idx = self.active_panel.tab_widget.currentIndex()
    current = self.active_panel.tab_widget.tabText(idx)
    title, ok = QInputDialog.getText(self, "Rename Tab", "Tab title:", text=current)
    if ok and title.strip():
        self.active_panel.tab_widget.setTabText(idx, title.strip())

def cmd_OpenDirInNewTab(self) -> None:
    entry = self.active_panel.current_model().current_entry()
    if entry and entry.is_dir:
        self.active_panel.add_tab(entry.path)
```

**Step 1.4: Tab Options (set_tab_option)** (1d)
```python
# file_panel.py
def set_tab_option(self, index: int, option: TabOption) -> None:
    self._tab_options[index] = option
    if option == TabOption.LOCKED_WITH_DIR_CHANGES:
        self._tab_original_paths[index] = self.get_tab_path(index)

def navigate_to(self, path: str) -> None:
    idx = self.tab_widget.currentIndex()
    option = self._tab_options.get(idx, TabOption.NORMAL)

    if option == TabOption.LOCKED:
        return  # Block navigation
    elif option == TabOption.LOCKED_WITH_NEW_TABS:
        if Path(path).is_dir():
            self.add_tab(path)  # Open in new tab
            return
    elif option == TabOption.LOCKED_WITH_DIR_CHANGES:
        # Allow, but store original for reset
        pass

    # Normal navigation
    self._load_directory(path)
```

**Step 1.5: All-Tabs Variants** (0.5d)
```python
def set_all_tabs_option(self, option: TabOption) -> None:
    for i in range(self.tab_widget.count()):
        self.set_tab_option(i, option)

# In main_window.py — 8 cmd_* wrappers
def cmd_SetTabOptionNormal(self):           self.active_panel.set_tab_option(-1, TabOption.NORMAL)
def cmd_SetTabOptionLock(self):             self.active_panel.set_tab_option(-1, TabOption.LOCKED)
def cmd_SetTabOptionLockWithSubdirs(self):  self.active_panel.set_tab_option(-1, TabOption.LOCKED_WITH_DIR_CHANGES)
def cmd_SetTabOptionLockNoNavigation(self): self.active_panel.set_tab_option(-1, TabOption.LOCKED_WITH_NEW_TABS)
# Similarly for SetAllTabsOption* — call set_all_tabs_option instead
```

### Phase 2 — 持久化 + 收藏标签 (10 commands, 3d)

**Step 2.1: SaveTabs / LoadTabs** (1d)
```python
# main_window.py
def cmd_SaveTabs(self) -> None:
    path, _ = QFileDialog.getSaveFileName(self, "Save Tabs", "", "Tab Files (*.tabs)")
    if not path: return
    data = {
        "left": [TabInfo.to_dict(t) for t in self.left_panel.get_all_tab_infos()],
        "right": [TabInfo.to_dict(t) for t in self.right_panel.get_all_tab_infos()],
    }
    with open(path, 'w') as f:
        json.dump(data, f, indent=2)

def cmd_LoadTabs(self) -> None:
    path, _ = QFileDialog.getOpenFileName(self, "Load Tabs", "", "Tab Files (*.tabs)")
    if not path: return
    with open(path) as f:
        data = json.load(f)
    self.left_panel.load_tab_infos([TabInfo.from_dict(t) for t in data["left"]])
    self.right_panel.load_tab_infos([TabInfo.from_dict(t) for t in data["right"]])
```

**Step 2.2: SaveFavoriteTabs / LoadFavoriteTabs** (1d)
```python
def cmd_SaveFavoriteTabs(self) -> None:
    name, ok = QInputDialog.getText(self, "Save Favorite Tabs", "Name for this tab set:")
    if not ok or not name.strip(): return
    cfg = Config()
    tabs_list = []
    for panel_name, panel in [("left", self.left_panel), ("right", self.right_panel)]:
        for info in panel.get_all_tab_infos():
            tabs_list.append({"panel": panel_name, "path": info.path,
                              "option": info.option.value, "title": info.title,
                              "original_path": info.original_path})
    cfg.set("favorite_tabs", name.strip(), tabs_list)
    cfg.save()

def cmd_LoadFavoriteTabs(self) -> None:
    cfg = Config()
    favs = cfg.get("favorite_tabs", default={})
    if not favs:
        QMessageBox.information(self, "Favorite Tabs", "No favorite tab sets saved.")
        return
    # Show popup menu
    menu = QMenu(self)
    for name in sorted(favs.keys()):
        act = menu.addAction(name)
        act.triggered.connect(lambda checked, n=name: self._load_favorite_tabs_by_name(n))
    # Show at cursor position
    menu.exec(QCursor.pos())

def _load_favorite_tabs_by_name(self, name: str) -> None:
    cfg = Config()
    tabs = cfg.get("favorite_tabs", name, default=[])
    self._last_loaded_fav_name = name
    left_infos, right_infos = [], []
    for t in tabs:
        info = TabInfo.from_dict(t)
        (left_infos if t.get("panel") == "left" else right_infos).append(info)
    self.left_panel.load_tab_infos(left_infos)
    self.right_panel.load_tab_infos(right_infos)
```

**Step 2.3: ResaveFav / ReloadFav** (0.5d)
```python
def cmd_ResaveFavoriteTabs(self) -> None:
    if not self._last_loaded_fav_name:
        self.cmd_SaveFavoriteTabs()  # Fallback to save-as-new
    else:
        cfg = Config()
        del cfg._data["favorite_tabs"][self._last_loaded_fav_name]
        self.cmd_SaveFavoriteTabs()  # Then save with same name
        # Actually simpler: just overwrite
        # re-implement inline

def cmd_ReloadFavoriteTabs(self) -> None:
    if self._last_loaded_fav_name:
        self._load_favorite_tabs_by_name(self._last_loaded_fav_name)
```

**Step 2.4: CopyAllTabsToOpposite** (0.5d)
```python
def cmd_CopyAllTabsToOpposite(self) -> None:
    target = self._opposite_panel()
    for info in self.active_panel.get_all_tab_infos():
        target.add_tab(info.path)
```

### Phase 3 — 配置界面 (2 commands, 2d)

**Step 3.1: ConfigFolderTabs** (`options/page_tabs.py`)
- 扩展现有 `TabsPage` 或创建配置对话框
- 设置: 默认标签行为、标签位置 (top/bottom)、新标签默认路径

**Step 3.2: ConfigFavoriteTabs** (`main_window.py` or new dialog)
- 创建 `FavoriteTabsManager` 对话框
- 列出所有收藏标签集 → 重命名/删除/排序
- 预览每个集合中的标签列表

## Dependencies

| 依赖 | 说明 |
|------|------|
| `file_panel.py` | Tab 系统核心 (需暴露 TabOption API) |
| `core/config.py` | Favorite tabs XML 存储 |
| `json` (stdlib) | Tab 文件序列化 |

## Files Affected

| File | Change | Phase |
|------|--------|-------|
| `src/atbcmder/ui/file_panel.py` | Add TabOption, TabInfo, locking logic, API | 1-2 |
| `src/atbcmder/ui/main_window.py` | Implement 24 cmd_* wrappers | 1-3 |
| `src/atbcmder/core/config.py` | Add favorite_tabs defaults | 2 |
| `src/atbcmder/ui/options/page_tabs.py` | Extend tab config page | 3 |
| `src/atbcmder/tests/test_tab_system.py` | New: comprehensive tab tests | 1-3 |
