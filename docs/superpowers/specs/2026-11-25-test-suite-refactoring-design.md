# ATBCmder 测试套件重构与完善设计方案

- **日期**: 2026-11-25
- **范围**: `tests/` 全量测试资产（498 个 `.py` 文件、5 个 `.go` 测试文件、5,060 个已收集 pytest 用例、103,215 行测试代码）以及 `src/atbsys-bridge/`、`pyproject.toml`、`AGENTS.md`、CI 门禁的配套改造
- **目标**: 消除 `tests/codereview/` 历史包袱、建立按功能域划分的目录结构、清理废弃与重复测试、补齐零覆盖模块与边界深度，并完善测试基础设施与长效防回归门禁。

---

## 一、现状审计基线

对当前 `tests/` 目录与 `src/atbcmder/`（313 个源码 `.py` 文件）进行静态 AST 与结构审计，核心基线指标如下：

| 审计维度 | 当前基线数据 | 主要问题表现 |
|---|---|---|
| 测试文件规模 | **498** 个 `.py` 文件（492 个 `test_*.py`、2 个 `__init__.py`、2 个 `conftest.py`、2 个 `tests/tmp/` 调试脚本）+ **5** 个 `.go` 测试文件 | 测试文件数量超过源码文件（313 个），导航与维护成本极高 |
| 测试用例数量 | `pytest --collect-only` 收集 **5,060** 个测试项（含 `4,345` 个 `def test_*`），共 **103,215** 行 | 用例总量大，但存在批次回顾文件与重复断言堆积 |
| 目录扁平化 | `tests/` 根目录直接平铺 **391** 个 `.py` 文件；`tests/ui/` 仅有 6 个文件（半迁移遗留） | 根目录单层近四百个文件，按模块检索与局部执行极不直观 |
| `tests/codereview/` 积压 | **53** 个时间戳/Issue 子目录，含 **98** 个 `test_*.py`、**1** 个 `conftest.py`、**5** 个 `.go` 测试 | 按审查批次和日期切片存放，同一模块测试被拆散在十余个子目录中 |
| 批次/Issue 杂糅命名 | `test_batch*.py` **28** 个（**16,273** 行）、`test_issue*.py` **18** 个、`test_p0/p1_*.py` **3** 个、`test_category*_fixes.py` 等 | 按修复历史时间线而非被测功能归档，导致跨模块大杂烩与命名碰撞 |
| 路径深度脆弱性 | **41** 个测试文件使用 `Path(__file__).resolve().parents[...]` 或 `dirname(__file__)` 计算仓库路径 | 目录迁移时 `parents[1]` / `parents[3]` 必然断裂 |
| 文件名与函数名碰撞 | **7** 组跨目录重名文件（如 `tests/test_search_dlg.py` 与 `tests/ui/test_search_dlg.py`、`test_category1..4_fixes.py` 两份）；**20** 个跨文件同名 `test_*` 函数 | 同名文件降低可读性并增加重构误删/收集冲突风险；部分回归用例在两处重复出现 |
| 测试间耦合 | **3** 处跨测试文件直接导入（`tests.test_network_transfer`、`tests.test_network_transfer_safety`、`tests.conftest`） | 移动测试文件会直接引发 `ImportError` |
| 零覆盖源码模块 | **22** 个 `>= 30` 行的源码 `.py` 模块没有任何测试文件直接导入（合计 4,300+ 行） | `main_window_*` 拆分模块、`core/commands/*`、`base_transfer_worker.py`、`zip_fs.py` 等缺少直接单测 |
| 基础设施与反模式 | `tests/conftest.py` 高达 **646** 行且含 8 个 `autouse=True` fixture；**91** 个文件直接 `.read_text()` 检查源码；**45** 个文件重复局部 mock `QMessageBox`；**25** 个文件手写 `qapp`/`QApplication`；**9** 个文件重定义 `_isolate_config`；**5** 个仍使用 `unittest.TestCase`；**14** 个文件含 **19** 处 `time.sleep()`；**37** 个文件含 **85** 处 `skip/skipif/xfail` | 纯单元测试被强行加载 Qt 清理开销；脆弱的文本匹配与 `sleep` 降低稳定性；`ruff check src` 未覆盖 `tests/` |
| 遗留垃圾目录 | 存在未跟踪调试脚本 `tests/tmp/`（`debug_cm.py`、`debug_flow.py`）、运行时污染目录 `tests/.test_config/`、空目录 `src/atbcmder/tests/` | 临时调试脚本与运行时配置残留在测试树中 |

> [!CAUTION]
> **安全与卫生提醒**：未跟踪的 `tests/tmp/debug_flow.py` 中包含本地调试用的明文地址与口令样本。重构过程中应直接清理 `tests/tmp/` 目录，并严禁将任何调试脚本中的局部环境配置写入版本库、设计文档或 Issue。

---

## 二、模块一：归并并删除 `tests/codereview/`

### 1.1 将 Go 桥接回归测试回归 `src/atbsys-bridge/`
目前 `tests/codereview/` 下存在 5 个 `.go` 测试文件，其中 3 组通过 Python 子进程调用 `go test -overlay` 执行，不仅路径耦合深，而且重复了 CI 已有的 Go 测试步骤（`.github/workflows/test.yml` 已直接执行 `(cd src/atbsys-bridge && go test -v ./...)`）：

| 原路径 | 目标路径 | 配套 Python 包装文件处置 |
|---|---|---|
| `tests/codereview/20261024_133805/status_regression_test.go` | `src/atbsys-bridge/cmd/status/status_regression_test.go` | 删除 `test_status_regressions.py`（直接由 `go test ./...` 执行） |
| `tests/codereview/20261024_133805/safety_review_regression_test.go` | `src/atbsys-bridge/internal/safety/safety_review_regression_test.go` | 删除 `test_uninstall_review_regressions.py` 中的 overlay 包装 |
| `tests/codereview/20261024_133805/safety_boundary_review_test.go` | `src/atbsys-bridge/internal/safety/safety_boundary_review_test.go` | 同上 |
| `tests/codereview/20261024_133805/uninstall_review_regression_test.go` | `src/atbsys-bridge/cmd/uninstall/uninstall_review_regression_test.go` | 同上 |
| `tests/codereview/20261025_app_cleaning/app_review_test.go` | `src/atbsys-bridge/cmd/clean/app_review_test.go` | 删除 `test_go_app_review.py` |

> 若迁移时发现目标 Go 测试存在与 `src/atbsys-bridge/` 现有 `*_test.go` 同包符号冲突（例如辅助函数重名），统一以 `review_` / `regression_` 前缀规范命名并验证 `go test -v ./...` 全绿。

### 1.2 提升共享 `bridge_binary` Fixture
- 将 `tests/codereview/20261024_133805/conftest.py` 中的 session-scoped `bridge_binary` fixture 迁移至 `tests/system_tools/conftest.py`，内部改用 `tests/_paths.py` 提供的 `REPO_ROOT`，彻底消除 `parents[3]` 路径硬编码。

### 1.3 98 个 Python 审查测试的归并策略
将 `tests/codereview/` 下 53 个子目录中的 98 个 `test_*.py` 按“**单域直迁、跨域拆分、保留溯源注释**”三原则合并入普通测试目录：

1. **单域专测直接迁入对应功能目录**（示例）：
   - `20261018_135550`、`20261018_194648`、`20261018_203335`、`20261113_issue204/test_markdown_size_cap.py`、`test_sqlite_lazy_counts.py`、`20261114_issue232/test_issue232_save_integrity.py` → 迁入 `tests/viewer/` 并与现有文本/表格/SQLite/图像/编辑器测试合并。
   - `20261019_072041/test_memory_*.py`、`20261105_120000/test_stream_move_safety.py`、`20261106_110000`–`20261106_130000`、`20261107_000000`、`20261107_010000`、`20261113_issue198..200`、`20261113_issue202/test_issue202_cancellable_delete.py`、`20261113_issue207/*`、`20261114_issue228/*` → 迁入 `tests/core/`。
   - `20261022_131244/test_category1_safety_fixes.py`、`test_category2_worker_lifecycle.py` → 迁入 `tests/search/` 并与 `test_sync_dirs*.py` 整合。
   - `20261024_133805`（`test_analyze_safety.py`、`test_clean_safety.py`、`test_uninstall_safety.py`、`test_bridge_results.py` 等）、`20261025_app_cleaning/test_app_cleaning.py`、`20261113_issue202/test_issue202_disk_analyze_trash.py` → 迁入 `tests/system_tools/`。
   - `20261025_packaging/*`、`20261106_160000/test_upgrade_hardening.py`、`20261113_issue205/*` → 迁入 `tests/packaging/`。
   - `20261106_170000..190000`、`20261107_020000`、`20261113_230000`、`20261114_issue227`、`20261114_issue229` → 迁入 `tests/vfs/`。
   - `20261107_030000/test_i18n_gaps.py`、`20261113_issue206/*` → 迁入 `tests/i18n/`。
   - `20261114_120000/test_issue231_*.py` → 按具体组件分别归入 `tests/archive/`、`tests/search/`、`tests/panels/`。
2. **跨域大杂烩审查文件按被测对象拆散**：
   - `20261007_115000/test_category1..4_fixes.py`、`20261031_182000/test_category1..4_fixes.py`、`20261031_182000/test_audit_fixes_round2.py`、`20261023_195900/test_post_2_3_9_review_fixes.py`、`20261106_issue129/test_command_registry_misc.py`、`20261107_issue163/test_issue163_hang_and_cancel.py`、`20261113_issue201/test_issue201_small_fixes.py`、`20261114_issue234/test_issue234_robustness.py`、`20261123_review/test_p0_*` & `test_p1_*`：逐条拆分至对应的功能域测试文件中，原 Issue/Audit 编号保留在测试函数 docstring 或模块注释中（不出现在文件命名中）。
3. **彻底移除 `tests/codereview/`**，并同步更新 `AGENTS.md` 中的测试目录说明与数量基线。

---

## 三、模块二：按功能领域重构 `tests/` 目录结构

### 2.1 前置解耦：路径解析与测试助手抽离（先于移动文件）
在移动任何一个文件之前，先消除路径深度耦合与测试间互相 import：

1. **引入 `tests/_paths.py`**：
   ```python
   from pathlib import Path

   TESTS_ROOT = Path(__file__).resolve().parent
   REPO_ROOT = TESTS_ROOT.parent
   SRC_ROOT = REPO_ROOT / "src"
   ATBCMDER_ROOT = SRC_ROOT / "atbcmder"
   LOCALE_DIR = ATBCMDER_ROOT / "locale"
   SCRIPTS_DIR = REPO_ROOT / "scripts"
   BRIDGE_DIR = SRC_ROOT / "atbsys-bridge"
   ```
   将全部 **41** 个文件中的 `Path(__file__).resolve().parents[...]` / `dirname(__file__)` 统一替换为 `from tests._paths import REPO_ROOT, ...`。此后任何测试文件在 `tests/` 子目录间自由迁移都不会失效。
2. **抽离跨测试辅助模块**：
   - `tests/test_network_transfer_safety.py` 与 `tests/codereview/20261113_230000/test_transfer_rename_answers.py` 存在 `from tests.test_network_transfer ...` / `tests.test_network_transfer_safety` 跨文件导入；将其公共 fake/stub 类抽离到 `tests/vfs/_helpers.py`。
   - `tests/test_conftest_config_backup.py` 对 `tests.conftest` 的测试迁入 `tests/core/test_test_isolation.py`（或保留在 `tests/config/`）。
3. **清理无效与污染路径**：
   - 删除空目录 `src/atbcmder/tests/`。
   - 清理未跟踪的 `tests/tmp/` 调试脚本。
   - 改造 `scripts/ATBCmder_test.sh`，使其将运行时测试配置写入系统临时目录（`mktemp -d`）或仓库根 `.pytest_cache/` 之外的独立临时目录，不再在 `tests/.test_config/` 下生成运行态文件。

### 2.2 目标 13 大功能测试域布局
彻底消除根目录扁平堆积与半迁移的 `tests/ui/`，确保 `tests/` 根目录**零 `test_*.py` 文件**（仅保留 `conftest.py`、`_paths.py`、`README.md`、`.gitignore`）：

```text
tests/
├── __init__.py
├── _paths.py                 # 统一仓库/源码/locale/scripts 路径常量
├── conftest.py               # 精简后的全局隔离与按需 Qt fixture
├── README.md                 # 测试分层、标记规范与编写指南
├── core/                     # 文件模型、本地 IO 引擎、复制/移动/删除/回收站、目录监控、线程与内存回收、脚本/CLI/日志
├── config/                   # Config XML、迁移、快捷键、Hotlist、Toolbar 管理器、会话管理、列配置、Options 设置页
├── panels/                   # MainWindow 集成与拆分模块、FilePanel、Tabs、导航、排序、选中、路径栏/面包屑、目录树、缩略图、状态栏、菜单与命令注册表
├── vfs/                      # VFSManager、ConnectionManager、SessionCache、FTP/SFTP/FTPS/SMB/WebDAV/GDrive/Dropbox、OAuth、网络传输与流式复制
├── archive/                  # Archive VFS、归档驱动 (7z/zip)、压缩/解压 Worker 与对话框、符号链接安全、分割/合并、校验和
├── viewer/                   # Universal Viewer 各格式面板 (Text/Data/Doc/Office/Email/EPUB/PDF/SQLite/Markdown)、QuickView、Editor、DiffViewer、ImageEditor、AudioPlayer
├── search/                   # SearchDialog、搜索后端、QuickSearch/Pinyin、DSX 插件、语义过滤/历史/模板、目录同步 (SyncDirs/Comparer)、批量重命名
├── system_tools/             # AtbSysBridge、Schema、CleanPanel、DiskAnalyze/Treemap/StorageMeter、UninstallPanel、SystemStatus、RecentChanges、Benchmark (+ 本地 conftest.py)
├── theme/                    # ThemeManager、ThemeTokens、Appearance、字体排版、图标变体、Tooltips、SegmentedControl、表格样式、无障碍
├── i18n/                     # i18n 引擎、retranslate_ui 闭环、多语言目录完整性、sync_catalogs / extract_strings / compile_mo
├── platform/                 # macOS 原生 API/标签/拖拽/触控板/剪贴板、权限引导、沙箱合规、提权、终端、托盘、文件关联与打开分发、IPC
├── tutorial/                 # 新手引导引擎/步骤/遮罩/卡片/欢迎窗、Demo 剧本演练、Release Notes / What's New
└── packaging/                # CI workflow & 构建脚本 (test_ci_*)、Nuitka/DMG/PKG/Keychain、Bridge 打包、授权/IAP/Paywall、版本与升级管理、测试套件卫生门禁
```

**为什么采用 `13` 个按“业务功能域”而非单纯“镜像 `src/atbcmder/` 包”划分的目录？**
`src/atbcmder/core/`（87 个文件）和 `src/atbcmder/ui/`（156 个文件）过于庞大，若按 `tests/core` + `tests/ui` 二分，依然会出现超过 150 个文件的巨型扁平目录。按功能域（`viewer`、`vfs`、`archive`、`search`、`system_tools`、`theme`、`i18n` 等）划分后，每个测试目录均在 **15–55 个文件** 的健康规模内，且将对应域的 Model + Worker + Dialog 聚合在一起，极大提升定位效率。

---

## 三、模块三：废弃、重复与低质量测试审查清理

### 3.1 已确认的重复与碰撞用例清理清单
1. **重名与重叠文件合并**：
   - `tests/test_search_dlg.py`（4 个内存关闭测试） + `tests/ui/test_search_dlg.py`（26 个对话框测试） + `tests/codereview/20261114_120000/test_issue231_search_dialog_stop.py` → 统一合并为 `tests/search/test_search_dialog.py`，删除 `tests/ui/`。
   - `tests/test_tree_model_scratch.py`（22 行临时草稿文件） → 验证唯一性后并入 `tests/panels/test_tree_model.py` 并删除。
   - 审查并合并全部 **20** 组跨文件重复 `test_*` 函数名（如 `test_p1_156_io_engine_move_reports_source_unlink_failure` 在 `test_batch3_core_ops.py` 与 `test_p1_core_i18n_ui.py` 完全重名；`test_confirmer_exception_denies` 在 `test_lua_hardening.py` 与 `test_script_runner.py` 重名）。
2. **拆解 28 个 `test_batch*.py`（16,273 行）与杂项桶文件**：
   - `test_batch1..10_*.py` 是历次审计批量修复的产物，内部同时测试十几个不相关模块，并与常规单测高度重叠（例如 `test_batch3_vfs_conn.py` 与 `test_connection_manager.py` / `test_cloud_auth.py`；`test_batch6_i18n_catalogs.py` 与 `test_i18n_all_languages.py` / `test_audit_i18n.py` / `test_catalog_integrity.py`）。
   - 逐文件提取有效断言合并到目标功能域模块中，删除全部重复断言并移除 `test_batch*.py`。
   - 将 `tests/test_low_priority_modules.py`（混装 `NavigationHistory`、`CommandParser`、`ColumnManager`、`CLI`）拆回各自归属模块：`tests/panels/test_navigation_history.py`、`tests/panels/test_command_parser.py`、`tests/config/test_column_manager.py`、`tests/core/test_cli.py`。
   - 将 `tests/test_misc_commands.py` 按命令归属拆分。
3. **收敛高度碎片化的测试簇**：
   - 当前 `MainWindow` 被 **102** 个测试文件、`Config` 被 **82** 个、`i18n` 被 **78** 个测试文件散点导入。通过整理形成清晰的“主测试文件 + 专项特性测试文件”层级（如 `tests/i18n/` 收敛为 `test_i18n_engine.py`、`test_catalog_integrity.py`、`test_i18n_scripts.py`、`test_retranslate_dialogs.py`、`test_retranslate_panels.py`）。

### 3.2 废弃与历史遗留目标审计
1. **已迁移/更名组件审计（`mole` / `mole-bridge`）**：
   - 目前在 `test_analyze_safety.py`、`test_atbsys_packaging_integration.py`、`test_atbsys_schemas.py`、`test_i18n_editor_viewer.py` 中仍有 `mole-bridge` / `Mole Bridge Unavailable` 引用。须逐一核查 `src/atbcmder/core/mole/` 是否仅作为向后兼容壳保留：保留明确验证兼容边界的用例，清理已废弃的旧命名断言，统一对齐 `atbsys`。
2. **旧配置环境变量与主题库遗留（`DOUBLECMD_CONFIG_PATH` / `ATMCMDER_CONFIG_PATH` / `qdarktheme`）**：
   - 核查 `test_config.py`、`test_main_startup.py`、`test_operation_log.py`、`test_page_hotkeys.py`、`test_batch6_i18n_src.py` 中的旧环境变量断言：将显式兼容迁移逻辑集中到单一测试函数，移除重复且过时的环境设置写法。
   - 核查 `test_theme_manager.py`、`test_theme_integration.py`、`test_theme_review_regressions.py`、`test_batch5_main_core.py` 对 `qdarktheme` 的 mock 测试，确认是否仍与现行主题系统（`ThemeManager` / `theme_tokens`）一致，清理无效 mock 或与现行实现脱节的断言。
3. **脆弱的源码文本扫描测试（91 个文件）**：
   - 审计使用 `.read_text()` / `inspect.getsource()` 的 **91** 个文件：
     - 保留**真正的静态契约/门禁测试**（例如 CI workflow 校验、ruff 门禁校验、禁止特定模块顶层重型导入、打包脚本检查）。
     - 将**用正则匹配源码来充当行为测试**的脆弱用例（如检查某个函数源码里是否出现某字符串来代替调用测试）重构为运行时行为断言，防止代码重构或格式化导致误报。

---

## 四、模块四：完善测试覆盖率与测试深度

### 4.1 补齐 22 个零直接测试覆盖的源码模块（`>= 30` 行）
静态审计发现以下源码模块没有任何测试文件直接导入（按代码行数降序重点梳理）：

| 优先级 | 源码模块 | 行数 | 目标测试文件 | 重点补测场景 |
|---|---|---|---|---|
| P0 | `ui/main_window_semantic.py` | 565 | `tests/panels/test_main_window_semantic.py` | 语义命令执行、历史记录、模板补全联动、异常命令降级 |
| P0 | `ui/main_window_open.py` | 486 | `tests/platform/test_main_window_open.py` | 文件打开分发、VFS 临时下载后打开、关联回退与命令注入防护 |
| P0 | `core/base_transfer_worker.py` | 122 | `tests/vfs/test_base_transfer_worker.py` | 基类取消信号、进度节流、暂停/恢复、冲突回调契约 |
| P0 | `vfs/zip_fs.py` | 61 | `tests/archive/test_zip_fs.py` | ZIP VFS 列表、读写流、路径穿越防护、损坏包异常处理 |
| P1 | `ui/main_window_toolbar.py` | 352 | `tests/panels/test_main_window_toolbar.py` | 工具栏动态构建、图标主题刷新、自定义按钮回调与命令状态 |
| P1 | `ui/main_window_app_commands.py` | 310 | `tests/panels/test_main_window_app_commands.py` | 应用级命令分发（退出、偏好设置、系统工具、帮助、关于） |
| P1 | `ui/universal_viewer/pagination_capsule.py` | 276 | `tests/viewer/test_pagination_capsule.py` | 页码跳转边界、首页/末页禁用态、缩放/分页联动与 i18n |
| P1 | `ui/main_window_view_modes.py` | 241 | `tests/panels/test_main_window_view_modes.py` | 列表/缩略图/树形/QuickView 模式切换与 Tab 状态保持 |
| P1 | `ui/main_window_window.py` | 218 | `tests/panels/test_main_window_window.py` | 窗口几何状态保存/恢复、最小化/最大化、多显示器边界 |
| P1 | `ui/main_window_audio.py` | 209 | `tests/viewer/test_main_window_audio.py` | 主窗体音频播放联动、VFS 音频流释放、关闭清理 |
| P1 | `ui/main_window_network.py` | 182 | `tests/vfs/test_main_window_network.py` | 网络连接触发、凭据弹窗回退、断连/切换面板保护 |
| P1 | `ui/main_window_tool_panels.py` | 172 | `tests/system_tools/test_main_window_tool_panels.py` | 系统工具侧栏/面板加载、Bridge 不可用降级态 |
| P1 | `platform/macos_native_drag_panel.py` | 387 | `tests/platform/test_macos_native_drag_panel.py` | 状态机、URL 提取与边界清理（在 `macos` 标记下 Mock/隔离 AppKit） |
| P1 | `ui/semantic_completion.py` & `ui/toolbar_layout.py` | 96 / 57 | `tests/search/test_semantic_completion.py`、`tests/theme/test_toolbar_layout.py` | 前缀补全过滤、流式布局折行与 DPI 缩放边界 |
| P2 | `core/commands/`（`file_commands.py`、`view_commands.py`、`config_commands.py`、`network_commands.py`、`window_commands.py`、`stub_commands.py`、`dummy_i18n.py`） | 合计 ~948 | `tests/panels/test_command_groups.py` | 命令分组注册完整性、`implemented`/`stub` 状态一致性（配合 Issue #251） |

### 4.2 深化协议契约、边界异常与端到端用户旅程测试
1. **统一 VFS 协议契约测试套件 (`tests/vfs/test_vfs_protocol_contract.py`)**：
   - 使用 `@pytest.mark.parametrize` 对 FTP、SFTP、WebDAV、SMB、GDrive、Dropbox（通过统一 mock server/transport stub）施加同一套契约断言：路径穿越防御（`..` / 绝对路径 / 空字节）、`stat`/`listdir` 空目录与特殊字符、流式读写中断与取消、连接池复用与断线重连。
2. **高频失败边界补强**：
   - 文件操作冲突矩阵（覆盖 / 跳过 / 自动重命名 / 全部应用）在本地、跨盘与 VFS 场景的行为一致性；
   - macOS/POSIX 特殊文件系统对象（断链 symlink、FIFO 管道、只读权限、NFC/NFD 中文/Emoji 长路径）防卡死测试；
   - 损坏配置 XML（`atbcmder.xml`、`atbvfs.xml`）与非标准编码归档包的降级恢复。
3. **关键端到端（E2E）用户旅程 (`tests/panels/test_e2e_workflows.py`)**：
   - 双栏选中 → 打包压缩 → 校验和验证 → 目标栏解包 → 自动刷新；
   - 运行时动态切换主题与 31 种语言中的典型语言（含 RTL/CJK），验证主窗口及已打开对话框无崩溃且 `retranslate_ui` 生效；
   - 会话保存与重启恢复（多 Tab、锁定 Tab、分栏比例、历史栈）。

---

## 五、模块五：测试基础设施、性能与长效治理改进

### 5.1 拆分瘦身 `tests/conftest.py`（当前 646 行）
1. **剥离轻重 Fixture 职责**：
   - 当前 8 个 `autouse=True` fixture 在每个纯逻辑单元测试结束后仍执行 `QApplication.topLevelWidgets()` 遍历、`QThreadPool.waitForDone`、`gc.collect()` 和 `ThemeManager`/`AtbSysBridge` 清理。
   - 重构策略：全局 `autouse` 仅保留轻量的配置/Keyring/i18n/QMessageBox 隔离；重型 Qt 清理（`MainWindow`、`FileTableView`、`QToolTip`、Palette/Stylesheet 复位）改为 **仅在 `QApplication.instance() is not None` 时激活**，彻底消除纯单测的额外开销。
2. **清理各测试文件中的重复样板**：
   - 移除 **9** 个文件中重复定义的 `_isolate_config` fixture（直接依赖全局隔离或局部小幅覆盖）；
   - 移除 **25** 个文件中手动构造 `qapp`/`QApplication` 的代码（统一使用 `pytest-qt` 的 `qapp`/`qtbot`）；
   - 清理 **45** 个文件中冗余的 `QMessageBox` mock（仅保留需要断言弹窗参数或特定返回值 `Yes/No/Cancel` 的局部 patch）；
   - 移除 **7** 个文件中硬编码的 `os.environ["QT_QPA_PLATFORM"] = "offscreen"`（由测试运行环境或 `pytest` 启动早期统一处理，避免干扰需要真实 Cocoa 平台的局部测试）；
   - 将剩余 **5** 个 `unittest.TestCase` 文件迁移为原生 `pytest` 函数与 fixture。

### 5.2 Pytest Marks 体系与运行分层（`pyproject.toml`）
在 `[tool.pytest.ini_options]` 中启用 `--strict-markers` 并注册标准标记，支持开发期极速反馈与 CI 全量运行：

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src", "."]
addopts = "--import-mode=importlib --strict-markers"
markers = [
    "unit: pure Python tests without Qt event loop or external binaries",
    "ui: PySide6 widget/dialog tests requiring qapp or qtbot",
    "integration: multi-component or MainWindow workflow tests",
    "slow: long-running stress, large-file, or real-subprocess tests",
    "macos: tests requiring macOS-specific APIs or filesystem semantics",
    "security: regression tests for path traversal, command injection, and credential safety",
    "packaging: CI workflow, Nuitka/DMG/PKG, and repository hygiene checks",
    "i18n: translation catalog integrity and runtime localization tests",
]
```
- 本地开发快速回归：`QT_QPA_PLATFORM=offscreen pytest -m "not ui and not slow"`；
- CI 全量门禁：`pytest -v --durations=20 --tb=short`。

### 5.3 确定性与执行性能治理
1. **消除 `time.sleep()` 不稳定因素**：重构 **14** 个测试文件中的 **19** 处 `time.sleep()`，统一改为 `qtbot.waitUntil(...)`、`threading.Event.wait(timeout=...)` 或注入可控时钟/fake timer。
2. **审计 **85** 处 `skip` / `skipif` / `xfail`（分布于 **37** 个文件）**：
   - 保留合理的平台/权限条件跳过（如 `sys.platform != "darwin"`、`os.geteuid() == 0`、APFS clonefile 检测）；
   - 将“CI 必须工具缺失却静默 skip”的情况（如 `test_ruff_gate.py`、`test_issue201_small_fixes.py` 中 `ruff not installed` 时 `pytest.skip`）改为在 CI 环境下显式失败或移入专门 lint 步骤，防止假绿；
   - 为所有 `skip`/`xfail` 强制附带明确 `reason`。
3. **测试提速与并行化评估**：使用 `--durations=20` 识别 Top 20 最慢用例，缩短不必要的大超时等待与重复 `MainWindow()` 实例化；评估对纯 `unit` 层启用 `pytest-xdist` (`-n auto`)。

### 5.4 代码规范、覆盖率度量与防退化门禁
1. **扩大 Ruff 检查范围至 `tests/`**：
   - 更新 `pyproject.toml` 中的 `ruff` 配置（`src = ["src", "tests"]`），为 `tests/**` 配置合理的 `per-file-ignores`（如允许 `S101` `assert`、`S105/S106` 测试哑口令、`S603/S607` 测试子进程调用），并将 CI 中的 `ruff check src` 升级为 `ruff check src tests`。
2. **引入测试覆盖率基线 (`pytest-cov`)**：
   - 在 `pyproject.toml` 的 `[project.optional-dependencies].test` 中加入 `pytest-cov>=5.0.0`，建立核心包（`core`、`vfs`、`ui`、`platform`）的覆盖率基线报告，作为后续 PR 的增量参考。
3. **编写测试规范文档与自动化卫生守卫**：
   - 新增 `tests/README.md`，更新 `AGENTS.md`（同步最新测试目录结构、运行命令、`tests/_paths.py` 用法、标记约定）。
   - 新增 `tests/packaging/test_test_suite_hygiene.py` 自动化门禁测试，强制拦截以下退化行为：
     - 禁止重新出现 `tests/codereview/` 目录；
     - 禁止在 `tests/` 根目录直接新增 `test_*.py`；
     - 禁止使用 `test_batch*`、`test_issue*`、`test_fix*`、`test_scratch*` 等非功能域命名；
     - 禁止新增 `Path(__file__).resolve().parents[...]` 路径深度硬编码（必须使用 `tests._paths`）；
     - 禁止跨测试文件直接 `import tests...test_*`；
     - 禁止未在 `pyproject.toml` 注册的新增标记或无原因 `skip`。

---

## 六、分阶段实施路线图与验收标准

为确保在超过 5,000 个用例的规模下零回归完成重构，采用 **6 个增量阶段（每阶段独立 PR / 验证闭环）** 推进：

| 阶段 | 核心内容 | 风险与关键动作 | 阶段验收标准 |
|---|---|---|---|
| **Phase 0** | 基础设施准备 | 新增 `tests/_paths.py`、替换 41 处 `__file__` 路径计算、抽离 `tests/vfs/_helpers.py`、瘦身 `tests/conftest.py`、在 `pyproject.toml` 注册 pytest markers、采集 `pytest-cov` 初始基线 | `pytest` 与 `go test` 100% 通过，耗时与用例数不少于基线 |
| **Phase 1** | 归并并删除 `tests/codereview/` | 将 5 个 `.go` 测试迁入 `src/atbsys-bridge/` 并删除 Go overlay 包装；迁移 `bridge_binary` 至 `tests/system_tools/conftest.py`；归并/拆散 98 个审查测试；删除 `tests/codereview/` | `tests/codereview/` 不存在；`(cd src/atbsys-bridge && go test -v ./...)` 全绿；`pytest` 零回归 |
| **Phase 2** | 13 大功能目录重组 | 将根目录 391 个文件与 `tests/ui/` 5 个测试文件全部迁移到 13 个功能目录；删除 `tests/ui/`、`tests/tmp/`、`src/atbcmder/tests/`；改造 `scripts/ATBCmder_test.sh` | `tests/` 根目录零 `test_*.py`；所有测试在新路径下收集并全绿 |
| **Phase 3** | 去重、拆批与废弃清理 | 合并重名文件与 20 组重名测试函数；拆解 28 个 `test_batch*.py` 与 `test_low_priority_modules.py`；审计清理 `mole` / `qdarktheme` / `DOUBLECMD` 遗留及 91 个源码文本检查测试 | 消除批次回顾文件与重复用例；行为覆盖率不下降（对比 Phase 0 `pytest-cov` 基线） |
| **Phase 4** | 覆盖率补齐与深度加强 | 为 22 个零直接测试模块补充单测；构建统一 VFS 协议契约套件；补全冲突/权限/特殊文件边界及 E2E 用户旅程测试 | 22 个高优先级模块均拥有直接测试；核心模块覆盖率显著提升 |
| **Phase 5** | 确定性、Lint 与长效治理 | 消除 19 处 `time.sleep()`、收敛 `skip/xfail`、转换 5 个 `unittest.TestCase`、扩展 `ruff check src tests`、输出 `tests/README.md` 与 `AGENTS.md`、上线 `test_test_suite_hygiene.py` | `ruff check src tests` 0 错误、`go test ./...` 全绿、`pytest` 全绿且 `test_test_suite_hygiene.py` 通过 |

### 全局不变式（Safety Invariants）
1. **行为覆盖不回退**：去重与合并只能删除真正冗余/已废弃的断言；每阶段结束时通过 `pytest-cov` 对比确认核心源码覆盖率 `>=` Phase 0 基线。
2. **禁止静默跳过**：任何迁移或拆分过程中不得通过新增 `@pytest.mark.skip` 来掩盖失败。
3. **三端门禁全绿**：每个阶段提交前必须通过 `ruff check`、`go test ./...` 与 `QT_QPA_PLATFORM=offscreen pytest`。
