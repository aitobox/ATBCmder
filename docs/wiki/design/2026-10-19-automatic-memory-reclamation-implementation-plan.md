# 自动内存回收首批 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. 本批由当前会话直接实施，完成后另做一次独立代码审查；不派发多份实现任务。

**Goal:** 在当前 PR #59 实施 AUTO-MEM-01A/01B，将现有重复、无条件的完整 GC 改为可合并、交互空闲时执行、可观察的保守回收辅助机制。

**Architecture:** 由 QApplication 持有一个 GUI 线程回收协调器，接收有界的标量原因，不持有查看器/编辑器对象。协调器负责合并、冷却、重入/退出防护；平台模块分别记录 GC 和 allocator 的实际结果，不管理业务资源，不调用缓存清理。

**Tech Stack:** Python 3.12+、PySide6 QtCore/QtWidgets、标准库、现有 psutil、pytest/pytest-qt；不新增依赖或原生二进制。

**Spec:** [自动内存回收研究](2026-10-19-automatic-memory-reclamation-research.md)，只实现其 AUTO-MEM-01A/01B；其余任务仍未实施。用户已明确确认本计划范围与本会话直接实施、审查后更新当前 PR 的方法。

## Global Constraints

- 沿用当前目录分支 `codex/preview-memory-optimizations` 和 PR #59，不新建 worktree、不混入其他分支、不合并 main。
- 不改变图片质量、缩放、动画、多窗口、编辑器内容/撤销、业务 cleanup、worker 生命周期、VFS 连接或传输。
- 不改变 `pynput`/macOS keyboard 启动导入、网络 driver 按需加载/连接时机；不为了回收导入未用过的 viewer/driver。
- 不调用任何 cache clear/trim，不删磁盘文件，不新增压力监控/平台桥，不拿现有 atbsys nominal 作为可信压力输入。
- 保留 Python 默认自动 GC；显式完整 GC 仍在 GUI 线程，不使用 processEvents/sendPostedEvents 强制清队列，不在析构栈内执行回收。
- 首批只报告 RSS 辅助指标；footprint 未取得时明确 unavailable，不能将 allocator 字节或 RSS 差描述成 footprint 节省。
- 新回归放 `tests/codereview/<timestamp>/`；运行使用独立 config/cache/TMPDIR 与 offscreen，保护真实用户目录。
- 不新增用户可见控件或文案，不涉及新翻译；所有新增函数标注类型，模块有用途 docstring。

## Review Focus

1. 上一次 GC 的冷却与合并不能让连续关闭永久推迟检查，也不能让新请求丢失或递归触发。
2. QObject 析构、GC callback 和 QApplication 退出之后不能留下保活窗口的引用、全局 callback 或 timer。
3. 自动 GC 正在执行、模态确认、鼠标拖拽/键盘输入时不能插入显式重回收；输入检查不能被误称为全局后台任务 idle。
4. 平台不可用、allocator/采样失败必须可诊断且不破坏下一次调度；兼容入口继续返回非负整数，不把异常对象/traceback 留在记录中。
5. 第一个窗口/重复 MainWindow 实例共用一个协调器，启动期间没有主动 GC；拒绝关闭没有回收请求，另一个活动查看器保持可用。

## 文件职责

- 修改 `src/atbcmder/platform/macos_memory.py`：GC/allocator 分阶段结果、耗时和可失败 RSS 采样；保留旧入口。
- 新增 `src/atbcmder/core/memory_reclaim.py`：唯一协调器、有限原因/历史、Qt 空闲输入感知、冷却/退避与退出生命周期。
- 修改 `src/atbcmder/ui/main_window.py`：替换本窗口 60 秒完整 GC timer，关闭回调只提交标量请求；不改现有关闭/跟踪策略。
- 修改现有 `tests/codereview/20261007_115000/test_category4_fixes.py` 的旧 timer 结构断言，改为验证共享协调与无无条件回收。
- 新增本批平台、调度、GUI 集成测试；更新研究/主计划并记录最终实际验证结果。

### Task 1: 平台回收结果与兼容接口（AUTO-MEM-01B）

**Interfaces:** 在 `platform/macos_memory.py` 新增冻结 dataclass `MemoryCompactionReport`，包含 GC 对象数/耗时、allocator 能力/释放字节/耗时以及分阶段失败标记；不保存 exception。新增 `compact_memory_detailed() -> MemoryCompactionReport`、`get_current_rss_bytes() -> int | None`。保留 `compact_memory() -> int` 和 `get_current_rss_mb() -> float` 的既有返回口径。

- [x] 写失败优先测试：`test_gc_and_allocator_have_separate_results` 断言 GC 数量与 allocator 字节分别记录；受控时钟断言两个阶段耗时，不混成一个节省量。
- [x] 写测试：`test_unsupported_allocator_is_not_successful_zero_release`、`test_allocator_failure_does_not_retain_exception`、`test_gc_failure_skips_allocator`；不可用/失败不同于成功返回 0。
- [x] 写测试：兼容入口返回 allocator 的非负整数；采样失败详细接口返回 None，兼容 MB 接口仍返回 0.0；正确换算字节/MB。
- [x] 运行新增测试观察预期 RED；只替换真实 GC/native allocator/psutil 的外部或不可控部分，测试真实包装逻辑。
- [x] 实现最小平台逻辑，运行新增测试及现有平台回归得到 GREEN；不调用 Qt 或清理缓存。
- [x] 记录实际命令/结果并提交独立代码批次。

### Task 2: GUI 线程协调与关闭入口接入（AUTO-MEM-01A）

**Interfaces:** 新建 `ReclaimReason`（viewer/editor 关闭两个枚举原因）；`MemoryReclaimCoordinator(QObject)` 提供 `request_reclaim(reason: ReclaimReason) -> None`、`stop() -> None` 和只读有限记录；`get_memory_reclaim_coordinator(app: QApplication) -> MemoryReclaimCoordinator` 获取进程内共享实例。构造允许注入 monotonic clock、collector 和 RSS sampler，便于确定性时序测试；生产方法不包含测试专用 drain/advance。

**调度决定:** 合并等待 500ms，最近有意义输入后至少 2 秒，完整回收最短间隔 30 秒；无可观察回收/失败后将间隔逐次增至 60/120/240/300 秒上限，有观察到回收则回到 30 秒。60 秒维护 timer 只检查已有 pending，无 pending 不采样、不 GC。单一 single-shot timer 不因重复请求无限重启；每轮最多执行一次，运行中新请求保留为下一批。待处理原因是有界集合，计数饱和；结果历史 deque 最大 64 条，仅存标量与冻结报告。此参数组是保守初值，不是性能承诺。

**交互与 GC 防护:** QApplication event filter 只记录输入时间，不保存事件/文本；有模态窗口或鼠标按钮按下时延后。`gc.callbacks` 仅引用独立布尔状态，不持有任何 QObject、不调用 Qt；当前正在 GC 时只排队。stop/原生 QObject 销毁注销 callback，停止 timer、移除 event filter 并清待办。无可信系统压力输入时保持 unknown，不声称具备告警抑制策略。

- [x] 写调度 RED：100 次连续请求合并一批，空闲不足不执行，到期执行一次；没有请求时重复维护不采样/不 GC；原因/计数正确。
- [x] 写冷却/退避 RED：30 秒边界、无效果/失败上限与恢复；持续通知不饿死最早检查，运行内请求不递归且后续仍执行。
- [x] 写安全 RED：模态/拖拽/新输入延后；automatic-GC callback 中请求不嵌套 collect；collector/RSS sampler 抛错不破坏后续；stop 后及已排队 timeout 不执行。
- [x] 写引用 RED：app 共用实例、独立 owner/窗口可销毁；callback 不保活协调器，原生 QObject 销毁后 gc.callbacks 数量回到原值，历史最多 64 条。
- [x] 实现协调器；测试用 fake clock 驱动真实调度逻辑，不等待 30/60 秒；另外用真实 Qt timer 的短事件循环路径验证投递。
- [x] 写 MainWindow 集成 RED：关闭 20 个真实管理查看器、拒绝关闭、另一个窗口仍显示、编辑器关闭提交另一原因；不再安排独立 compaction singleShot；记录不持有窗口。
- [x] MainWindow 初始化获取共享协调器；viewer/editor 关闭回调提交原因，保留原有移除跟踪/显示/WA_DeleteOnClose 逻辑。用共享协调器契约替换旧 timer 测试，不新增旧字段别名维持无意义断言。
- [x] 运行平台/本批/窗口销毁/文本流式/编辑器/VFS 入口联合测试；所有 GREEN 后提交。

### Task 3: 独立审查、项目验证与当前 PR 更新

- [x] 审查 Pascal `fviewer.pas` 的 caFree/线程等待语义，确认本批未改变对应产品生命周期；记录 scope 排除项。
- [x] 一名全新上下文 reviewer 审查本批源代码、测试、研究与本计划；不运行并发 GUI 测试。必须处理重要问题并补 RED→GREEN，其他判断/暂缓项在实施记录中明确。
- [x] 项目级运行 `pytest tests/ -q --deselect=tests/test_universal_viewer_document.py::test_huahuadie_docx_pagination_if_exists -ra --durations=15`，沿用本 PR 的唯一私人 fixture 排除口径；逐项报告任何失败/跳过，不宣称无排除全套通过。
- [x] `compileall`、`git diff --check`；更新主计划/研究状态与实施记录，不能把历史结果写成本批结果，不能声称新 Nuitka 内存收益已测。
- [x] 明确文件列表提交并推送当前 PR 分支，更新 PR #59 正文与验证结果；不 force push、不合并、不修改已安装 APP。
- [x] 推送后重跑本批 37 项 smoke，并核对远程 PR head 与本地 HEAD；此前项目级结果仍对应相同产品源码。

## 自审与确认

Task 2 消费 Task 1 的冻结报告和可失败 RSS sampler；它们不依赖缓存/压力桥/worker 改造。Task 3 使用同一分支与当前源码，先完成最后代码修正再做最终项目验证。上述五项 Review Focus 均有对应测试步骤；本轮明确不实现 AUTO-MEM-02–06，不以调度完成冒充完整内存治理完成。

用户已确认；按 Task 1 → Task 2 → Task 3 连续推进，不逐任务再次询问。Task 1 新增 9 项用例，RED 为 6 failed / 3 兼容控制 passed，平台联合 GREEN 为 12 passed；最终项目级验证待 Task 3。

独立审查后的必要补充：`suspend() -> Iterator[None]` 保证关闭处理中的嵌套事件循环不执行重回收；实际退出确认后、业务取消前停止调度，非退出式关闭保持可恢复。RSS 采样后重查 GC，忙碌时恢复已认领 pending。对应 5 项新测试修改前 4 failed / 1 控制 passed，修改后联合 109 passed；不扩大至缓存/worker 生命周期。

最终产品源码 `96c2a0f2` 的项目级结果：2669 passed, 3 skipped, 1 deselected in 450.63s，退出码 0。跳过均因缺少 lupa，排除为指定私人文档；之后不再修改产品代码。

已推送当前 PR 分支并更新正文；推送后本批 smoke 为 37 passed in 5.37s，远程 head 与本地核对一致。最后的文档状态记录不改变被测产品源码；CI 为独立后续检查，未自动合并。
