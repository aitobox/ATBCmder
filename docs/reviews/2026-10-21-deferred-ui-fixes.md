# 三项延后 UI 问题修复记录

基线：`568be2b2`。分支：`codex/default-theme-refinement`。用户明确要求一并处理上一轮报告中延后的三项问题。

## 修复

| 问题 | 根因与修正 | 回归覆盖 |
| --- | --- | --- |
| 文件名临界宽度缺少完整提示 | `MacFileItemDelegate.paint()` 预留 22 px 勾选槽，继承的 `sizeHint()` 未计入。现在尺寸提示与绘制共用 `MARK_SLOT_WIDTH`；悬停与键盘当前行提示都通过已安装 delegate 获取完整宽度。 | 8 组中英文件名、14/28 pt、有/无图标；每组覆盖勾选/未勾选、名称/其他列悬停、当前行提示，以及放宽列宽后隐藏提示。 |
| 其他主题授权徽章装饰失效 | 徽章已迁移为 `QToolButton`，三个授权状态仍使用 `QLabel` 选择器。改为对应按钮选择器，恢复原状态底色、边框、圆角与悬停填充。 | classic/light/dark × 已授权/试用中/试用过期，共 9 组真实按钮像素检查，含悬停。 |
| 折叠路径提示未即时重译 | `EllipsisButton` 缺少 `retranslate_ui()`，路径栏的重译也未遍历折叠按钮。补齐两处入口，同步提示及可访问名称。 | stylish/classic 下英→中→法→英；通过真实 MainWindow 语言回调检查现有折叠按钮。共 3 组，保留按钮对象和路径数据。 |

文件名尺寸仍由 Qt 负责图标、字体与字形测量，现有 CJK 无 rect 测量方式保留；普通 delegate 与其他列不增加勾选槽。路径重译使用既有子控件遍历，没有新增语言订阅或重建路径按钮。

实现前参照原 Pascal `ucolumnsfileview.pas` 的 `GetCellBounds`：文本宽度需连同单元格留白和图标宽度计算。另检查 `upathlabel.pas` 的路径片段测量与折叠逻辑。授权徽章与 Python 热切换入口按本项目现有实现修正。

## 验证

- 新增用例在修正前：**20 failed，7.15 s**；错误分别为缺少临界宽度提示、徽章未绘制状态底色、折叠提示仍保留旧语言。
- 实现后同组用例：**20 passed，6.96 s**。
- 首次整套运行暴露新增文件名测试对全局主题状态的依赖；用例已显式安装要验证的 `MacFileItemDelegate`，同时继续通过真实列表调用键盘提示。
- 该次诊断运行结束时为 18 failed、2835 passed、6 skipped、1 error（504.28 s）：8 个文件名用例的 delegate 前提未固定；9 个徽章用例悬停等待超时；`test_menu_shortcuts_sync` 及一次徽章清理由尝试中断时 Qt 回调捕获的 `KeyboardInterrupt` 影响。该次不作为最终验收。在修正后的干净进程中，三个相关模块 **67 passed，15.58 s**，含所有徽章悬停检查。
- 下一次整套运行：2844 passed、6 skipped、9 failed（529.78 s），9 项均为徽章悬停超时。进一步确认两项既有右键测试 `test_file_panel_right_click_immediate` / `test_file_panel_right_click_background` 只发送按下，未释放。独立 Qt 复现显示：遗留 `RightButton` 时 `underMouse=false`、仅绘制普通底色；释放后为 `NoButton`、`underMouse=true`、恢复悬停底色。为两项测试加入 `finally` 配对释放，原即时菜单断言仍在释放之前。两项右键测试与三个相关模块顺序运行后：**69 passed，16.87 s**，保留真实鼠标悬停检查。
- 最终完整回归：**2853 passed、6 skipped，509.86 s，无失败**。命令：`PYTHONPATH=src conda run --no-capture-output -n ATBCmder python -u -m pytest tests/ -q`。
- 字符串提取：3286 条，0 warnings。复用原有翻译文案，没有新增 PO/MO 条目。
- 独立审查未发现需要修改的问题；测试初始化与右键状态清理均已另行复审，保留全部原有断言。
- `git diff --check` 通过。

### 安装包

已重新构建 `atbcmder-2.3.8-py3-none-any.whl`。263 个 Python 文件、154 个 SVG、31 个 MO 均与工作区逐字节相同；SVG 与 MO 均可解析。

SHA-256：`6aae4aa1a26d5e76d08f0405b422ef20061d9efac73f494a6afd79caa8dab197`。

原有中文界面的选择统计英中混排属于另一个基线问题，不属于这三项延期修复。此前的视觉调整与截图见[彩色主题恢复记录](2026-10-21-default-theme-color-restoration.md)。
