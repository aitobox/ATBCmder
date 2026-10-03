# 设计规范：目录同步功能（cm_SyncDirs）全面完善与缺陷修复

**文档标识**：`docs/superpowers/specs/2026-10-03-sync-dirs-improvements-design.md`  
**关联模块**：`src/atbcmder/ui/sync_dirs_dlg.py`, `tests/test_sync_dirs.py`  
**参考实现**：`.doublecmd/src/fsyncdirsdlg.pas`, `.doublecmd/src/fsyncdirsperformdlg.pas`  
**设计状态**：待评审 (Proposed)  

---

## 1. 概述与背景

ATBCmder 的“命令 -> 同步文件夹”（`cm_SyncDirs`）功能由 `SyncDirsDialog`、`SyncCompareWorker`、`SyncExecuteWorker` 与 `SyncPerformDialog` 实现。当前版本已具备基础的双向比对、非对称镜像、冲突检测与文件拷贝/删除执行能力，并通过了 33 项核心测试。

但在对比原始 Lazarus/Pascal 经典实现（`fsyncdirsdlg.pas`，2291行）并进行严格的边界测试分析后，发现当前实现存在以下三类缺陷与不足：
1. **P0 逻辑缺陷与安全性问题**：显示过滤映射错误混淆删除与拷贝、日期忽略时单侧文件判断异常、同步出错后 UI 按钮状态死锁；
2. **P1 核心功能缺失**：缺少双向删除（`OP_DELETE_BOTH`）、过滤规则历史下拉记录（QComboBox）、设置与过滤状态持久化（Config）、Duplicates/Singles 过滤维度；
3. **P2 交互体验与健壮性**：`by_content` 与 `ignore_date` 缺乏互斥联动、切换非对称模式时产生冗余磁盘 I/O、扫描阶段进度不透明、批量错误提示受限截断。

本规范详细定义以上问题的修复方案与架构改造，确保行为与 Double Commander 原版对齐，同时符合 Python 3.12+ / PySide6 的现代化代码规范。

---

## 2. 详细功能规范与架构变更

### 2.1 P0：逻辑缺陷修复

#### 2.1.1 修复显示过滤映射（Delete 与 Copy Left 解耦）
* **现状问题**：`_apply_display_filter` 将 `OP_DELETE_RIGHT` 和 `OP_DELETE_LEFT` 混入 `show_copy_left_cb`（`"← Copy Left / Delete Right"`）。导致用户若关闭向左拷贝，会连带隐藏向右删除项目；反之亦然。
* **重构方案**：
  * 将显示过滤条细化为标准 5 态独立过滤：
    1. `show_copy_right_cb`: `→ Copy Right` (`OP_COPY_RIGHT`)
    2. `show_copy_left_cb`: `← Copy Left` (`OP_COPY_LEFT`)
    3. `show_delete_cb`: `✕ Delete` (`OP_DELETE_RIGHT`, `OP_DELETE_LEFT`, `OP_DELETE_BOTH`)
    4. `show_equal_cb`: `= Equal` (`OP_EQUAL`)
    5. `show_conflict_cb`: `≠ Conflict / Skip` (`OP_CONFLICT`, `OP_DO_NOTHING`)
  * 同时增加 Duplicates / Singles 维度切换（见 2.2.4）。

#### 2.1.2 修复 `ignore_date=True` 时单侧文件的判断逻辑
* **现状问题**：在 `SyncCompareWorker._compare_files` 中，`ignore_date=True` 将两侧同名不同内容/大小的文件标记为 `OP_CONFLICT`。但在根扫描 `_compare_recursive` 中，若某一侧不存在该文件（Singles），应当依然正确识别为 `OP_COPY_RIGHT` 或 `OP_COPY_LEFT`。经排查，需确保 `ignore_date` 仅作用于两边同名且内容不一致的已有文件，不得影响单侧缺失文件的判定。

#### 2.1.3 修复 `_on_sync_finished` 失败时 `sync_btn` 与 `compare_btn` 状态死锁
* **现状问题**：当 `SyncExecuteWorker` 执行报错或用户中断时，`_on_sync_finished` 会弹出警告，但未恢复 `compare_btn` 与 `sync_btn` 的可点击状态，用户无法进行重试或重新比对。
* **重构方案**：
  * 在 `_on_sync_finished` 中无论 `success` 是 True 还是 False，始终恢复 `compare_btn.setEnabled(True)`、`stop_btn.setEnabled(False)`、`settings_group.setEnabled(True)`、`progress_bar.setVisible(False)`。
  * 根据当前表格中是否仍有可执行项目（`actionable`），重新计算并更新 `sync_btn.setEnabled(bool(actionable))`。

---

### 2.2 P1：核心功能补全（对齐 DC 原版）

#### 2.2.1 新增双侧删除操作：`OP_DELETE_BOTH`
* **常量定义**：`OP_DELETE_BOTH = "X-X"`（表示左侧与右侧均执行删除，对应 Pascal 的 `srsDeleteBoth`）。
* **UI 交互**：
  * 在方向列右键菜单增加“两边均删除 (Delete on Both)”快捷动作；
  * 方向轮转 `_OP_CYCLE` 包含：`[OP_COPY_RIGHT, OP_COPY_LEFT, OP_DO_NOTHING, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH]`；
  * `_detail_for_item` 返回 `tr("Delete on Both")`；
  * 文本颜色设置为深暗红 `QColor(180, 0, 0)`。
* **执行器支持**：
  * 在 `SyncExecuteWorker.run()` 中，检测到 `OP_DELETE_BOTH` 时，依次删除 `left_path` 与 `right_path`，并将两侧父目录均加入候选清理集合。
  * 在 `SyncPerformDialog` 中增加“Delete on Both”复选框统计。

#### 2.2.2 过滤掩码历史下拉框（QComboBox）
* **现状**：`filter_edit` 为单个 `QLineEdit`。
* **方案**：
  * 将 `filter_edit` 替换为可编辑的 `QComboBox`。
  * 比较执行（`_on_compare`）时，若当前文本不为空且不在下拉列表中，自动插入到最前项。
  * 最多保留 15 条历史。
  * 保存与读取至 `Config` 键：`[sync_dirs] filter_history`。

#### 2.2.3 设置项与显示过滤状态持久化（Config）
* **持久化节点**：`sync_dirs`
* **保存配置项**：
  * `recursive` (bool, default `True`)
  * `by_content` (bool, default `False`)
  * `ignore_date` (bool, default `False`)
  * `asymmetric` (bool, default `False`)
  * `filter_history` (list[str], default `["*.*"]`)
  * `last_filter` (str, default `"*.*"`)
  * `show_copy_right` (bool, default `True`)
  * `show_copy_left` (bool, default `True`)
  * `show_delete` (bool, default `True`)
  * `show_equal` (bool, default `False`)
  * `show_conflict` (bool, default `True`)
  * `show_duplicates` (bool, default `True`)
  * `show_singles` (bool, default `True`)
* **生命周期**：
  * `__init__` 中调用 `self._load_settings()`；
  * `closeEvent` / `reject` / `accept` 中统一触发 `self._save_settings()`。

#### 2.2.4 增加 Duplicates / Singles 过滤维度
* **对应 DC 特性**：`sbDuplicates` 与 `sbSingles`。
  * `Singles`（单侧文件）：仅在左侧或仅在右侧存在的文件。
  * `Duplicates`（同名文件）：两侧均存在该相对路径的文件（无论是否一致或冲突）。
* **UI 布局**：在过滤工具栏后增加两个复选框：
  * `show_duplicates_cb`: `tr("Duplicates")`（默认勾选）
  * `show_singles_cb`: `tr("Singles")`（默认勾选）
* **过滤逻辑**：
  ```python
  is_duplicate = (d.left_size >= 0 or d.left_is_dir) and (d.right_size >= 0 or d.right_is_dir)
  if is_duplicate and not self.show_duplicates_cb.isChecked():
      continue
  if not is_duplicate and not self.show_singles_cb.isChecked():
      continue
  ```

---

### 2.3 P2：交互体验与健壮性优化

#### 2.3.1 互斥与联动设置
* 当用户勾选 `content_cb`（按内容比较）时，自动禁用 `ignore_date_cb` 并取消勾选，提示或明确其不可用状态（按内容比对时日期已无参考意义）；取消勾选时恢复其启用状态。

#### 2.3.2 纯数据驱动的 `_on_asymmetric_changed`
* **问题**：当前切换非对称模式时调用了 `os.path.lexists(d.left_path)` 进行实时文件检查。
* **改进**：
  * 利用 `d.original_operation` 与 `d.left_size` / `d.right_size` 判断：
    * 若条目在左侧不存在（`left_size < 0` 且不是左侧目录），在非对称模式下直接置为 `OP_DELETE_RIGHT`；若切回对称模式则还原为 `OP_COPY_LEFT`。
    * 避免任何同步阻塞的磁盘 I/O。

#### 2.3.3 比较进度计数器
* `SyncCompareWorker.progress` 信号扩展或改为上报扫描文件计数：`progress = Signal(str, int)`（当前路径，已发现项计数）。
* 对话框状态栏实时刷新：`Comparing: %s (%d items found)`。

#### 2.3.4 可滚动的结构化错误报告对话框
* 当同步遇到多个错误时，不再使用可能超出屏幕的单个纯文本 `QMessageBox.warning`。
* 弹出专门的 `SyncErrorsDialog`（包含 `QListWidget` 或可复制文本框），允许用户一键复制全部错误日志。

---

## 3. 文件修改规划

| 影响文件 | 修改性质 | 主要变更点 |
| :--- | :--- | :--- |
| `src/atbcmder/ui/sync_dirs_dlg.py` | 核心实现修改 | 引入 `OP_DELETE_BOTH`，更新 `SyncDiffItem` 辅助判断，更新 `SyncCompareWorker` 进度，更新 `SyncExecuteWorker`，完善 `SyncDirsDialog`（QComboBox、状态持久化、新过滤按钮、错误弹窗、联动锁） |
| `tests/test_sync_dirs.py` | 测试用例扩展 | 补充 `OP_DELETE_BOTH` 测试、配置持久化测试、过滤解耦与 Duplicates/Singles 测试、错误弹窗测试 |

---

## 4. 国际化 (i18n) 字符串

所有新出现的用户可见字符串均需包裹在 `tr(...)` 中：
- `tr("Delete on Both (X-X)")`
- `tr("Duplicates")`
- `tr("Singles")`
- `tr("Delete (%d)")`
- `tr("Sync Errors Summary")`
- `tr("Copy All Errors")`

---

## 5. 验收标准与测试策略

1. **自动化测试**：
   - 现有 33 个测试用例全部通过，保持无回归。
   - 新增针对 `OP_DELETE_BOTH` 的执行测试（验证左右两侧文件均被正确删除，并清理父空目录）。
   - 新增针对 `Duplicates` / `Singles` 独立过滤逻辑的测试。
   - 新增关于 `Config` 保存与恢复配置项的单元测试。
2. **UI 操作一致性**：
   - 双击方向列能够循环到 `X-X`；
   - 过滤下拉框能记录最近输入的通配符；
   - 重新打开对话框时，上次的复选框选项与过滤按钮状态正确恢复。
