# ATBSys Bridge 修正记录

更新：2026-10-25（Asia/Shanghai）。对照本地 `3rd/Mole` 的 `db704956981f7c1c6d2b4b51ad13eafd9fef3b79`，修正已移植的 clean、uninstall、analyze、status 及 Python 消费端。原始发现和证据保留在同目录 `implementation_plan.md`；该文件描述的是修正前状态。

## 已实现的修正

| 审计项 | 修正行为 |
| --- | --- |
| S01、S02 | 扫描、执行共用 HOME 边界和白名单策略；保护白名单的祖先及后代，读取不可信时拒绝执行；拒绝符号链接祖先。逐个条目通过已验证父目录句柄删除，复核祖先、inode 和内容元数据，停止目录在删除期间被重定向后的后续操作。 |
| S03 | 保留 Deno 持久状态、自定义 DENO_DIR、Control Center、e5bundlecache、SQLite 主库/WAL/SHM；运行中及探测不明的数据保留。删除点重新检查句柄/进程。 |
| S04 | Maven 本地仓库在 CLI JSON 中只读报告，GUI 不列入清理项；Gradle 限于 build-cache 叶子并检查进程；Homebrew 限于已完成的下载归档，保留 API、锁和未完成下载。界面说明同步更新。 |
| S05 | 残留使用严格 bundle ID 边界；同 ID/同名存活副本保留共享数据。应用库存有深度、目录数、条目数和时间上限；截断或不可读都按“归属不明”处理。未知应用不能授权宽泛删除。 |
| S06 | 个人数据、Containers、Application Support 等默认保留，Steam 游戏库硬保护；界面明确显示保留项。未增加手工强制删除个人数据的入口。 |
| S07 | 本体删除失败立即停止该应用的后续数据清理；仅删残留模式独立执行同一已审核计划。 |
| C01 | CleanResult 保留 completed/failed/skipped 路径、状态及估算口径；失败或部分完成不再发成功信号。审计日志只记录实际结果路径，并转义控制字符。 |
| C02 | 清理和卸载均持久保存私有、限时的身份快照计划。执行绑定计划 ID、HOME、候选路径、完整节点摘要及安装集合，拒绝新增或替换目标。沙盒先移入 Trash 后仍使用原计划；原生 Trash 前检查有效期、应用及 Info.plist 身份。 |
| C03 | XML plist 使用根字典解析；二进制 plist 通过有超时的系统 plutil 转换。支持日期、实体和嵌套字典，不以嵌套 ID 代替根 ID。安装日期探针也使用绝对路径和超时。 |
| C04 | 区分逻辑长度与磁盘占用，按分配块与逻辑长度较小值统计；扫描范围内去重硬链接和完全共享 APFS clone。清理与卸载预览跨候选复用计数器。删除结果标为估算，不承诺等量物理空间释放。 |
| C05 | 分析输出 complete/partial/unavailable、错误和取消状态；根失败仍输出结构化结果，UI 保留可用的部分数据。 |
| C06 | 所有直接子项均可浏览；JSON 深度受限，深层目录带可继续扫描标识，双击进入继续分析。 |
| C07、C08 | 系统探针使用固定绝对路径及 C locale，有单探针/整帧 deadline、取消传播和进程组清理；独立指标并发采集，静态信息有缓存；单项失败仍输出部分帧。 |
| C09 | 处理无 MAC 的 utun 行，分别计算收发；失败不覆盖成功基线，处理计数回退和接口变化，避免恢复后的尖峰和隧道/载体重复相加。 |
| C10 | 显式传递 df available 和 free_kind，界面直接使用 available；不以 APFS Data 卷 used 推算整个容器可用量，也不请求 Finder 自动化权限。 |
| C11 | GPU 利用率有独立可用标记；电池 condition 来自系统探测，未知值显示未知。CPU、内存和网络也区分有效零值与不可用。 |

补充修正：清理确认金额按白名单过滤后的路径估算；尊重 category.selected；切换语言保留用户取消的选项；卸载列表按精确路径移除；预览切换时清除旧计划。卸载确认只计算将删除的项目，仅删残留后继续显示保留项，只有保留项时禁止执行。清理、卸载、磁盘分析面板实现 `retranslate_ui`；分析 insight 改为代码和参数，由 Python 本地化。新增 11 条文案已补齐 31 个语言目录并编译 MO。

删除路径使用 Go `os.Root` 的目录句柄 API，模块和四个 CI 工作流的最低 Go 版本同步到 1.25。

## 验证方式

新增回归位于 `tests/codereview/20261024_133805/`。Go 回归通过 overlay 加载，避免把审计专用测试混入生产包。所有删除、权限、硬链接、clone、SQLite 和应用替换测试只使用临时 HOME/假应用，没有清理用户数据或卸载真实应用。

关键回归先观察到失败，再修正并重跑，包括：SQLite/WAL 保护、白名单祖先、替换候选、Trash 后继续原计划、跨残留硬链接重复计数、篡改节点摘要/候选路径、删除期间将缓存目录换成指向 Documents 的相对链接、语言切换重新勾选，以及错误状态被误报成功。

| 验证 | 结果 |
| --- | --- |
| `GOTOOLCHAIN=go1.25.0 go test -race -overlay /tmp/atbsys-final-overlay-20261025.json ./... -count=1 -timeout=90s` | 全包通过，包含状态、快照/重定向、计划绑定和 Trash 后残留的审计回归 |
| `GOTOOLCHAIN=go1.25.0 go vet ./...` | 通过 |
| `GOTOOLCHAIN=go1.25.0 go build ./...` | 通过，确认最低工具链能够编译 |
| `CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build ./...` | 通过 |
| `CGO_ENABLED=0 GOOS=darwin GOARCH=amd64 go build ./...` | 通过 |
| `./scripts/build_atbsys.sh` | 通过；开发环境本地及用户目录的 arm64 bridge 已重新构建 |
| i18n 提取、MO 编译 | 3322 个唯一字符串，0 条提取警告；31 个 MO 已编译 |
| i18n 专项（i18n、全语言、主窗口、工具菜单、审计、对话框、新安全文案） | `44 passed in 10.39s` |
| 新审计回归 + bridge/schema/audit/clean/uninstall/analyze/status UI/沙盒/e2e/打包消费端 | `208 passed, 2 deselected in 67.18s`；仅排除下述已独立确认的两个基线可见性失败 |

Go overlay 的路径映射可参考 `test_status_regressions.py` 和 `test_uninstall_review_regressions.py`；Python 审计套件会自动构建临时 bridge 并加载这些 Go 回归，不依赖本机 `/tmp` 文件。

全 Python 仓库长测：`2 failed, 3033 passed, 4 skipped in 762.43s`。该次长测在最后一轮修正前启动，加载了旧版“Trash 后必定删除缓存”的测试；新的归属策略在本机库存不完整时正确保留缓存，因此该旧断言失败。已将 CLI 测试明确区分“选中删除”和“归属不明保留”，并额外在完全隔离的 Go 应用库存中验证缓存被选中且确实删除、新出现的日志保留。更新后的测试包含在上述最终 `208 passed` 中。

剩余一项为下述原始基线也失败的 NAS 环境断言。此次全库运行中的状态组件可见性和 Tab 焦点导航测试通过；独立运行时的两个可见性基线失败仍单独记录，以免将测试上下文差异当成修复证据。没有声称全库零失败。

长测结束后单独复跑这两个失败节点：`1 passed, 1 failed in 3.58s`；卸载缓存测试通过，只有 NAS 环境断言仍失败。

状态组件默认可见性的两个测试，在未包含本轮修改的基线 `2827a5a1` 中也失败：`test_main_window_has_status_widget`、`test_main_window_status_widget_visibility_and_toggle`。2026-10-25 独立复跑基线仍为 `2 failed in 2.42s`；这两项没有通过改产品行为或放宽断言来掩盖。

`tests/test_macos_xattr.py::test_is_network_filesystem_real_or_mock_darwin` 同样在原始基线与当前代码均失败（各 `1 failed in 0.32s`）：本机 `/Volumes/NASPool` 路径存在，但测试假定它一定是已挂载网络文件系统。没有修改此项断言或无关的网络文件系统实现。

## 行为差异和验证边界

- 个人数据和归属不明数据只展示并保留；没有新增上游完整的逐项个人数据删除流程、Group Containers 扫描或未移植命令。
- GUI 执行必须使用预览计划；CLI 保留直接执行入口，但仍执行相同的范围、白名单、快照和删除边界校验。传入计划时只接受计划中的原候选。
- 库存扫描不完整、白名单不可读、句柄/进程状态未知时，清理量可能减少。这是删除前必须具备归属证据的结果。
- 分配块、硬链接和 clone 的统计是扫描范围内归属估计；扫描范围外的引用、编辑后的部分共享 clone，以及删除到一半失败，不能推导精确物理回收量。
- 分析取消在目录批次和文件之间检查；已阻塞在操作系统中的单次文件系统调用无法保证立即返回。
- 已保留 QProcess 的异步取消和旧回调断开机制；未增加跨面板请求 ID 协议。CLI 直接运行和强制终止时的完整逐项持久审计仍可后续完善。
- 未验证实际 App Store 沙盒签名包、真实故障电池、所有 macOS/文件系统组合，或 Apple Silicon 停驻核心的 CPU 计时偏差。未运行整个 Mole 上游套件。

## Git 交付

修正在 `codex/mole-sync-fixes` 分支整理为提交 `46768789`，保留已有的 `27c5ed17`（同步 Mole 的用户提交）及与本轮无关的工作区修改。应用户要求提交 PR 时，已合并 `origin/main` 的版本 2.4.1 和 CSV/i18n 更新（`a9a80ced`）；逐条验证 main 的翻译没有丢失，再加入本轮 11 条文案并重新编译 31 个 MO。合并后的回归结果记录于下方。

- 系统工具审计、bridge/schema/UI/沙盒/e2e/打包、i18n、CSV/表格/Notebook/SQLite 查看器回归：`273 passed, 2 deselected in 36.01s`。排除项仍为前文已在原始基线单独复现的两个状态组件可见性测试。
- 再次提取翻译：3322 个唯一字符串，0 条警告；所有 main 的原有 PO 译文逐条比对通过，31 个 MO 已重新编译。
- `src/atbsys-bridge` 相对修正提交 `46768789` 没有变化；Go 1.25 下的全包 race/vet/构建结果保持适用。

## 后续打包审计（2026-10-25）

[打包审计记录](../2026-10-25-packaging-audit.md)补充了版本 2.4.2、Go 1.26.10 发布编译器、macOS 12 / Qt 6.9 约束、架构及签名失败检查和沙盒计划存储修正。上文 Go 1.25 的测试记录为当时结果；发布构建策略及最新验证以新记录为准。
