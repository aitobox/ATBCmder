# 自动内存回收首批实施记录

日期：2026-10-19。分支：`codex/preview-memory-optimizations`，PR：[#59](https://github.com/aitobox/ATBCmder/pull/59)。本批基于 `c7df1945`，对应用户批准的 [AUTO-MEM-01A/01B 实施计划](2026-10-19-automatic-memory-reclamation-implementation-plan.md)与[研究建议](2026-10-19-automatic-memory-reclamation-research.md)。

状态：平台结果与协调器已实现；独立审查发现的两项重要边界已用失败优先测试修复，最终项目级 **2669 passed / 3 skipped / 1 deselected，零失败**。本记录不作为原生内存收益的验收证明。

## 实际改动

- `790a0e87`：`MemoryCompactionReport` 分别记录 GC 对象数/耗时、allocator 能力/释放字节/耗时与失败标记；不持有异常或 traceback。GC 失败不继续 allocator。原 `compact_memory() -> int` 与 RSS MiB 接口保留兼容口径；新增 RSS bytes 接口失败时返回 None。
- `ff9142bf`：新增 QApplication 持有的 `MemoryReclaimCoordinator`；MainWindow 共享它，不再各自安装完整 GC timer。查看器/编辑器接受关闭后提交有限枚举原因，不再每个窗口各安排 200ms compaction。
- 合并窗口 500ms，最近输入后至少 2 秒；有模态窗口、鼠标按钮按下或 GC 正在执行时延后。完整回收最短间隔 30 秒，无可观察结果或失败后退避至 60/120/240/300 秒，观察到 GC 对象或 allocator 字节释放后回到 30 秒。这些参数是保守初值，未证明其对所有机器最优。
- 60 秒维护 timer 只检查已有 pending；没有请求不采样、不触发显式 GC。运行中请求并入下一批，不递归执行；重复请求不无限延后第一批检查。
- 原因仅两个枚举，待办计数在 65535 饱和，历史最多 64 条冻结记录；记录不保存窗口、文件内容、凭据或异常。全局 GC callback 仅持有独立布尔状态，不捕获任何 QObject；stop 和原生销毁均注销它。退出后丢弃待办、停 timer/输入监听。
- RSS 采样后、显式收集前重新检查 GC 状态；若此时忙碌，将已认领的原因/计数与采样期间新增请求合并退回 pending，不记录虚假执行、不推进退避。主窗口关闭流程使用可嵌套 suspend，阻止其既有取消循环的 processEvents 插入重回收；真正退出经确认后，在取消/清理前停止协调器。拒绝退出或 `_skip_app_quit` 非退出式关闭不会永久停掉共享协调器。
- 按现有 owner 的关闭/清理语义执行，不强制 processEvents、不枚举隐藏窗口猜测可删对象、不新建回收线程。拒绝关闭不会发出回收 hint，活动查看器和编辑器未保存内容保持。

## 范围与平台边界

此批只在既有 accepted-close 管理入口增加调度，不能声称自动治理所有退役路径。日志查看器、嵌入 Quick View/旧模型的额外通知仍是 AUTO-MEM-02；缓存淘汰/预算、压力桥、缩略图/PDF 队列改造、完整文本 worker 生命周期均未实施。

尤其保留上轮撤回的文本线程提前删除实验：未重新引入任何 QThread 删除、信号重构或 wait 改动。原 Pascal `fviewer.pas` 的 caFree 与先等待再释放线程的语义已再次核对，本批不改变对应业务 owner。

没有修改图片解码、画质、缩放、动画、后台播放、编辑器撤销、文件操作和传输；没有修改 VFS driver 按需加载/连接时机或 `pynput`/macOS keyboard 启动导入。不调用 cache clear/trim，不删除磁盘缓存，不安装新依赖或原生桥。

交互空闲不代表全部后台 worker 已停止；协调器不判断任何资源能否销毁。完整 GC 和 allocator relief 仍是同步操作，不能承诺硬耗时上限。Python 默认自动 GC 保持，辅助调度不能保证任意活动大图/多窗口低于 1 GiB。

首批没有可信的系统压力输入，不能宣称已响应 warning/critical；不使用会将失败默认为 nominal 的 atbsys 消息做策略依据。RSS 在批次前后同步采样，仅为辅助指标；没有实现产品内 footprint 采样或延后稳定态测量。GC 对象数、allocator 返回字节、RSS 差值分别记录，不拼成“节省的 footprint”。

## 失败优先与回归证据

新增正式用例在 `tests/codereview/20261019_072041/`，共 37 项：平台 9、协调器 21、应用集成 7。涵盖：100 个 hint 合并、无请求空闲、冷却/退避/恢复、重入、输入/模态/拖拽、automatic GC 内不嵌套收集、采样后再次检查 GC、采样失败、采样/收集中退出、可嵌套 suspend 与异常恢复、原生销毁注销、历史/计数上限、实际 Qt timer、独立进程 aboutToQuit，以及真实查看器 20 次关闭/弱引用、编辑器取消/丢弃、多 MainWindow 共享、退出确认与取消循环处理事件。

- 修改前相关基线：70 passed in 24.65s。
- 平台 RED：6 failed（缺详细报告与可失败 RSS 接口），3 个兼容控制 passed；平台联合 GREEN：12 passed。
- 协调器首次运行因新模块不存在，在 fixture 的显式 presence 断言出现 17 项 setup errors；这不是 17 个产品崩溃。实现后纠正一个 Qt 静态函数 test double 的绑定错误；另补到期采样中 stop 的回归，观察到 1 failed / 18 passed 后增加终止检查。
- 首次集成 RED 中，2 项图片 fixture 把 parent 误传成 file_list，已改为关键字参数；随后暂时恢复旧查看器关闭 hook，两个修正后的查看器测试均在“未收到回收 hint”上失败，恢复新 hook 后通过。其余 MainWindow/editor 的 missing-hook 失败已观察。
- 本批与既有生命周期/文本流式/编辑器/VFS/文件打开入口联合：104 passed in 26.23s；Task 2 结束重跑为 104 passed in 28.23s。两次同集合，不相加为唯一测试数。
- 独立审查未发现 Critical/minor，提出两项 Important：RSS 采样后的 GC 状态检查、主窗口实际退出前的停止/挂起。补 5 项测试，修改前 4 failed / 1 拒绝退出控制 passed；修复后联合 **109 passed in 36.36s**。按本批流程不再派发第二轮审查，由最终项目级验证覆盖修正后的源码。
- Python 编译检查及 `git diff --check` 通过；未运行/替换安装中的 APP。测试使用本批独立 TMPDIR/config、offscreen，并以系统沙盒禁止写入真实应用配置/cache/container。

一次修复前的项目级运行主动中断，用于处理上述审查发现，不能当作通过记录。最终完整执行命令为 `pytest tests/ -q --deselect=tests/test_universal_viewer_document.py::test_huahuadie_docx_pagination_if_exists -ra --durations=15`，通过本批独立配置/写保护 runner 运行：**2669 passed, 3 skipped, 1 deselected in 450.63s (0:07:30)，退出码 0**。3 项均为 `tests/test_scripting.py` 缺少 `lupa`；唯一排除项依赖本机私人文档，与原 PR 口径一致，不是无排除全套通过。最终被测产品源码为 `96c2a0f2`，之后仅更新文档/PR 记录；未用此前 `c7df1945` 的 2632 项结果替代新代码验证。

当前分支已追加推送到 PR #59 并更新正文；推送后本批重跑 **37 passed in 5.37s**，核对远程 head 与本地一致。最后状态文档不改变产品源码。没有 force push、合并或更改已安装应用；GitHub CI 的独立状态不替代上述本地结果。

### 独立审查保留边界

| 审查未替代验收的内容 | 本批决策与代价 |
|---|---|
| 完整生产者/文本 worker 安全退役 | 保持暂缓，不重新引入析构崩溃实验；相应旧回调/持有问题仍需专门修复 |
| 缓存、Quick View/日志入口、系统压力 admission | AUTO-MEM-02–06 不纳入首批；这些路径的预算/回收覆盖仍不完整 |
| 原生 footprint、打包稳定性、暂停耗时分布 | 没有编译产物 A/B 不承诺降幅或硬暂停上限；源码全绿不能代替发布验收 |
| 所有后台任务是否空闲 | 只判断交互空闲；不取消后台工作，也不以该状态决定业务资源可销毁 |

## 尚待编译版验证

使用同工具链的基线/候选两份可追踪 Nuitka 产物，对图片/动画 20/50 次预览关闭记录真实窗口/backing store 数、footprint、关闭后 1/5 分钟平台期，以及输入/绘制、GC/allocator 耗时和启动指标。已有约 880 MiB Qt backing store 分类数据来自旧编译进程，不能直接视为本批节省量。
