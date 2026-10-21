# 默认主题精修实施与验收记录

后续视觉反馈已落实：彩色图标、底部功能键轮廓与淡蓝面板见[2026-10-21 调整记录](2026-10-21-default-theme-color-restoration.md)。本篇保留上一轮实施历史。

实施分支：`codex/default-theme-refinement`。方案与计划于 2026-10-20 获准，收尾验证于 2026-10-21 继续完成。代码基线 `dbdc3b20`，对照截图使用规格提交 `e8224d1e`（尚未实施的产品代码）。

## 实施结果

- `stylish` 使用系统颜色、强调色和统一语义 token；支持深浅外观、提高对比度、减少动态效果与减少透明度输入。
- 统一正文、控件、辅助文字层级，修复勾选标记、键盘访问、文件当前行与批量标记的视觉区别。
- 默认工具栏采用单色图标与三组动作；保留原 QAction、原生溢出、自定义命令和参数。
- 面板顶部整合磁盘、标签与路径；窄窗口隐藏次要导航，完整路径继续可访问。
- 完善容量未知状态、偏好设置、底部操作和大字号布局；31 个语言目录包含本轮新增文案。
- 旧配置在合并默认值之前进行幂等归一化；显式用户尺寸、自定义工具栏和用户字号继续优先。

## 环境与可复现截图

运行环境：macOS 27.0.1、arm64、Qt 6.11.1、conda `ATBCmder`。几何数据为逻辑像素；图片为 Retina 2 倍分辨率。

入口：`scripts/capture_theme_review.py`。在导入配置模块之前设置临时配置路径；演示文件与配置均位于临时目录。`--appearance light/dark` 使用应用内 AppKit 外观和 Qt color scheme，读取真实原生颜色，不修改系统全局偏好。

```bash
PYTHONPATH=src conda run -n ATBCmder python scripts/capture_theme_review.py \
  --output-dir docs/reviews/default-theme-refinement/current \
  --width 1200 --height 800 --font-size 14 --language zh_CN --appearance light
```

基线通过 `git archive e8224d1e` 导出到临时目录，以相同捕获脚本运行；未切换主工作区或实施工作区。其余场景为 `dark/1200×800/14 pt` 和 `light/1000×700/28 pt`。

| 场景 | 基线 | 当前 |
| --- | --- | --- |
| 浅色，14 pt | [主窗口](default-theme-refinement/baseline/light-1200x800-14pt-zh_CN-main.png) · [偏好设置](default-theme-refinement/baseline/light-1200x800-14pt-zh_CN-preferences.png) | [主窗口](default-theme-refinement/current/light-1200x800-14pt-zh_CN-main.png) · [偏好设置](default-theme-refinement/current/light-1200x800-14pt-zh_CN-preferences.png) |
| 深色，14 pt | [主窗口](default-theme-refinement/baseline/dark-1200x800-14pt-zh_CN-main.png) · [偏好设置](default-theme-refinement/baseline/dark-1200x800-14pt-zh_CN-preferences.png) | [主窗口](default-theme-refinement/current/dark-1200x800-14pt-zh_CN-main.png) · [偏好设置](default-theme-refinement/current/dark-1200x800-14pt-zh_CN-preferences.png) |
| 浅色，28 pt | [主窗口](default-theme-refinement/baseline/light-1000x700-28pt-zh_CN-main.png) · [偏好设置](default-theme-refinement/baseline/light-1000x700-28pt-zh_CN-preferences.png) | [主窗口](default-theme-refinement/current/light-1000x700-28pt-zh_CN-main.png) · [偏好设置](default-theme-refinement/current/light-1000x700-28pt-zh_CN-preferences.png) |

| 度量 | 基线 | 当前 |
| --- | --- | --- |
| 1200×800、14 pt 工具栏高度 | 52 | 44 |
| 同场景左侧文件区高度（深浅相同） | 554 | 574 |
| 同场景文件行高 | 24 | 26 |
| 请求 1000×700、28 pt 的实际窗口 | 1017×700 | 1000×700 |
| 28 pt 文件行高 | 37 | 39 |

28 pt 下长文件名、标签与路径按可用宽度省略，偏好设置可滚动；完整路径通过提示与可访问名称保留。基线中部分控件未跟随内容字号，不能以两张图的可见文字数量直接比较空间效率。

## 验证证据

计划任务 1–12 均有独立提交及失败→通过记录。集成阶段另修复并补充回归：原生 NSColor 转换方法、显式深色主题 token、工具栏重复留白、导航行过度扩张、初始活动面板、系统状态字体、长命令提示导致窗口变宽、大字号路径垂直裁切、部分旧尺寸迁移、颜色标签列背景，以及系统辅助文字在窗口底色上的对比度。

| 检查 | 实际结果 |
| --- | --- |
| 颜色、提供器、主题、字体、列表状态、图标组 | 54 passed |
| 配置、工具栏、面板、路径、标签焦点组 | 79 passed |
| 容量、表单、翻译、集成、资源及命令行组 | 45 passed |
| 扩展 i18n 回归 | 66 passed |
| 常用对话框与偏好设置回归 | 39 passed |
| 字符串提取 | 3286 messages，0 warnings |
| 翻译编译 | 31 个 MO |
| wheel 构建 | `atbcmder-2.3.8-py3-none-any.whl` 成功 |
| wheel 内容核验 | 72 个单色 SVG、31 个 MO 全部存在、可解析且与源文件逐字节一致 |

测试命令完整列于[实施计划](../superpowers/plans/2026-10-20-default-theme-refinement.md)。完整项目测试与独立审查结果列于下方；逐任务记录见[执行日志](2026-10-20-default-theme-refinement-execution.md)。

## 验收矩阵与限制

| 范围 | 覆盖与结论 |
| --- | --- |
| 深浅外观、当前行与标记、偏好设置 | 真实 Qt 窗口截图，已检查 |
| 1000×700、1200×800、28 pt、长中文 | 真实截图与几何断言；14 pt 文件区比基线增加 20 px |
| 紧凑路径、RTL、标签切换、上下排列、quick view | 自动化控件回归；没有为所有组合单独拍摄截图 |
| 系统回调、重复订阅、非 GUI 线程交付、不重扫目录 | 提供器与集成回归；实际原生颜色读取另有实机测试 |
| 提高对比度、减少动态效果、减少透明度 | 注入外观输入的测试；未切换机器全局辅助功能开关验证通知链 |
| 当前行、标记、hover、失焦、代理模型、剪切、拖放状态 | 纯状态与真实 delegate 回归；非每种状态均有人工截图 |
| 旧配置、导入、自定义大小与命令、原生溢出 | 自动化回归；本机 Qt 的扩展按钮会就地展开工具栏 |
| 容量未知、完整可访问描述、实时换语言 | 自动化回归，全部 31 个 MO 资源核验 |
| 冲突确认、取消、搜索、属性和快捷键 | 相关既有回归；没有手工执行完整文件操作流程矩阵 |
| Intel、旧 Qt、Windows、Linux | 本次未在这些运行环境实测；新 API 使用能力检查与回退 |
| VoiceOver 完整朗读流程、实际网络服务和性能基准 | 未完整覆盖；不宣称已通过人工验收或性能提升 |

现有基线仍有部分选择统计文本在中文界面显示英文，本轮截图如实保留；该文案不属于本轮新增控件。

## 实施裁定

1. 子控件通过 `retranslate_all` 更新，不直接订阅语言切换：遵循项目 i18n 技能；如果判断不适合某独立控件，其所有者需显式调用重译。
2. 接受 macOS 上 Qt 原生工具栏扩展按钮就地展开：保留原生行为与原 QAction，避免依赖 Qt 私有接口；代价是展开时工具栏可能暂时增高。

## 最终审查与完整回归

独立审查使用全新上下文，审查范围 `353998f3..6bd25883`；审查者只读源码、测试、截图并执行无 GUI 探针，没有修改工作区。结论为 0 项 Critical、7 项 Important、3 项 Minor。7 项 Important 均按对用户的实际影响保留原等级，并进入同一次修复。

| 修复 | 复现与覆盖 |
| --- | --- |
| 系统通知覆盖显式 dark/light/classic token | `test_explicit_theme_tokens_survive_native_notification`，三个主题 |
| HUD 局部颜色及两个持久入口图标不刷新 | `test_persistent_controls_refresh_with_appearance`，文字、监视器图标、导航图标 |
| XML 数字布尔值覆盖显式 38/42 尺寸 | `test_numeric_explicit_toolbar_size_survives_xml`，真实 load/import |
| 移动磁盘选择器后遗留 TopLeftCorner 引用 | `test_moving_drive_selector_releases_left_corner`，classic/quick view |
| 参数解析损坏文件名引号和 Windows 反斜杠 | `test_external_macro_expansion_preserves_filename_quotes`、`test_external_windows_arguments_keep_backslashes`；先拆分模板，再逐参数展开宏 |
| 提供器销毁后未清理原生观察者 | `test_native_observers_removed_when_provider_destroyed`；真实销毁 QObject 并调用已排队 block |
| 28 pt 中文底部 F7 文字裁切 | `test_large_chinese_footer_labels_fit_actual_button_width`；按单个按钮分配宽度折叠 |
| 完整回归额外发现的图片编辑器状态栏裁切 | `test_status_bar_buttons_no_overflow`，14/28 pt、深浅 QSS；状态栏与按钮改为可增长最小高度 |

上述复现组合在修正前为 16 failed、1 passed（已加引号的宏模板兼容案例原本可用），修正后 17 passed；相关模块回归 81 passed。原有 hover 用例改为校验统一语义 token，工具栏用例改为检查 More 内重命名动作，路径布局用例改为等待异步模型和控件可见状态。

完整测试首次运行：`2799 passed, 6 skipped, 6 failed`（484.56 s）。失败分别为两个旧 hover 颜色断言、一个旧工具栏布局断言、两个固定 30 ms 等待的路径布局断言，以及图片编辑器实际裁切。修正后的完整测试：**2821 passed, 6 skipped，455.91 s**，无失败。命令为 `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`。`git diff --check` 无错误。

### 延后的小项

下列三项的后续处理见[修复记录](2026-10-21-deferred-ui-fixes.md)。本节保留首次审查时的记录。

1. 文件名尺寸提示和截断提示的测量尚未包含新加的 22 px 标记槽，临界宽度可能省略文件名却不显示完整名称提示。
2. 其他主题的授权徽章仍使用旧 QLabel 选择器，切换为 QToolButton 后旧徽章装饰样式不生效。
3. 原地切换语言时，折叠路径按钮的提示与可访问名称仍可能保留旧语言。

### 审查裁定

既有选择统计的英中混排维持原状：该字符串和行为不是本分支新增，报告已明确列为基线限制；代价是中文用户仍会看到英文选择摘要。

最终 wheel SHA-256：`8b16efb186c7392b5685b4391cd35f375747c6fd43cecff3cb9186b92779f156`。263 个 Python 源文件、72 个单色 SVG 和 31 个 MO 资源已与 wheel 逐字节核对。
