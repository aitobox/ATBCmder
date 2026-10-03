# 垂直中间工具栏（Middle Toolbar）设计规范

**日期**: 2026-07-18  
**状态**: 已审批，待实现  
**参考**: DoubleCMD Pascal 源码 `.doublecmd/src/fmain.pas`、`foptionstoolbarmiddle.pas`、`uglobs.pas`

---

## 概述

将 DoubleCMD 的"中间分隔栏工具栏"（`MiddleToolBar`）移植到 Python/PySide6 实现。

该工具栏位于左右文件面板之间，**同时承担分隔条的拖拽功能**，用户可直接点击栏上的按钮执行常用操作（复制、移动、删除等），无需切换焦点到菜单或主工具栏。

原版 DoubleCMD 中默认隐藏（`gMiddleToolBar = False`），由用户在设置中开启。

---

## 功能需求

| 功能 | 描述 |
|------|------|
| 垂直工具栏 | 在左右面板之间显示一列垂直按钮 |
| 分隔条拖拽 | 整个中间条可以被拖拽以调整左右面板比例 |
| 按钮点击 | 点击按钮执行 cm_* 命令（以 active_panel 为目标） |
| 可见性切换 | 可在设置中切换显示/隐藏 |
| 图标支持 | 每个按钮显示图标（与主工具栏同规格） |
| 分隔符 | 支持在按钮之间插入分隔线 |
| 工具提示 | 悬停时显示命令描述 |
| 外观配置 | 图标大小、按钮大小、平面按钮、显示标题均可配置 |

---

## 数据模型

### 配置项（`[middle_toolbar]` section）

| 键 | 类型 | 默认值 | 说明 |
|----|------|--------|------|
| `visible` | bool | `False` | 工具栏是否显示 |
| `flat_buttons` | bool | `True` | 平面按钮风格 |
| `button_size` | int | `24` | 按钮尺寸（px） |
| `icon_size` | int | `16` | 图标尺寸（px） |
| `show_captions` | bool | `False` | 是否在图标下显示文字标题 |

### 按钮定义

完全复用现有 `ToolbarItem` / `ToolbarDef` 数据类，通过 `ToolbarManager` 以 `"middle"` 为 key 存储（与 `"main"` 并列，存于 `[ui]["toolbars"]`）。

### 默认按钮布局

```
cm_Copy      (edit-copy)
cm_Move      (edit-cut)
cm_Delete    (edit-delete)
--- separator ---
cm_MkDir     (folder-new)
cm_Rename    (edit-rename)
--- separator ---
cm_View      (document-preview)
cm_Edit      (document-edit)
--- separator ---
cm_Exchange          (view-exchange)
cm_TargetEqualSource (folder-target-equal)
cm_SyncDirs          (folder-sync)
cm_FileSearch        (edit-find)
```

---

## 架构设计

### 模块结构

```
src/atbcmder/ui/
├── middle_toolbar.py           [新建] MiddleToolBarWidget
└── options/
    └── page_middle_toolbar.py  [新建] 配置页
```

### MiddleToolBarWidget (middle_toolbar.py)

一个 `QWidget` 子类，取代原有 `QSplitter`，在 `QHBoxLayout` 容器中位于左右面板之间。

**核心职责**：
1. 垂直排列 `QToolButton`，执行 `cm_*` 命令
2. 拖拽处理——整个 widget 是可拖拽的分隔条

**布局结构**：
```
MiddleToolBarWidget (QWidget, 固定宽约 40px)
└── QVBoxLayout
    ├── QToolButton (Copy)
    ├── QFrame (separator)
    ├── QToolButton (Move)
    ...
    └── stretch（填充底部空白）
```

**关键接口**：
- `populate(toolbar_def, command_executor)` — 清空并重建按钮列表
- `apply_appearance(cfg)` — 应用图标大小、按钮大小等外观设置
- `get_ratio() -> float` — 返回当前左右面板宽度比例
- `set_ratio(ratio: float)` — 恢复比例
- `panel_ratio_changed: Signal(float)` — 分隔比例改变后发出

**鼠标事件（拖拽分隔）**：
- `mousePressEvent`: 记录拖拽起点坐标和当前左右宽度
- `mouseMoveEvent`: 计算 delta，调用 `_resize_panels(delta)`
- `mouseReleaseEvent`: 保存比例到 Config
- 光标: 非按钮区域显示 `Qt.SplitHCursor`

### 主窗口布局变化

**Before（现在）**：
```
main_layout (QVBoxLayout)
└── self.splitter (QSplitter)
    ├── left_panel
    └── right_panel
```

**After（新）**：
```
main_layout (QVBoxLayout)
└── panels_container (QWidget + QHBoxLayout)
    ├── left_panel (stretch=1)
    ├── self.middle_toolbar_bar (MiddleToolBarWidget, 隐藏时宽度为 0)
    └── right_panel (stretch=1)
```

**main_window.py 新增方法**：
- `populate_middle_toolbar()` — 从 ToolbarManager 加载 "middle" 工具栏
- `apply_middle_toolbar_appearance()` — 从配置读取外观并应用
- `_on_middle_toolbar_panel_ratio_changed(ratio)` — 保存分隔比例

### MiddleToolbarOptionsPage (page_middle_toolbar.py)

结构与 `ToolbarOptionsPage` 相同，差异：
1. `page_title = "Middle Toolbar"`
2. 外观 Group 额外增加 `visible_check = QCheckBox("Show Middle Toolbar")`
3. `_load_tree()` 使用 `toolbar_mgr.get_toolbar("middle")`
4. `save_settings()` 保存到 `[middle_toolbar]` section，并调用 `apply_middle_toolbar_appearance()`

**重构**：将两页面共用逻辑提取为 `ToolbarEditorBase(QWidget)` 基类，两页面均继承它。

---

## 文件清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `src/atbcmder/ui/middle_toolbar.py` | **[新建]** | `MiddleToolBarWidget` 实现 |
| `src/atbcmder/ui/options/page_middle_toolbar.py` | **[新建]** | 配置页 |
| `src/atbcmder/ui/options/page_toolbar.py` | **[修改]** | 提取 `ToolbarEditorBase` 基类 |
| `src/atbcmder/ui/main_window.py` | **[修改]** | 替换 QSplitter，集成 MiddleToolBarWidget |
| `src/atbcmder/ui/options/options_dialog.py` | **[修改]** | 注册新配置页 |
| `src/atbcmder/core/toolbar_manager.py` | **[修改]** | 添加 "middle" 工具栏默认定义 |
| `tests/test_middle_toolbar.py` | **[新建]** | 单元测试 |

---

## 分阶段实现计划

### Phase 1：数据层
- `ToolbarManager._load_defaults()` 添加 `"middle"` 默认定义
- 确认 `Config` 的 `[middle_toolbar]` section 读写正常

### Phase 2：UI 组件（MiddleToolBarWidget）
- 新建 `middle_toolbar.py`
  - 垂直按钮布局 + 分隔符
  - 拖拽分隔逻辑（mousePressEvent / mouseMoveEvent / mouseReleaseEvent）
  - `populate()` / `apply_appearance()`

### Phase 3：主窗口集成
- `main_window.py` 用 `QHBoxLayout` 容器替换 `QSplitter`
- 新增 `populate_middle_toolbar()` / `apply_middle_toolbar_appearance()`
- 配置恢复比例 / 可见性
- 向后兼容 `splitter_ratio` 旧配置键

### Phase 4：配置页
- 重构 `page_toolbar.py`，提取 `ToolbarEditorBase`
- 新建 `page_middle_toolbar.py`
- `options_dialog.py` 注册新页面

### Phase 5：测试
- 单元测试：ToolbarManager 默认值、配置持久化
- 手动验证：显示/隐藏、拖拽分隔、按钮执行命令

---

## 验证计划

```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_middle_toolbar.py -v
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -v
```

手动验证步骤：
1. 设置 → Middle Toolbar，开启可见性，添加/调整按钮，保存
2. 确认中间工具栏出现在面板之间
3. 拖拽中间工具栏，确认左右面板宽度相应调整
4. 点击 Copy 按钮，确认触发 cm_Copy 命令
5. 重启应用，确认配置持久化

---

## 设计约束

- **默认隐藏**（与原版一致，`visible = False`）
- **只支持垂直模式**（横向面板的水平工具栏留作后续）
- **工具栏最小宽度 32px，最大 64px**（固定，保持分隔条紧凑）
- **向后兼容**：`splitter_ratio` 旧配置键继续读取，新写入用 `window.panel_ratio`
