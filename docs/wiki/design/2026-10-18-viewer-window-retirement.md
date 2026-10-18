# 查看器窗口最终销毁：现场证据与保守实施记录

日期：2026-10-18。PR：[#59](https://github.com/aitobox/ATBCmder/pull/59)。本批基于 `425ae894`，保留前两批优化及现有功能，按用户要求继续完善原 PR。

## 新现场证据

用户确认全部预览窗口关闭，仅剩文件管理主窗口。对 `/Applications/ATBCmder.app` PID 97065 的只读采样记录了：

- 版本 2.3.7 (1318)，实际运行 ARM64；进程启动于 2026-10-18 17:51:36 +0800。
- 可执行文件修改时间 2026-10-17 07:24:58 +0800，SHA-256 `29aa43036bb3c84509efc66dae77f8cdeda2df20d30dec5adc76c4f2e1ec2c5f`。磁盘摘要不等于原子进程镜像身份，未找到源码 commit 清单；不能用该进程验收 10 月 18 日的 PR 修复。
- `footprint` 最终值 1800555352 B（约 1.68 GiB），峰值 1883032456 B；RSS 只有约 300 MiB，不能将压缩/交换记账当作应用已经释放所有权。
- 独立时点的完整 vmmap 中，152 个不同 SurfaceID 明确标为 **Qt Raster Backingstore**，按地址跨度合计 922484736 B（879.75 MiB）；其中 75 个 1600×1200 缓冲共 549.609375 MiB。
- 原生堆有 26 个 QMainWindowWrapper、14 个 QDialogWrapper。尚未建立每个表面到 Python 子类/窗口的所有权映射，不能将全部 880 MiB 都认定为可回收预览内存。
- malloc zone 约 616 MiB 已分配、约 39 MiB 碎片（约 6%）；大量 non-object 分配没有调用栈，不能全部归到 Python、图片或某种格式。atbsys 子进程约 10.9 MiB，不是本次大头。

完整诊断工具输出、原生堆/线程样本及独立探针保存在本机临时诊断目录；不将包含本机环境细节的原始数据加入仓库。REA vmmap 采集 ID：`ev_b6ff8705e170e5169b3311593cd302465655c73ff29687f05b8f896d3babd4bf`；raw terminal frames 完整，rendered-terminal 副本有预算截断。以上分类数据来自实际读取的原始工具输出，不依赖截断副本补齐。

## 原因与本批设计边界

`MainWindow._show_viewer()` 从 Python 列表移除关闭窗口，不解除 Qt parent 的销毁所有权。前一批已经清理 QLabel、pixmap/movie 或 panel，但窗口本身仍可存活，连带原生 backing store 不属于 malloc pressure relief 可代为销毁的对象。

独立 offscreen 诊断中，ImageViewerDialog 与 UniversalViewerDialog 各关闭 20 次，GC、compact_memory 和 DeferredDelete 后仍各有 20 个隐藏子窗口；显式销毁后才归零。该探针仅证明源码对象所有权，不量测原生显存/足迹收益。原 Pascal `.doublecmd/src/fviewer.pas` 的 `frmViewerClose` 使用 `caFree`，关闭前另有线程收尾；应保留这一生命周期语义，不简单全局开启删除。

### 已实施

1. **仅在管理入口设置丢弃型策略。** `_show_viewer()` 接收的都是入口新建的独立查看器，在显示前设置 `WA_DeleteOnClose`；不修改查看器类的全局默认，不改变直接创建的图片查看器关闭后显式 reload 的能力。VFS 临时文件已有 destroyed 清理继续执行，不改变 driver 导入、注册、连接或传输时机。
2. **接受关闭后再退役。** UniversalViewerDialog 先让基类处理事件；若拒绝，保留 panel、内容、语言订阅及跟踪列表；接受后才沿原有路径 cleanup、安排 panel 删除并发出 closed。图片查看器已有接受关闭保护保持。
3. **独立修正过期追加状态写入顺序。** TextPanel `_on_append_chunk_loaded()` 先核对 generation，再修改 `_is_streaming`，避免过期结果熄灭新请求的 loading 状态。不改变 worker 生命周期、信号签名或读文件调度。

### 明确暂缓

- **完整文本 worker 回收与全部初始回调隔离：未纳入。** 实验方案在 GUI 接收者/finished 退役路径中新增了提前删除 QThread。虽然新增小样本可以通过，但联合流式测试及单独 `tests/ui/test_text_panel_stream.py` 出现 SIGSEGV / SIGBUS / pure-virtual abort，原生栈落在 QObject/QThread 析构。调整接收者归属和删除顺序未获得稳定结果，不能宣称确切底层原因已经定位。因此完整撤回该方案，保留既有取消/等待/parent 销毁行为；实验差异、测试与失败日志移入 ignored 诊断目录，不作为已通过回归或正式修复提交。MEM-FIX-01 只完成上述状态写入顺序小项，其余仍待独立设计和验证。
- 大图视口渲染、原图/放大位图预算、PDF/缩略图调度，以及主动回收遥测不混入此小批次；保持图片质量、缩放范围、动画及原有格式支持。
- 本批不是对所有 QDialog/QWidget 的无差别销毁；主窗口/缓存窗口、编辑器和后台音频的策略不改。

## 回归与验证

新增正式测试在 `tests/codereview/20261018_203335/`：9 项，修改前 8 项观察到预期失败，1 项验证既有复用能力。覆盖图片/动画/通用图片/文本四条管理路径各 20 次关闭，原生包装对象失效及 parent 子窗口归零；另一查看器保持显示；拒绝关闭不破坏内容与跟踪；现有 destroyed 临时文件清理；非管理图片查看器仍可显式重新加载；旧追加结果不修改当前 loading 状态。

- 修改前相关模块基线：44 passed。
- 保守实现联合回归：60 passed in 6.98s，包含四项真实文本流式/分页回归。早期实验中的原生崩溃不是通过/跳过项；最终方案不包含该实验代码。
- 应用入口/VFS/前批联合回归：60 passed in 38.61s。与上述集合有重叠，不相加作为唯一用例数。
- 独立审查批准最终最小差异，无必须修复项；审查未运行并行测试。审查确认 `_show_viewer()` 当前所有调用方均新建实例，Universal Viewer 原先已清理/删除面板，VFS destroyed 清理不变。
- 审查边界逐项保留：编译版收益须原生 A/B；完整文本 worker/初始回调隔离仍待设计；多媒体/退出穷尽竞态不能由小样本证明；渲染/PDF/缩略图及 keyboard/VFS 受保护策略不改。`cmd_ViewLogFile()` 直接 show 的日志查看器不经过本管理入口，保留既有策略并列为后续逐入口审计项，因此不能宣称已消除全部隐藏窗口。
- Python 编译检查与 `git diff --check` 通过。
- 最终项目级命令：`pytest tests/ -q --deselect=tests/test_universal_viewer_document.py::test_huahuadie_docx_pagination_if_exists -ra --durations=15`，**2632 passed, 3 skipped, 1 deselected in 434.31s，0 failed，退出码 0**。3 项均因缺少 `lupa` 跳过；唯一排除项依赖本机私人文档，与前两批口径保持一致，不是无排除全套通过。

测试沿用隔离 TMPDIR/config、offscreen 和系统沙盒保护真实 Preferences/cache/container。没有操作运行中的 APP，也没有重建或替换其安装包。源码验证不能代替原生 Qt、跨架构、Nuitka 沙盒包的同工具链 A/B；特别是旧进程不会因为源码提交就释放已有窗口。

## 验收仍需完成

以基线与候选两份产物、相同配置和文件序列，测 1/20/50 次打开关闭后的窗口对象数、Qt backing store 数、footprint 与 1/5 分钟稳定态；同时覆盖取消关闭、多窗口、远程临时文件、文本/多媒体正在加载时关闭及退出。收益不得由“880 MiB 分类占用”直接推算为“已节省 880 MiB”。
