# Specification: Issue #76 - 限制目录同步窗口最大宽度并防止比对时无限制横向撑宽

## 1. Problem Statement
唤醒“同步文件夹”（`cm_SyncDirs`）窗口（`SyncDirsDialog`）后，初始尺寸正常（默认 1020x600）。但在点击“比较”（Compare）开始扫描比对后，状态文本标签（`status_lbl`）更新为较长的统计信息（如相等、左右复制、双向删除、冲突/跳过等组合统计）以及扫描比对时的长文件路径。

由于 `SyncDirsDialog` 未设置最大宽度（`maximumWidth`），且底部 `status_lbl` 未启用折行（`setWordWrap(True)`），其单行文本宽度急剧膨胀，导致 Qt 布局计算出的 `minimumSizeHint` 强行将整个同步窗口拉伸至极其宽大（甚至超过 4000px），横向超出屏幕边界；此外，窗口关闭时 `_save_settings()` 会将该异常宽度写入配置持久化保存，导致后续再次打开窗口时继承被撑宽的尺寸。

## 2. Proposed Architecture & Solution Design

### 2.1 窗口最大宽度约束 (Window Maximum Width Constraint)
在 `SyncDirsDialog.__init__` 中基于屏幕可用宽度安全设定上限：
- 获取当前屏幕：`screen = self.screen() or QGuiApplication.primaryScreen()`
- 可用宽度：`screen_w = screen.availableGeometry().width() if screen else 1920`
- 安全最大宽度：`max_w = min(1600, max(1020, int(screen_w * 0.9)))`
- 设置窗口最大宽度：`self.setMaximumWidth(max_w)`

### 2.2 状态文本标签防止横向撑大 (Status Label Containment)
在 `SyncDirsDialog.__init__` 中初始化 `self.status_lbl`：
- 启用折行：`self.status_lbl.setWordWrap(True)`
- 限制尺寸策略：`self.status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)`
- 此组合确保：
  1. 状态文本可根据窗口当前宽度自适应折行显示；
  2. 即使出现超长连续单词或长路径（无空格断行），`status_lbl` 水平尺寸提示被忽略，绝不会反向撑大父级 `QVBoxLayout` 和窗口的 `minimumSizeHint`。

### 2.3 配置加载与保存安全截断 (Config Load/Save Clamping)
- `_load_settings()`：从配置读取历史 `window_width` 时，进行上限截断：
  `win_w = min(win_w, self.maximumWidth())`，防止历史异常尺寸继续导致窗口过宽。
- `_save_settings()`：保存窗口尺寸时，同步进行上限截断：
  `cfg.set("sync_dirs", "window_width", min(self.width(), self.maximumWidth()))`。

## 3. Edge Cases & Robustness Analysis (Think One Step Ahead)
1. **Headless / CI / 无屏幕环境**：`screen` 可能为 `None`，默认降级为 1920，保证 `max_w` 稳定计算为 1600，绝不抛出 `AttributeError`。
2. **小屏幕环境（如 1024x768 或 1280x800）**：`max_w` 下限受 `max(1020, ...)` 保护，确保窗口至少能维持默认 1020 宽度的可用性，上限为 1600，且不超过屏幕宽度的 90%。
3. **极端超长无空格路径**：水平尺寸策略为 `Ignored`，标签宽度完全由父布局分配，不强行要求最小宽度。
4. **历史脏配置修复**：用户如果已有超过屏幕宽度的旧配置，读取后立即被安全截断，且下一次关闭时自动持久化更正后的合法宽度。
5. **i18n 完整性**：现有状态文本的 `tr()` 和 `safe_tr()` 保持不变。

## 4. Verification Plan
1. 单元测试验证：
   - 验证 `SyncDirsDialog` 实例的 `maximumWidth()` 处于 `[1020, 1600]` 且 <= `screen_w * 0.9`；
   - 验证 `self.status_lbl.wordWrap()` 为 `True` 且水平尺寸策略为 `Ignored`；
   - 验证输入极端超长文本（> 300 字符）时，`dialog.minimumSizeHint().width()` 不发生横向膨胀；
   - 验证 `_load_settings()` 在配置中存在超大宽度（如 3840）时自动截断至 `<= maximumWidth()`；
   - 验证 `_save_settings()` 保存的宽度同样被限制在 `<= maximumWidth()`。
2. 回归测试验证：
   - 运行现有的同步对话框单元测试集 `tests/test_sync_dirs.py` 确保 62 项现有测试完全通过。
