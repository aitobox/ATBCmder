# 自动内存回收机制：研究结论与分阶段设计建议

日期：2026-10-19。研究基线：`c7df1945`（PR #59）。状态：**用户随后已批准首批 AUTO-MEM-01A/01B 实施，见[实施计划](2026-10-19-automatic-memory-reclamation-implementation-plan.md)；其他建议仍待独立评审。以下研究阶段结论与边界保留，不操作正在运行的 APP、不重建安装包**。

关联：[内存与启动主计划](2026-10-17-runtime-memory-optimization-plan.md)、[窗口最终销毁的现场证据](2026-10-18-viewer-window-retirement.md)、[ADR-002 资源退役契约](adr/ADR-002_preview_resource_retirement.md)。本文是后续设计的输入，不将候选 interface、参数或测试要求描述成已有能力。

## 1. 目标与结论

用户的主要痛点是图片/动画预览后，即使关闭全部预览窗口，内存仍不明显回落，重复操作继续累积。目标是让不再需要的资源及时退出所有权图，让可重建缓存与新任务分配有边界，并以可观察的结果证明回收发生，而不是周期性让内存数字暂时变小。

推荐 **确定性资源退役 + 正常期有界缓存/任务 + 合并式空闲回收 + 内存压力下抑制新分配**。`gc.collect()` 和 `malloc_zone_pressure_relief()` 只是最后两步，不能替代前面几层。

本机制不能保证任意大图、任意数量的活动预览都低于 1 GiB，也不能保证关闭后 RSS 立即回到启动值。活动内容、解码工作集、Python arena、Qt/系统图形映射和共享库都有各自成本；若目标是限制单次大图打开的峰值，还要独立实施图片渲染/解码预算。

必须保留：原图质量、完整缩放与动画、多窗口、编辑器未保存内容和撤销、后台播放、文件操作/传输、会话及标签状态。不能通过关闭活动窗口、清空当前文档或断开 VFS 达成回收；`pynput`/macOS keyboard 启动导入及网络 driver 按需加载/连接时机仍是保护项。

## 2. 研究基线 c7df1945 提供了什么，缺少什么

下表保留研究时源码事实；随后首批调度/遥测的实际变更见[实施记录](2026-10-19-automatic-memory-reclamation-batch.md)，不能把该表的旧 timer 当成当前源码仍有的行为。

| 路径 | 当前事实 | 对自动回收的含义 |
|---|---|---|
| `platform/macos_memory.py:32-45` | 完整 `gc.collect()` 后调用 `malloc_zone_pressure_relief(None, 0)`，返回 allocator 的字节数 | 没有区分 GC 数量、耗时、不可用和回收后 footprint；不是 Qt 对象扫描/销毁器 |
| `ui/main_window.py:674-679` | 每个 MainWindow 建立 60 秒 timer，timeout 直接调用上述函数 | 在 GUI 线程执行，不是“后台/仅空闲”；无事件合并与重入协调 |
| `ui/main_window.py:3013-3071` | 查看器/编辑器 closed 各安排一次 200ms 后的 compaction | 连续关窗可重复完整 GC；200ms 不是对象销毁/worker 完成的证明 |
| `_show_viewer()` | 已为这里新建的一次性窗口设置 `WA_DeleteOnClose`；拒绝关闭时保留资源 | 继续保留，不能用全局 GC 或删隐藏窗口替代入口的所有权策略 |
| `cmd_ViewLogFile()`（`:6290`） | 新建 UniversalViewerDialog 后直接 `show()`，绕开管理入口 | 后续单独核查关闭策略；不据此扩展为“所有隐藏窗口都可删除” |
| `core/thumbnail_manager.py:217-230` | 已有 `clear_memory_cache()`、`trim_memory_cache()`；`clear_cache()` **还删除磁盘 PNG** | 纯内存入口可以成为未来 adapter；自动回收禁止调用会删磁盘缓存的入口 |
| `core/fs_model.py:2835-2855` | 缩略图 manager 惰性创建；生产 `DecorationRole` 仍同步调用 get_thumbnail | 不得为了回收创建这个 singleton；正常期频繁淘汰会重新触发同步解码，需测 UI 代价 |
| `ui/icons.py`、`core/fs_model.py` | symbol 图标 256 项、文件图标 200 项上限 | 只清管理字典不能收回其他 QIcon/控件的引用；不作为 GiB 级收益来源 |
| `pdf_thumbnail_list.py:75-165` | 主线程 timer 最终渲染全部页，dict 和 item icon 都持有图像 | 需要有界渲染/重新生成契约；只 clear dict 无效，只清图标可能造成永久空白 |
| `text_panel.py:385-407` | cleanup 取消/等待当前 worker；完整旧回调隔离与已结束 worker 退役尚未完成 | 通用回收器不能擅自 delete QThread，不能把现有 wait 删除冒充非阻塞优化 |
| `ui/quick_view_panel.py:334-350,394-401`、`file_panel.py:1780-1795` | 嵌入预览换文件/退出时已有 cleanup/remove/deleteLater | 退役通知不能只覆盖顶层窗口；但也不重复 cleanup 或把仍显示的 Quick View 当缓存 |
| `vfs/session_cache.py`、`vfs_manager.py:714-725` | session/FS 缓存保存连接；clear_cache 会 close 连接 | 不是纯内存缓存，不接入通用 trim，更不能借压力告警自动断开 |

以上为源码路径事实，不是新的性能测量。上轮旧编译进程约 1.68 GiB footprint、约 880 MiB Qt Raster Backingstore 的证据仍有效，但该二进制早于本 PR；不能推算本方案将节省 880 MiB，更不能据此认定所有剩余分配都是泄漏。

原 Pascal `.doublecmd/src/fviewer.pas` 中 `frmViewerClose` 使用 `caFree`，`TThumbThread.Finish` 先终止/等待再释放，析构另释放缩略图管理器和临时文件所有者；`.doublecmd/src/uthumbnails.pas` 的 `CompactCache` 是磁盘缓存维护。可继承“所有者负责完整退役”的语义，不能把磁盘维护照搬成进程内存回收。

## 3. 三种路线的取舍

1. **加快 timer、超过 1 GiB 就全量 GC/清缓存：不推荐。** 改动小，却无法释放活对象，可能卡顿、重复解码或触发换页；单一阈值也不区分正常大图和真正泄漏。
2. **按所有权退役、分层预算及事件驱动协调：推荐。** 可以从低风险的调度/遥测起步，不改预览内容；逐个缓存接入，线程退役保留独立审查门槛。代价是必须明确每类资源的 owner 和重建契约。
3. **重型预览独立进程：长期备选，不进入首批。** 辅助进程退出可提供更强的地址空间隔离，但 GUI 仍持有的结果必须另行退役；增加 IPC、崩溃恢复、沙盒授权、签名/Nuitka 打包及启动成本。必须先证明剩余占用来自不能可靠收回的解码库/工作集，不能承诺改成子进程就零成本或全部归零。

## 4. 推荐设计：一个协调模块，资源仍由原 owner 释放

### 4.1 确定性退役是基础，不等内存告警

沿用 ADR-002：`Active → Detached → ProducerClosed → DeleteScheduled → Destroyed`，并独立记录 CloseAccepted/Hidden。接受关闭、换文件/模型、退出 Quick View 等已不需要旧内容的事件立即走现有 owner 的退役流程；不等 60 秒或 footprint 超阈值才处理。

- 当前 view、label、scene、movie、模型、缓存和 queued payload 都可能持有资源；每条路径检查完整持有链，而非只把 `_pixmap` 等字段置空。
- 拒绝关闭不产生 retired 通知。最小化/隐藏/失焦不代表资源可丢弃，后台播放与复用窗口另有契约。
- `destroyed` 发出时子对象不一定都已完成析构；这里只投递不持有窗口的标量通知，在返回正常事件循环后安排回收，不能在析构栈内直接 GC。固定 0ms/200ms 和一次事件循环 tick 都不作为“所有资源已退役”的证明。
- 迟到回调在任何写状态前检查请求 generation；断开信号并不能撤回已排队调用。回收协调器不代替此正确性防线。
- worker 取消是请求，不是完成。timeout/finished/run 返回、底层收尾和安全析构需要按各 worker/Qt 版本验证；未完成任务保留 owner，不强制终止线程，不通过 GC 销毁运行中的 QThread。[Qt 线程收尾说明](https://doc.qt.io/qt-6.8/qthread.html#isFinished)

**已知阻断点：** 上轮文本 worker 提前退役实验在联合流式回归中出现 SIGSEGV/SIGBUS/原生析构 abort，已经完整撤回。它必须先独立定位并验证，不能作为接入协调器的顺手改动；本研究不声称该问题已解决。

### 4.2 GUI 线程的进程级协调模块

候选 `core/memory_reclaim.py` 提供一个由 QApplication 持有的 `MemoryReclaimCoordinator(QObject)`，不为每个窗口建一个完整回收器。小型 interface：提交退役/压力原因、登记可选 cache adapter、停止；状态/统计供测试和诊断读取。以下职责集中在 implementation 内，而不是散落到每个关闭回调：

- 将连续请求合并成有界 reason 集合和最高优先级，不保存窗口、文件内容、图片、异常 traceback 或无限事件列表。
- 状态为 `Idle → Pending → Running → Cooldown → Idle`，退出进入 `Stopped`；Running 期间的新请求只合并为至多一次后续检查，不递归调用 GC。
- 使用 monotonic 时钟与一个可取消的 single-shot timer。候选合并窗口 250–500ms、显式完整 GC 最短间隔 30 秒；都是需要测量的初值，不是已验证的性能参数。合并不无限后移最早检查时间，防止持续通知饿死检查；连续关窗不允许每个窗口各跑一次 GC。
- 记录最近有意义的用户输入；“APP 在后台”不等于空闲。正常完整 GC 候选在至少约 2 秒无输入、无交互/退出确认的安全点运行；条件不满足则延后重检查，不强制到期执行。当前 `_has_active_operations()` 只检查部分文件 worker，不覆盖全部传输队列、预览解码和其他后台工作，不能把它单独当成全局 idle 判据；各 owner 明确自己的活动/不可淘汰状态。
- 原 60 秒 timer 可先改成低成本 pending/计数检查：没有退役/预算超限/可信压力原因就不进行完整 GC。启动装配期间不执行重回收，不提前导入未使用的 viewer/driver。
- cache adapter 的登记使用弱引用/可注销 token；注意强持有 bound method 仍会强持有 owner。Qt parent 负责销毁不等于 Python wrapper 有效；GUI owner 在销毁前注销，协调器不遍历所有 QObject 猜测可删对象。
- `aboutToQuit` 停止 timer/外部通知，拒收新任务；业务 owner 仍完成自己的退出流程。不能在事件循环结束后依赖 deleteLater，也不在析构中启动新线程/重 GC。

Qt QObject 的归属、延迟删除和已投递调用规则见 [QObject](https://doc.qt.io/qt-6.8/qobject.html#deleteLater)。不在生产回收路径手动 `processEvents()` / 全局 `sendPostedEvents()` 来“刷干净队列”，避免重入；测试可以显式排队/消费以核验时序。

### 4.3 将“资源释放”“GC”“堆页归还”分开记录

推荐顺序：owner 正常退役 → 正常事件循环处理安全销毁 → 经审查的缓存维护 → 必要时 GC → 一次 allocator relief → 延后采样。缺少某个条件时可只完成安全部分，不通过重复完整回收补偿。

- 保留 Python 默认自动 GC，不关闭、不为了漂亮的指标全局修改阈值，不启用 DEBUG_SAVEALL（它会保留诊断对象）。显式 `gc.collect()` 只在 GUI 安全点由协调器触发；不能搬进普通 worker 以隐藏卡顿，因为它可能触发包装对象/终结器释放。还要记录 `gc.callbacks` 的收集状态，避免显式收集重入；Python 文档明确收集期间再调用 collect 的效果未定义。[Python GC](https://docs.python.org/3.12/library/gc.html#gc.collect)
- 完整 GC **不能拆分成有硬上限的 4ms 时间片，也不能中途取消**。可对 adapter 的多步维护设软时间片，但每个单次析构也可能超时；GC/allocator 的实际耗时必须单独测量。若拖慢交互，降低显式 GC 频率/暂不执行，不能承诺“绝对不卡顿”。
- 当前 relief 传 `goal=0` 意味尽力最大回收，`zone=None` 检查所有 zone。后续可拆出纯 allocator 入口并测量成本，原 `compact_memory()` 保留兼容包装；有限 goal 也不是耗时上限。[Apple malloc 接口契约](https://github.com/apple-oss-distributions/libmalloc/blob/main/include/malloc/malloc.h)
- GC 返回的是对象数，allocator 返回的是报告释放的字节数；二者都不是进程 footprint 的下降量。它们也不能销毁 live QObject、强制归还所有 IOSurface 或移动活着的 Python 小对象来压缩内存。CPython 默认小对象采用 arena，libmalloc relief 不能替它重排仍有活对象的 arena。[CPython 分配器](https://docs.python.org/3.12/c-api/memory.html#the-pymalloc-allocator)

## 5. 正常期预算与压力响应必须区分

### 5.1 正常运行时：从源头避免可回收部分无界增长

为实际占用显著的缓存建立条目数与像素字节双上限，维护“可淘汰缓存、活动/固定资源、应用待办、in-flight 解码、GUI 待消费结果”五类台账。不把活动内容算成可淘汰缓存，也不把相同隐式共享像素重复计算为精确节省量。

- QImage 用 `sizeInBytes()`，QPixmap 记录来源像素成本或近似物理像素估算，不能调用不存在的 QPixmap.sizeInBytes，也不在热路径转回 QImage 计数。真实原生占用另外测。
- 字节预算覆盖结果发布前后的重叠峰值；解码尺寸估计只是 admission 提示，压缩图片全尺寸工作缓冲可能远大于最终缩略图。限制队列和结果数，不能只限制四个线程。
- 当前 150 个 96×96 RGBA 缩略图仅约 5.3 MiB，裁到 50 项理论上只减少约 3.5 MiB 的该缓存像素引用，不含解码、显示和其他持有方。因此第一批不靠砍缓存解释 GiB 级问题。
- 维护时只触及已创建、已登记且有重建保证的 adapter；不导入未使用模块、不创建 thumbnail singleton。正常期超预算时做增量 LRU/过期维护，减少冷缓存长期积累。

| 资源 | 正常期允许的处理 | 接入前置/禁止事项 |
|---|---|---|
| 一次性已关闭窗口/旧私有模型 | owner 按既有契约释放；回收器接收轻量退役通知 | 必须接受关闭、无活动消费者；不遍历隐藏窗口统一删除 |
| ThumbnailManager 内存缓存 | 经 UI 成本验证后，纯内存、增量裁剪 | 不调用 clear_cache，不取消其他 tab 共享请求；当前同步 miss 要防回收→重绘→重解码循环 |
| symbol/文件图标缓存 | 正常期按现有上限，必要时另加预算 | 优先级低，不承诺释放控件仍持有的 QIcon，不反复全部清空 |
| QPixmapCache | 可选接入，先读取实际 cacheLimit、测收益 | 只在 GUI 线程操作；Qt 6.8 默认上限 10 MiB，本身不是 GiB 来源；clear 不能消除所有像素引用。[Qt 契约](https://doc.qt.io/qt-6.8/qpixmapcache.html) |
| PDF 页缩略图 | 独立任务实现视口窗口、缓存与 item icon 联合淘汰和重新渲染 | 当前不能直接登记一个 dict.clear；保留完整页码/点击/滚动，有限提交，避免清后永久空白或立即全量重渲染 |
| 大图源像素、当前 movie/frame | 活动期间保留；换图/关闭由原 owner 退役 | 不能因压力丢原图、改画质、强停动画或丢唯一可用副本；降低渲染峰值另立任务 |
| 文本、表格、目录条目与选择 | 仅退役确已失效的代际 | 不能截断历史/行/目录，不破坏搜索/复制；分页另行设计 |
| VFS session、FS handle、在传缓冲 | 原业务生命周期关闭 | 通用 trim 禁止 disconnect/close_all/clear_cache；需要协议级 lease/借用契约后才可能讨论空闲连接淘汰 |

### 5.2 系统压力：先减少未来分配，不全量翻旧堆

Apple 的 Dispatch memory-pressure source 观察的是**系统压力**，不等同于本进程超过某个阈值。[Apple 接口](https://developer.apple.com/documentation/dispatch/dispatch_source_type_memorypressure)

**关键约束：** 本机 SDK 与 Apple libdispatch 的 `dispatch/source.h` 均说明，应在压力升高时调整未来内存行为；不应为丢弃过往缓存而遍历它们，因为触发 VM 操作可能进一步加剧压力。因此不采用“critical → 遍历所有缓存/对象 → 全部 clear → 全堆 GC”的通用应急配方。[Apple libdispatch 原文依据](https://github.com/apple-oss-distributions/libdispatch/blob/main/dispatch/source.h)

| 信号 | 建议默认动作 |
|---|---|
| 正常退役/关闭批次 | 立即按 owner 语义退役；正常期空闲合并一次必要的 GC/relief，不等待高内存 |
| 缓存预算超限，系统压力正常 | 由本缓存在插入/普通维护时增量裁剪，控制后续 admission；不启动新解码来完成回收 |
| warning | 降低**新**缓存 admission，暂停可选预读/预渲染，合并通知；维持用户当前请求，不遍历冷对象/全量清缓存 |
| critical | 进一步抑制可选新分配并丢弃尚未提交的无消费者预取意图；不销毁活动对象、不强杀线程、不触碰事务/连接；纯 allocator relief 仅在平台验证后作为独立受限动作，不默认触发全量 GC |
| 恢复 normal | 稳定一段时间后逐步恢复未来预算/预取，不立即补满缓存；压力状态与普通回收 cooldown 独立 |
| footprint 持续较高，但系统压力正常 | 只结合可淘汰预算/退役积压触发检查；若安全部分已空，不反复 GC“直到低于 1 GiB”，记录诊断并退避 |

压力等级提高时立即更新 admission 策略，不能因普通 GC 冷却而被忽略；重回收仍然不重入。恢复采用滞回，系统告警可直接升级，normal 连续稳定后才降级。高压期间暂缓全堆扫描；该阶段积累的退役原因有界保留，恢复后检查。

### 5.3 压力与进程指标的取得方式

- 首批**不引入新平台桥**，先做事件合并/遥测。现有 `atbsys` 状态流如已运行，可作为带时间戳/能力标记的辅助输入；不能为了回收而启动它、改变用户状态监控设置。没有可信压力输入时状态是 unknown：01A/01B 只能声称改进既有辅助调度，不声称具备完整的系统告警保护，不依据 unknown 启动更激进的 GC/trim。
- `src/atbsys-bridge/cmd/status/metrics.go:154-166` 通过 sysctl 读取压力；失败、未知值都会回退 nominal。`MemInfo` 也默认 nominal，因此当前消息无法区分“系统正常”和“指标读取失败”。正式用于决策前必须加有效性/新鲜度契约；`warn`/`warning` 需标准化，不能直接将 nominal 当作恢复正常的强证据。此处不另行修改系统状态工具行为。
- 长期优选经平台封装的 Dispatch source。独立只读进程探针确认本机 Python 3.12.0 / Qt 6.11.1，`objc`/`psutil` 可用，但 `dispatch` 和 `libdispatch` Python 模块均未找到；不能假设安装 PyObjC 就可直接 import 它们。需单独比较已有桥扩展与小型原生 adapter 的分发成本。
- 原生回调只传标量事件，通过明确 GUI QObject 的 queued slot 更新协调器；不能从 GCD 回调调用 Qt 控件/GC。source、callback、取消完成和解释器退出顺序必须完整管理；不在第一批用未经验证的 ctypes block/function-pointer 拼接。
- 进程指标优先评估本进程 `task_info(TASK_VM_INFO)` 的 `phys_footprint`，使用 SDK 对应结构、返回 count/错误校验并验证两种架构/沙盒；不能凭猜测硬编码 ctypes struct。RSS 只作辅助；缺失值用 unavailable，不伪造为 0。[Apple task_vm_info](https://developer.apple.com/documentation/kernel/task_vm_info_data_t)
- 产品内不高频执行 footprint/vmmap/heap，也不拿系统已用 RAM 百分比冒充压力；原生工具保留在开发验收。采样间隔候选 5–10 秒并可退避，不因监控新增明显启动/稳态开销；平台不可用时事件退役机制仍然工作。

## 6. 闭环诊断，而不是“函数调用成功即回收成功”

候选结果记录包含：原因/级别、请求合并数、已退役/等待中计数、adapter 移除项数与**估计**像素成本、GC 对象数/耗时、allocator 是否可用/返回字节/耗时、同口径的前后 footprint/RSS 及采样时间。诊断本身只保留有限标量，建议固定 64 条摘要环形记录；不能保留对象快照、路径/凭据、用户内容和无限日志。

对外区分 `skipped_busy`、`nothing_eligible`、`reclaimed`、`unsupported`、`failed`；单个 adapter 失败不阻断其他安全步骤，限频记录并可禁用该 adapter。compat wrapper 的返回 0 保持已有契约，详细结果不能把“不可用”混写成“成功释放 0 字节”。

前后 footprint 差可能为负、零或正：同期有加载、压缩、共享页/图形记账变化，不能截成正数冒充节省。下列检查分层进行：

1. **对象层：** 窗口/模型/生产者是否按声明真正销毁，queued 结果是否不再污染新状态。
2. **预算层：** 有资格淘汰部分是否有界；被活动使用方固定的成本另外列出。
3. **原生层：** 新编译版重复工作负载是否形成平台期，退役后 backing store/footprint 是否回到可复现区间。

若对象层已归零、预算已满足，但 native 指标仍随重复轮次上升，限频生成诊断线索，停止无效重回收循环；再用原生分配栈定位。不能自动重启 APP、强制 purge 系统内存、卸载 Python 模块或清空 OS 文件缓存来隐藏问题。

## 7. 候选任务与执行门槛

本表是研究建议，不是已批准的逐文件施工计划。优先做 A 小批次；B/C 要分别评审，不把“自动回收”整体标成低风险。

| Task | 范围与验收结果 | 风险 / 依赖 |
|---|---|---|
| AUTO-MEM-01A | 合并 `_show_viewer/_show_editor` 关闭请求和 60 秒检查为进程级协调；空闲/重入/冷却/退出控制，保留现有 compact_memory 兼容入口 | 低到中；先补调度时序测试，不改任何 worker/预览内容；替换旧 timer 测试契约 |
| AUTO-MEM-01B | 分开记录 GC/allocator 的耗时与结果、能力缺失；无效重复检查退避 | 低；保持采样可失败，不在热路径导入重模块；与 01A 分别验证 |
| AUTO-MEM-02 | 审查日志查看器等绕过管理入口的临时窗口；嵌入 Quick View/旧模型退役只发轻量通知 | 各入口低到中；拒绝关闭/重开/临时文件/多实例逐项回归，不全局 DeleteOnClose |
| AUTO-MEM-03 | 正常期纯内存 cache adapter，惰性登记、增量裁剪、预算/固定引用统计；优先已有 thumbnail 入口 | 中；先证实收益大于重新解码/卡顿代价；不含磁盘清理/PDF/VFS |
| AUTO-MEM-04 | 压力输入有效性/新鲜度、GUI 投递、滞回与未来 admission；必要时增加原生 adapter | 中；先验证 ARM/x86、Qt/Nuitka、签名/沙盒、取消与退出；不依赖可选 atbsys 一直在线 |
| AUTO-MEM-05 | 缩略图/PDF 有限待办、结果预算、视口/消费者 generation 和重建；系统告警下减少可选分配 | 中到高；复用 MEM-QW-03/04 的设计，不能靠通用回收器补救既有调度缺陷 |
| AUTO-MEM-06 | 完整文本 callback/worker 安全退役 | **暂缓**；对应 MEM-FIX-01，先解释上轮原生崩溃再独立设计；不强制 finished→deleteLater 补丁 |
| AUTO-MEM-VERIFY | 两份可追踪编译产物的生命周期/原生内存/交互 A/B | 必须；低风险源码测试不代替发布验收 |

## 8. 实施前必须补的测试与验收

- **调度确定性：** 注入时钟/采样/allocator，100 个连续退役请求只形成一个可执行批次；Running 内新请求不递归；持续无变化不做重回收；忙碌、冷却、高压升级/恢复、休眠唤醒和退出不丢状态/积累 timer。测试不靠真实 sleep 等待 30/60 秒。
- **引用与 Qt：** 登记 adapter 不保活 owner，不创建未使用 singleton；回调不捕获完整 viewer；关闭被拒绝时保持内容；多窗口有一个仍活动；接受关闭后处理 DeferredDelete 检查真实 C++ 有效性。异常 adapter 不破坏其他 owner；重入/析构期间请求只入队。
- **缓存正确性：** 纯内存维护不删除磁盘文件、不改变活动像素；插入/共享引用/零预算/重绘 miss 均可用；PDF 在独立改造后验证 icon/cache 同时退役、可重新生成且无全量任务风暴。
- **压力输入：** unknown/过期/不可用不变成 normal 或高压；GCD/bridge 只到 GUI slot；高压时不遍历旧缓存、不跑全量 GC，未来可选分配下降；恢复不立即补满；明确不取消传输、不关闭 session、不改 keyboard/driver 时机。
- **线程路径：** 快速换文件/编码/tail、迟到的所有类别结果、慢 I/O、关闭和退出分别验证；未完成 worker 仍被安全 owner 持有。MEM-FIX-01 独立解决前不扩大自动回收到这些 QThread。
- **原生 A/B：** 固定工具链与样本，用基线/候选 Nuitka 包分别测启动、图片/动画反复预览、普通与高倍缩放、20/50 次关闭、日志入口、嵌入预览、远程临时文件；记录窗口/模型/Qt backing store 数及关闭后 1/5 分钟同口径指标。每种负载多次运行，报告稳态增长斜率和噪声，不能只挑单次下降。
- **交互成本：** 同时报告输入/绘制延迟、GC/relief/adapter 最长与分位耗时、重复预览/滚动的缓存命中损失、启动首帧与可操作时间。对照实验验证收益大于测量波动；达不到则禁用该批次，不用“回收调用次数增加”作为成功标准。

新测试按仓库规范进入 `tests/codereview/<timestamp>/`，使用隔离配置、合成文件与沙盒保护用户目录。正常的发布验收之外，系统压力策略用可注入事件验证；不要为了测试对用户机器施加人工内存压力。

## 9. 本轮范围与下一步

本轮完成源码/既有设计复核、原 Pascal 资源所有权对照、Qt/Python/Apple 一手资料核查及独立解释器的模块可用性检查；**没有新增产品代码、执行当前 APP 的强制回收、运行新回归或重做编译版内存测量**。此前 2632 passed / 3 skipped / 1 deselected 是 `c7df1945` 的历史源码验证，不是本设计的测试结果。

建议先评审 AUTO-MEM-01A/01B：它们把现有“无条件反复 GC”改成可合并、可观察的保守辅助机制。缓存预算、压力 bridge、PDF/缩略图与完整 worker 回收保持独立门槛。预期先获得更可靠的退役与更少无效回收，不承诺仅靠调度模块解决全部 GiB 占用。
