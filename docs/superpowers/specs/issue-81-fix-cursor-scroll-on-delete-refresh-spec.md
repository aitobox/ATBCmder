# Specification: Issue #81 - fix(panel): 删除文件或刷新后保持当前焦点行与滚动位置，防止跳回顶部

## 1. Overview & Context

当用户在文件面板（`FilePanel` / `FileTableView`）中浏览长文件列表（纵向高度超过单屏、存在滚动条）时，若光标聚焦在列表的中间位置并删除该文件，删除完成后文件面板会自动触发刷新（`model.refresh()`）。
由于现有刷新逻辑在文件丢失时未保留行号，直接将焦点重置回 `self._active_row = 0`，同时发出 `cursor_restored.emit(0)`，导致表格视图自动滚动到顶部第 0 项（通常是 `..` 或列表首项），使得用户丢失了操作位置与上下文。

本特性旨在确保文件被删除或同目录刷新后：
1. 焦点光标智能保持在原行索引 `min(old_active_row, len(self._entries) - 1)`（有效范围 `>= 0`），使焦点顺移至同位置的新文件（或末尾项）。
2. 保持视口垂直滚动位置稳定，避免跳回面板最顶端。
3. 保持跨目录导航（`navigate_to`）的正常行为不变（新目录按导航历史光标或默认聚焦）。

## 2. Technical Root Causes

1. **`FileSystemModel.refresh()` 标记错误**：
   在 `refresh()` 中，代码执行了 `self._is_navigation = True`。这导致刷新操作被当作跨目录路径导航处理，从而跳过了本专为同目录内容变更设计的 `_apply_watcher_refresh()` 分支。
2. **`_on_loaded` 焦点丢失回退错误**：
   在 `_on_loaded` 处理加载完成时：
   - `active_name` 获取的是被删除文件的名称。
   - 在新数据列表中查找 `entry.name == active_name` 失败，`new_active_row` 保持为 `-1`。
   - 当 `new_active_row < 0` 时，若并非真正的跨目录路径导航（`not is_path_nav`），代码没有保留 `old_active_row`，而是直接进入 `else` 分支将 `self._active_row` 重置为 `0`，并发出 `self.cursor_restored.emit(0)`。
3. **`_on_cursor_restored(0)` 覆盖视口滚动**：
   `FileTableView._on_model_reset` 已经正确记录并恢复了 `_saved_vscroll`。但随后收到的 `cursor_restored.emit(0)` 信号调用了 `view.scrollTo(index_0, EnsureVisible)`，强行把视口滚回了第 0 项。

## 3. Architecture & Implementation Design

### 3.1 `FileSystemModel` (`src/atbcmder/core/fs_model.py`)
1. **修正 `refresh()` 的导航标志**：
   将 `refresh()` 中的 `self._is_navigation = True` 改为 `self._is_navigation = False`。同目录刷新并非路径切换，无需执行导航流插入动画或清空历史行号。
2. **在 `_on_loaded` 中完善非路径导航下的焦点行保留与钳位**：
   在 `_on_loaded` 中，如果未匹配到 `active_name`（如文件被删除或重命名）：
   - 若 `is_path_nav` 为 False（同目录加载/刷新）：
     - 保留先前的 `old_active_row`；
     - 若 `0 <= old_active_row < len(self._entries)`，则 `self._active_row = old_active_row`；
     - 若 `old_active_row >= len(self._entries)` 且列表不为空，则 `self._active_row = len(self._entries) - 1`；
     - 发出 `cursor_restored.emit(self._active_row)`。
3. **在 `_apply_watcher_refresh` 中确保焦点钳位与恢复**：
   - 在新旧文件集合不同的分支中：
     - 若 `new_active_row >= 0`，设置 `self._active_row = new_active_row`；
     - 否则若 `self._active_row >= len(self._entries)`，设置 `self._active_row = max(len(self._entries) - 1, 0)`；
     - 确保 `self.cursor_restored.emit(self._active_row)` 正确发射有效的顺移行索引。

### 3.2 `FilePanel` / `FileTableView` (`src/atbcmder/ui/file_panel.py`)
1. **视口滚动协调**：
   `_on_cursor_restored` 接收到合理的顺移行索引（如 50）后，由于该行原本就在当前视口内，`view.scrollTo(index, QAbstractItemView.ScrollHint.EnsureVisible)` 不会产生视口剧烈跳动，保持平滑稳定。

## 4. Implementation Task List

- [x] Task 1: 编写复现单元测试（验证删除中间文件及刷新后焦点行保持不变，不重置回 0）
- [x] Task 2: 修复 `FileSystemModel.refresh()`，将 `_is_navigation` 正确置为 `False`
- [x] Task 3: 优化 `FileSystemModel._on_loaded()` 与 `_apply_watcher_refresh()`，在焦点文件丢失时智能顺移保持同位置行号或末尾行
- [x] Task 4: 运行 `tests/test_fs_model.py` 及全量测试套件，确认零回归
- [x] Task 5: 进行 `grill-me` 压力审计与边界测试
