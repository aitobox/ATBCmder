# ATBCmder 运行时内存与启动性能优化计划

**日期：** 2026-10-17

**状态：** 2026-10-18 首批五项优化已完成（当时全套测试 2593 项通过、3 项跳过，见[首批记录](2026-10-18-low-risk-optimization-batch.md)）。[实施后质询](2026-10-18-post-implementation-grill-review.md)新增的图片关闭/面板状态、表格通知、SQLite 和异常绘制五类修复也已实现：31 项新增回归及独立审查通过；项目级验证 2623 项通过、3 项因缺少 lupa 跳过、1 项本机私人文档用例明确排除，详见[第二批记录](2026-10-18-preview-resource-fixes.md)。编译版 1 GiB 工作流贡献、内存降幅、启动收益及窗口壳/渲染架构仍待独立验证。

**目标：** 在不删减现有功能的前提下，定位并降低 Nuitka macOS 版本的常驻/高峰内存与冷启动延迟，避免长期增长和窗口关闭后资源滞留。

**最新现场与后续实施：** 2026-10-18 晚间在用户关闭全部预览后实际测得 footprint 约 1.68 GiB，其中明确标记的 Qt Raster Backingstore 约 880 MiB。窗口最终销毁由候选升级为本批重点：仅在 `_show_viewer()` 管理的新建查看器入口启用接受关闭后销毁，并保护拒绝关闭；完整文本 worker 提前回收实验因原生析构崩溃撤回，仅保留过期追加结果的状态写入顺序修复。新增 9 项正式回归及独立审查通过；最终项目级 2632 项通过、3 项因缺少 lupa 跳过、1 项私人文档用例明确排除。详见[现场证据与保守实施记录](2026-10-18-viewer-window-retirement.md)；编译版收益仍待 A/B。

**2026-10-19 自动回收：** [研究建议](2026-10-19-automatic-memory-reclamation-research.md)随后经用户批准，[首批 AUTO-MEM-01A/01B](2026-10-19-automatic-memory-reclamation-batch.md)已实现，新增 37 项回归；独立审查两项重要发现均已失败优先修复，联合回归 109 项通过，最终项目级 **2669 passed / 3 skipped / 1 deselected，零失败**。现在由 QApplication 共享协调器合并关闭请求、等待交互空闲并冷却/退避，60 秒 timer 不再无条件完整 GC；GC、allocator 和 RSS 各自记录，不视为 footprint 节省。缓存、平台桥、PDF/缩略图和完整文本 worker 退役继续独立设门槛，均未在本批实施；尤其没有系统压力输入，不声称具备 warning/critical 响应。Apple libdispatch 警示压力告警时遍历丢弃旧缓存可能加剧 VM 压力，不能采用通用全量清理配方。

## 结论摘要

当前代码已经包含多项内存措施：重型对话框代理懒加载、Universal Viewer 按扩展名加载面板、`ui` 包的惰性导出、默认 Nuitka 构建排除 Qt WebEngine、缩略图线程池上限为 4、缩略图数量上限为 150、扩展名图标 LRU 上限为 200，以及关闭窗口后的 GC / macOS 堆回收。因此，单纯再做一轮“延迟导入”或删除 Nuitka 包含项，既可能重复已有工作，也未必能降低运行时内存。

已对正在运行的编译版 `/Applications/ATBCmder.app` 做只读采样：PID 70468，版本 2.3.7 (1318)，ARM64，bundle id `com.aitobox.atbcmder`。进程启动后约 21–112 秒，`ps` RSS 约 405–592 MiB，`vmmap` Physical footprint 约 324–517 MiB，采样期间峰值从 337 MiB 增至 547 MiB；因此本次没有观察到 RSS 或 Physical footprint 超过 1 GiB。最后一次 `vmmap` 的汇总 `TOTAL RESIDENT` 为约 1.1 GiB，但这是另一种映射区域汇总口径，不能与 RSS 或 Physical footprint 混为一谈。约 14–112 秒间 IOSurface resident 从约 62 MiB 增至 168 MiB，只是需要与窗口大小/绘制事件对齐的辅助信号，不足以单独证明泄漏或归因到某项功能。此次没有记录具体 UI 操作/文件工作负载，也没有等到稳定空闲态，因此不能据此排除用户所说的 1 GiB 场景。

第二轮代码复核发现两个值得优先验证的调用路径：默认属性轮询可能因目录大小哨兵值不一致而每 30 秒误触发整目录刷新；缩略图视图在模型数据请求中同步解码，现有 `request_async()` 的缓存未命中路径也会先同步生成。前者是低风险、高收益修复候选，后者潜在收益高但需改为真正有界的异步处理，列为中风险任务。两者都不能在没有工作负载对照的情况下直接归因为此次启动期内存上升。

仓库中的 ADR-001 曾记录启动 RSS 70–110 MB、重负载峰值 220–280 MB；它与本次启动期采样的 RSS/footprint 数字和当前“运行时超过 1 GB”的报告均不宜直接横向比较，且初次复核时 ADR 部分描述与实现不同（例如 `compact_memory()` 未调用图标缓存清理，当时主窗口计时器每 60 秒无条件运行；该调度后来由 2026-10-19 首批协调器替换）。下面的风险排序来自代码路径审计和有限的现场信号，不能代替根因归属。第一步仍是在用户实际看到超过 1 GiB 的构建、指标口径和工作流上建立可复现基线。

启动性能复核中，开发环境一次 `import atbcmder.main` 累计约 1.56 秒，其中 `pynput`/Darwin keyboard backend 约 0.55 秒，VFS 相关模块也出现在启动导入链中。用户已明确这两处行为均为功能要求：必须保留 `pynput`/macOS 键盘后端的启动导入，以及网络 VFS 驱动的按需加载语义；因此相关耗时仅作为背景数据，不登记为优化任务，也不得通过延迟导入或改动驱动加载策略来压缩。多标签会话恢复可能影响首屏，先测量编译版冷启动，再决定是否存在不触及上述约束的优化空间。

第三轮做了启动主路径、双面板初始化、会话恢复、工具栏、状态服务、拖拽缓存、驱动列表和大型预览缓存的交叉复核。新发现的快赢不是删依赖：工具栏在进入事件循环前完整构建两次；两个面板会重复枚举卷/云盘/保存的连接，且每侧重复读取连接配置；会话恢复会逐个激活新标签，重复重绘面包屑、查询容量并创建待删除的 UI 对象。它们都不需要改变 `pynput` 的启动导入、VFS driver 注册/按需加载或连接建立语义。另发现 PDF 缩略图列表会最终渲染并缓存全部页，属于高页数文档的内存增长候选，但实施风险高于上述快赢。

第四轮沿入口、会话、模型、预览、缓存与构建边界再次交叉检查，新增三个**条件性**候选：结构化数据预览在已经建好 Qt 树后仍持有完整解析对象（大 JSON/TOML/YAML/XML/Plist 的稳态内存）；恢复首个标签前先按配置路径启动一次导航，随后又按会话路径启动一次导航（慢路径的重复 `isdir` 检查和线程对象）；最大化会话在构造主窗口的中途先显示，入口结束时再次显示（最大化启动路径的重复 native show/layout 可能性）。前一项有直接的无后续读取证据；后两项的端到端收益仍需 trace 验证，尤其**不能把两次 `navigate_to()` 直接写成两次完整目录扫描**：启动前 Qt 事件循环尚未运行，旧导航结果可能在真正扫描前被 token 丢弃。

**执行排序修正：** 下文 P1/P2 是代码风险与潜在收益的**候选标签**，不是对用户 1 GiB 根因的认定，也不是无条件施工顺序。阶段 0 先按真实工作流归因：若峰值来自文本/tail、结构化数据、PDF、云盘传输或大目录，就把该路径排在毫秒级启动快赢之前。只有有确定重复工作且回归边界清楚的修复可作为独立小批次先做；跨线程、后台标签惰性扫描、虚拟化列表和窗口生命周期重构必须独立设计、实测及验收，不与低风险任务合并。

第五轮新增的重点不是继续缩减导入：表格预览切换 sheet 后旧模型仍持有已加载行；文本加载的旧 queued 回调能在 `cleanup()` 后重新填充文档，已结束 worker 也未及时销毁；文本搜索对全部匹配创建高亮对象并随光标移动整批重建。前两类已有独立 Qt 小样本复现，后者已量测小样本交互成本。另纠正图像字节预算的不存在 API、PDF 请求队列取消假设、拖拽清理的多进程安全及首帧测量口径。详见第五轮任务；均不能据此宣称已定位编译版 1 GiB 根因。

## 运行时采样记录

采样时间为 2026-10-17 09:01–09:04（+0800）。主进程启动时间为 09:01:10.395；采样期间未向应用发送输入，也未主动打开文件或预览。**窗口是否有用户操作、启动恢复了什么会话、当前界面内容均未确认**，故本记录只代表这次启动期观察，不应标为“空闲基线”。下表各行均为主进程；另发现一个 `atbsys status --interval 1.0 --json` 子进程，后续补充采样单独列出。

| 启动后约 | `ps` RSS | `vmmap` Physical footprint | `vmmap` footprint peak | IOSurface resident |
|---:|---:|---:|---:|---:|
| 21 秒 | 405.0 MiB | 323.6 MiB | 336.8 MiB | 未保留该次明细 |
| 35 秒 | 461.5 MiB | 372.6 MiB | 385.3 MiB | 60.2 MiB |
| 71 秒 | 592.1 MiB | 466.7 MiB | 484.2 MiB | 140.6 MiB |
| 112 秒 | 569.0 MiB | 516.5 MiB | 546.9 MiB | 168.0 MiB |

另在启动后约 14 秒采到 Physical footprint 324.1 MiB、当时峰值 336.8 MiB、IOSurface resident 61.9 MiB。启动后约 171 秒的进程树复核中，主进程 RSS 为 331.1 MiB、Physical footprint 为 486.8 MiB（峰值仍为 546.9 MiB）；`atbsys` 子进程 RSS 为 13.7 MiB、Physical footprint 为 10.2 MiB，且未发现它的子进程。该时点父子进程 RSS 简单相加约 344.8 MiB；Footprint 若按进程相加约 497.0 MiB，仅表示逐进程指标之和，不保证去重共享页。

在启动后约 112 秒，主进程 `vmmap` 最后一行区域汇总 `TOTAL RESIDENT` 约 1.1 GiB，而 `ps` RSS 为约 569 MiB、Physical footprint 为 516.5 MiB；`ps` VSZ 约 467 GiB 也只是虚拟地址空间量级，不是实际 RAM 使用量。报告内存数字时必须写明工具与字段，不能把 `vmmap TOTAL RESIDENT`、RSS、Physical footprint 或虚拟大小相互替代。

**现场判断：** 主进程 Physical footprint 在约 21–112 秒持续上升，虽然 RSS 最后一个样本回落；随后在约 171 秒时 footprint 回落约 30 MiB，RSS 也继续回落。同时 IOSurface resident 明显增加。应优先在同一构建上记录用户实际工作流及窗口/面板/缩略图/预览操作时间线；若 IOSurface 与异常增量和关闭后不回落呈现相关性，再用 Instruments VM Tracker / Allocations 及 `vmmap` 分解。当前证据不能证明图形表面是根因。要解释用户报告的“超过 1 GiB”，还需确认该数字来自 Activity Monitor 的哪个列/工具，以及对应的操作和打开文件。

## 已确认的优化点（修改前问题清单）

下表保留排查时的代码状态；当前是否已实施以各 Task 的状态和首批实施记录为准，不能把已修复的历史证据当成仍待修改的代码。

| 优先级 | 观察 | 影响判断 | 主要位置 |
|---|---|---|---|
| P0 | 已找到编译主进程并采到启动期指标，但没有记录用户报告的 1 GiB 读数来源、对应工作负载或稳定态；旧 ADR 的口径/构建也不明 | 目前无法断言超过 1 GiB 来自泄漏、正常峰值、Qt 原生图像内存，还是指标口径差异 | `docs/wiki/design/adr/ADR-001_pyside6_memory_optimization.md`、`src/atbcmder/platform/macos_memory.py`、`src/atbcmder/ui/main_window.py` |
| P0（指标核对） | 本次启动样本的 Physical footprint 在约 21–112 秒从 323.6 MiB 上升至 516.5 MiB，footprint peak 达 546.9 MiB；IOSurface resident 从约 62 MiB 增至 168 MiB，但 UI 工作负载未知 | 先复现用户的 1 GiB 工作流和测量口径；IOSurface 可随窗口尺寸、Retina 图层与 Qt 绘制正常增长，只有与异常稳态/峰值及操作时间线相关时才深入分解，不能单独作为泄漏归因。`vmmap TOTAL RESIDENT` 约 1.1 GiB 不应直接视为 footprint | `vmmap -summary` 现场采样；有相关性时再用 Instruments VM Tracker / Allocations 分解 |
| P1 | 属性轮询默认开启（30 秒）；`FileEntry` 将目录大小规范化为 `-1`，但 `_poll_attributes()` 比较的是 `DirEntry.stat().st_size` 原始值 | 普通子目录的真实 `st_size` 与 `-1` 不同，可能使每次轮询都误判变化并完整重载目录；多标签下会重复扫描并制造周期性分配/峰值。该路径与本次启动增长是否相关仍需用实测工作目录确认 | `src/atbcmder/core/fs_model.py:99-109,1009-1018,1092-1128`；现有测试 `tests/test_auto_refresh.py:83-97` 只覆盖普通文件 |
| P1 | `NavigationHistory.push()` 直接向选择/光标字典写入；裁剪逻辑只在 `save_selection()` / `save_cursor()` 中调用 | 长时间跨越大量不同目录导航时，历史栈虽有上限，两个辅助缓存仍可能持续增长。单独看它们不太可能解释一次 1 GB 峰值，但这是边界明确、低风险的长期增长候选 | `src/atbcmder/core/navigation_history.py:40-67,114-137`；调用点 `src/atbcmder/core/fs_model.py:1507-1515` |
| P1 | 静态图片查看器和 Universal Viewer 图片面板直接读取原图，再转成 `QPixmap`；查看器保留当前 pixmap 以支持缩放 | 高分辨率图片可能在解码、格式转换、缩放和动画期间同时占用多份像素缓冲；风险集中于图片查看工作流，不代表空闲启动必然如此 | `src/atbcmder/ui/image_viewer.py:245-266`、`src/atbcmder/ui/universal_viewer/image_panel.py:327-349` |
| P1 | 缩略图视图的 `DecorationRole` 直接在模型 `data()` 中调用同步 `get_thumbnail()`；已有 `request_async()` 在缓存未命中时也先调用会同步生成的 `get_thumbnail()`，且代码库没有调用 `request_async()` 的位置 | 缓存未命中时原图解码、转换和落盘发生在 UI 查询路径，可能卡 UI 并产生全尺寸解码峰值；真正异步化有较高潜在收益，但需限制并发、处理过期结果，属于中风险改造。96×96、RGBA、150 张的常驻像素预算约 5.3 MiB，单纯降低缓存数量收益有限 | `src/atbcmder/core/fs_model.py:1317-1325,2841-2853`、`src/atbcmder/core/thumbnail_manager.py:123-155,157-201,243-265` |
| P1 | Notebook 预览使用 `json.load()` 载入完整文件，再构造完整 HTML；PPTX 预览保留完整 Presentation、slides 列表和所有卡片 HTML | 含大量嵌入图片/输出或页数很多的文档会同时持有源对象与渲染结果，可能造成大峰值 | `src/atbcmder/ui/universal_viewer/notebook_panel.py:299-335`、`src/atbcmder/ui/universal_viewer/presentation_panel.py:694-730`；Markdown 也有整文件读取路径 |
| P2 | 每个文件标签页创建独立 `FileSystemModel`；每个模型保存 `_all_entries` 和 `_entries` 两个列表，普通目录未设条目上限 | 两个列表至少重复保存引用数组；每个标签还保留自己的 `FileEntry` 与视图对象。大目录和大量打开的标签会按标签数累积元数据。扁平视图的默认 50,000 上限不覆盖普通目录 | `src/atbcmder/ui/file_panel.py:1057-1077,2386-2427`、`src/atbcmder/core/fs_model.py:798-817,2116-2127` |
| P2 | 开启 Finder 颜色标签后，每个模型会为当前目录启动扫描，并缓存路径到标签的映射 | 特性默认关闭；启用且目录很大时会增加一份路径字典和标签对象，需在该配置下单独量测 | `src/atbcmder/core/fs_model.py:854-865,890-929` |
| P2 | 主窗口已经延迟加载不少重型对话框，但仍有固定导入；Nuitka 显式打包了 NumPy、OpenCV、Pillow 等可选依赖 | `--include-package` 主要决定包是否进入构建产物，不等于启动时全部导入。只有确认它们出现在实际运行导入链、或形成可测量的原生常驻内存后，才应调整导入边界或构建参数 | `src/atbcmder/ui/main_window.py:19-74`、`scripts/build_app_nuitka.sh:44-87` |
| P1 | `ToolbarManager` 构造、工具栏定义读取及主工具栏完整建造在首屏前分别发生多次；第一次创建的动作/控件仅 `deleteLater()` | 每次都会创建 QAction、QToolButton、QMenu、图标及富提示关联。事件循环尚未启动时，第一套 Qt 对象不能及时处理延迟销毁，形成启动 CPU 与临时原生内存峰值 | `src/atbcmder/ui/main_window.py:923-927,1560-1652,1685-1695`、`src/atbcmder/core/toolbar_manager.py:52-65` |
| P1 | 左右 `FilePanel` 在构造时独立同步构造相同驱动列表；每侧还会使 `ConnectionManager.load()` 执行两次 | 会重复枚举 mount、解析原生卷名/图标、探测本地云盘、读取 VFS 配置；不连接网络驱动，但会在首屏前做不必要的同步磁盘/配置工作 | `src/atbcmder/ui/file_panel.py:1705,1804-1911`、`src/atbcmder/utils/drive_utils.py:63-160,230-290`、`src/atbcmder/vfs/connection_manager.py:68-76` |
| P1（多标签条件性） | 会话恢复的循环每增加一个 tab 都切到该 tab；`_on_tab_changed()` 随之重复更新路径/面包屑、查询容量、申请列宽/焦点 | 不改变标签本身的创建或目录加载，但会产生无用户可见价值的中间激活；面包屑旧控件与其他 Qt 对象在首次事件循环前也会累积待删除对象 | `src/atbcmder/ui/file_panel.py:2386-2427,2571-2609`、`src/atbcmder/core/file_ops.py:1249-1340` |
| P1（高页数 PDF 条件性） | PDF 缩略图组件将所有页排入 20 ms 批处理队列，并以无上限字典保存每页 `QPixmap` | 按 130×170 RGBA 示例，1,000 页约 84 MiB；现有纵向分支并未同时限宽，近方形页可达约 170×170，不能将 84 MiB 当硬上界。Qt item 图标也可能继续持有像素，须按实际输出计量 | `src/atbcmder/ui/universal_viewer/pdf_thumbnail_list.py:25-32,75-170` |

## 本轮复核：低风险 / 高收益候选任务

以下任务来自对实际调用路径及现有测试的复核；先处理能证明的无效工作，暂不做全局降缓存或删功能依赖。收益均需用阶段 0 的同一工作目录/构建复测，不把代码层面的推断冒充成已测得的 MiB 数。

### Task MEM-QW-01：消除目录属性轮询的周期性误刷新

**优先级：P1｜风险：低到中｜预期收益：高（适用于默认开启轮询且含子目录的标签）**

- **代码证据：** `FileEntry.__init__()` 对目录将 `size` 设置为 `-1`，但 `mtime` 取自 `entry.stat(follow_symlinks=False)`（`src/atbcmder/core/fs_model.py:99-109`）；`_update_attr_snapshot()` 却把可变的 `FileEntry.size/mtime` 当作文件系统基线（`:1092-1095`），`_poll_attributes()` 用默认跟随链接的 `DirEntry.stat()` 比较原始 `st_size/mtime`（`:1108-1128`）。普通目录大小哨兵与原始大小不等；指向目录的符号链接还可能因 follow 规则不一致而反复误判。`calculate_dir_size()` 会原地写回可见目录的 `entry.size`（`:2642-2651`）；它不会立即更新快照，但随后 watcher 刷新会保留该计算值并重建快照（`:2315-2324,2408`），再次污染轮询基线。默认配置 `watch_attributes_change=true`、间隔 30 秒（`src/atbcmder/core/config.py:104-111`）。
- **影响链：** 每个仍开启轮询的目录模型/标签可能周期性重新扫描整个目录，重建 `FileEntry`、模型列表和属性快照。它更确定地增加 I/O、CPU 和瞬时分配；是否造成观测到的常驻增长仍要验证。
- **实施：** 从不可变的文件系统属性建立快照，不再由显示用、可能被计算目录大小改写的 `FileEntry.size` 提供基线；快照与轮询必须使用一致的 `follow_symlinks` 规则。先以现有行为测试确定符号链接目标变化是否需要触发刷新；若需要，显式记录/比较链接与目标的不同属性，不能简单一律改为 no-follow。普通文件仍检测大小与 mtime，目录与 symlink 仍检测有意义的变化；不要关闭默认属性监控来绕过误判。后台 Tab 是否暂停轮询另列独立实验，不能混入此低风险修复。
- **补充边界：** 优先复用目录扫描时取得的原始属性并与该批目录结果一起发布；不要在 GUI 线程额外全量 `stat()` 一遍以建立快照，也不要在应用重新激活时先采新快照、再比较而吞掉后台变化。导航 generation 不匹配、扫描失败/取消或权限导致结果不完整时，不得把半成品当作新的完整基线；文件名集合与属性基线应属于同一次有效扫描。
- **回归测试：** 扩展 `tests/test_auto_refresh.py`：稳定目录含子目录时轮询不触发 `_do_refresh()`；直接文件大小/mtime 改变、直接子项新增/删除仍能触发；覆盖隐藏项配置、权限错误、符号链接本身/目标变化、计算目录大小→watcher 刷新→连续轮询、重复多个轮询周期。现有 `test_poll_attributes_no_false_positive` 只创建文件，未能发现目录分支。
- **验收：** 未变化的含子目录样本连续轮询至少 3 次不重载；真实变化仍按设置刷新；在相同大目录、多标签场景下比较刷新次数、CPU/I/O 以及 RSS/Physical footprint 峰值和稳态。

### Task MEM-QW-02：让所有导航历史缓存写入都经过既有上限

**优先级：P2｜风险：低｜预期收益：中（长时间导航且选择集合较大时更明显）**

**2026-10-18 实施：** 已让 `push()` 的两条写入路径复用既有 save 方法；250 个不同目录回归验证两个缓存均截到 200，保留选择集合引用、空选择、back/forward 和信号语义。详见实施记录 Task 1；下述代码证据为修改前状态。

- **代码证据：** `push()` 在同路径和切换路径分支都直接写 `_selection_cache` / `_cursor_cache`（`src/atbcmder/core/navigation_history.py:40-55`）；类中已有 `MAX_CACHE_ENTRIES=200` 和 `_bound_cache()`，但仅 `save_selection()` / `save_cursor()` 会调用（`:114-137`）。FileSystemModel 将选择集合和光标随导航传给 `push()`。
- **实施：** 统一 push 与 save 方法的缓存写入/裁剪路径，保持现有 200 条缓存上限及当前 back/forward 栈语义；不要为省内存改动用户可见的历史栈长度。
- **回归测试：** 在历史测试中导航超过 200 个不同目录并保存非空选择/光标，验证两个缓存都有界；最近仍在缓存范围的路径可以恢复；back/forward、重复当前路径、空选择、清空历史行为不变。
- **验收：** 缓存长度永不超过既有上限；长导航后缓存大小稳定，不随导航次数继续增长。

### Task MEM-QW-03：缩略图走真正的有界异步解码

**优先级：P1（条件性）｜风险：中｜预期收益：高（仅在缩略图视图和未缓存大图工作流）**

- **代码证据：** `FileSystemModel.data()` 的装饰角色同步调用 `_thumbnail_for_entry()`，后者同步调用 `get_thumbnail()`；缓存未命中会执行完整 `_generate()`，再转 `QPixmap` 并写磁盘（`src/atbcmder/core/fs_model.py:1317-1325,2841-2853`；`src/atbcmder/core/thumbnail_manager.py:123-155`）。`request_async()` 先调用相同的 `get_thumbnail()`，所以未命中时会在启动 worker 前同步解码（`:157-178`）；当前没有生产调用点。即使修掉这条同步 miss，`_on_done()` 仍负责把结果转 `QPixmap` 并调用 `pixmap.save()` 压缩/写入 PNG（`:179-200`），需要验证回调的实际执行线程并把 GUI 更新限定在主线程。`set_thumbnail_mode()` 还为每个模型创建 `_thumb_mgr`，但实际数据路径使用模块级 singleton（`fs_model.py:2005-2014,2836-2851`）。
- **实施：** 保留同步 `get_thumbnail()` 的现有契约供其他调用方使用；视图侧分离快速缓存查询与真正异步 miss。工作线程只处理 `QImage` 解码、缩放及磁盘编码/写入，主线程只处理 `QPixmap` 转换、有限内存缓存和仍有效行的刷新；不得把 `QPixmap` 移到 worker。显式用具有主线程 affinity 的接收者处理完成信号，并做线程断言。用**可见行优先、有限待办队列、目录/视口 generation、离开视口时取消或跳过未开始任务**避免快速滚动留下数百个过期工作；保留有限公平性，不能让可见页持续饥饿。任务和 QImage 在取消/关闭后须可回收；磁盘缓存写入使用临时文件/原子替换及原文件 mtime 校验，避免半写文件或旧图覆盖新图。先量测再设解码并发与像素字节预算。复用一个明确的 manager 生命周期，避免无用的每标签 manager。
- **调度闭环：** GUI 快速查询只读已解码内存缓存，磁盘 PNG 命中也放到 worker；不能用“缓存文件很小”保证慢卷/磁盘无阻塞。应用层待办、正在解码、**已完成但尚未被 GUI 消费的 QImage** 都计入预算，不能只限制线程数。跨标签去重采用资源键（路径/尺寸/文件版本）与订阅者身份分离：关闭一个 tab 只退订它自己的请求，不能按路径前缀取消另一个 tab 的同图请求；完成时按当前行映射及 generation 更新，不能持有旧 row/QModelIndex。`waitForDone(200)` 返回超时不代表 worker 已停止，释放 manager/pool 必须有存活 owner 负责最终收尾，禁止销毁仍工作的对象或靠强杀线程退出。
- **回归测试：** 缓存命中、磁盘缓存命中、miss/磁盘 PNG 保存均不阻塞 GUI、主线程回调断言、重复请求去重、快速滚动与可见行优先、队列上限、切换目录/关闭标签后的迟到结果、文件在解码中被替换、损坏/删除文件、透明图与方向处理。缩略图最终仍出现，失败时保留原系统图标行为。
- **验收：** 同一超大图片集和连续滚动场景下测 UI 响应、解码并发数及峰值 Footprint；同时确认实际像素尺寸、EXIF/透明度、失败 fallback 和缓存命中行为未退化。

### Task MEM-QW-04：给 PDF 页缩略图建立可验证的可见区缓存上限

**优先级：P1（高页数 PDF 条件性）｜风险：中（有界缓存）/高（跨线程渲染与列表虚拟化）｜预期收益：高（数百页以上文档，待实测）**

- **代码证据：** `PdfThumbnailList.setDocument()` 为每一页创建 item，并把所有页号加入 `_render_queue`；定时器每 20 ms 渲染两页，队列最终会耗尽（`src/atbcmder/ui/universal_viewer/pdf_thumbnail_list.py:75-102,115-125`）。`_render_page_thumbnail()` 将结果保存到无上限 `dict[int, QPixmap]`（`:127-170`）。130×170 RGBA 的示例像素成本为 88,400 bytes（约 86 KiB），1,000 页约 84 MiB；但当前纵向分支以高 170 计算宽，近方形页可达约 170×170（1,000 页约 110 MiB），不能用名义 iconSize 当实际像素硬上限。给 item 设置 `QIcon(pixmap)` 后，不能假设只清空 `_cache` 就一定释放像素，必须一并验证持有关系。
- **影响链：** 组件名称和注释称“lazy asynchronous/batched”，但实际是 GUI 线程上的 `QTimer` 每 20 ms 最多同步调用两次 `QPdfDocument.render()`，然后最终渲染并持有全部页；复杂页可能阻塞事件循环。`setDocument()` 还预先创建每页一个 `QListWidgetItem`，滚动时 `_on_scroll()` 逐页检查可见性（`src/atbcmder/ui/universal_viewer/pdf_thumbnail_list.py:75-102,112-180`）。这些路径不影响应用冷启动，不能称作后台 CPU 工作；item 本身的内存贡献与渲染像素应分开测，不能先假定是 1 GiB 根因。
- **实施 A（先做）：** 将渲染队列限定为可见区域、当前页及有限预读窗口；使用明确的 LRU 条目/字节预算。驱逐时把对应不可见 item 恢复为共享占位图标，确保 Qt item 不继续强持有被驱逐的像素；滚回该页时重新排队。保留页数、页码、点击跳转、当前页同步、滚动、关闭文档释放或 QtPdf 不可用时的降级行为。`QPixmap` **没有** `sizeInBytes()`：在转 pixmap 前记录 `QImage.sizeInBytes()` 作为像素预算，结合 `cacheKey()`/Instruments 验证图标持有关系；这不是 GPU/原生分配的精确计数，也不要为统计在热路径反复 `toImage()`。隐藏侧栏或未选中缩略图页签时暂停预取，显示、resize 和滚动后重新计算可见集；预算必须容纳当前可见集，不能让可见页被立即驱逐后反复渲染。
- **实施 B（仅在 A 后仍有明显卡顿/元数据开销时）：** 优先验证项目使用的 PySide6/Qt 版本与 Nuitka 构建是否支持官方 `QPdfPageRenderer`，并显式选择 `MultiThreaded`（默认是 `SingleThreaded`）；当前开发环境 PySide6 6.11.1 可导入该类。不要直接从任意 `QRunnable` 跨线程调用现有、隶属 GUI 线程的 `QPdfDocument`，也不要在 worker 中创建/传递 `QPixmap`。若证实大量 `QListWidgetItem` 或逐页可见性遍历是主要成本，再单列 `QListView + QAbstractListModel` 虚拟化设计，作为高风险架构任务而非快赢。
- **B 的必要前置设计：** 已核对的 `QPdfPageRenderer` 公开 API 有 `requestPage()`、无逐请求取消方法；必须在应用层保留有限待办，仅向 renderer 提交少量 in-flight 请求，不能把全部页提交后再假定能取消。结果以 renderer 身份、requestId 和文档 generation 联合校验。`PdfPanel` 会复用同一个 `QPdfDocument` 加载新路径（`pdf_panel.py:436-454`），所以只比较 document 指针不够；加载、关闭前停止提交，并验证 renderer 与 doc 的解除绑定/释放顺序。`setDocument(None)` 本身不能未经验证便当作所有工作已结束的证明。ARM64 开发环境可导入也不等于 x86_64 的 Qt 6.8/6.9 或两个 Nuitka 包通过兼容验收。
- **回归测试：** 以可控 fake/真实 `QPdfDocument` 覆盖 1、边界值、数百页，横/竖/近方形页面、窗口 resize 和 DPR；验证首次可见页优先、滚动到远页、回滚重渲染、当前页显示、队列去重、快速切文档/关闭时停止 timer、隐藏侧栏不预取、失败占位，以及 cache/图标/待消费结果不超预算。若进入 B，再加 renderer 身份/requestId/generation、防旧文档回调污染、密码 PDF、快速关闭、Nuitka QtPdf 打包，以及虚拟模型页数/页码/选中/键盘导航一致性测试。补充 `tests/ui/test_pdf_panel.py` 或专用 `tests/test_pdf_thumbnail_list.py`。
- **验收：** 对固定 500/1,000 页 PDF，记录打开后 10 秒、滚动到底部、闲置至原实现会完成全量渲染的时点以及关闭后的 Footprint；缓存和像素对象数必须有硬上限，页码导航与可视缩略图正确性不退化。由于涉及 Qt item 图标生命周期，本任务不与 MEM-QW-03 混改。

### Task MEM-QW-06：只读文本预览禁用无用途的撤销历史

**优先级：P1（文本/tail 工作流条件性）｜风险：低｜预期收益：待量测，流式追加越多越可能有收益；不改变启动**

**2026-10-18 实施：** 仅在 `TextPanel` 初始化时禁用 undo/redo；stream/tail 追加、编码切换和重新载入验证撤销步数为 0，通用 `CodeViewerWidget` 仍可撤销。没有修改文本保留量、worker 生命周期或搜索实现。详见实施记录 Task 3。

- **代码证据：** `TextPanel` 将 `CodeViewerWidget(QPlainTextEdit)` 设为只读（`src/atbcmder/ui/universal_viewer/text_panel.py:239-244`），但没有禁用 undo；普通流式加载与 tail 都通过 `QTextCursor.insertText()` 追加（`:708-722,960-974`）。在本机 PySide6 6.11.1 的 offscreen 实测中，只读的 `CodeViewerWidget` 仍报告 `isUndoRedoEnabled() == True`，一次程序式 `insertText()` 后 `availableUndoSteps() == 1`。Qt 文档也说明 `QTextDocument` 默认启用 undo，禁用时会清空栈。
- **实施：** 仅对只读文本查看器禁用文档 undo/redo，不改编辑器、文本内容、分页、tail、搜索、复制、选择、滚动或语法高亮。先确认 UI/快捷键不存在依赖该查看器撤销历史的功能；切换文件/编码和重新加载后保持禁用。这个任务不能替代 tail 文档有界化：文本本体和排版对象仍会增长。
- **回归测试与验收：** 对普通 1/10 MiB 加载、重复分页、tail 多批次追加断言 undo 步数持续为 0，且内容/搜索/复制/滚动与现状一致；比较相同文本集的加载后 Physical footprint、峰值与关闭回落。若未见可重复收益，降低优先级而不是声称解决 1 GiB。

## 启动速度复核：代码证据与保护性约束

### 启动链和测量边界

当前启动大致经过：执行 `main.py` 顶层导入（其中立即导入 `MainWindow`）→ 创建 `QApplication`、读取/迁移配置与语言主题 → `MainWindow.__init__()` 构建双面板、恢复会话并创建菜单/工具栏 → `show()` → 进入 `app.exec()`。这次对源码做了单次 `-X importtime` 剖析，没有启动或计时编译后的 `.app`；因此数据只量化 Python 模块导入成本，不能直接当作“进程启动到首帧/可交互”的实际改善值。

剖析命令：`PYTHONPATH=src conda run -n ATBCmder python -X importtime -c 'import atbcmder.main'`。本机该次结果：`atbcmder.main` 累计导入约 **1.563 秒**，`atbcmder.ui.main_window` 约 **1.307 秒**。`pynput` 累计约 **0.551 秒**（约为该次导入累计时间的 35%）；该导入链带入 Darwin/Quartz 相关模块。以下是 importtime 的包含式累计时间，父模块包含子模块耗时，**不可把层级数字直接相加当作可节省时间**。用户确认相关启动/加载行为是必需项，表中数字只用于解释启动导入构成，不表示应当移除：

| 启动导入分支 | 该次包含式累计时间 | 代码证据 | 判断 |
|---|---:|---|---|
| `pynput` / Darwin keyboard backend | 约 551 ms | `src/atbcmder/ui/main_window.py` 模块顶层导入 `pynput`，并在 Darwin 下导入/修补 keycode backend；listener 是否启动仍由 `ui/minimize_to_tray` 配置决定 | **保护项：** 用户要求保留启动导入；不得懒加载、延迟初始化或以此为由移除 backend |
| `core.file_ops` → `vfs.session_cache` → `vfs.registry` | `core.file_ops` 约 414 ms；其中 `vfs.registry` 约 341 ms | `file_ops.py` 顶层导入 `VFSSessionCache`；`session_cache.py` 顶层导入 `registry.create_driver`；`registry.py` 导入时注册 SFTP/FTP/SMB/WebDAV/GDrive/Dropbox 驱动 | **保护项：** 网络 VFS 驱动按需加载语义是必需功能；不以本次导入耗时为依据改动驱动注册或加载策略 |
| `core.stream_copy_worker` → `vfs.vfs_manager` | 约 143 ms | `main_window.py` 顶层导入 `StreamCopyWorker`，它顶层导入 `VFSManager`/`fsspec`；`file_panel.py` 顶层导入 `VfsTableModel`，其属性路径也有按需导入 | 属于 VFS 功能依赖链；不登记删除/延迟导入任务，需保留 VFS 行为及按需加载要求 |

### 用户确认的保护性约束

- 保留 `pynput` 与 macOS keyboard backend 在启动导入阶段的加载；不尝试按 `minimize_to_tray` 配置改为懒加载或推迟初始化。
- 保留网络 VFS 驱动的按需加载语义及现有 VFS 功能路径；不通过改变 driver 注册/导入时机、移除模块或挪动初始化来换取启动时间。
- 上述模块的启动导入耗时仅作为诊断和基线说明，**不作为可优化的开销，也不作为验收目标**。

### Task START-BASE-01：测量编译版冷启动和会话恢复基线

**优先级：P1｜风险：低｜收益：定位性（只测量，不改产品行为）**

- **目的：** 确定首屏延迟是否随会话标签数、路径检查或首个目录扫描变化，为后续寻找不触及保护性约束的优化点提供证据。
- **实施：** 固定同一 Nuitka `.app`、配置和本地目录，分别用 0/2/10/30 个会话标签做至少 5 次冷启动；记录进程启动→窗口首帧、活动面板目录列表 ready、首个输入响应，并记录首次 VFS 操作作为功能基线。不改 `pynput`/macOS backend 导入，也不改 VFS 驱动按需加载时机。
- **验收：** 报告各场景中位数、范围和启动配置；只有发现其他不受保护的启动步骤造成显著延迟时，才单独提出新的优化任务。单次 `importtime` 不能替代 `.app` 端到端测量。

### 第三轮快赢任务：不改变受保护导入或 VFS driver 行为

下列任务均明确排除两项用户保护要求：不变更 `pynput`/macOS keyboard backend 的启动导入；不调整网络 VFS driver 的注册、按需加载、连接或认证时机。驱动列表任务只读取已经保存的连接元数据，不主动连接任何网络端点。

### Task START-QW-01：把首屏工具栏初始化收敛为一次构建

**优先级：P1｜风险：低｜预期收益：高（所有启动场景的 CPU 与临时原生内存）**

- **代码证据：** `ToolbarManager()` 的构造函数已调用 `load()`（`src/atbcmder/core/toolbar_manager.py:52-65`）。随后主窗口又依次调用 `populate_toolbar()`、`apply_toolbar_appearance()`、`apply_middle_toolbar_appearance()`（`src/atbcmder/ui/main_window.py:923-927`）；后两者分别再次 `toolbar_mgr.load()`，前者还再次调用 `populate_toolbar()`（`:1560-1652,1685-1695`）。`populate_toolbar()` 清理上一套动作/控件时使用 `deleteLater()`（`:1560-1579`），而这段代码发生在 `app.exec()` 之前，第一套对象只能在稍后的事件循环处理删除。
- **影响链：** 首屏前至少重复读取工具栏定义两次、完整创建主工具栏两次；每次涉及 QAction、QToolButton、子菜单、QIcon 和富提示关联。第二次结果覆盖第一次，第一次却会短暂保留 Qt/C++ 对象。这是确定的重复工作，不依赖文件数量、网络 VFS 或用户配置。
- **实施：** 设计一条显式的 bootstrap 路径：读取一次定义、创建主工具栏一次、应用尺寸/文字/扁平外观一次、创建中间工具栏一次。保留 `apply_toolbar_appearance()`、`apply_middle_toolbar_appearance()` 在“设置已保存、语言切换、主题切换、用户重置工具栏”后的完整刷新契约；不要仅凭启动路径删掉这些方法中的 refresh。实现可使用明确的 `reload_definition`/`rebuild` 参数或专用初始化方法，避免默认调用方静默失效。
- **回归测试：** 为正常启动、定制工具栏、空工具栏、菜单型工具栏、语言切换、主题切换和 Options 保存后的刷新增加 spy/count 测试；断言启动期的 `load()` 与主 `populate_toolbar()` 各一次，最终 action 顺序、命令绑定、图标、status HUD、license badge 与 overflow 菜单与现状相同。还应验证刷新后的 `_cmd_actions` 没有指向已删除 QAction。
- **验收：** 在固定 `.app` 的 5 次冷启动中比较 `first window painted` 与首帧前 Qt 对象/Footprint 峰值；首屏工具栏可见内容和交互完全一致，运行时主动刷新工具栏仍只按既有操作重建一次。

### Task START-QW-02：一次采样，填充双面板的初始驱动列表

**优先级：P1｜风险：低到中｜预期收益：中到高（卷/云盘/保存连接较多的启动）**

**2026-10-18 部分实施（START-QW-02A）：** 只删除 `ConnectionManager()` 后紧跟的第二次 `load()`。每次列表刷新连接配置读取由 2 次降至 1 次；外部保存配置变化仍在下一次刷新可见，原有凭据迁移测试通过。双面板共享卷/云盘快照及枚举合并仍待实施；不能把本次结果描述为“双面板总计只枚举一次”或量化启动提速。详见实施记录 Task 5；下面是修改前完整任务分析。

- **代码证据：** 两个 `FilePanel` 都在构造期间调用 `_refresh_drive_list()`（`src/atbcmder/ui/file_panel.py:1524-1733`）。该方法会调用 `psutil.disk_partitions(all=True)`、为每个卷解析原生显示名和图标、扫描 iCloud/FileProvider/常见云盘目录，并读取保存的网络连接（`:1804-1911`；`src/atbcmder/utils/drive_utils.py:63-160,230-290`）。其中 `ConnectionManager()` 的构造函数已 `load()`，该方法又立即显式调用一次 `cm.load()`，所以每个面板会重复读取连接配置（`file_panel.py:1892-1894`；`src/atbcmder/vfs/connection_manager.py:68-76`）。
- **影响链：** 正常双面板启动至少将本地卷/云盘探测做两轮、将连接配置读四次（每个 panel 的构造加载一次和显式加载一次）。这不启动网络 driver、也不访问 keychain（除旧明文迁移外），但会在首次显示前重复做本地 I/O、Foundation/LaunchServices 图标查询和 Qt item 创建。
- **实施：** 将“采集逻辑”从“填充某个 `QComboBox`”分离，创建不可变的驱动列表快照（图标、短文本、详情、路径）；在主窗口启动时采集一次并填充两个 combo。删除 `ConnectionManager()` 后多余的 `cm.load()`；连接配置变更、手动连接成功、外部卷变化等现有刷新入口仍应重新采样一次，再同时更新两侧，而不是永久缓存。只共享展示元数据，不共享/预创建 VFS driver，不调用 `get_or_connect()`，不为枚举额外读取密码或 token。保留 `ConnectionManager.load()` 已有的旧明文 client credentials 迁移：正常配置无 keyring 访问，存在旧配置时仍执行原有一次迁移，不能用绝对“零凭据访问”断言阻断它。先只合并同步采集，不能顺手将原生图标/QPixmap 查询搬到 worker。
- **回归测试：** mock `disk_partitions`、cloud discovery 和 `ConnectionManager.load()`，验证首次双面板只有一次枚举/一次配置读取，两个 combo 的 item 数、文本、UserRole 路径、详情 role、图标和选中路径一致；覆盖无 `psutil` fallback、无卷、重复挂载点、云盘去重、保存连接增删与手动刷新。断言均未调用 VFS driver 工厂或 `VFSSessionCache.get_or_connect()`；正常配置无 keyring 读取，旧明文配置单独测试原有迁移成功/失败行为不变。
- **验收：** 固定卷/云盘/连接配置的情况下，双面板仍显示相同可导航条目；挂载/连接变化后一次刷新即可在两侧同步出现或消失。记录首次窗口绘制前的同步 I/O 时间，尤其覆盖 FileProvider 和大量保存连接机器。

### Task START-QW-03：恢复会话时不逐个激活后台标签

**优先级：P1（多标签条件性）｜风险：低到中｜预期收益：高（会话每侧有多个标签时）**

- **代码证据：** `restore_state()` 对每个剩余状态调用 `add_tab()`，`add_tab()` 无条件 `setCurrentWidget(tab)`（`src/atbcmder/ui/file_panel.py:2386-2427,2571-2594`）。每次 currentChanged 都执行 `_on_tab_changed()`，同步更新 path edit、重建 breadcrumb、调用 `_update_drive_info()`，后者会进 `get_disk_usage()`（`:2596-2609,2076-2108`）；macOS 本地路径会查询 NSURL volume resource，VFS 当前路径还可调用已连接 driver 的 disk-usage 方法（`src/atbcmder/core/file_ops.py:1249-1340`）。
- **影响链：** 恢复 N 个标签时，用户最终只看到一个 active tab，却先进行 N 次中间 UI 激活、路径容量查询、列宽/焦点状态更新；breadcrumb 的旧 segment widget 以 `deleteLater()` 回收，事件循环开始前会形成临时对象堆积。标签 model/view 的构建和 `navigate_to()` 仍需保留，本任务只删除无意义的中间“切到前台”动作。
- **实施：** 为 `add_tab()` 引入默认保持当前行为的 `activate=True`，恢复循环中的非最终标签使用 `activate=False`，最后仅选择 `PanelState.active_tab` 并做一次激活同步。**本任务**只消除中间 UI 激活，不延迟/跳过后台 tab 的 model 创建、`navigate_to()`、错误状态、会话路径校验或 VFS 访问；这样可保持目录加载与 driver 按需语义。报告指出的“后台本地目录扫描调度”另列 START-EXP-01，不再作为所有未来方案的永久禁令。处理 active tab 为 0、空/非法 active index、首个 tab 重用、restore 中异常和从普通路径/VFS 路径恢复的所有分支。
- **回归测试：** 在 `tests/test_file_panel_session.py`（或对应现有文件）覆盖左右面板各 1/2/10 个标签、不同 active index、排序/视图/tree/flat 状态、缺失本地路径、VFS URI、恢复后立即切换标签。spy `_on_tab_changed()` / `_update_drive_info()`，断言中间标签不触发前台更新但最终 active tab 完整更新；同时确认每个 tab 仍调用既有 `navigate_to()`，不得因优化少建 tab 或改变 VFS driver 调用次数。
- **验收：** 0/2/10/30 标签的 `.app` 冷启动基线中，首帧和 active-panel-ready 随标签数的斜率下降；最终活动标签、其他标签的目录加载/错误状态、首次切换到后台标签的内容与现有语义一致。

### Task START-QW-04：把遗留拖拽缓存清理移出首帧关键路径

**优先级：P1 安全前置 / P2 启动收益（条件性）｜风险：中｜预期收益：高尾延迟、稳态内存无直接收益**

- **代码证据：** `main()` 在创建主窗口前同步调用 `DragPayloadHelper.cleanup_stale_caches()`（`src/atbcmder/main.py:260-265`）。函数先调用 `cleanup_cache()` 删除当前 PID 目录，再按宽松前缀遍历系统临时目录，删除所有其他匹配目录；**没有验证进程已退出**（`src/atbcmder/ui/drag_helper.py:43-59`）。所以“其他 PID”不能直接称为“遗留进程”。整体延后原函数还会使其与本进程首次拖拽竞争。
- **实施 A（安全前置）：** 将启动前的本进程清理与其他实例的孤儿清理分离。后置 worker 永不清理当前实例，不碰活跃/无法确认状态的其他实例；严格匹配目录名，检查路径边界、目录所有权和 symlink，使用能处理 PID 复用的实例标识/存活锁协议，旧目录证据不足则保守保留，不能把探测异常当作进程死亡。保留退出清理及拖拽语义。与正在写入实例的竞争未解决前，不实施延期删除。
- **实施 B（性能）：** 仅对已安全识别的孤儿目录安排一次性、可取消的后台清理。单次递归 `rmtree()` 搬入 QTimer 仍会阻塞 GUI，不属于分批；若采用 timer，必须有真实的时间/工作量分片。退出时不得留下访问已销毁 Qt 对象的回调。此项释放磁盘空间，不包装成 steady-state RAM 优化。
- **回归测试与验收：** 必须先把 `tests/test_drag_helper.py:307-315` 的真实 `tempfile.gettempdir()` 扫描替换为测试隔离目录，再测当前/活跃其他进程/已退出实例、PID 复用、权限错误、symlink、相似前缀、清理与首次拖拽并发、退出。禁止测试误删正在运行沙盒版的拖拽缓存。确认安全后分别测无遗留/大量遗留的首帧。

### Task START-QW-05：去除首屏前重复的原生 license check

**优先级：P2｜风险：低｜预期收益：待量测，可能高（StoreKit/native bridge 慢时）**

- **代码证据：** `MainWindow.__init__()` 获取同一个 `LicenseService` 单例并调用 `check()` 来设置 badge（`src/atbcmder/ui/main_window.py:798-801`）；`main()` 在 `window.show()` 后、`app.exec()` 前再次调用 `lic_svc.check()`（`src/atbcmder/main.py:332-350`）。每次 native `check()` 都会调用 `atb_check_license()` 和 `atb_get_trial_days_remaining()`（`src/atbcmder/core/license_service.py:139-177`）；窗口尚未进入事件循环，因而第二次调用仍会阻塞实际首帧。随后的 `refresh()` 保持异步刷新/撤销检测职责。
- **实施：** 复用主窗口刚取得的 `LicenseService.current_state` 作为 launch reminder 的判断，不再立即调用第二次 `check()`；保留首次 check、badge、到期 paywall 定时显示和 `refresh()`。只有能证明没有先前 `check()` 的替代启动路径时，才显式 fallback 到一次 check，避免把 `UNKNOWN` 当作有效状态。
- **回归测试与验收：** 使用 mock dylib/service 断言正常启动只调用一次 native check，badge、试用天数、到期 paywall 计划和 `refresh()` 均不变；覆盖 dylib 缺失、mock license、已授权/试用/到期状态。用 Instruments 或桥接日志分别量测两次 native check 的耗时，若近乎零则降低优先级而非宣称收益。

### Task START-QW-06：首帧后再启动 ATBSys 状态子进程（先做时序验证）

**优先级：P2｜风险：低到中｜预期收益：首屏竞争与早期约 10 MiB 子进程推迟，不降低稳态占用**

- **代码证据：** 主窗口构造中直接 `AtbSysBridge.instance().start_status_watch()`（`src/atbcmder/ui/main_window.py:830-838`），其同步解析 binary path、创建并启动 `atbsys status --interval 1.0 --json` 的 QProcess（`src/atbcmder/core/atbsys/bridge.py:174-223`）。本次现场采样的该子进程约为 RSS 13.7 MiB、Physical footprint 10.2 MiB。它与 VFS 无关。
- **实施与边界：** 首次呈现后的启动调度必须 idempotent，并以实际 paint/expose 时间线验证；`show()` 返回、`showEvent` 或 `QTimer.singleShot(0, ...)` 均不能证明屏幕已完成首帧，零 timer 与其他事件源的顺序未指定。若短 timer 仍抢在绘制前运行，不能标为“首帧后”。保留状态 widget、错误提示、watch crash-retry、退出 stop、隐藏/再次 show 不重复启动及 pytest 跳过逻辑；最小化到托盘启动也需定义启动服务的路径，不能无限等可见 paint。状态胶囊在首个有效采样前明确显示 loading/unknown。仅在端到端测量证实竞争时实施。
- **回归测试与验收：** 断言构造期不启动、show 后只启动一次、状态仍可更新、bridge 不可用/进程崩溃/窗口关闭均保持既有处理。比较首帧与 2 秒后常驻值；稳态内存不减少是预期结果，不能把延期误报成内存优化。

### 第三轮已复核但不登记为快赢的方向

- **图标与普通缩略图缓存：** 扩展名图标已有 200 项 LRU 上限（`src/atbcmder/core/fs_model.py:2742-2777`），普通文件缩略图已有 150 项上限和四线程上限（`src/atbcmder/core/thumbnail_manager.py:88-118,267-278`）。其主要问题是 MEM-QW-03 的同步 miss/解码峰值，而不是简单的条目上限；继续盲目降上限很可能以重复 I/O 换来很小的内存收益。
- **非模态查看器与编辑器：** `MainWindow._show_viewer()` / `_show_editor()` 已在关闭回调和下次打开时清理强引用（`src/atbcmder/ui/main_window.py:3013-3075`），并已有相关回归测试；没有把它们再次列为“列表泄漏”任务。
- **主题、原生菜单和命令注册：** 这些启动工作仍值得在端到端 trace 中量化，但主题需在 widget 创建前生效，macOS 原生菜单/命令需要在首个交互前完整可用。未发现比 START-QW-01 更小且不改变时序的安全削减点，暂不做以首个点击补回开销的伪优化。
- **网络 VFS：** 驱动注册、按需加载、连接、认证、缓存和网络路径恢复均作为保护范围；即便某些调用在 importtime 或会话恢复中可见，也不通过改变它们的时机降低启动数字。

### 第四轮补充：按收益场景拆分的新任务

本轮再次检查了 `main.py`、`MainWindow`/`FilePanel`/`FileSystemModel`、会话和配置路径、Qt 图标/模型缓存、Universal Viewer 各类面板、Nuitka 构建边界。以下任务不以源码导入秒数或单次 RSS 推断实际收益，均要在同一编译版、同一文件集上前后比较。

### Task MEM-QW-05：结构化数据预览建树后不再持有完整解析对象

**优先级：P1（大数据文件条件性）｜风险：低｜预期收益：高（预览打开期间的 Python 稳态内存）；不改善应用空闲启动**

**2026-10-18 实施：** 移除 `_raw_data` 字段及赋值，保留解析器、树构建和截断规则。通过解析 dict 的弱引用证明 load 返回后不再被 panel 额外持有；树节点、过滤、有效/错误/空文件切换及重复 cleanup 回归通过。仅改善建树后的持有量，不减少解析/建树峰值。详见实施记录 Task 2。

- **代码证据：** `DataPanel.load()` 把 JSON/TOML/YAML/XML/Plist 整体解析到 `data`，赋给 `self._raw_data` 后创建 `QTreeWidgetItem`（`src/atbcmder/ui/universal_viewer/data_panel.py:198-242,287-319`）。仓库内 `_raw_data` 除初始化、赋值和 cleanup 置空外没有读取；筛选使用 `_all_items` 中的 Qt item（`:324-346`）。列表预览每层最多建立 1000 个 item，但 `_raw_data` 使包括未建树部分在内的整个解析对象一直存活。新文件为空或解析失败时，旧 `_raw_data` 还可能保持到 cleanup。
- **实施边界：** 仅去掉这份无消费者的持久强引用，解析及建树过程、现有 1000 项预览规则、筛选/展开/文案、错误展示和关闭清理均不变。加载函数执行期间仍需要完整 `data`，因此这项主要降低**加载完成后的常驻**，不能宣称消除解析瞬间峰值，也不以简单丢弃不可见数据来改变后续功能；若发现隐藏消费者/未来导出需求，应先补对应使用契约。
- **回归测试与验收：** 覆盖五种格式、嵌套结构、超过 1000 项的列表、连续加载 A→B、有效文件→空/损坏文件、筛选与关闭；验证 UI 树和错误态与现状一致，并用大 JSON 的 Python allocations 与 Physical footprint 测量加载完成、关闭后 1 分钟的差值。无大文件场景不得报告为全局 1 GiB 根因。

### Task START-QW-07：会话首标签与面板初始导航只启动一次

**优先级：P1（恢复会话/慢挂载路径条件性）｜风险：低到中｜预期收益：待量测，慢卷/多标签可能高；稳态内存不变**

- **代码证据：** `MainWindow.__init__()` 先按配置路径构造两个 `FilePanel`，面板立即 `add_tab(initial_path)`；`FilePanelTab` 构造时调用 `model.navigate_to()`（`src/atbcmder/ui/main_window.py:512-536`、`src/atbcmder/ui/file_panel.py:1117-1127,1729-1731`）。随后主窗口才 `SessionManager.load()`，`restore_state()` 对首标签再次 `navigate_to(first_state.path, flat_view=fv)`（`main_window.py:589-597`、`file_panel.py:2571-2594`）。本地 `navigate_to()` 每次都创建并启动 `IsDirChecker`；即使路径相同，显式 `flat_view` 参数也绕过“同路径直接返回”分支（`src/atbcmder/core/fs_model.py:1454-1482`）。旧导航的 token 会阻止其结果应用，故不能未经 trace 就称目录扫描了两遍。
- **实施边界：** 仅在**本地路径会话**分支，在构造两个面板前确定已验证的首标签状态，令每侧第一个 tab 只按最终路径/视图启动一次导航；无会话、损坏会话、失效本地路径仍走当前 fallback。VFS 首标签先保持原有恢复顺序，不因该快赢调整其 driver 注册、按需加载或连接时机。每个后台 tab 的创建和导航时机、flat/tree/排序/选择恢复、错误提示及沙盒可读性处理均不变；不要以“跳过非活动标签加载”替代本任务。
- **回归测试与验收：** spy 两侧首标签 `navigate_to()`/`IsDirChecker` 次数，覆盖配置路径与会话路径相同/不同、0/1/多标签、无效路径、flat/tree、VFS 首标签、沙盒 home fallback、会话 XML 错误。编译版分别测本地 SSD 与慢挂载卷的首帧、首个目录 ready、首次输入响应和短时 Footprint；若只省一次很快的 `isdir`，应下调优先级。

### Task START-QW-08：最大化会话只走一次窗口显示路径

**优先级：P2（仅最大化会话）｜风险：低到中｜预期收益：待量测的首帧/layout 与临时原生资源；稳态内存不变**

- **代码证据：** 会话 `maximized=true` 时，`MainWindow.__init__()` 在工具栏/菜单和其余初始化尚未结束前调用 `self.showMaximized()`（`src/atbcmder/ui/main_window.py:616-618`），而 `main()` 在构造返回后仍依据配置执行 `window.showMaximized()` 或 `window.show()`（`src/atbcmder/main.py:328-332`）。因此该分支存在两次显式显示调用；是否引发两次昂贵 native layout/paint 还需事件 trace，不能从调用次数直接推断。
- **实施边界：** 只调整启动 show 的所有权：会话恢复先记录期望窗口状态，待构造完成后由入口统一显示一次；保留会话与配置最大化状态的现有优先级、窗口位置/尺寸、托盘、`showEvent`、首次显示前的 toolbar positioning、启动提醒和直接实例化 `MainWindow` 的测试契约。不把必须在 `showEvent` 触发的工作延期到首次交互。
- **回归测试与验收：** 覆盖会话/配置最大化状态的四种组合、无会话、隐藏→恢复、托盘最小化、双屏无效坐标；断言最终 `isMaximized()`、普通窗口几何与历史版本一致，正常入口仅一次显式 show。仅在 Instruments/Qt 事件计数及 5 次冷启动显示明显收益后列为优先实施项。

### 第四轮排除项与测量提示

- `FilePanel` 虽在顶层导入 `thumbnail_view`、`tree_view`，而对象按需创建，但一次源码 `-X importtime` 复核显示两模块累计约 2.6/2.9 ms；仅移动这两处 import 难以解释高内存或明显冷启动延迟，不登记为快赢。`vfs_table_model`/`fsspec` 属于受保护的 VFS 加载链，保持现状。

### 设计报告复核：高占用工作流与有条件架构任务

以下是**新增的测量/设计门槛**，不自动授权功能代码重构。代码证据与报告中的推断分开记录，防止将低风险快赢扩大成改变语义的方案。

| 编号与风险 | 已核实代码 / 需要实测的判断 | 决策门槛及不变量 |
|---|---|---|
| **MEM-INV-TEXT-01｜P0 排查，中高实施风险** | `TextPanel` 普通模式已有 1 MiB 分块、10 MiB 自动流式阈值和当前窗口 50 MiB 上限（`text_panel.py:173-176,881-885,914-924`），所以“打开 50 MiB 文本必占 1 GiB”不是现有证据；但 Qt 文本排版的原生分配可能明显大于文件字节。tail 模式的 `FileTailWatcher.poll_now()` 一次性读取全部新增字节，`_on_tail_appended()` 持续向 `QTextDocument` 追加且无文档上限（`tail_watcher.py:117-126`、`text_panel.py:708-722`）。另有独立快赢 MEM-QW-06 可去掉只读查看器的撤销历史。 | 首先分别测 1/10/50/100 MiB 普通文本、超长行与大量短行、hex、持续 tail 和一次突增的大日志，记录 Document block 数、undo 步数、Python/Qt 原生内存与关闭回落。若 tail 证实无界，在 MEM-QW-06 之外设计“有界当前文档 + 按需从磁盘回看/搜索历史”的分页方案；单纯 `setMaximumBlockCount()` 会丢旧内容和搜索语义，不能直接实施。增量读取分块只解决峰值，不等于解决稳态。 |
| **MEM-INV-DIR-01｜P1 排查，中实施风险** | `FileEntry` 已有 `__slots__`，但普通目录不设条目上限，且每个标签各有模型、条目、属性快照、过滤/选择结构（`fs_model.py:78-89,798-865,1092-1095`）。原计划阶段 3 已覆盖规模效应；报告给出的每项固定字节数和“多个 Tab 必达数百 MiB”没有同构建测量。 | 用 1 万/5 万/10 万项、不同文件名长度、单/双面板及多标签测每标签增量，分解 `FileEntry`、字符串、`_last_attr_snapshot`、列表、Qt item/图标。只有主成本定位后才设计紧凑表示/不可变属性快照或分段模型；不直接共享 `_all_entries` 与可原地排序的 `_entries`，不截断目录、选择或排序。 |
| **MEM-INV-NATIVE-01｜P2 条件性排查** | `drive_utils.get_native_volume_name()` 在启动的 GUI 线程调用 Foundation（`drive_utils.py:63-87`），不是已证实的“临时对象留到进程退出”。Apple 文档说明 AppKit 主事件循环每轮有 autorelease pool；但长循环/工作线程可受益于局部 pool。现有 `ColorTagLoader` 已对逐项查询采用 `objc.autorelease_pool()`（`fs_model.py:741-769`）。 | 先用 Instruments/ObjC Allocations 在卷枚举、容量查询、Finder 标签大量扫描时看 autoreleased 对象是否跨事件循环累积；只给**确有大量临时对象的循环或无池的后台线程**补局部 pool。避免在未验证线程/调用频率前全局包裹所有 Cocoa 调用。 |
| **MEM-INV-VFS-01｜P1 条件性排查** | 保护的是网络 VFS **驱动按需加载时机**，不意味着运行期传输和缓存免审。通用 `StreamCopyWorker` 以约 1 MiB 块读取（`stream_copy_worker.py:42,110-115`），但 Dropbox 对不超过 150 MiB 的上传会 `f.read()` 全量载入（`dropbox_vfs.py:45-46,370-381`）；GDrive 有路径/元数据/目录项字典缓存（`gdrive_vfs.py:114-116`），`VFSSessionCache` 保存已连接 driver，显式 `disconnect()`/`close_all()` 会释放（`session_cache.py:240-277`）。 | 只在大远程文件上传/下载/预览、反复浏览许多目录或连接许多端点的重现场景中测峰值、缓存项数及断开/关闭后的回落；如由 Dropbox 整读或某驱动缓存造成，再单独设计有界传输/失效策略并做协议、断线、取消、覆盖、进度回归。**不得**改变 driver 注册、启动导入、首次连接或按需加载时机。 |
| **MEM-EXP-01｜P2 测量后决策，中风险** | `watch_only_foreground` 目前只判断 App 活跃，不判断 tab 是否当前可见（`fs_model.py:1100-1103`）；`MainWindow._on_app_state_changed()` 给两侧所有模型同步 App 状态（`main_window.py:1417-1423`）。所以后台标签仍可能每 30 秒扫自己的本地目录。 | 先在修好 MEM-QW-01 后测 1/10/30 标签的 timer 次数与 CPU/I/O。若确有显著浪费，再设计仅暂停**两侧面板各自未选中的本地 tab 的属性轮询**、保留现有 watcher 与 VFS 语义；切回时异步补偿一次一致性检测，不能在 tab 切换处理器同步全量扫描。两侧当前 tab 即使一侧没有键盘焦点也仍然可见；禁止以 `_is_active_panel` 焦点配色标志判断是否暂停。补偿结果通过 generation 发布，验证标签提示、文件增删、属性变化及切换瞬间内容，不塞进 MEM-QW-01 的低风险补丁。 |
| **START-EXP-01｜P1（多本地标签条件性），中高风险** | 恢复每个 tab 会创建本地 `IsDirChecker`，路径有效后又建立 `DirectoryLoader`（`file_panel.py:2386-2427,2571-2594`、`fs_model.py:1454-1509,2100-2174`）。10–20 个本地/挂载目录并发是否拖慢活动 tab、是否真的同时扫描，仍需线程与 I/O trace；现有快赢 START-QW-03 只省中间 UI 激活。 | 比较 2/10/30 个全本地/慢挂载标签的活动列表 ready、后台列表最终 ready、线程峰值和首帧 Footprint。若并发争用明显，可设计“即时恢复 tab 骨架，**本地后台目录**延后扫描，首次激活或低优先级受控预取时补做”；必须处理失效路径、后台错误反馈、快速切换、保存/关闭前状态与启动后未触碰后台 tab 的内容新鲜度。网络 VFS tab 保持现有导航/driver 按需加载时机，不用全局 lazy navigation 改动它。该行为变化独立评审，不并入 START-QW-03/07。 |
| **START-ARCH-01｜P2 架构候选，高风险** | 会话最大化时构造中调用 `showMaximized()`，入口随后再显示（`main_window.py:616-618`、`main.py:328-332`）；两次显式调用是真事实，“必然闪烁/布局抖动”尚未被录屏或事件 trace 证明。 | START-QW-07/08 保持可独立回滚。只有多配置 trace 证明其他构造期 show/导航职责确实互相耦合、局部修正仍有回归时，才设计显式 `build → merge session/config → present` 生命周期；在所有窗口进入点、托盘恢复、Finder Services、沙盒权限、启动提醒和测试 fixture 中保持行为。不得为追求三阶段形式而跳过首个 VFS 导航或推迟用户要求保留的启动导入。 |

> [!IMPORTANT]
> 上表的 P0/P1 是**排查顺序**而非直接修改优先级。尤其不可把 PDF 全量 `QListWidgetItem` 改成虚拟模型、把所有后台 tab 懒加载、或把现有 `QPdfDocument` 直接丢进工作线程视作低风险快赢。待 1 GiB 场景被复现后，以实测的内存增量和首屏/交互延迟重新排列实施队列。

### 第五轮复核（2026-10-18）：独立小样本证据

本轮对启动/会话、文件模型、预览面板、worker/缓存/关闭路径、VFS 传输以及相关设计文档交叉扫描。以下验证在独立的 `conda ATBCmder` 源码进程、PySide6 **6.11.1**、`QT_QPA_PLATFORM=offscreen` 下完成；不操作正在运行的沙盒 APP，不代表编译版内存/启动验收。计数与事件顺序可作为缺陷证据，单次毫秒数仅供定位，不外推成整体收益。

| 验证方法 | 观察结果 | 结论 / 对应任务 |
|---|---|---|
| 读取 `QPixmap`、`QImage`、`QPdfPageRenderer` 的实际公开成员 | `QPixmap.sizeInBytes=False`；`QImage.sizeInBytes=True`；renderer 有 `requestPage`，无 cancel 方法 | 修正 MEM-QW-03/04 的预算 API 与应用层有限提交设计 |
| `TextPanel.load("pyproject.toml", encoding="utf-8")`；等待 worker 结束但暂不消费 GUI 队列；`cleanup()` 后再 `processEvents()` | 内容从清理后的 0 字符恢复为 2,028 字符；`_filepath` 已为空，`_loaded_bytes` 却恢复为 2,028 | 已排队初始结果能污染清理/新一代状态；MEM-FIX-01 |
| 同一文本 panel 再加载/清理 5 轮，并处理 DeferredDelete | 已结束的 `FileLoaderWorker` 子对象数由 2 增至 6；运行中数量为 0 | 是 parent 持有的已结束 worker 积累，不等于 6 个活线程或每个都持有全文；MEM-FIX-01 |
| 同一 spreadsheet panel 连续 `_set_model()` 5 次，每个模型 500 行、`parent=panel`；处理 DeferredDelete | 模型数 1→5，保留行数 500→2,500；`cleanup()` 后仍为 2,500；selection model 子对象数也增长（含 header 内部对象） | Qt 父子所有权使旧模型未释放；MEM-QW-07。大 sheet 的具体 MiB 收益仍待编译版测量 |
| 20,000 字符（`"a b\n" * 5000`）搜索 `a`，再触发光标更新 | 5,000 个匹配、5,001 个 ExtraSelection；单次搜索约 108 ms，光标更新约 20 ms | 即使小文档，高命中率也能使交互路径昂贵；MEM-PERF-01 |

#### Task MEM-QW-07：表格切换后释放旧模型与选择模型

**状态：已实施窄范围回收，编译版复测待做｜优先级：P1（反复切换大 sheet 条件性）｜风险：低到中｜收益：移除确定的旧数据持有**

**2026-10-18 实施：** 先替换/解除 view 绑定，再关闭并 `deleteLater()` panel 独占的旧模型及 view 创建的旧 selection model；空模型统一由 panel 持有，相同模型重设直接返回，外部 parent 的模型不关闭/销毁。cleanup 先关闭行 iterator，再关闭 workbook。20 次真实 XLSX 切换及 CSV/错误/空文件回归通过；模型数稳定为 1，cleanup 后为 0。当前 Qt 6.11.1 下内部 selection 子对象达到固定平台基线，不对 Qt header 内部对象做遍历删除；跨 Qt 版本和 Nuitka 包仍需复验。详见实施记录 Task 4；以下证据描述修改前问题。

- **证据：** `VirtualSpreadsheetModel` 把所有已访问行保存在 `_loaded_rows`；`close()` 只关闭迭代器，不清行（`spreadsheet_panel.py:65-106`）。CSV/sheet 模型以 panel 为 parent，`_set_model()` 仅 close 旧模型再 `setModel()`，没有销毁旧模型（`:293-304,348-397`）；`cleanup()` 只处理当前模型及工作簿（`:584-600`）。Qt 文档明确 `setModel()` 不代替调用者回收旧 model/selection model。`canFetchMore()` 只是渐进加载，不是有界分页，更不会自动回收旧 sheet。
- **实施：** 明确 panel 独占模型的所有权。替换时保存旧 model/selection model，先切换 view、关闭旧 iterator，再对确认未被其他 view 使用的旧对象 `deleteLater()`；cleanup 时解除当前 view 与数据模型的绑定，释放行缓存/peek 和迭代器后再关闭工作簿。避免把新 model 或共享 selection model 误删；相同 model 再设置应幂等。所有步骤保持 sheet 切换、懒加载、选择、复制、搜索、列宽与错误显示契约。
- **回归与验收：** 扩展 `tests/test_universal_viewer_spreadsheet.py`，先把两张大 sheet 分别滚动加载较多行，再切换至少 20 次；处理 DeferredDelete 后旧模型/行数不随切换线性增长，selection model 数回到固定平台相关基线，不硬写“只能有一个”。覆盖 CSV→XLSX→损坏文件→空文件、关闭重开、generator/文件句柄释放与复制/搜索；真实文件编译版测峰值、驻留及关闭回落。此任务不改当前 sheet 的读取算法；当前 sheet 本身持续滚动的增长另测，不宣称已实现有界分页。

#### Task MEM-FIX-01：文本加载的过期回调隔离与 worker 回收

**状态：仅过期追加结果的状态写入顺序已修复；全部初始回调隔离/worker 回收仍待实现，提前销毁实验因原生崩溃撤回｜优先级：P1 正确性前置｜风险：中｜收益：避免旧内容回填、对象积累与后续异步优化引入竞态**

- **证据：** 初始 chunk、encoding、hex、error 信号没有 generation 校验（`text_panel.py:814-845,994-998`）；追加 chunk 虽校验 generation，却先写 `_is_streaming=False` 再检查（`:950-959`），追加 error 也没有校验。两类 worker 都以 panel 为 parent，未接 finished 回收（`:814-828,932-948`）。`cleanup()` 和换 chunk 在 GUI 线程无期限 `wait()`（`:383-395,800-803`）；取消标志既不能撤回已投递信号，也不能中断正在阻塞的文件读取。
- **实施 A（先做正确性与小范围回收）：** 每个初始/追加 worker 的所有数据、编码、模式、错误回调都携带 request 身份与 generation，并在**任何**状态写入前检查。明确 GUI 接收者，finished 路径只清理匹配 worker 的引用、安排 deleteLater，不能清掉后发新请求。cleanup 幂等；过期结果释放而不重启 timer、修改文档、覆盖错误或影响 loading 状态。单纯 disconnect/blockSignals 不足以撤回已排队结果。
- **实施 B（独立设计，不与 A 偷换）：** 如慢卷 trace 证实 `wait()` 阻塞，再设计可取消、有限并发的异步退场。不能简单删掉 `wait()` 后销毁 parent/QThread；worker 由存活 owner 持有至 finished，限制快速换页产生的未完成读取数量，关闭窗口与进程退出分别定义收尾。不要承诺布尔 cancel 能立即取消 OS I/O，也不要使用 `QThread.terminate()`。
- **回归与验收：** 在 `tests/test_universal_viewer_text.py`、`tests/ui/test_text_panel_stream.py` 增加可控顺序：A 已 emit 未投递→cleanup/加载 B→投递 A 的内容/编码/hex/error；断言 B 所有状态不变。覆盖旧追加回调不清除新 `_is_streaming`、关闭期间 error、重复 cleanup、finished 顺序反转、分页/编码/tail 切换。反复加载后已结束 worker 数有界；B 另测慢读取退出延迟及存活线程。A 的验证是正确性和对象数，不假定 worker 持有全文或直接解释 1 GiB。

#### Task MEM-PERF-01：文本搜索区分匹配索引与可见高亮

**状态：待设计/实现｜优先级：P1（高命中率搜索条件性）｜风险：中｜收益：搜索/光标移动响应与高亮对象峰值**

- **证据：** 每次搜索从 Qt 文档复制 `toPlainText()`，构建全量 Python `(start, length)` 列表（`text_panel.py:594-625`），为每条匹配构造 `QTextEdit.ExtraSelection`（`:665-695`）；光标变化又整批重建（`:567-580`）。50 MiB 的加载窗口上限并不约束匹配数，更不约束这些 Python/Qt 辅助对象。
- **实施 A：** 分离“搜索结果/总数”与“绘制高亮”；只为可见区域及当前命中维护高亮，滚动/resize/选中变化时增量更新，保留总命中数、上一/下一、循环导航及可见匹配效果。先避免每次光标移动重建全部 ExtraSelection，可增加短 debounce 合并连续输入；generation 绑定查询、选项与文档修订，不能显示旧结果。
- **实施 B（A 后按实测决策）：** 若匹配索引/整份字符串仍是主成本，再评估紧凑索引和可取消扫描。Qt 文本位置是 UTF-16 code unit，Python 正则偏移是 Unicode code point，需要统一映射并覆盖 emoji；不能直接拿旧偏移移到新缓存。任意正则的跨块匹配、零长度匹配和灾难性回溯不能靠固定块重叠或“放入 QThread”就解决；此类语义/执行隔离需独立评审，不能默默截断结果或关闭正则功能。
- **回归与验收：** 测 0、1、5,000、高密度命中与正则、大小写/全词、中文/emoji、跨行、tail/流式追加、切文件和清空查询。保持当前“已加载窗口内搜索”的范围提示，不虚报全文件命中；下一匹配触发加载的行为保持。记录主线程最长阻塞、可见高亮对象上限、匹配索引与原生内存；不是仅把搜索推迟到用户下一次按键。

### 第六轮：首批实施后的质询与资源契约补充

用户本轮确认高占用主要来自图片/动画预览，关闭后不明显回落、反复预览继续累积。优先验证独立图片窗口和通用图片面板，不继续把启动导入优化当作该工作流主线。合成小图/数据库诊断已复现下列独立问题；尚未用用户大文件测到每项的 footprint 贡献。

| 新任务 | 复核时证据与边界 | 当前状态 | 优先级 / 风险 |
|---|---|---|---|
| MEM-FIX-IMAGE-01 | 源 pixmap 清空后 label 仍保留像素；有 parent 的 3 个关闭窗口仍有 3 份显示绑定；晚间现场进一步发现约 880 MiB Qt backing store | A 显示资源释放已修复；B 管理入口接受关闭后销毁已实施，非管理默认策略保留，编译版收益待测 | P1，A 低 / B 中 |
| MEM-FIX-IMAGE-02 | scene.clear 后字段指向已删除 item；动画重载异常；坏图保留旧像素 | 状态清理、几何与失败重载已修复 | P1 正确性，低到中 |
| MEM-INV-IMAGE-01 | 整张缩放 pixmap 的像素成本随放大倍数平方增长；movie 已是 CacheNone | 原生峰值测量待做，未替换渲染器 | P1 测量；渲染替换中到高 |
| MEM-FIX-02 | aboutTo 时 rowCount 已增加；后续列扩张无通知 | 有限批次发布、行列通知和 fetch 重入已修复 | P1 正确性，中 |
| MEM-FIX-03 | SQLite cleanup 仍保留模型行；空文件加载仍持有旧连接 | 模型/源退役及保留筛选的重载已修复 | P1 条件性，低到中 |
| MEM-QW-08 | 建树异常后绘制状态未恢复 | finally 恢复原始状态已修复 | P2，低；错误恢复收益 |
| PERF-VERIFY-01 | 源码/目标 Qt/构建与工作集需能准确对应 | 本批资源契约回归通过；两份编译产物 A/B 待做 | P1 验收，低 |

完整复现与边界见[质询报告](2026-10-18-post-implementation-grill-review.md)，后续实现/结果见[第二批记录](2026-10-18-preview-resource-fixes.md)；资源退役、显示持有方和通知事务见 [ADR-002](adr/ADR-002_preview_resource_retirement.md)。首批修改保留；未用全局销毁窗口或降低图片质量替代资源释放。

#### 前五轮实施依赖与文档治理（历史阶段）

- **可以独立优先验证的小批次：** MEM-QW-01（误刷新）、MEM-QW-05/06（无用引用/撤销历史）、MEM-QW-07（旧 sheet 数据）；按真实用户工作流排序。MEM-FIX-01A 是文本异步/分页重构的正确性前置，不等待 1 GiB 复现才记录。
- **有明确门槛的组合：** START-QW-04A 安全与测试隔离→04B 延后清理；MEM-FIX-01A→文本进一步异步/窗口改造；缩略图与 PDF 的有限提交/结果预算/生命周期设计→切换生产调用路径。每批单独验证和回滚，不把一批任务整体命名为“低风险”。
- **第五轮设计阶段只改文档：** 当时未跑完整 pytest、未执行真实拖拽缓存删除，也未重测 Nuitka APP。随后首批实现已完成完整 pytest，见顶部状态；第六轮诊断说明现有全绿仍不足以排除未覆盖的生命周期/通知问题。新增正式回归按仓库规范放在 `tests/codereview/<timestamp>/` 或明确扩展现有对应测试。
- **修正文档权威性：** ADR-001 保留历史决策，但撤回将无构建/工作负载的历史 RSS、24 小时无泄漏、全功能零回归当作当前已验证事实；术语表纠正 `QImage`“100% 线程安全”、autorelease 必等退出及 blockSignals 等于 disconnect 的说法。旧缩略图文档的 worker 返回 QPixmap 方案已被替代，不能照其旧示例重新实现。

### 启动速度验收基线要求

后续启动性能审计统一记录 `process start → first window painted`、`→ active panel first directory listing ready`、`→ first user input handled` 三个时间点；冷启动至少 5 次并报告中位数及范围，另做已有进程/OS 文件缓存的暖启动对照。测试时固定 app bundle、commit、芯片、macOS、配置、会话标签数、本地目录、插件设置和系统权限。源码 `-X importtime` 只用于定位 Python 导入链；编译版用实际 `.app` 首屏计时和进程跟踪复核。任何方案都必须遵守上述 `pynput` 与 VFS 加载约束，且不能只挑最有利指标。

**口径补充：** 区分“新进程、OS 文件缓存可能已热”的进程冷启动、“重启后首次运行”等注明方法的系统冷缓存样本，以及同进程再开窗口；反复 quit/open 五次不能冒充五次系统冷缓存。`showEvent`、首次 paint 回调和真正屏幕呈现是不同时间点：记录探针口径，用录屏/系统 trace 交叉验证，不通过 `processEvents()` 人为改写启动顺序来提速。双面板分别记录列表 ready，再记录两侧均可交互；无焦点一侧不等于后台 tab。首帧后 2 秒、5 秒和首次切 tab 也要测，防止延迟任务集中在首个交互时爆发。慢挂载卷即使是本地路径字符串，也不能当作普通 SSD。

> [!WARNING]
> 不要把 `_entries` 与 `_all_entries` 直接改为同一列表来“去重”：自定义排序会原地重排 `_entries`，而 `_all_entries` 是过滤/刷新使用的基准列表。两份列表主要重复的是每条约一个指针（64 位下 100,000 条约 0.8 MiB），直接共享有排序/过滤语义风险，收益不足以作为快赢。也不要先降低缩略图数量上限：文件模型当前请求 96px 缩略图，150 张 RGBA 像素面约 5.3 MiB，远低于未缓存原图解码峰值的潜在规模。

> [!IMPORTANT]
> `_last_attr_snapshot` 的值看起来可压缩，但目录大小计算等路径会原地修改 `FileEntry.size`；简单把快照值替换成 `FileEntry` 引用可能改变“基线”并漏掉变化。先完成 MEM-QW-01 并测量大目录静态占比，再单独设计紧凑且不可变的快照表示，不与误刷新修复混在一个改动批次。

### 现有措施与边界

- `_make_lazy_dialog()` 延迟创建多个二级对话框；Universal Viewer 根据扩展名按需导入面板；`src/atbcmder/ui/__init__.py` 不再做级联导入。
- `scripts/build_app_nuitka.sh` 默认 `BUILD_WEBENGINE=0`，排除 Qt WebEngine；启用该选项或更改 EPUB 阅读器偏好时，构建与实际依赖需要另行核对。
- `FileEntry` 使用 `__slots__`；扩展名/路径图标缓存有 200 项上限；缩略图缓存默认 150 项。`ThumbnailManager` 的线程池配置为 4，但当前文件模型的缩略图装饰角色仍通过模块级管理器同步生成，不能把这个线程数当作实际缩略图解码并发。
- 关闭标签会调用模型 `shutdown()` 并 `deleteLater()`；需在 MEM-QW-03 中一并明确缩略图任务和 manager 的生命周期，避免异步化后迟到结果持有已关闭标签。
- `compact_memory()` 保留兼容入口；2026-10-19 起管理入口通过应用级协调器调用详细报告接口，分开记录 `gc.collect()` 和 Darwin `malloc_zone_pressure_relief`，无 pending 的 60 秒检查不执行重回收。它不能释放仍被模型、窗口、`QImage`/`QPixmap` 或 Qt 原生对象引用的资源；仍是回收辅助措施，不是泄漏修复。见[首批记录](2026-10-19-automatic-memory-reclamation-batch.md)。
- RSS、macOS Memory Footprint、Python 堆和 Qt/图像解码器的原生内存不是同一口径。`tracemalloc` 看不到全部 Qt、CoreGraphics、视频解码和 GPU 资源，必须至少与 macOS 原生内存时间线配合。

## 实施计划

### 阶段 0：建立目标版本基线（先做，不改产品代码）

1. 固定测试对象：记录 Git commit、Nuitka 构建脚本、应用版本、芯片架构、macOS 版本、`BUILD_WEBENGINE`、配置文件、是否恢复会话以及内存指标口径。当前现场对象为 `/Applications/ATBCmder.app`、2.3.7 (1318)、ARM64、macOS 27.0.1；构建 commit 和配置尚未确认。
2. 对相同 `.app` 做至少 5 次受控冷启动测量，记录启动完成、空闲 60 秒和 5 分钟后的稳态及全过程峰值，并以暖启动作对照；同时记录 Activity Monitor / Instruments 的 Memory Footprint 或 Allocations 时间线。每个数字注明工具、字段、单位和样本时间；`vmmap TOTAL RESIDENT`、RSS、Physical footprint、VSZ 分栏记录，不能互相代替。RSS 只作为辅助指标。
3. 先复现并记下用户所说“超过 1 GiB”来自 Activity Monitor 的哪一列/哪个工具、何时出现及当时操作；再固定以下工作流并逐步记录增量：
   - 默认启动与会话恢复（分别覆盖少量和大量标签、普通与最大化窗口、快速本地盘与慢挂载路径）；
   - 普通大目录、扁平视图、搜索结果标签；对含直接子目录/符号链接及已计算目录大小的普通路径，在默认属性监控下静置超过两个轮询周期，并比较单标签/多标签；
   - 缩略图视图快速滚动普通图片和超高分辨率图片，记录可见区任务、等待队列和 PNG 写盘时主线程耗时；
   - 打开/关闭图片查看器、500/1,000 页 PDF、Notebook、PPTX、文本查看器和编辑器；单独测普通文本 1/10/50/100 MiB、超长行/短行、hex、tail 追加及突发增长，加入高命中率搜索、快速换页/编码及关闭期间旧回调；另用大 JSON/TOML/YAML/XML/Plist 记录结构化数据解析峰值与建树后常驻，用大 XLSX/CSV 测当前 sheet 滚动、反复换 sheet 和清理后的模型/行数；
   - 多端点 VFS 连接/断开与远程大文件传输、预览；记录通用分块与各 driver 缓存/整读行为，但不变更其启动加载策略；
   - Finder 标签功能关闭/开启；
   - 重复执行“打开、浏览、关闭”至少 5 轮并观察稳态是否回落。
4. 对可疑阶段采集 Python 分配快照与原生分配栈，优先按能否复现 1 GiB 及每操作增量排序；只有 IOSurface 增长与异常窗口操作同步、且对象未随关闭回落时，再用 Instruments VM Tracker / Allocations 深挖图形表面。记录每个场景开始、峰值、关闭后 1 分钟和 5 分钟的 RSS/Footprint。以相同进程、相同文件集和相同构建复测，先确认超过 1 GiB 的具体场景，再确定数值目标。

**阶段 0 决策门槛：** 一页基线表、按实际峰值贡献排序的来源列表，以及每个候选“已证实/未证实/被排除”的证据标签。先按复现路径重排阶段 1–6；若没有任何 1 GiB 复现，继续用有限快赢修正确定的无效工作，但不得称为已解决核心内存问题。若旧 ADR 的 220–280 MB 峰值无法复现，应先确认构建和测量差异，不直接据此调整代码。

### 阶段 1：修复周期性无效刷新与可控的长期缓存增长

1. 若静置轮询证实误刷新，优先实施 Task MEM-QW-01，在 `tests/test_auto_refresh.py` 覆盖含子目录、符号链接和已计算目录大小后的无变化轮询及真实文件变化；修复前后比较大目录、多标签下的周期性重载次数与内存分配。
2. 实施 Task MEM-QW-02：在 `tests/test_navigation_history.py`（或现有历史测试文件）增加超过 200 个不同目录的缓存边界测试；统一 `push()` 与 `save_selection()` / `save_cursor()` 的缓存裁剪路径，保留当前 back/forward 与选择恢复语义。
3. 用长导航用例复测缓存有界；同时验证空选择、路径重复、back/forward、光标为空、标签关闭等状态。两项改动分别提交/验证，不混为一个批次。
4. 仅在 MEM-QW-01 之后、后台标签轮询的实测开销显著时，再评审 MEM-EXP-01；暂停轮询可能改变后台刷新时机，必须作为单独行为改动。

### 阶段 2：压低图片与缩略图的瞬时峰值

1. 先完成 Task MEM-QW-03 所需基线：用超大 JPEG/PNG、透明 PNG、带 EXIF 旋转的图、动画 GIF 和损坏图片分别测量缩略图与查看器峰值，标记是缓存、解码还是显示副本占用；只有缩略图场景证实收益后才切换视图调用路径。
2. 若缩略图缓存贡献明显，增加以转换前 `QImage.sizeInBytes()` 记录的像素成本预算，保留条目数上限；只有 pixmap 的路径按实际像素宽高/深度保守估计并注明误差，不调用不存在的 `QPixmap.sizeInBytes()`，也不在热路径转回 QImage 计数。缓存、in-flight 解码估计与 GUI 待消费结果分别记账；Retina 不把逻辑尺寸当像素尺寸，也不重复乘 DPR。用原生分配校准，不将预算冒充精确进程内存。测试命中、LRU、不同尺寸、清空和零/极小预算下的正确显示。
3. 若峰值主要来自解码，评估用 `QImageReader` 目标尺寸解码缩略图、限制同时解码的大图数量，或让查看器先按窗口尺寸解码、用户放大时再读取原图。必须保留 100% 缩放能力、方向/透明度/动画行为和失败提示；对极端尺寸、读取中断、文件变化及解码失败单独验证。
4. MEM-QW-03 分开验证异步 miss、后台 `QImage` PNG 写盘、有限队列/可见优先与失效结果丢弃；以快滚动后停在新视口的“可见缩略图就绪时间”、主线程最长阻塞及峰值 Footprint 验收，而非只看四线程上限。
5. 每项优化单独提交并按阶段 0 的相同图片集复测，避免把画质变化误判为内存优化。

### 阶段 3：控制大目录与多标签的持有量

1. 执行 MEM-INV-DIR-01：对 1 万、5 万及 10 万条目数的目录，记录单模型、两侧面板、多标签及会话恢复的每标签增量，分解条目/字符串/快照/Qt 占比；同时分别测量启用 Finder 颜色标签的场景。再按用户的真实内存工作流决定是否重构模型。
2. 只有在模型列表/每标签元数据占比显著时，才调整 `src/atbcmder/core/fs_model.py` 与 `src/atbcmder/ui/file_panel.py`。优先评估减少无筛选状态下重复的列表引用、释放过期批次/辅助缓存或降低非活动标签的额外缓存；不截断普通目录、不丢失选中项、活动行、排序、筛选、刷新或 watcher 语义。
3. 扩展 `tests/test_fs_model.py`、`tests/test_file_panel_session.py` 覆盖排序/过滤切换、刷新增删、文件 watcher、切换标签、关闭标签、扁平视图上限、搜索结果以及路径选择恢复。
4. 如果 Finder 标签扫描是主要来源，按批次和模型生命周期优化缓存；仍须保证非当前可见区域的颜色标签最终可以正确显示，不能通过只检查 viewport 悄悄改变功能。

### 阶段 4：按需渲染大型预览

1. 用大 Notebook（含 base64 图片输出）、大 PPTX、大 Markdown、长 PDF、普通/尾随超大文本和结构化数据文件作为固定样本，分别记录加载峰值、滚动稳定内存和关闭后的回落；MEM-INV-TEXT-01 若证实 tail 或文本排版是 1 GiB 来源，则优先于 PDF/Notebook 改造。
2. 分别验证两个小范围任务：MEM-QW-05 只删除结构化数据无消费者的持久引用；MEM-QW-06 只禁用只读文本查看器的撤销历史。它们均不调整解析器、Qt 树或文本分页，分别用大数据文件/多批次 tail 测常驻和行为；不等待高风险预览重构。
3. 在高页数 PDF 基线上先验证 MEM-QW-04A：限制渲染到可见区/预读窗口，并让 QPixmap 与 QListWidget 图标一同受预算约束；同时记录 GUI 线程每页 `doc.render()` 耗时。只有仍有明显卡顿或 item/滚动开销时，独立评审 MEM-QW-04B 的官方多线程页渲染器与列表虚拟化；完整页码、点击跳转、滚动和当前页同步必须保留。
4. 只针对已确认的来源实现按需渲染/分批转换，优先避免同时保留完整解析对象、完整中间 HTML 和完整 Qt 文档副本；完整内容仍须可浏览、搜索或分页访问。
5. 在 `tests/test_universal_viewer_notebook.py`、`tests/test_universal_viewer_presentation.py`、`tests/test_universal_viewer_markdown.py`、`tests/ui/test_pdf_panel.py`（或新增 PDF 缩略图测试）、结构化数据面板测试和 `tests/test_universal_viewer_text.py` 增加大文件、嵌入图片、滚动/分页、取消/关闭、解析错误等回归场景。
6. 对多窗口重复打开/关闭，检查 `QMovie`、文档缓冲、编辑器撤销栈、播放器/视频表面及窗口引用是否释放；保留已有的关闭行为和多实例支持。只读查看器的 MEM-QW-06 不得误关编辑器的 undo。
7. 按第五轮证据单独实施 MEM-QW-07 和 MEM-FIX-01A，并补能确定事件投递顺序的回归测试；先保证旧模型与回调不会污染后续状态，再按高命中率搜索基线决定 MEM-PERF-01。无期限 wait 的改造、搜索执行隔离和真正分页各自另行评审，不能混进简单 deleteLater 补丁。

### 阶段 5：复核 Nuitka 导入和构建边界

1. 对比源代码启动、Nuitka `.app` 启动以及打开各类功能后的模块导入集合；把 Python 模块导入与 Qt 插件/共享库常驻内存分别记录。
2. 先检查 `src/atbcmder/ui/main_window.py` 的固定导入与可选功能依赖，确认哪些重模块确实在空闲启动链路中载入。默认 WebEngine 排除策略保持不变，除非阶段 0 证明该模块被意外载入。
3. 只有确认某构建项不会影响任何受支持功能时，才调整 `scripts/build_app_nuitka.sh` / `scripts/build_app_nuitka_for_store.sh`。逐类执行现有查看器、编辑器、网络 VFS、缩略图、音视频和 EPUB 功能的 Nuitka 包 smoke test；不能仅凭包体积或 `--include-package` 清单推断 RSS。
4. 对 MEM-INV-VFS-01 在**运行期**核查 driver 缓存、传输缓冲与断开后的释放，重点区分通用 1 MiB 流复制和 Dropbox ≤150 MiB 整读上传；任何修复不得改变网络 driver 的按需加载/启动时机。若无对应工作流，不为缩小包体或导入耗时而修改 VFS。
5. 对 MEM-INV-NATIVE-01 只在原生分配栈证实有长循环/后台线程临时对象堆积时补局部 autorelease pool；GUI 主事件循环的正常临时对象不先假定为泄漏。
6. 本轮已校正 ADR-001、内存术语表与旧缩略图文档的证据边界/线程契约；后续每个实施批次补构建、工作负载、原始采样和回归结果，不用新推测替换旧的未核验数字。

### 阶段 6：测量冷启动与首屏就绪

1. 执行 Task START-BASE-01，先采集编译 `.app` 的至少 5 次冷启动数据，记录首个窗口绘制、活动目录列表可用及首次输入响应；不能以 `import atbcmder.main` 的剖析值替代端到端结果。
2. 严格遵守保护性约束：不改变 `pynput`/macOS keyboard backend 的启动导入，不调整网络 VFS 驱动按需加载策略，不为了启动速度删除相关依赖或改变注册/激活路径。
3. 先实施 START-QW-01：它是配置无关、路径确定的重复工具栏构建；单独回归工具栏刷新/语言/主题后再比较首帧和首帧前临时 Qt 对象峰值。
4. 再实施 START-QW-02：将采集与填充分离，一次快照初始化双面板，用户触发刷新仍重新采样；对云盘/保存连接不创建 driver、不连接做负向测试，正常配置无凭据读取，旧明文配置保留既有迁移。
5. 若 2/10/30 标签基线显示明显斜率，先实施 START-QW-03，只压缩中间前台激活，不改后台 tab 的 `navigate_to()` 或 VFS driver 调用。随后用线程/I/O trace 判断是否进入独立的 START-EXP-01（仅本地后台目录的受控延后扫描），而不是在一个改动里同时改变激活与加载语义。
6. START-QW-04 至 START-QW-06 按实测排序：拖拽清理先完成多进程安全/测试隔离再改时序；native license check 昂贵时去重；ATBSys 若确实与首帧争用再延期启动。它们都必须报告“首屏收益”和“稳态内存是否不变”，不能把延期工作误报为消除工作。
7. 若 trace 显示首标签路径校验/导航耗时显著，再独立实施 START-QW-07；仅去掉恢复前的冗余初始导航，不减少后台标签的导航或触碰 VFS driver 加载行为。慢卷与 SSD 分开验收，避免把旧 token 丢弃的导航误记成双重目录扫描。
8. 对最大化会话先记录 `showEvent`/layout 次数、录屏闪烁和首帧；若重复显示确实产生明显开销，再实施 START-QW-08，并逐一复核会话与配置最大化状态的四种组合。START-ARCH-01 三阶段生命周期只是局部修正仍不足时的高风险候选，不能先入为主取代 07/08。
9. 任何后续启动优化均分别对比首帧、首目录列表、后台标签最终 ready、首次输入响应和内存 Footprint；不能只把开销转移到首个交互或只报告最有利指标。

## 验收标准

- 阶段 0 固定一个或多个能复现用户 1 GB 报告的场景，并设定明确的稳态/峰值目标；没有该场景的实测，不宣称找到根因或完成降内存。
- 每个代码批次用固定工具链/构建参数产出的基线 A、候选 B 两份 Nuitka 产物及同一数据集对比；记录产物摘要和未提交补丁身份，不能把“同一构建配置”混写成同一个二进制。结果同时列出空闲稳态、峰值、窗口关闭后的回落及测量方差。
- 用户可见行为不变：目录内容完整，文件格式仍可打开，图像仍可放大，标签/选择/光标/排序/筛选/刷新语义保持，窗口可多实例打开，错误输入仍有合理提示。
- 进行至少 5 轮重复打开/关闭后，内存回到可重复的稳态区间，不随轮数持续线性上升；若 macOS 分配器保留 RSS，则用原生 Footprint/Allocations 证明已释放对象，而不把 RSS 不立刻下降直接等同于泄漏。
- 所有改动通过对应单元回归和完整现有测试套件；两个 Nuitka 分发构建分别确认打包及功能路径正常。
- 启动性能审计使用固定 `.app` 与相同配置至少 5 次冷启动，报告首帧、活动目录列表 ready、首次输入响应的中位数/范围；`pynput`/macOS backend 启动导入和网络 VFS 按需加载行为属于保护性要求，不作为优化对象。

## 风险与控制

- **延迟/分批加载可能改变可见顺序或交互时机：** 用大目录的排序、快速搜索、选择恢复、实时刷新与取消操作回归。
- **图片缩放解码可能影响画质或缩放：** 保留原图重载路径，并检查 EXIF、透明通道、动画和非标准格式。
- **降低缓存上限可能增加磁盘/CPU访问：** 以内存收益和连续滚动、重复预览响应时间共同验收，不盲目减小缓存。
- **Nuitka 的静态包含与运行时导入容易混淆：** 禁止仅为减小包体删除功能依赖；先以运行导入证据和打包 smoke test 验证。
- **macOS RSS 回落慢不一定是仍有活对象：** 同时看 Footprint、分配栈和对象生命周期，不用周期性 GC 掩盖仍被引用的资源。
- **保护性功能不应为启动指标让路：** 保留 `pynput`/macOS backend 的启动导入和网络 VFS 驱动按需加载语义；任何未来优化不得改变这两条路径，若无法在约束内获得启动收益，应如实记录而非迁移开销。
- **“复用采样结果”容易错过动态变化：** 初始双面板可以共享同一次驱动列表快照，但用户触发刷新、连接管理变更和挂载变化必须重新采样；快照不得包含 driver、密码、token 或连接对象本身。
- **区分低风险激活快赢与高风险后台扫描调度：** START-QW-03 仍创建每个恢复标签并发起既有导航；START-EXP-01 若经证实有必要，只能另行设计本地后台目录的延后扫描与补偿。网络 VFS 恢复/driver 按需加载时机保持现状；必须同时验收首次切换、错误、数据新鲜度和关闭/保存会话。
- **Qt 图标可能继续持有 QPixmap：** PDF 缩略图任务必须同时管理 cache 与 item icon 生命周期，以原生内存/像素计数验证上限；只给 Python `dict` 加上限不构成验收。
- **Qt 跨线程对象有归属限制：** 工作线程可以处理独立 `QImage`，不得假设 GUI 线程创建的 `QPdfDocument` 可直接从任意 worker 调用，也不能在 worker 创建/操作 `QPixmap`；先验证官方 `QPdfPageRenderer.MultiThreaded`、项目 PySide6 与 Nuitka 兼容，再设计异步 PDF。缩略图完成回调必须有明确的 GUI 线程接收者和过期结果丢弃规则。
- **对象释放与任务取消不是同一件事：** Python 引用置空、停止 timer、disconnect、`wait(timeout)` 返回均不证明后台停止或 queued 结果被撤回；generation 检查必须先于状态修改，结束任务需最终 owner 收尾。Qt parent 持有的旧 model/worker 也不会因为 Python 局部变量消失而释放。
- **有界线程池不等于有界总内存：** 应用待办、正在解码、GUI 尚未消费的结果、图标及缓存持有分别验收；PDF renderer 的内部队列不能靠不存在的逐项 cancel API 补救，必须控制提交量。
- **文本/尾随日志的低峰值与完整历史不可混淆：** 普通文本当前有分块/窗口上限，tail 没有同等约束；直接截断 `QTextDocument` 会破坏回看和搜索，必须以磁盘分页或等效方式保留访问能力。
- **会话路径与窗口显示的时序有隐藏契约：** START-QW-07/08 不得改变首标签最终路径、flat/tree/排序状态、沙盒 fallback、VFS 加载/连接时机、最大化优先级或首次 show 前后依赖 `showEvent` 的 UI 更新；先加调用次数与最终状态测试，再改启动装配。
- **减少结构化数据常驻不等于降低解析峰值：** MEM-QW-05 仅去掉建树后的完整对象引用；大文件解析和 Qt item 构造仍可能是峰值来源，必须分别量测。
- **importtime 数字是本机开发环境的单次累计导入时间：** Nuitka 编译、文件缓存、macOS 动态库装载和系统权限可能改变实际收益；编译 `.app` 的冷启动端到端结果才是最终依据。

## 参考

- [内存架构术语表](memory_architecture_glossary.md)
- [ADR-001：PySide6 macOS 内存架构与占用优化](adr/ADR-001_pyside6_memory_optimization.md)（其中历史基线需按当前 Nuitka 构建复测）
- [首批实施后质询与补充任务](2026-10-18-post-implementation-grill-review.md)、[ADR-002：预览资源退役契约](adr/ADR-002_preview_resource_retirement.md)
- [第二批：预览资源与模型契约修复记录](2026-10-18-preview-resource-fixes.md)
- `src/atbcmder/core/navigation_history.py`
- `src/atbcmder/core/fs_model.py`
- `src/atbcmder/core/thumbnail_manager.py`
- `src/atbcmder/core/file_ops.py`、`src/atbcmder/core/stream_copy_worker.py`
- `src/atbcmder/vfs/session_cache.py`、`src/atbcmder/vfs/registry.py`、`src/atbcmder/vfs/vfs_manager.py`
- `src/atbcmder/main.py`、`src/atbcmder/ui/main_window.py`、`src/atbcmder/ui/file_panel.py`
- `src/atbcmder/ui/universal_viewer/`
- [Qt：QPdfPageRenderer（MultiThreaded 模式）](https://doc.qt.io/qt-6/qpdfpagerenderer.html)、[Qt：线程与 QObject 归属](https://doc.qt.io/qt-6/threads-qobject.html)、[Qt：GUI 线程与 QPixmap](https://doc.qt.io/qt-6.8/thread-basics.html)
- [Qt：QTextDocument 撤销历史与最大 block 数](https://doc.qt.io/qt-6/qtextdocument.html)
- [Qt：QImage 的 reentrant 与 sizeInBytes](https://doc.qt.io/qt-6/qimage.html)、[Qt：setModel 与旧 selection model 的所有权](https://doc.qt.io/qt-6/qabstractitemview.html#setModel)、[Qt：断开信号后已投递事件仍可到达](https://doc.qt.io/qt-6/qobject.html#disconnect)、[Qt：零 timer 的事件顺序](https://doc.qt.io/qt-6/qtimer.html)
- [Apple：Autorelease Pool Blocks](https://developer.apple.com/library/archive/documentation/Cocoa/Conceptual/MemoryMgmt/Articles/mmAutoreleasePools.html)、[PyObjC：线程与 autorelease pool](https://pyobjc.readthedocs.io/en/latest/core/intro.html#working-with-threads)
- `scripts/build_app_nuitka.sh`、`scripts/build_app_nuitka_for_store.sh`
