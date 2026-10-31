# Design: Network Connection & File Panel Column Header Sorting

- **Author**: Antigravity & User
- **Date**: 2026-10-31
- **Status**: Proposed
- **Target Release**: ATBCmder 1.3.x

---

## 1. Intent & The Why

在 ATBCmder 连接远程网络文件系统（SFTP、FTP、WebDAV、SMB 等）或本地目录时，用户直接用鼠标点击文件面板的列标题（如名称、大小、扩展名、修改时间）没有任何反应，无法触发列排序。此外，远程目录条目在某些解析分支中被错误标记为 `0` 字节（而非 `-1` / `<DIR>`），导致排序逻辑将目录与小文件混淆。

本次改动的目的是彻底修复表头点击排序的交互响应，打通鼠标点击与快捷键/菜单排序的双向视觉指示器同步，并确保远程网络条目与本地条目在排序时表现一致、准确稳定。

---

## 2. Goals, Non-Goals, Anti-Goals

### Goals
1. **启用表头点击排序**：用户鼠标单击面板表头（名称、大小、扩展名、时间等）能够立即按该列升序/降序排序，并更新排序箭头。
2. **指示器双向联动**：无论通过鼠标点击表头、快捷键（`Ctrl+F3` ~ `Ctrl+F6`），还是菜单触发排序，表头指示箭头与模型排序状态必须严格保持一致。
3. **修复远程网络目录条目属性**：修复 `_load_network_vfs` 中对目录条目大小的赋值逻辑，确保目录大小为 `-1`（识别为 `<DIR>`），保证大小排序中目录分组（`folders_first` 等）正常工作。
4. **统一 VFS 排序接口**：在 `VfsTableModel` 中补齐 `sort()` 方法，保持接口同构性。
5. **完备测试**：编写针对表头点击排序、快捷键指示器联动、以及 SFTP 等网络条目排序的自动化单元测试。

### Non-Goals
- 不修改原有的排序键计算逻辑（如自然排序、中英文拼音混合排序、大小写敏感等已完善的算法）。
- 不重写 Qt 底层模型架构，不引入 `QSortFilterProxyModel` 代理层。

### Anti-Goals
- 严禁影响表头列宽拖拽（`HeaderResizeCursorController`）的交互灵敏度与边界双击自动调整列宽功能。
- 严禁破坏现有目录平铺模式（flat view）或搜索结果界面的排序行为。

---

## 3. Constraints
- 技术栈：Python 3.12+、PySide6 (Qt6)。
- 保持跨平台（macOS、Linux、Windows）兼容，遵循现有 `Fusion` 样式。
- 遵循零外部重型依赖原则。

---

## 4. Approaches Considered

| 方案 | 描述 | 权衡 / 决策 |
|---|---|---|
| **方案一：轻量修补** | 仅在 `FileTableView` 中添加 `setSectionsClickable(True)`，并修复 `_load_network_vfs` 的 `size` 判定。 | **未采纳**：未解决快捷键/菜单排序时表头排序指示箭头不同步的问题，用户体验割裂。 |
| **方案二：端到端排序闭环（已选）** | 启用表头点击 + 快捷键指示器双向联动 + 网络目录属性修复 + `VfsTableModel` 补齐 `sort()`。 | **采纳**：彻底修复鼠标与键盘两种交互路径下的状态一致性，全面消除网络与本地差异。 |
| **方案三：QSortFilterProxyModel 代理层** | 为表格视图挂载 Qt 代理模型负责排序。 | **排除**：代理模型会严重破坏平铺模式递归流式加载、拼音排序算法、光标记忆和选中集索引，改动巨大且风险极高。 |

---

## 5. Implementation Details

### 5.1 表头点击启用与拖拽隔离 (`src/atbcmder/ui/file_panel.py`)
- 在 `FileTableView.__init__` 中为 `header` 显式调用：
  ```python
  header.setSectionsClickable(True)
  ```
- 验证 `HeaderResizeCursorController`：
  - 当鼠标在列边缘交互区域（`HIT_RADIUS = 8px`）内按下并拖动时，由控制器接管用于调整列宽；
  - 当鼠标在列主体区域（非边缘拖拽区）点击时，控制器忽略该事件，由 `QHeaderView` 正常接收并触发 `sectionClicked` / `sortIndicatorChanged`，驱动 `sortByColumn`。

### 5.2 菜单/快捷键排序与表头指示器联动 (`src/atbcmder/ui/main_window.py`)
- 修改 `MainWindow._sort_active_panel(self, col_index: int)`：
  - 现代码仅直接调用 `model.sort(col_index, order)`，缺少视图指示器更新。
  - 增加对当前视图（`table_view`）的联动：
    ```python
    tab = self.active_panel.current_tab() if self.active_panel else None
    if tab and tab.table_view:
        tab.table_view.horizontalHeader().setSortIndicator(col_index, order)
    if model:
        model.sort(col_index, order)
    ```
- 同步修正左右分栏独立排序命令（`cmd_LeftSortBy*`、`cmd_RightSortBy*`、`cmd_ReverseOrder`）。

### 5.3 远程网络条目属性修复 (`src/atbcmder/core/fs_model.py`)
- 在 `DirectoryLoader._load_network_vfs` 回退分支中：
  - 修正前：`size = rentry.size if rentry.size >= 0 else 0` （导致 `is_dir=True` 的 `-1` 变为 `0`）。
  - 修正后：
    ```python
    size = -1 if rentry.is_dir else (rentry.size if rentry.size >= 0 else 0)
    ```
  - 同步补齐 `mode`、`owner`、`is_link` 等属性赋值，使远程文件详情显示与排序更精确。

### 5.4 `VfsTableModel` 排序方法补充 (`src/atbcmder/core/vfs_table_model.py`)
- 补充 `sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None` 实现：
  - 记录 `_sort_col` 与 `_sort_order`。
  - 在 `layoutAboutToBeChanged` 与 `layoutChanged` 信号之间，对内部 `_entries` 执行排序列逻辑（保留 `..` 置顶、目录优先/混合模式、名称/大小/扩展名/修改时间排序）。

---

## 6. What's Left to the Builder
- 编写 `tests/test_file_panel_sorting.py` 与 `tests/test_vfs_sorting.py`，覆盖：
  1. 模拟鼠标点击表头各列后的模型排序列与排序方向切换。
  2. 模拟菜单/快捷键排序后表头 `sortIndicatorSection()` 与 `sortIndicatorOrder()` 的正确联动。
  3. SFTP/FTP 远程目录与文件混合条目按大小、名称的正反向排序正确性。
