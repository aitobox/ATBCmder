# 预览资源与模型契约修复实施记录

日期：2026-10-18。依据：[实施后质询](2026-10-18-post-implementation-grill-review.md)与 [ADR-002](adr/ADR-002_preview_resource_retirement.md)。用户批准修复已确认的五类问题，继续在 `codex/low-risk-memory-startup` 工作，保留已有未提交修改。

## 范围与验证

本批修复图片显示持有方、图片面板状态、共享表格通知、SQLite 资源退役、DataPanel 异常恢复。不改原图质量/缩放范围、不换渲染器、不全局销毁关闭窗口，不改 keyboard / VFS 时机。窗口壳最终销毁及编译版性能 A/B 仍单独验收。

新增正式回归放在 `tests/codereview/20261018_194648/`。逐项观察失败再实现，完成后联合回归及一次独立整批审查。全项目验证单列此前耗时 10308 秒、依赖本机个人文件的文档用例；本批不重新加载该个人文件，报告准确的 deselect 数，避免将结果写成无排除全套通过。

## Task 1: MEM-FIX-IMAGE-01A 图片窗口关闭释放显示资源

接受关闭后清 label 的 pixmap/movie 绑定，关闭并延迟释放独占 movie，清源 pixmap；拒绝关闭时保留内容。静态↔动画切换、重复关闭、多窗口及 parent 持有的关闭窗口都验证；不改变 WA_DeleteOnClose 策略。

## Task 2: MEM-FIX-IMAGE-02 图片面板一致清图与动画重载

由 InteractiveImageView 统一清 scene/item/geometry；加载失败不保留旧图。动画新文件首帧重新建立尺寸和显示，错误输入、cleanup 重复调用、旋转/缩放及不同尺寸静态/GIF 切换保持可用。保留幻灯片的既有切图行为，不引入加载线程。

## Task 3: MEM-FIX-02 渐进模型正确通知行列插入

有限批次读取与模型发布分开，公开维度仅在 begin/end 内改变；列扩张有独立通知。覆盖 0/1/499/500/501/1200 行、变宽行、异常生成器、持久索引、选区、实际 CSV/XLSX 和 SQLite 消费者；保留首次 500 行及 peek 行为。

## Task 4: MEM-FIX-03 SQLite 清理与重载退役数据源

私有模型替换后回收旧 model/selection；数据源退役依次解绑 view、关闭 generator/cursor、关闭 connection。load 开始只释放旧资源，不重置筛选/搜索语义；空/缺失/损坏/无表数据库不能留下旧连接。覆盖 20 次切表及数据库重载、BLOB/NULL、复制和 viewer 复用入口。

## Task 5: MEM-QW-08 建树异常后恢复绘制

DataPanel 保存进入前的 updatesEnabled 状态，以 finally 恢复；保留错误文案、解析器和树预览规则。注入中途建树异常，验证错误态、再次加载和调用方原先禁用更新的情形。

## Review Focus

图片像素及 QLabel movie 绑定是否真的释放；拒绝 close 是否仍保留内容；重复清理和静态/GIF 切换是否使用失效 item；模型通知阶段、空行与后续列扩张是否保持选择/持久索引；Qt aboutTo 回调重入 fetch/close；SQLite generator/cursor/connection 的关闭顺序与重载筛选语义；初始列/peek/EOF/异常行为；DataPanel finally 是否恢复原始绘制状态。最终审查对照本批开始前的工作区快照，区分首批已有修改。

## 结果

### 已实现

| 修复 | 实际行为与验证 |
|---|---|
| 图片窗口关闭 | QMainWindow 接受关闭后才清源像素、QLabel 显示绑定及 movie；独占 movie 安排 deleteLater。20 次重复开关静态/GIF 窗口后 label 无像素/movie，其他窗口仍显示；拒绝 close 时内容和动画继续可用 |
| 图片面板 | `clear_image()` 同步清 item 字段、scene 和 geometry；切图先退役上一张，坏图不留下旧像素，合法动画在 start 前建立 loaded 状态，首帧更新正确尺寸。保留幻灯片计时及旋转/缩放操作 |
| 渐进模型 | 有限读取与发布分离；列和行分别在 begin/end 中改变维度；同步 fetch 回调重入被拦截。EOF、部分批次读取失败、空行、501 行边界及后续更宽行保持一致；选择/持久索引仍有效 |
| SQLite | view 脱离旧模型后关闭 generator/cursor 再关闭 connection；旧 model/selection 延迟回收。重载不清筛选/搜索输入，空/缺失/坏/无表数据库不保留旧连接；真实 viewer 复用入口及 20 次切表验证通过 |
| 结构化数据 | 以 finally 恢复原先 updatesEnabled；建树异常后可继续加载，调用方原已禁用更新时也保留该状态 |

### 验证记录

- 新增 5 个测试文件、31 个用例，全部在上述时间戳目录；逐任务先观察对应缺陷失败再实现。一个 viewer 集成用例最初未 show 窗口，因既有 showEvent 才启动加载而拿到 None；修正测试入口，没有改变产品显示/加载时机。
- 各任务组合回归：18 / 36 / 39 / 39 / 13 项通过（集合有交叠，不相加作为唯一测试数）。
- 独立整批审查没有 Critical / Important / Minor 修复项；审查方独立运行本批测试，**31 passed in 3.78s**。
- 项目级测试：`pytest tests/ -q --deselect=tests/test_universal_viewer_document.py::test_huahuadie_docx_pagination_if_exists -ra --durations=15`，**2623 passed, 3 skipped, 1 deselected in 443.75s，0 failed，退出码 0**。3 项跳过均为 `tests/test_scripting.py` 的 `lupa not installed`；唯一排除项是上述本机私人文档用例。不能将此结果写成无排除的全套通过。
- Python 编译检查和 `git diff --check` 均通过。测试在独立 TMPDIR/config 和 offscreen 下执行，并以系统沙盒阻止真实应用配置/cache/container 写入；未操作运行中的 ATBCmder。
- 上述实现与验证阶段保留原分支和已有未提交改动，没有 commit、merge 或 push。原始日志与开始时源码差异保存在 ignored `.superpowers/sdd/2026-10-18-preview-resource-fixes/`。

### 保留的边界

窗口壳及原有 Qt parent 策略保留；本批释放重型显示资源，没有全局设置 WA_DeleteOnClose。图像缩放渲染、后续动画解码失败策略、异步加载和原生 Qt/Nuitka 跨架构验收仍为独立工作。表格回归直接覆盖行通知中的 fetch/close 回调，列通知也使用同一 guard，但没有单列回调重入用例。

源码回归与资源绑定计数证明这些已复现问题被修复，不代表编译版已消除 1 GiB 场景。图片/动画工作集的打开、放大、反复开关与 1/5 分钟 footprint A/B 测量仍按 MEM-INV-IMAGE-01 / PERF-VERIFY-01 执行，保持原图质量和现有功能。

当前安装的 Nuitka 沙盒包不会因源码改动自动更新，必须重新构建后才能包含本批修复；本轮没有重建或替换该应用。

## PR 集成验证（2026-10-18）

用户随后授权提交 PR，并要求只提交本次优化、保留原分支。两批实现、49 项新增回归及相关设计文档已保存于 `codex/low-risk-memory-startup` 的 `5cfd9173`，再完整移植到基于远程 `main` 的 `codex/preview-memory-optimizations`。移植前后补丁及文件树一致；实际远程基线为 `b4509c8f95e128723995a83cb3b9dd49f374380c`，此前本地的 5 个既有发布/权限提交此时已位于远程 `main`，不作为本 PR 的新增提交或差异。

在新 PR 分支重新执行同一项目级命令，结果为 **2623 passed, 3 skipped, 1 deselected in 455.54s，0 failed，退出码 0**。跳过与排除原因同上；Python 编译检查及差异空白检查通过。本次集成不合并 PR、不触发额外发布、不替换安装中的沙盒应用。
