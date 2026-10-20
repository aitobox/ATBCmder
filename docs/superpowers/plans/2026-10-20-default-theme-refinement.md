# Default Theme Refinement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 `stylish` 默认主题实现为清晰、简洁的 macOS 双栏工作台，修复可访问性缺陷并保留现有操作和自定义配置。

**Architecture:** 由纯值 token、系统外观提供器和 ThemeManager 生成唯一的外观快照；控件消费快照，不在绘制中读取系统设置。配置归一化、工具栏尺寸、列表状态和容量文本分别使用小模块负责，现有大窗口只保留连接与布局集成。

**Tech Stack:** Python 3.12+、PySide6/Fusion、项目已有 PyObjC/Cocoa、gettext、pytest/pytest-qt，conda 环境 `ATBCmder`。

**Spec:** [已确认的设计规格](../specs/2026-10-20-default-theme-refinement-design.md)。用户于 2026-10-20 确认书面规格；本实施计划已获用户确认，采用 Native 顺序实施。

## Global Constraints

- 工作区：`/Users/brainzhang/.codex/worktrees/default-theme-refinement/ATBCmder`；分支：`codex/default-theme-refinement`；规格提交：`e8224d1e`。主工作区的归档修复不属于本分支。
- Python 源码位于 `src/atbcmder/`，以下源文件路径均相对该目录；测试、资源打包和脚本路径注明仓库相对路径。
- 继续使用 PySide6/Fusion、系统窗口控制和 macOS 菜单栏；保留 `apply()`、`get_theme()`、`is_dark()` 与 `theme_changed(str)` 兼容入口。
- 沿用当前依赖约束：非 x86_64 的 PySide6>=6.6.0；x86_64 的 PySide6>=6.8.0,<6.10.0；macOS 使用现有 pyobjc-core/pyobjc-framework-Cocoa>=10.0.0。本机读取到 Qt 6.11.1，不能据此假设 Intel 或旧 Qt 具备相同新增 API。
- `stylish` 跟随系统外观；`classic`、`light`、`dark` 的原有布局、彩色资源和配置保持可用。
- 出厂正文 14 pt，控件 13 pt，辅助文字 12 pt，分组标题 13 pt Semibold；保留已保存用户字号。支持正文 200%，即出厂字号下至少 28 pt。
- Qt 几何使用逻辑像素：列表行高基准 26，工具栏图标 22、按钮 32×32、总高 44；常规命中区域至少 28×28，标签关闭最小 20×20。
- 主工具栏默认尺寸：`stylish` 为 22/36，其他主题为 38/42；显式用户尺寸优先。尺寸顺序为 icon_size/bar_size。
- 小字号可用文字对比度至少 4.5:1；必要焦点和状态轮廓目标至少 3:1。所有已选中背景在 hover 下仍满足文字阈值。
- 使用 `tr()`/`safe_tr()` 并更新 `retranslate_ui()`，新增/改动文本覆盖全部现有 `.po` 和 `.mo`；不拼接英文碎片形成中文提示。
- 不新增外观主题、平台运行时依赖或装饰动画；保留已有分段控件最多 160 ms 过渡，Reduce Motion 下直接切换。
- 每个任务遵循一次明确的失败→实现→通过循环；只提交该任务文件。运行 GUI 测试前保持项目现有配置隔离 fixture，不读取真实用户目录作为测试数据。
- 全部命令从本工作区根目录执行。首次执行记录相关测试基线和界面基线；本计划中的预期结果不是已执行结果。

## Review Focus

1. 同版本旧 XML、导入文件、恢复默认值中的缺失/字符串化设置不能被默认值掩盖或覆盖自定义项：任务 7 的 `test_visual_migration_raw_import_and_custom_roundtrip`。
2. 外观回调来自非 GUI 线程、窗口已销毁或多次 apply 时，必须安全刷新且不重载目录：任务 2 的 `test_appearance_callback_thread_and_disposal`，任务 13 的 `test_theme_refresh_preserves_panel_context_without_scan`。
3. 排序代理模型、快速筛选和失焦切换下，当前行/标记必须映射到正确源行：任务 5 的 `test_proxy_row_states_and_hover_do_not_change_selection`。
4. 窄工具栏中的嵌套菜单、外部命令参数及禁用/勾选状态必须保持正确且只触发一次：任务 8 的 `test_native_overflow_preserves_nested_actions_and_external_args`。
5. 长中文、RTL 和 200% 内容字号下不能覆盖关闭按钮或让当前位置不可达：任务 9 的 `test_compact_panel_header_long_path_rtl_and_large_font`，任务 12 的 `test_live_retranslation_updates_accessibility_and_capacity`。

---

## 文件边界与依赖

| 新增单元 | 责任 | 消费方 |
| --- | --- | --- |
| `core/theme_tokens.py` | 不可变外观输入、语义颜色与对比度 | 系统提供器、ThemeManager、状态解析 |
| `platform/appearance.py` | 读取和订阅系统外观；GUI 线程交付 | ThemeManager |
| `core/theme_styles.py` | 默认主题 QSS 与 QPalette 生成 | ThemeManager |
| `ui/typography.py` | 系统字体角色和内容度量 | 列表、路径、对话框、底部区域 |
| `ui/file_row_style.py` | 纯状态到样式的映射 | 文件列表与缩略图 delegate |
| `core/toolbar_appearance.py` | 归一化旧视觉配置，解析有效工具栏尺寸 | Config、MainWindow、工具栏设置页 |
| `ui/toolbar_layout.py` | 工具栏辅助区的紧凑模式与原生溢出集成 | MainWindow |
| `resources/icons/monochrome/` | 默认主题的单色符号与控件标记 | 图标加载器、QSS |
| `scripts/capture_theme_review.py` | 使用临时配置和演示目录捕获可复现对照图 | 人工验收 |

依赖顺序：1 → 2 → 3；4 在 3 后；5 在 1/2/3 后；6 在 3 后；7 为配置独立单元；8 在 4/6/7 后；9 在 3/4/5/8 后；10 在 3/9 后；11 在 3/9 后；12 汇总 4/8/9/10/11 的文案；13 集成验收。各部分共享公共接口，适合单计划按序交付。

## 批次一：可用性底线与共享基础

### Task 1: 定义外观输入、颜色角色和对比度规则

**Files:** Create `core/theme_tokens.py`、`tests/test_theme_tokens.py`；Modify `tests/conftest.py`。

**Interfaces:**
- 新增 frozen/slots `AppearanceState`：`dark: bool=False`、`accent: str|None=None`、`high_contrast: bool=False`、`reduce_motion: bool=False`、`reduce_transparency: bool=False`、`system_colors: Mapping[str,str]=field(default_factory=dict)`。构造后用 MappingProxyType 复制并冻结映射；键限定为 window/surface/text/secondary/selection/selection_text/separator。
- 新增 frozen/slots `ThemeTokens`，字段统一为 hex 字符串：window/surface/text/secondary/accent/selection/selection_text/separator/border/focus/hover/marked/marked_text/inactive/inactive_text/danger/disabled_text。
- `contrast_ratio(foreground: str, background: str) -> float`；`ensure_contrast(color: str, against: str, minimum: float=4.5) -> str`；`resolve_tokens(state: AppearanceState) -> ThemeTokens`。
- 新增 `fallback_appearance` fixture，返回不读取系统的 `AppearanceState()`；现有配置隔离 fixture 继续复用。

- [x] **Step 1: 写失败测试。** `test_fallback_tokens_meet_spec_contrast` 参数化明暗/提高对比度；`test_invalid_native_colors_fall_back` 覆盖坏 hex、透明/缺失输入；`test_appearance_state_copies_color_mapping` 确认调用方修改原 dict 不改变快照。

```python
tokens = resolve_tokens(AppearanceState())
assert tokens.surface.upper() == "#FFFFFF"
assert tokens.selection.upper() == "#0062CC"
assert contrast_ratio(tokens.selection_text, tokens.selection) >= 4.5
assert contrast_ratio(tokens.secondary, tokens.surface) >= 4.5
```

- [x] **Step 2: 运行失败测试。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_tokens.py -q`；预期因新接口尚不存在而失败。
- [x] **Step 3: 实现上述纯接口。** 使用 sRGB 线性化亮度；对 accent 的明度向可满足阈值的方向校正，保持色相。不能满足请求阈值时返回最大对比度的黑/白候选，`resolve_tokens()` 对最终可用文字组合再检查并回退整个对应颜色对。固定回退值逐项采用规格 4.1。禁止静默接受无效 RGB 字符串。
- [x] **Step 4: 重跑 Task 1 命令。** 预期全部通过；暗色 fallback 的 selection 为 `#006BD6`，白字至少 4.5:1；普通文字与必要状态轮廓分别满足 4.5/3.0。
- [x] **Step 5: 提交。** `git add src/atbcmder/core/theme_tokens.py tests/test_theme_tokens.py tests/conftest.py` 后提交 `feat(theme): add semantic appearance tokens and contrast rules`。

### Task 2: 系统外观提供器与安全刷新

**Files:** Create `platform/appearance.py`、`tests/test_appearance.py`；Modify `core/theme_manager.py:1814`、`tests/test_theme_manager.py`、`tests/conftest.py`。

**Interfaces:**
- `AppearanceProvider(QObject)`：`changed = Signal(object)`；`__init__(self, parent: QObject|None=None) -> None`；`read(self) -> AppearanceState`；`start(self) -> None`；`stop(self) -> None`。
- ThemeManager 构造允许 `appearance_provider: AppearanceProvider|None=None`；新增 `tokens(self) -> ThemeTokens`、`appearance(self) -> AppearanceState`、`refresh(self) -> None`；原接口保持兼容。
- `fake_appearance_provider` fixture 实现同样的 read/start/stop，另有 `set_state(state: AppearanceState) -> None` 发出 changed；测试不修改系统设置。

- [x] **Step 1: 写失败测试。** `test_provider_start_stop_are_idempotent`、`test_native_api_failure_returns_fallback`、`test_appearance_callback_thread_and_disposal`；模拟线程发出变更后断言 GUI 线程处理、单次通知、stop 后不再更新，销毁后无回调异常。

```python
manager = ThemeManager(appearance_provider=fake_appearance_provider)
manager.apply("stylish")
fake_appearance_provider.set_state(AppearanceState(dark=True, reduce_motion=True))
qtbot.waitUntil(lambda: manager.appearance().dark)
assert manager.appearance().reduce_motion
assert contrast_ratio(manager.tokens().selection_text, manager.tokens().selection) >= 4.5
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_appearance.py tests/test_theme_manager.py -q`；预期新提供器/构造接口相关测试失败。
- [x] **Step 3: 实现提供器与 ThemeManager 集成。** macOS 读取 NSColor 的 controlAccentColor/windowBackgroundColor/controlBackgroundColor/labelColor/secondaryLabelColor/selectedContentBackgroundColor/selectedTextColor/separatorColor，使用 NSColorSpace.sRGBColorSpace 转换颜色；前景如有 alpha，先与对应表面合成。NSWorkspace 读取 accessibilityDisplayShouldIncreaseContrast、accessibilityDisplayShouldReduceMotion、accessibilityDisplayShouldReduceTransparency。暗色变化订阅现有 Qt colorSchemeChanged；系统颜色和辅助功能变化通过 Cocoa 各自通知中心订阅，token 在 stop 时释放，缺失 API 时回退。原生回调仅排队刷新，实际快照和 Qt 更新在 GUI 线程。非 macOS 使用 Qt 系统 hints 与原始系统调色板；避免把 ThemeManager 已覆盖的 palette 当成系统输入。重复状态和重入刷新需合并，连接只建立一次，应用关闭时 stop。`is_system_dark()` 保留静态入口但统一读同一提供器数据。
- [x] **Step 4: 重跑 Task 2 命令。** 预期通过；更新只断言旧蓝色或整段 QSS 恒等的用例为当前快照、主题回退和通知行为；classic/qdarktheme 分支仍保留原行为断言。
- [x] **Step 5: 提交。** 提交以上文件，消息 `feat(theme): respond safely to system appearance preferences`。

### Task 3: 生成共享控件样式、字体与可辨认的勾选状态

**Files:** Create `core/theme_styles.py`、`ui/typography.py`、`tests/test_theme_controls.py`、`tests/test_typography.py`；Modify `core/theme_manager.py`、`main.py:269`、`tests/test_theme_manager.py`；Create 控件 SVG `check.svg`、`minus.svg`、`radio-dot.svg` 于 `resources/icons/monochrome/`；Modify `pyproject.toml` 资源声明。

**Interfaces:**
- `build_stylish_qss(tokens: ThemeTokens, *, font_size: int=14) -> str`；`build_palette(tokens: ThemeTokens) -> QPalette`。
- `FontRole = Literal["body","control","caption","heading","monospace"]`；`font_for(role: FontRole, base_size: int) -> QFont`；`row_height(font: QFont, minimum: int=26) -> int`。
- 保留 `STYLISH_QSS`、`STYLISH_LIGHT_QSS`、`STYLISH_DARK_QSS` 为确定性的 fallback 导出；运行时样式由当前 tokens 生成。`create_light_palette()`/`create_dark_palette()` 的无参数调用继续有效。

- [x] **Step 1: 写失败测试。** `test_checked_partial_radio_have_shape_markers` 渲染同色背景并确认勾号/横线/圆点区域具有不同像素结构，而非仅检查样式字符串；`test_input_keyboard_focus_is_visible`；`test_typography_grows_rows_at_28pt`；`test_editor_content_palette_not_overridden`。

```python
body = font_for("body", 28)
assert body.pointSizeF() == 28
assert row_height(body) >= max(26, QFontMetrics(body).height() + 6)
assert font_for("control", 14).pointSizeF() == 13
assert font_for("caption", 14).pointSizeF() == 12
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_controls.py tests/test_typography.py tests/test_theme_manager.py -q`；预期新标记/字体接口失败。
- [x] **Step 3: 提取默认主题生成逻辑。** classic/light/dark 附加 QSS 留在原兼容分支；使用纯 token 替换默认主题渐变和散落色值。QSS 字号使用 pt；字体角色随基准字号调整，控件/标题 `max(10, base_size-1)`、辅助 `max(10, base_size-2)`，正文采用用户值。清理输入框和底部控件的固定最大高度。勾号 SVG 使用固定白色或对比度合格的状态前景；禁用态单独覆盖。补齐按钮、列表/表单输入焦点的可见提示。
- [x] **Step 4: 重跑 Task 3 命令。** 预期通过，无新增 Qt 样式解析警告；重复切换主题不会残留默认主题控件样式。
- [x] **Step 5: 提交。** 提交任务文件，消息 `feat(theme): unify controls typography and checked indicators`。

### Task 4: 富工具提示的可访问名称与键盘入口

**Files:** Modify `ui/rich_tooltip.py:284`、`ui/middle_toolbar.py:386`、`ui/segmented_control.py`、`ui/breadcrumb_bar.py:690`、`tests/test_rich_tooltip.py`、`tests/test_toolbars_rich_tooltip.py`、`tests/test_segmented_control.py`；Create `tests/test_theme_accessibility.py`。

**Interfaces:**
- 保留 `attach_rich_tooltip(target: QWidget, key_or_data: str|TooltipData) -> None` 与 `update_rich_tooltip(...)`；两者同步设置 accessibleName/accessibleDescription。
- `MacSegmentedControl.keyPressEvent(self, event: QKeyEvent) -> None`、`retranslate_ui(self) -> None`，使用原 `selection_changed(int)` 交付；键盘左右/Home/End 可操作且返回焦点正常。

- [x] **Step 1: 写失败测试。** `test_rich_tooltip_keeps_accessible_name_when_native_tip_cleared`、`test_retranslation_replaces_managed_accessible_name`；`test_segmented_control_keyboard_and_reduced_motion`；按钮名称不为空，不以 cm_ 开头，更新 tooltip 后名称随之更新。

```python
button = QToolButton()
attach_rich_tooltip(button, TooltipData("Copy", "Copy selected files", "F5", ""))
assert button.toolTip() == ""
assert button.accessibleName() == "Copy"
assert button.accessibleDescription() == "Copy selected files"
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_accessibility.py tests/test_rich_tooltip.py tests/test_toolbars_rich_tooltip.py tests/test_segmented_control.py -q`；预期新的可访问性断言失败。
- [x] **Step 3: 实现。** tooltip 工具维护自己生成的名称，保留调用者明确提供的独立名称；更新自己管理的名称时不保留旧语言。中央按钮无 tooltip 数据时从翻译后的命令 description 设置名称。导航控件使用正常键盘焦点和至少 28 命中区域；分段控件提供可访问标签与当前项说明，并遵守 Reduce Motion。不修改全局 Tab 的面板切换约定。
- [x] **Step 4: 重跑 Task 4 命令。** 预期全部通过，原 tooltip 单例与鼠标延时行为仍正确。
- [x] **Step 5: 提交。** 消息 `fix(a11y): name toolbar actions and expose keyboard controls`。

### Task 5: 列表状态、代理映射和数字排版

**Files:** Create `ui/file_row_style.py`、`tests/test_file_row_style.py`；Modify `ui/delegates.py:200`、`ui/file_panel.py:70`、`tests/test_stylish_table_view.py`、`tests/test_panel_focus_and_move_selection.py`。

**Interfaces:**
- frozen/slots `RowState(current: bool=False, marked: bool=False, hovered: bool=False, focused: bool=False, active_window: bool=True, drop_target: bool=False)`。
- frozen/slots `RowStyle(background: str, foreground: str, outline: str|None, show_mark: bool)`；`resolve_row_style(tokens: ThemeTokens, state: RowState) -> RowStyle`。
- delegate 使用 source index 判断标记/当前行，视觉列位置只负责边缘和名称标记布局；支持代理链，列拖动不能让左/右轮廓移错。

- [x] **Step 1: 写失败测试。** 参数化全部状态；`test_proxy_row_states_and_hover_do_not_change_selection` 用真实排序代理和反向顺序，标记源行后移动 hover，断言源标记和当前行不变；`test_painted_selected_text_matches_resolved_contrast` 检查代表性绘制结果，避免基类再次用旧 palette 覆盖。

```python
tokens = resolve_tokens(AppearanceState())
plain = resolve_row_style(tokens, RowState(current=True, focused=True))
hover = resolve_row_style(tokens, RowState(current=True, focused=True, hovered=True))
assert contrast_ratio(hover.foreground, hover.background) >= 4.5
assert hover.background == plain.background
assert resolve_row_style(tokens, RowState(marked=True)).show_mark
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_row_style.py tests/test_stylish_table_view.py tests/test_panel_focus_and_move_selection.py -q`；预期新状态接口或原 hover 对比度断言失败。
- [x] **Step 3: 实现。** 按规格状态矩阵绘制连续整行填充、批量勾号和拖放目标。将当前重复的背景选择移到纯解析器；在 delegate 中读取缓存快照，禁止 paint 时文件/系统查询。日期和大小恢复系统字体，大小右对齐；Qt 支持时使用等宽数字，否则保持系统字体。剪切只弱化图标，保留文字对比度。行高由任务 3 的度量更新。快速筛选输入持有焦点时按原面板上下文显示当前匹配行。
- [x] **Step 4: 重跑 Task 5 命令。** 预期通过；将旧「日期必须 Monospace」断言改为系统字体/对齐，保留失焦与多选行为检查。
- [x] **Step 5: 提交。** 消息 `feat(panel): unify readable current marked and hover states`。

## 批次二：图标与配置兼容

### Task 6: 单色操作图标与有界缓存

**Files:** Modify `ui/utils.py:37`、`ui/icons.py`、`pyproject.toml`；Create/extend `resources/icons/monochrome/*.svg`、`tests/test_action_icon_variants.py`。

**Interfaces:**
- 保留 `get_action_icon(command_id: str|None, icon_name: str|None=None, size: int=24) -> QIcon` 调用约定，内部按当前主题选择变体；`get_app_icon_by_name()` 分类图标继续使用原资源。
- 保留 `invalidate_icon_cache() -> None`；图标 key 包含资源路径、变体、颜色和逻辑尺寸。自定义 icon_path 仍优先由已有路径逻辑加载。

- [x] **Step 1: 写失败测试。** `test_stylish_action_icons_are_monochrome_and_sharp`，渲染代表性图标确认非透明区域只使用前景色/抗锯齿透明度，无彩底；`test_classic_and_custom_icons_keep_original_asset`；`test_missing_monochrome_asset_has_recognizable_fallback`；`test_theme_refresh_invalidates_icon_cache`。

```python
ThemeManager.instance().apply("stylish")
assert not get_action_icon("cm_Copy", "edit-copy", 22).isNull()
assert not get_action_icon("cm_FileProperties", "document-properties", 22).isNull()
assert not get_action_icon("cm_About", size=22).isNull()
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_action_icon_variants.py tests/test_toolbar_options_save.py -q`；预期单色像素检查失败。
- [x] **Step 3: 实现。** 提供现有主/中央默认动作、更多、关闭、导航符号的 SVG，复用现有图标笔画形状。保留 lucide 彩色资源并按调用场景选择；补全 `cm_Properties` 与 `cm_FileProperties` 兼容映射。缓存上限保持 128，支持 1x/2x/3x pixmap；主题变化统一清理。修订包资源声明。
- [x] **Step 4: 重跑 Task 6 命令。** 预期通过；自定义图标和未知命令 fallback 均可识别。
- [x] **Step 5: 提交。** 消息 `feat(theme): add adaptive monochrome action icons`。

### Task 7: 无损配置归一化和工具栏尺寸解析

**Files:** Create `core/toolbar_appearance.py`、`tests/test_toolbar_appearance.py`；Modify `core/config.py:521,602`、`resources/default_config.xml`、`ui/options/page_toolbar.py:195,609`、`ui/main_window.py:1605,1663,1716`、`tests/test_config.py`、`tests/test_toolbar_options_save.py`。

**Interfaces:**
- `normalize_visual_config(raw: Mapping[str, Any]) -> tuple[dict[str, Any], bool]`，返回深拷贝归一化数据及是否变化；在 defaults/type coercion 合并前调用，与 app_version 无关。
- frozen/slots `ToolbarMetrics(icon_size: int, bar_size: int, button_size: int, height: int, custom: bool)`。
- `resolve_toolbar_metrics(config: Mapping[str, Any], theme: str, *, captions: bool=False) -> ToolbarMetrics`；只读，不保存配置。

- [x] **Step 1: 写失败测试。** `test_visual_migration_raw_import_and_custom_roundtrip` 参数化旧默认、缺字段、布尔字符串、same-version XML、显式小尺寸、不熟悉的尺寸组合、带嵌套菜单和明确空 items 的自定义工具栏；`test_normalization_is_idempotent_and_does_not_mutate_input`；`test_future_visual_version_not_downgraded`；`test_migration_save_failure_keeps_original_xml`。

```python
raw = {"toolbar": {"icon_size": 38, "bar_size": 42}, "ui": {"font_size": 18}}
updated, changed = normalize_visual_config(raw)
assert changed and raw["toolbar"]["icon_size"] == 38
assert resolve_toolbar_metrics(updated, "stylish").icon_size == 22
assert resolve_toolbar_metrics(updated, "classic").icon_size == 38
assert updated["ui"]["font_size"] == 18
assert normalize_visual_config(updated)[1] is False
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_toolbar_appearance.py tests/test_config.py tests/test_toolbar_options_save.py -q`；预期新归一化/尺寸行为失败。
- [x] **Step 3: 实现。** 视觉版本 2、显式尺寸优先和 22/36 ↔ 38/42 仅显示层解析完全按规格 7。使用 Config 原有原子 write_xml 保存；失败只保留内存变更并记录诊断。`import_from()` 同样先归一化。原三个自动放大入口全部使用 resolver，设置页显示有效值、用户确实改动尺寸后设置 custom_size_set，单纯点击应用其他页面不得把默认值误标成自定义。随包 XML 加入视觉版本和新默认尺寸，移除预置 main 工具栏节点以让新安装走主题默认布局；保留 middle 节点。已保存用户文件中的 ui.toolbars 不删除或重写。
- [x] **Step 4: 重跑 Task 7 命令。** 预期全部通过；补充 `test_first_launch_template_allows_stylish_defaults` 调用真实 `_initialize_configuration()` 并验证首次启动不被随包 XML 的旧 main 定义覆盖。读取/导入后重复归一化无变化，保存失败时磁盘 XML 保持原字节。
- [x] **Step 5: 提交。** 消息 `fix(config): preserve custom toolbars across visual defaults migration`。

## 批次三：主窗口与面板精修

### Task 8: 三组默认工具栏与原生溢出

**Files:** Create `ui/toolbar_layout.py`；Modify `core/toolbar_manager.py:160`、`ui/main_window.py:1570,8486`、`ui/system_tools/status_bar_widget.py`、`tests/test_toolbar_manager.py`、`tests/test_main_window_toolbar.py`；Create `tests/test_theme_toolbar_layout.py`。

**Interfaces:**
- `ToolbarManager._load_defaults(self) -> None` 保留入口，按 Config 的当前主题选择无保存定义时的默认布局；`load()` 和 `reset_to_defaults()` 复用同一生成路径。
- `ToolbarLayoutController(QObject)`：`__init__(self, toolbar: QToolBar, status_widget: StatusBarWidget, license_widget: QWidget, parent: QObject|None=None) -> None`；`update(self) -> None`。负责辅助区紧凑状态，不执行命令。
- `StatusBarWidget.set_compact(self, compact: bool) -> None`；紧凑入口仍打开现有 status popup。

- [x] **Step 1: 写失败测试。** 默认动作顺序精确为 Refresh/RunTerm/Exchange、BriefView/ColumnsView/ThumbnailsView、Copy/Move/MkDir/FileSearch/More；`test_native_overflow_preserves_nested_actions_and_external_args` 缩窄后操作嵌套菜单并断言一次触发、原参数、enabled/checkable/checked 保留；`test_saved_toolbar_not_reordered_on_theme_switch`。

```python
cfg = Config()
cfg.set("ui", "theme", "stylish")
manager = ToolbarManager()
toolbar = manager.get_toolbar("main")
assert toolbar.items[-1].item_type == "menu"
assert toolbar.items[-1].tooltip == "More"
assert any(item.command_id == "cm_SyncDirs" for item in toolbar.items[-1].children)
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_toolbar_layout.py tests/test_toolbar_manager.py tests/test_main_window_toolbar.py tests/test_toolbar_options_save.py -q`；预期新默认布局/紧凑显示失败。
- [x] **Step 3: 实现。** 按规格 5.2 固定组序，More 子动作沿用现有命令名称/处理器；保留 classic 原默认。菜单统一构建成 QMenu.menuAction()，避免自定义菜单按钮在溢出时丢失子菜单。将 HUD/授权入口作为常规 QWidgetAction 参与布局，移除手工克隆 action 和绝对定位的溢出层，使用 QToolBar 原生扩展菜单。宽度小于 1200 时 HUD 使用紧凑入口；大于等于 1200 恢复完整 HUD，Resize/字体变化时重新度量。授权入口设可访问名称、键盘入口和轻量样式。所有工具栏动作必须有菜单入口；缺失的已有命令别名补接到原动作处理器，不改变快捷键。
- [x] **Step 4: 重跑 Task 8 命令。** 预期通过；更新仅锁定旧默认包含 Options 的测试为主题区分检查。再次保存主/中央工具栏后，用户新增按钮仍存在。
- [x] **Step 5: 提交。** 消息 `feat(toolbar): simplify default actions and use native overflow`。

### Task 9: 两行面板顶部与紧凑路径导航

**Files:** Modify `ui/file_panel.py:1540`、`ui/breadcrumb_bar.py:690,889`、`ui/middle_toolbar.py`、`tests/test_breadcrumb_bar.py`、`tests/test_middle_toolbar.py`；Create `tests/test_panel_header_layout.py`。

**Interfaces:**
- `FilePanel._apply_header_layout(self, theme: str) -> None`；`FilePanel._attach_navigation_row(self, tab: FilePanelTab) -> None`；`FilePanel._update_header_compactness(self) -> None`。
- 保留 `panel.breadcrumb_bar`、`panel.path_edit`、`panel.drive_combo`、`panel.tab_widget` 与现有导航信号，避免修改业务命令调用点。

- [x] **Step 1: 写失败测试。** `test_compact_panel_header_long_path_rtl_and_large_font` 参数化面板宽 559/560/800、中文和阿拉伯语、14/28 pt；验证当前目录可定位、导航和关闭按钮命中区域、控件几何不相交。`test_tab_switch_and_theme_switch_preserve_path_and_focus`；`test_header_keeps_uri_and_tab_position_semantics` 覆盖 vfs://、根路径、顶部/底部标签及快速预览开关。

```python
panel = FilePanel(str(tmp_path))
qtbot.addWidget(panel)
panel.resize(559, 600)
panel.show()
assert panel.breadcrumb_bar.current_path == str(tmp_path)
assert panel.btn_up.width() >= 28
assert panel.tab_widget.count() == 1
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_panel_header_layout.py tests/test_breadcrumb_bar.py tests/test_middle_toolbar.py tests/test_tab_focus.py -q`；预期新布局/命中尺寸失败。
- [x] **Step 3: 实现。** 保留 QTabWidget 管理标签，在相应 top/bottom corner widget 放置 drive_combo；每个 FilePanelTab 的现有 QVBoxLayout 预留导航行宿主。共享路径/导航行在切换标签时移动到当前页首部，不复制模型或改变 signal 源；初始化尚无 tab 时延迟 attach，关闭当前 tab 后先附着到下一个 tab 再释放旧页，避免共享行被删除。切换主题时恢复原布局。按面板 560 阈值调整导航可见性，隐藏动作在可访问的导航菜单中保留。容量控件移动至状态区，并在位置选择器描述中提供完整信息。关闭按钮使用任务 6 中性 SVG；只保留活动标签一处强调。中间分隔条/操作按钮使用共享 token。切换/重排不会触发额外 navigate_to 或改变标记。
- [x] **Step 4: 重跑 Task 9 命令。** 预期通过；默认 1200×800 文件可用高度不低于基线；上下双面板与快速预览保留导航入口。
- [x] **Step 5: 提交。** 消息 `feat(panel): align tabs and paths with adaptive compact navigation`。

### Task 10: 可翻译容量状态与未知配额

**Files:** Modify `ui/storage_meter.py`、`ui/file_panel.py:2111`、`tests/test_storage_meter.py`；Create `tests/test_storage_meter_i18n.py`。

**Interfaces:**
- 保留 `set_usage(self, used_bytes: int, total_bytes: int) -> None`、`text(self) -> str`、`percentage(self) -> int`；新增 `set_compact(self, compact: bool) -> None`、`retranslate_ui(self) -> None`、`description(self) -> str`。
- 本模块提取 `_format_capacity(size_bytes: int) -> str`，延用 GB=10**9、TB=10**12 的十进制换算；不调用文件列表内部的二进制 `_format_size()`。
- 语义：total>0 为已知总容量；total<=0 且 used>0 为仅已用量；二者<=0 为容量未知。真实满盘由 total>0 且 used>=total 表示，不能与未知混淆。

- [x] **Step 1: 写失败测试。** `test_storage_unknown_is_not_zero_free`、`test_storage_full_negative_and_large_values`、`test_storage_description_survives_compact_mode`；未知时文字为翻译后的 Capacity unavailable，满盘显示实际零可用，负数安全归零；total=0/used>0 显示已用量，不伪造总量。

```python
meter = MacStorageMeter()
meter.set_usage(0, 0)
assert meter.text() == tr("Capacity unavailable")
meter.set_usage(100_000_000_000, 100_000_000_000)
assert meter.percentage() == 100
assert meter.description() != tr("Capacity unavailable")
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_storage_meter.py tests/test_storage_meter_i18n.py -q`；预期旧 0 GB free 断言和新说明接口失败。
- [x] **Step 3: 实现。** 使用本模块的十进制容量格式化接口，GB/TB 保持一位小数。完整消息固定为 `"{free} free of {total}"`、`"{used} used"`、`"{free} available"`、`"Capacity unavailable"`。危险容量同时有文字/可访问说明；语言订阅使用现有 `i18n.on_language_changed(callback: Callable[[str],None]) -> Callable[[],None]`，适配为调用无参数 retranslate_ui，销毁时取消，不重复订阅。刷新主题不查询磁盘。
- [x] **Step 4: 重跑 Task 10 命令。** 预期通过；语言目录完成前使用隔离的翻译替身验证占位符与整句翻译，真实 `.mo` 切换在任务 12 验收。
- [x] **Step 5: 提交。** 消息 `fix(storage): distinguish unknown capacity and localize summaries`。

## 批次四：对话框、本地化和验收

### Task 11: 偏好设置、底部区域与常用对话框

**Files:** Modify `ui/options/options_dialog.py`、`ui/options/page_general.py`、`ui/options/base_page.py`、`ui/main_window.py:690`、`ui/copy_dialog.py`、`ui/search_dlg.py`、`ui/network_connection_dialog.py`、`ui/properties_dlg.py`；Create `tests/test_theme_dialog_layout.py`；Modify `tests/test_page_general_layout.py`、`tests/test_dialog_focus.py`、`tests/test_fkeys_rich_tooltip.py`。

**Interfaces:**
- `ui/typography.py` 新增 `configure_form(layout: QFormLayout) -> None`，统一 12/16 间距与 label/field 对齐；`BaseOptionsPage.apply_visual_metrics(self) -> None`。
- `MainWindow._apply_footer_metrics(self) -> None`，字号/主题变化调用；保留 SemanticCommandEdit 的现有补全、Escape 和执行信号。

- [x] **Step 1: 写失败测试。** `test_preferences_form_width_and_data_pages` 断言表单宽度上限 720、热键表可使用剩余宽度；`test_28pt_dialog_and_footer_do_not_clip`；`test_command_line_tab_completion_and_keyboard_exit`；`test_shared_style_preserves_cancel_and_conflict_controls`。

```python
cfg = Config()
cfg.set("ui", "font_size", 28)
window = MainWindow()
qtbot.addWidget(window)
window.show()
assert window.cmd_edit.height() >= window.cmd_edit.fontMetrics().height()
assert all(button.height() >= 28 for *_, button in window._fkey_buttons)
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_dialog_layout.py tests/test_page_general_layout.py tests/test_dialog_focus.py tests/test_fkeys_rich_tooltip.py tests/test_copy_dialog.py tests/test_search_dlg.py tests/test_properties.py -q`；预期放大布局/表单宽度断言失败。
- [x] **Step 3: 实现。** 普通设置页内容最大宽 720，数据表页不限制；统一现有 QFormLayout 间距，逐项清理硬编码浅色局部样式。GeneralPage 字号范围与主窗口增减字号命令统一为现有主窗口范围 8–32，支持 28 pt；原设置页的 24 上限同步提高到 32。底部功能键基准高 28，按字体增长；命令路径省略但保留完整说明。沿用 shell Tab 补全，提供 Shift+Tab 退出输入区域；不覆盖全局 Ctrl/Command 快捷键。删除确认和覆盖冲突动作继续调用原处理器；公共控件样式不覆盖查看器/编辑器的内容 palette。
- [x] **Step 4: 重跑 Task 11 命令。** 预期通过；逐个打开常用对话框检查默认/取消、字段标签、焦点和长文本。不为外观修改文件操作结果与取消逻辑。
- [x] **Step 5: 提交。** 消息 `feat(ui): refine preferences dialogs and scalable footer controls`。

### Task 12: 完整目录翻译与实时语言切换

**Files:** Modify `locale/atbcmder.pot`、所有 `locale/*/LC_MESSAGES/atbcmder.po` 及其 `.mo`；Modify `tests/test_tooltip_i18n.py`、`tests/test_i18n_all_languages.py`；Create `tests/test_theme_i18n.py`。

**Interfaces:** 复用 `i18n.tr()`、`change_language(language)`、`retranslate_all()` 和已实现的各组件 `retranslate_ui()`；不新增翻译框架。执行本任务前读取项目 `atb-python-i18n` 技能。

- [x] **Step 1: 写失败测试。** `test_live_retranslation_updates_accessibility_and_capacity` 切换 en→zh_CN→zh_TW→ar，检查活动窗口中的按钮、More、路径操作和容量描述；`test_theme_messages_present_in_every_catalog` 检查全部现有语言条目和占位符集合。英文名称只要求正确源串，非英文译文按目录校对。

```python
window = MainWindow()
qtbot.addWidget(window)
meter = window.left_panel.storage_meter
meter.set_usage(0, 0)
change_language("zh_CN")
retranslate_all()
copy_action = next(a for a in window.main_toolbar.actions()
                   if a.property("command_id") == "cm_Copy")
copy_button = window.main_toolbar.widgetForAction(copy_action)
assert copy_button.accessibleName() == get_tooltip_data("cm_Copy").title
assert meter.text() == tr("Capacity unavailable")
assert tr("Capacity unavailable") == "无法获取容量"
```

- [x] **Step 2: 运行。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_i18n.py tests/test_storage_meter_i18n.py tests/test_tooltip_i18n.py -q`；预期新消息目录缺失或实时切换失败。
- [x] **Step 3: 更新目录与重译钩子。** 复用已有动作译文，新增容量句子的 zh_CN 使用「可用 {free}，共 {total}」「已用 {used}」「可用 {free}」「无法获取容量」。为全部现有语言提供完整句子和正确占位符，检查 RTL 标点与数字。避免修改与本任务无关的旧译文。工具提示名称由对应命令原有译文取得，不增加重复同义条目。
- [x] **Step 4: 编译并验证。** `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.compile_mo --locale-dir src/atbcmder/locale --domain atbcmder`；预期为每个现有目录生成 `.mo` 且退出 0。再运行 `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_i18n.py tests/test_i18n_all_languages.py tests/test_tooltip_i18n.py tests/test_storage_meter_i18n.py tests/test_dialogs_i18n.py -q`，预期通过。
- [x] **Step 5: 提交。** 消息 `feat(i18n): translate refined theme controls and capacity states`。

### Task 13: 集成回归、可复现截图与资源验收

**Files:** Create `scripts/capture_theme_review.py`、`tests/test_theme_integration.py`、`tests/test_theme_package_resources.py`、`docs/reviews/2026-10-20-default-theme-refinement.md`；必要时仅修正前述任务受影响文件。

**Interfaces:**
- `scripts.capture_theme_review.main(argv: list[str]|None=None) -> int`，CLI 参数 `--output-dir`、`--width`、`--height`、`--font-size`、`--language`；在导入 Config 前设置临时 ATBCMDER_CONFIG_PATH。使用临时演示目录和真实 Qt 控件，不覆盖用户设置。
- 审核报告记录基线提交、运行环境、真实运行结果、截图参数和已知限制，不把计划勾选视为测试通过。

- [x] **Step 1: 写集成失败测试。** `test_theme_refresh_preserves_panel_context_without_scan`：记录路径、标记、当前行、滚动位置，替身监控 navigate_to/目录扫描，切换外观后计数为零且上下文不变。`test_all_builtin_actions_have_menu_entry` 递归遍历 More/菜单；`test_packaged_svg_and_mo_are_available` 使用 importlib.resources 验证每项新资源非空可解析。对新的行为先确认失败，已被前序任务满足的集成覆盖作为绿基线记录，不人为破坏实现。
- [x] **Step 2: 运行集成用例。** `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_integration.py tests/test_theme_package_resources.py -q`；预期在修正集成遗漏后全部通过。
- [x] **Step 3: 实现截图入口并捕获对照。** 参照现有 `scripts/capture_help_screenshots.py` 的临时配置和 settle 方法。用 git archive 将基线 `e8224d1e` 导出到工作区外的临时目录，将本任务的捕获脚本复制到该导出的 scripts 目录，在其根目录以旧源码运行；完成分支使用相同演示内容和脚本，不切换当前工作树。至少捕获 1200×800 的主窗口、当前行+标记、偏好设置，另捕获 1000×700、28 pt 长中文。各图写明 light/dark、字体和窗口尺寸；实际浅色/深色及系统偏好实机检查通过 CUA 或正常应用操作完成，不用伪造系统快照替代实机验证。操作系统全局偏好如需变更，按当前工具权限规则处理。
- [x] **Step 4: 完成相关回归与打包检查。** 按下面命令分组运行；失败必须定位到新回归或基线已存在问题，不套用 AGENTS 中过时的固定失败数量。构建 wheel 后检查新 SVG 和全部 `.mo`，再按规格 9 的人工矩阵记录通过/失败/无法覆盖项。

```bash
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_tokens.py tests/test_appearance.py tests/test_theme_manager.py tests/test_theme_controls.py tests/test_typography.py tests/test_theme_accessibility.py tests/test_file_row_style.py tests/test_stylish_table_view.py tests/test_panel_focus_and_move_selection.py tests/test_action_icon_variants.py -q
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_toolbar_appearance.py tests/test_toolbar_manager.py tests/test_main_window_toolbar.py tests/test_toolbar_options_save.py tests/test_theme_toolbar_layout.py tests/test_panel_header_layout.py tests/test_breadcrumb_bar.py tests/test_middle_toolbar.py tests/test_tab_focus.py -q
PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_storage_meter.py tests/test_storage_meter_i18n.py tests/test_theme_dialog_layout.py tests/test_theme_i18n.py tests/test_theme_integration.py tests/test_theme_package_resources.py -q
conda run -n ATBCmder python -m pip wheel --no-deps --no-build-isolation --wheel-dir /tmp/atbcmder-theme-wheel .
git diff --check
```

构建产物留在工作区外。wheel 内容验证使用 zipfile 检查 `atbcmder/resources/icons/monochrome/` 全部被引用 SVG 和所有现有 `.mo` 的条目；缺一即失败。相关测试通过后，只因新增修改、失败或明确担忧扩大回归范围。

- [x] **Step 5: 整理交付并提交。** 记录人工矩阵、截图位置和命令结果，提交 `test(ui): verify refined theme flows and packaged resources`。根据用户选择的执行方式完成独立审查；审查覆盖规格一致性、现有行为与配置兼容。修复有证据的发现后仅重跑受影响检查，最后报告分支、提交、证据和限制；不自动合并或发布。

## 计划自审与执行交接

| 规格内容 | 对应任务 |
| --- | --- |
| 颜色/对比度、动态系统偏好 | 1、2、3 |
| 勾选状态、可访问名称、键盘焦点 | 3、4、5 |
| 字号、行高、数字排版、200% 内容 | 3、5、9、11 |
| 图标、跨主题隔离、缓存和包资源 | 6、13 |
| 默认布局、尺寸兼容、导入/新装/保存 | 7、8 |
| 路径、标签、两种面板排列、紧凑窗口 | 9、13 |
| 容量未知、短文本和说明 | 10、12 |
| 偏好设置、常用对话框、命令行与 F 键 | 11、13 |
| 全部目录与实时重译 | 12 |
| 原 Pascal 状态语义、VFS、冲突与取消、性能基线 | 5、9、11、13 |

- 文档所有新接口均有生产任务，消费者使用同名同类型；没有把新增接口描述为现有 API。
- Review Focus 的五类输入均有归属测试；前序结构调整不会用逐字 QSS 比较掩盖行为回归。
- 路径重排沿用 QTabWidget 管理结构，未引入第二套标签/选择模型；两个旧大文件只做目标范围的集成。
- Config 视觉归一化在 raw 字典上执行，覆盖读取与导入；包模板、Python 默认值和恢复默认值三条来源都已纳入。
- 执行进度与实际验证结果见 docs/reviews/2026-10-20-default-theme-refinement.md。

建议执行方式：Native，由当前会话逐项实现并在最后进行独立审查。这 13 个任务共享颜色快照、配置和控件接口，连续实施能减少接口交接成本；最终审查重点关注跨主题与用户配置兼容。

用户审阅本计划并确认执行方式后，读取对应执行技能并开始任务 1。
