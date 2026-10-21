# 默认主题：彩色图标与淡蓝面板恢复

用户认可顶部标签与紧凑布局，并确认恢复原有彩色图标、增强底部功能键轮廓、恢复淡蓝色面板基调。本轮以 `c6c3de5b` 为基线，在 `codex/default-theme-refinement` 分支实施这三项已确认调整。

## 实施结果

| 范围 | 调整 |
| --- | --- |
| 动作图标 | 顶部、中央工具栏及菜单恢复原 `lucide` 彩色资源，保留现有尺寸、Retina 渲染和用户自定义图标优先级。原资源缺少 More，补充同系列蓝灰底白色三点图标；缺失命令资源继续显示可辨认的徽章。 |
| 底部 F3–F10 | 白色表面、1 px 蓝灰边框、6 px 圆角；提供浅蓝悬停、按下及键盘焦点状态。深色模式使用对应蓝灰色。 |
| 面板层次 | 浅色框架 `#F2F5F9`、表头 `#EAF2FC`、白色文件区；当前行 `#DCEBFC` 配深色文字与焦点线。当前行、批量勾选、失焦行保持独立状态。 |
| 深色模式 | 框架 `#202733`、表头 `#27364A`、内容 `#1C222B`、当前行 `#284467`，使用同一套状态解析。 |

保留系统主操作与菜单的强调色语义。非 stylish 主题的既有 token 经基线对照保持原值；没有新增设置或界面文案，无须调整翻译目录。

实施前检查了深色可读性、大字号、用户自定义尺寸与图标、当前行和批量标记的区别；参考 `.doublecmd/src/fileviews/ucolumnsfileview.pas` 的 `PrepareColors` 活动、失焦和标记状态区分。

## 真实窗口对照

环境：macOS 27.0.1 / arm64、Qt 6.11.1、conda `ATBCmder`。脚本 `scripts/capture_theme_review.py` 使用临时配置与演示目录，只覆盖应用自身外观。基线通过 `git archive c6c3de5b` 导出到临时目录，使用同样脚本拍摄。

| 场景 | 调整前 | 调整后 |
| --- | --- | --- |
| 浅色 1200×800，14 pt | [主窗口](default-theme-refinement/color-before/light-1200x800-14pt-zh_CN-main.png) · [设置](default-theme-refinement/color-before/light-1200x800-14pt-zh_CN-preferences.png) | [主窗口](default-theme-refinement/color-restored/light-1200x800-14pt-zh_CN-main.png) · [设置](default-theme-refinement/color-restored/light-1200x800-14pt-zh_CN-preferences.png) |
| 深色 1200×800，14 pt | [主窗口](default-theme-refinement/color-before/dark-1200x800-14pt-zh_CN-main.png) · [设置](default-theme-refinement/color-before/dark-1200x800-14pt-zh_CN-preferences.png) | [主窗口](default-theme-refinement/color-restored/dark-1200x800-14pt-zh_CN-main.png) · [设置](default-theme-refinement/color-restored/dark-1200x800-14pt-zh_CN-preferences.png) |
| 浅色 1000×700，28 pt | [主窗口](default-theme-refinement/color-before/light-1000x700-28pt-zh_CN-main.png) · [设置](default-theme-refinement/color-before/light-1000x700-28pt-zh_CN-preferences.png) | [主窗口](default-theme-refinement/color-restored/light-1000x700-28pt-zh_CN-main.png) · [设置](default-theme-refinement/color-restored/light-1000x700-28pt-zh_CN-preferences.png) |

六个主窗口的 JSON 均记录 `active_window=true`、`focused_file_view=true`。捕获脚本在拍照前重新取得窗口与文件区焦点；无法取得时明确失败，避免误用失焦状态作为当前行证据。

| 几何数据（逻辑 px） | 调整前 | 调整后 |
| --- | --- | --- |
| 14 pt 工具栏 / 文件区 / 行高 | 44 / 574 / 26 | 44 / 574 / 26 |
| 28 pt 工具栏 / 文件区 / 行高 | 44 / 405 / 39 | 44 / 405 / 39 |

顶部标签布局和空间收益保持。28 pt 下功能键按既有规则折叠为 F3–F10，长路径与文件名省略，设置页保持可滚动。

真实原生颜色下，当前行文字对比度为浅色 **12.33:1**、深色 **7.32:1**。底部按钮边框对按钮表面 / 周围框架的对比度分别为浅色 **3.35 / 3.06**、深色 **4.46 / 4.19**。提高对比度输入另有自动化覆盖。

## 验证与审查

- 修改前相关基线：34 passed。
- 新外观回归首次运行：11 failed、5 passed；实现后 16 passed。More 图标用例先失败，补齐资源后通过。
- 最终相关回归：**110 passed，23.04 s**，覆盖图标、语义颜色、表格状态、深浅与大字号按钮实绘、配置、布局、溢出菜单和资源。
- 原生工具栏扩展用例暴露固定 50 ms 等待早于动画完成，改为等待原动作实际可见或已进入原生弹出菜单；动作身份、嵌套菜单及参数断言继续保留。
- 首次全项目测试：2831 passed、6 skipped、2 failed，476.40 s。两处失败为俄语完整功能键标签断言与工具栏徽章可见性断言。
- 徽章失败在 `c6c3de5b` 导出的基线也能独立复现；俄语用例独立运行通过，在 850 px 窗口下可复现相同失败（最长文字 96 px 加 20 px 留白，超过每键可用的 99 px，按既有规则折叠）。两个用例改用独立会话文件、明确窗口宽度与实际显示条件；徽章等待 Qt 完成可见布局。原文字与许可状态断言保留，紧凑标签仍由单独布局回归覆盖。
- 上述调整后的翻译、徽章与相关布局集成回归：**45 passed，27.85 s**。独立复审确认保留原测试意图，无新增问题。
- 最终全项目测试：**2833 passed、6 skipped，476.33 s，无失败**。命令：`PYTHONPATH=src conda run --no-capture-output -n ATBCmder python -u -m pytest tests/ -q`。
- `git diff --check` 无错误。
- 全新上下文独立审查：无已证实的 Critical、Important 或 Minor 问题。审查指出的深色截图失焦已通过重新捕获补齐；源码检查与对比度探针通过。

### 安装包资源

真实 wheel 检查发现根目录 SVG 未纳入包清单，其中包括当前 QSS 使用的上下箭头。补充 `resources/icons/*.svg` 后重新构建；**263 个 Python 源文件、154 个 SVG、31 个 MO** 全部存在、可解析（SVG/MO），并与源文件逐字节一致，包括 10 个根目录 SVG 与新增 More 图标。

另在临时目录实际安装 wheel，脱离源码路径运行 Qt：复制、移动和 More 三个彩色图标成功渲染，四个深浅 QSS 箭头资源均存在。

wheel：`atbcmder-2.3.8-py3-none-any.whl`。

SHA-256：`90132ed4555eee0b7a8e89f2844ed66ce7e086f3f9d4362369db769c57ac5b54`。

本轮未新增跨平台实机或 VoiceOver 人工验收。三项延后小项的后续处理见[修复记录](2026-10-21-deferred-ui-fixes.md)；既有选择统计英中混排仍为单独的基线问题。此前较大范围的布局、兼容修复与完整验证见[上一轮报告](2026-10-20-default-theme-refinement.md)。
