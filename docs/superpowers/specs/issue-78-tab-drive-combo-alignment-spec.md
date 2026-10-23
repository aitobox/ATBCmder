# Specification: 统一文件面板驱动器/路径选择框与Tab标签栏的UI风格、间距及高度底部对齐

- **Issue**: [#78](https://github.com/aitobox/ATBCmder/issues/78)
- **Branch**: `aitoboxinc/enhancement-ui-tab-ui`
- **Date**: 2026-10-23
- **Author**: Antigravity (Advanced Agentic Coding)

---

## 1. 背景与核心问题 (Problem Statement)

在 ATBCmder 双文件面板顶部区域（`FilePanel`），驱动器/路径选择下拉框（`DriveComboBox`）在现代 macOS 风格（Stylish 主题）下通过 `tab_widget.setCornerWidget(..., Qt.Corner.TopLeftCorner)` 放置在标签页左上角，与右侧的标签栏（`ATBTabBar`）并排呈现。

当前存在以下三项视觉与布局协调性问题：
1. **间距缺失 (Lack of Spacing)**: `DriveComboBox` 与右侧首个 Tab 之间黏连，缺乏呼吸空间（距离接近 0~1px）。
2. **高度与垂直基线不一致 (Height & Baseline Mismatch)**:
   - `QTabBar::tab` 高度（约 21~26px）与 `DriveComboBox` 高度（约 30~32px）不一致；
   - 驱动器选择框底部与标签栏底部存在高低差错位（`DriveComboBox` 底部悬空或偏移），破坏了 macOS 整体平直稳重的横向工具栏美感。
3. **视觉风格与微交互不统一 (Visual Style Inconsistency)**:
   - 边框圆角、内边距、背景色以及 Hover/Active 状态的样式规范不统一；
   - 深色（Dark）、浅色（Light）以及主题切换时缺乏统一的平滑表现。

---

## 2. 架构设计与技术方案 (Architecture & Proposed Design)

### 2.1 结构层：引入 `DriveCornerContainer`
在 `src/atbcmder/ui/file_panel.py` 中引入专用的 `DriveCornerContainer`（继承 `QWidget`），负责承载 `DriveComboBox`：
- 内部布局采用 `QHBoxLayout`，设置边距 `setContentsMargins(0, 0, 8, 0)`（明确提供 8px 右外边距，为右侧首个 Tab 留出充足呼吸间隔，满足 `>= 6px` 标准）；
- 布局添加子控件时强制指定底部对齐：`layout.addWidget(combo, alignment=Qt.AlignmentFlag.AlignBottom)`；
- 赋予 `setObjectName("DriveCornerContainer")`，并为 `self.drive_combo` 设置 `setObjectName("DriveComboBox")`；
- 在 `FilePanel._attach_navigation_row` 和 `_apply_header_layout` 中统一管理 `DriveComboBox` 的宿主转换（在 CornerWidget、NavigationRow 与 DriveContainer 间平滑切换，避免控件遗失或布局错位）。

### 2.2 视觉与样式层：统一高度与 macOS 质感
在 `src/atbcmder/core/theme_styles.py` 以及 `src/atbcmder/core/theme_manager.py`（Classic, Dark, Light 模板）中：
1. **高度统一**:
   - `QTabBar::tab` 高度统一固定为 28px（`height: 28px; min-height: 28px; max-height: 28px;`）；
   - `QComboBox#DriveComboBox` 高度计算与盒模型统一：`height: 20px; min-height: 20px; max-height: 20px; padding: 3px 24px 3px 10px; border: 1px solid ...`（20 + 3*2 + 1*2 = 28px）；
   - 焦点态 `border: 2px solid ...; padding: 2px 23px 2px 9px;` 保证尺寸恒定为 28px，避免聚焦产生抖动。
2. **底部基线对齐**:
   - 配合 28px 严格高度与 `AlignBottom`，`DriveComboBox` 底边与 `ATBTabBar` 底边处于完全相同的水平基准线上。
3. **圆角与微交互**:
   - 统一圆角为 `border-radius: 6px`；
   - 采用低对比度边框，柔和悬停背景反馈；
   - 兼容 Dark Mode 与 Light Mode，动态取用语义色彩标记（Tokens）。

### 2.3 容错与边缘情况设计 (Edge Case Handling)
- **单 Tab 隐藏与 Quick View 激活**: 当 `tab_bar.isHidden()` 时，`DriveComboBox` 自动回退至导航栏；当 Tab 重新出现时，平滑回到 `DriveCornerContainer`。
- **主题实时切换**: 用户从 Stylish 切换至 Classic / Dark / Light 再切回时，控件正确挂载，无多重重绘或孤儿控件。
- **窗口与面板极小缩放**: 响应 `_update_header_compactness`，在宽屏与窄屏下维持最小宽度约束与自适应。

---

## 3. 实现任务清单 (Implementation Task Checklist)

- [ ] Task 1: 在 `src/atbcmder/ui/file_panel.py` 中实现 `DriveCornerContainer`，设置 `DriveComboBox` 的 `objectName`，并在 `FilePanel` 中完善驱动器下拉框在 CornerWidget、导航行与驱动器条之间的挂载生命周期逻辑
- [ ] Task 2: 在 `src/atbcmder/core/theme_styles.py` 中统一 `QTabBar::tab` 与 `QComboBox#DriveComboBox` 的 28px 高度、6px 圆角、8px 右边距及 macOS 质感交互样式
- [ ] Task 3: 在 `src/atbcmder/core/theme_manager.py` 的 Classic、Dark、Light 主题模板中同步更新高度、边距与圆角对齐样式规则
- [ ] Task 4: 编写并扩展 `tests/test_file_panel.py` 中的自动化单元测试，验证间距（>= 6px）、高度一致（28px）、垂直底部对齐及主题切换稳定性，并修复既有测试用例断言
- [ ] Task 5: 运行全量测试套件验证零回归，执行 `grill-me` 压力审核并推进至代码评审阶段
