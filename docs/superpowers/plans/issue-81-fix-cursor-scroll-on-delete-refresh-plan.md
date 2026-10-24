# Implementation Plan: Issue #81 - fix(panel): 删除文件或刷新后保持当前焦点行与滚动位置，防止跳回顶部

## Task 1: 编写复现单元测试
- **Target File**: `tests/test_fs_model.py`
- **Goal**:
  - 构造一个包含多个文件（例如 10 个文件 `file_0` ~ `file_9`）的 `FileSystemModel`。
  - 将当前焦点行设置在中间位置（如第 5 行，对应 `file_5`）。
  - 模拟删除 `file_5`（在磁盘上删除或模拟刷新时返回不包含 `file_5` 的条目）。
  - 调用 `model.refresh()`。
  - 断言：`model.active_row` 应该保持为 5（顺移到原本的 `file_6`），而不是重置为 0；`cursor_restored` 发射的值也应为 5。
  - 模拟删除末尾项（如原本第 8 行，总共 9 项，删除后变为 8 项），调用 `model.refresh()`，断言 `model.active_row` 钳位到 `7`（新的末尾项），而不是 0。
- **Verification Command**:
  `pytest tests/test_fs_model.py -k "test_delete_or_refresh_preserves_cursor"`

## Task 2: 修复 `FileSystemModel.refresh()` 中的导航标志
- **Target File**: `src/atbcmder/core/fs_model.py`
- **Goal**:
  - 在 `FileSystemModel.refresh()` 中，将 `self._is_navigation = True` 改为 `self._is_navigation = False`。
  - 确保刷新操作被识别为原地重载，走 `_apply_watcher_refresh()` 路径，避免流式假插入。

## Task 3: 优化 `FileSystemModel._on_loaded()` 与 `_apply_watcher_refresh()` 中的焦点恢复
- **Target File**: `src/atbcmder/core/fs_model.py`
- **Goal**:
  - 在 `_apply_watcher_refresh()` 中：
    - 当文件被删除或新增导致集合变化时，记录 `old_active_row = self._active_row`。
    - 若 `active_name` 不存在（`new_active_row < 0`）：
      - 若 `0 <= old_active_row < len(self._entries)`，设置 `self._active_row = old_active_row`；
      - 若 `old_active_row >= len(self._entries)` 且列表非空，设置 `self._active_row = len(self._entries) - 1`；
      - 确保 `self.cursor_restored.emit(self._active_row)` 正确发射该行号。
  - 在 `_on_loaded()` 的导航路径中也加上同样的防护兜底：
    - 若 `not is_path_nav` 且未匹配到 `active_name`，不默认归零，而是同样钳位保持 `min(old_active_row, len(self._entries) - 1)`。

## Task 4: 完整验证与全量回归测试
- **Goal**:
  - 运行 `pytest tests/test_fs_model.py` 验证新用例与现有用例全部通过。
  - 运行项目全量相关面板与模型测试，确保没有回归。

## Task 5: `grill-me` 压力审计
- **Goal**:
  - 检查边缘情况：空目录、单个文件被删除、过滤筛选激活状态下的删除与刷新、跨目录导航不受影响。
