# Design: Path Bar "Enter Full Path and Go" Button (路径栏输入完整路径并跳转按钮)

**Date:** 2026-11-22  
**Size:** Small change (小改动)  
**Status:** Draft — awaiting approval  

---

## Intent & Why

用户在终端、Finder、IDE 或聊天工具中复制了一个很长且复杂的路径后，希望像 Total Commander (TC) 的可编辑路径栏一样，在 ATBCmder 左/右任意一侧面板中直接粘贴路径并按回车立即跳转，同时在日常浏览时继续保留默认的面包屑导航体验。

目前 `MacBreadcrumbBar` 内部其实已经实现了内联文本编辑模式（`BreadcrumbLineEdit`），但只能通过双击面包屑空白区域触发——入口隐蔽，而且当路径较长时几乎没有可双击的空白区域；同时 `MainWindow.cmd_EditPath()` 仍指向一个默认隐藏的旧 `path_edit` 控件。因此需要在两侧面板路径栏显式添加一个与现有导航按钮风格一致的“输入完整路径并跳转”按钮，并将路径清洗、异步校验及错误保留反馈完整打通。

---

## Goals

- 在左右两侧面板的“返回上级目录（`btn_up`）”按钮**紧邻左侧**新增一个风格一致的按钮 `btn_edit_path`（与现有 `28×28` 无边框 `QToolButton` + 单色矢量图标一致，适配 `stylish`、`classic`、深/浅色全主题）。
- 点击 `btn_edit_path` 后，将该侧面板的 `MacBreadcrumbBar` 切换为内联文本输入框模式，默认填入当前路径并全选文本，方便按 `⌘V` 一键粘贴覆盖。
- 按回车提交时自动清洗输入（去除首尾空白及成对的最外层引号 `"..."` / `'...'`、展开 `~` / `$VAR` / `%VAR%`、解析相对本地路径，并保持 `vfs://` 路径原样）再执行跳转；若目标为已存在的本地文件，则自动跳转到其父目录并选中定位到该文件（`model.request_focus(basename)`）。
- **错误处理（采用方案 A）**：若输入的路径不存在或加载失败，保持输入框开启并显示红色错误边框，同时在面板状态栏展示非阻塞错误提示，保留用户输入以便直接修改后重试；用户重新编辑内容时清除错误边框。
- 按 `Esc`、点击输入框外部或再次点击 `btn_edit_path`，取消编辑模式并恢复面包屑视图（需消除失焦事件与按钮点击之间的竞态，避免关闭后又立即重新打开）。
- 在 `stylish` 主题窄面板（`width < 560px`）收窄时，`btn_edit_path` 与 `btn_up` 一起保持常驻可见，不折叠进“更多”菜单。
- 注册 `cm_EditPath` 命令（默认快捷键 `Ctrl+Shift+G` / macOS 下 `⌘⇧G`），并将 `MainWindow.cmd_EditPath()` 统一指向当前活动面板的该编辑模式。
- 完整的国际化支持（`tr()`/`safe_tr()`、`retranslate_ui()`、`tooltip_registry` 及 `scripts.sync_catalogs` 同步）。

## Non-Goals

- 不在路径输入框内新增路径自动补全下拉列表（该能力归属于独立任务 Task 18）。
- 不移除或替换默认面包屑导航栏，也不对外暴露早已隐藏的旧控件 `FilePanel.path_edit`。
- 不在工具栏编辑器中开放该面板内嵌导航按钮的自定义排序。

## Anti-Goals

- **严禁取消隐藏 `FilePanel.path_edit`**：现有测试（如 `tests/test_breadcrumb_bar.py`）明确断言全主题下 `panel.path_edit.isHidden()` 为真。
- **严禁在 GUI 主线程同步调用文件系统 `stat`/`isdir`**：防止挂载盘或慢速网络路径导致界面卡顿。
- **严禁在跳转失败时丢弃用户输入**：必须保留已粘贴/修改的文本以便修正。

## Constraints

- 需同时兼容 `stylish` 主题（按钮位于 `_navigation_row` 中 `breadcrumb_bar` 右侧、支持 `< 560px` 紧凑模式）以及非 `stylish` 主题（按钮位于上方 `drive_layout` 中、在 `breadcrumb_bar` 之上）。
- 必须保持以下现有测试约束不退化：`tests/test_breadcrumb_bar.py`、`tests/test_panel_header_layout.py`、`tests/test_navigation_commands.py`（包括 `path_edit` 保持隐藏且 `focusPolicy != NoFocus`、`btn_up.width() >= 28`、`breadcrumb_bar` 可见）。
- 严格遵循 ATBCmder 国际化与双平台快捷键提示规范（`tr()`、`retranslate_ui()`、`scripts.sync_catalogs`、`enhance_tooltip_with_dual_shortcuts`）。

---

## Approaches Considered

### Approach 1 — 按钮放入 `FilePanel` 导航按钮组 + 复用 `MacBreadcrumbBar` 编辑态（已选定）

- **方案描述**：将 `btn_edit_path` 作为首个按钮加入 `FilePanel` 的导航按钮组（紧靠 `btn_up` 左侧）；`MacBreadcrumbBar` 保持纯视图职责（负责面包屑 ↔ `BreadcrumbLineEdit` 切换与红色错误边框样式），按回车时发出 `path_submitted(str)` 信号；由 `FilePanel` 负责路径清洗、文件路径父目录解析、后台异步校验/跳转以及失败时的状态栏提示与错误态反馈。
- **权衡**：需要妥善协调 `BreadcrumbLineEdit` 与 `btn_edit_path` 的焦点/点击联动；换来的是全主题下按钮均严格位于 `btn_up` 左侧、自动复用紧凑模式/主题刷新/i18n 生命周期，以及清晰的视图与控制逻辑分离。

### Approach 2 — 将按钮直接内嵌到 `MacBreadcrumbBar` 内部右侧（已拒绝）

- **方案描述**：将 `btn_edit_path` 直接放在 `MacBreadcrumbBar` 的水平布局最右侧。
- **拒绝原因**：虽然开关与焦点联动更自包含，但在非 `stylish` 主题中 `btn_up` 位于上一行的驱动器栏，会导致按钮脱离 `btn_up` 左侧，同时重复一套按钮样式与 i18n 管理逻辑，并且会固定占用面包屑栏内部 `28px` 宽度。

*(注：启用隐藏的旧 `FilePanel.path_edit` 方案在一开始即已排除，因其与 `MacBreadcrumbBar` 编辑态冲突、不在 `_navigation_row` 中，且会破坏现有主题测试断言。)*

**Chosen: Approach 1.**

---

## Decided Design Details

### 交互形态草图

```text
默认（面包屑模式）：
  /  ›  Users  ›  brainzhang  ›  Downloads  ›     [✎]  ^  🏠  /  ⭐  🕒  =

点击 [✎] 后（输入框模式）：
  [ /Users/brainzhang/Downloads                ]  [✎]  ^  🏠  /  ⭐  🕒  =
    ↑ 填入当前路径并全选，⌘V 直接粘贴覆盖，回车跳转

路径无效 / 加载失败时（方案 A）：
  [ /Users/brainzhang/wrong-path               ]  [✎]  ^  🏠  /  ⭐  🕒  =
    ↑ 红色边框高亮保留输入，状态栏提示错误；编辑输入即清除红框，Esc 或点外部取消
```

### 各模块设计决策

1. **图标与按钮 (`src/atbcmder/ui/icons.py`, `src/atbcmder/ui/file_panel.py`)**：
   - 在 `get_symbol_icon()` 中新增 `"edit_path"` 单色矢量编辑/铅笔图标（`size=32`），随主题色自动适配。
   - 在 `FilePanel` 中创建 `self.btn_edit_path = QToolButton(self)`，图标尺寸 `18×18`、按钮固定 `28×28`、`autoRaise=True`、`PointingHandCursor`、`StrongFocus`，置于 `self.btn_up` 之前。

2. **跨主题布局、紧凑模式与菜单/i18n (`src/atbcmder/ui/file_panel.py`)**：
   - 将 `buttons` 元组更新为 `(self.btn_edit_path, self.btn_up, self.btn_home, self.btn_root, self.btn_hotlist, self.btn_history, self.btn_equal)`，使 `stylish`（`_navigation_row`）与非 `stylish`（`drive_layout`）主题中该按钮均紧贴在 `btn_up` 左侧。
   - 在 `_update_header_compactness()` 中，`width < 560` 时仅折叠 `(btn_home, btn_root, btn_hotlist, btn_history, btn_equal)`，`btn_edit_path` 与 `btn_up` 保持可见。
   - 在 `retranslate_ui()` 与 `_navigation_menu` 中接入 `cm_EditPath` 的 `tooltip_registry` 文本与双平台快捷键提示，并在 `_update_theme_style()` 中刷新 `"edit_path"` 图标。

3. **编辑态切换与焦点联动 (`src/atbcmder/ui/breadcrumb_bar.py`, `src/atbcmder/ui/file_panel.py`)**：
   - 点击 `btn_edit_path` 调用 `FilePanel.toggle_edit_path()`（`start_edit_path()` / `cancel_edit_path()`）。
   - 协调 `BreadcrumbLineEdit.focusOutEvent` 与 `btn_edit_path`（例如在 `BreadcrumbLineEdit` 上绑定 toggle buddy 引用或按压跟踪），确保编辑态下再次点击 `btn_edit_path` 时直接退出编辑模式，而不会因先失焦退出又立即触发按钮点击而重新打开。
   - 按 `Esc` 取消编辑模式并将焦点交还给当前面板文件列表视图；双击面包屑空白区（`double_clicked`）沿用完全相同的编辑态入口与提交流程。

4. **路径清洗、文件定位与异步校验（方案 A）(`src/atbcmder/ui/breadcrumb_bar.py`, `src/atbcmder/ui/file_panel.py`)**：
   - 按回车时 `MacBreadcrumbBar` 发出 `path_submitted(raw_text)`，**不提前退出编辑模式**；输入框文本变化（`textEdited`）自动清除红色错误态。
   - `FilePanel` 对 `raw_text` 执行清洗：去除首尾空白、剥离一对匹配的最外层单/双引号、通过 `expand_path()` 展开 `~` / `$VAR` / `%VAR%`、对非 `vfs://` 的相对本地路径基于当前目录解析为规范路径。若清洗后为空或与当前目录一致，则直接退出编辑模式。
   - 本地路径分类校验放到后台工作线程执行，不阻塞 GUI 主线程：
     - 目标是已存在目录：调用 `navigate_to(target)`。
     - 目标是已存在本地文件：通过 `model.request_focus(basename)` 预约焦点并跳转到父目录（若已在父目录则直接聚焦该文件并退出编辑模式）。
     - 目标不存在、非有效目录或触发 `load_error`（且仍处于本次提交的待确认编辑态）：保持 `MacBreadcrumbBar` 编辑模式开启，在 `_line_edit` 上显示红色错误边框，并在面板状态栏展示错误信息（已处理 macOS 沙盒权限弹窗场景，不误拦截）。
   - 若标签页处于锁定模式（如 `LOCK_DIRS_IN_NEW_TAB`）并将跳转重定向至新标签页，原标签页的面包屑栏需正常退出编辑模式。

5. **命令与快捷键注册 (`src/atbcmder/core/commands/panel_commands.py`, `src/atbcmder/ui/tooltip_registry.py`, `src/atbcmder/ui/main_window*.py`)**：
   - 在 `panel_commands.py` 注册 `cm_EditPath`（默认快捷键 `Ctrl+Shift+G`，在 macOS 格式化后展示为 `⌘⇧G`）。
   - 在 `tooltip_registry.py` 中补充 `cm_EditPath` 标题、说明与快捷键信息。
   - 更新 `MainWindow.cmd_EditPath()` 调用当前活动面板的 `start_edit_path()`（在无面包屑栏的测试替身对象上保留安全兜底），并在 `MainWindow` 中绑定 `cm_EditPath` 命令动作。

6. **主题样式刷新 (`src/atbcmder/ui/breadcrumb_bar.py`)**：
   - 更新 `MacBreadcrumbBar._on_theme_changed()`，在切换 Light / Dark / Stylish 主题时同步刷新 `_line_edit` 的正常态与红色错误边框样式。

---

## What's Left to the Builder

- `src/atbcmder/ui/icons.py` 中 `"edit_path"` 图标的具体 `QPainter` 矢量路径笔画细节。
- 路径清洗与本地目标后台异步分类（目录 / 文件 / 不存在）的辅助函数/Worker 拆分实现。
- `BreadcrumbLineEdit` 与 `btn_edit_path` 之间 toggle buddy 焦点防抖/防重入的具体实现，以及各主题下错误红框 QSS 样式细节。
- 完整的单元测试与 QtBot 集成测试，覆盖：按钮位于 `btn_up` 左侧、全主题布局、窄屏（`< 560px`）可见性、再次点击按钮退出无重开竞态、外层引号与变量展开、输入文件路径自动跳父目录并聚焦文件、方案 A 错误保留与红框清除、`Esc`/失焦退出、`cm_EditPath` 命令触发，以及 `scripts.sync_catalogs` 国际化目录同步。
