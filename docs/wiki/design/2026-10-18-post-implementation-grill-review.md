# 首批优化实施后的设计质询与补充任务

日期：2026-10-18。对象：`codex/low-risk-memory-startup` 当前未提交改动、[主计划](2026-10-17-runtime-memory-optimization-plan.md)及[首批实施记录](2026-10-18-low-risk-optimization-batch.md)。

本记录的质询阶段只做代码审查、隔离诊断与文档修订；随后用户已批准并完成五类源码修复，见[修复实施记录](2026-10-18-preview-resource-fixes.md)。以下小样本表是修改前证据。首批优化的 2593 passed / 3 skipped 是更早一轮结果；不能用诊断脚本成功运行代替修复回归。

用户明确调用 `grill-with-docs`。已读取入口 `SKILL.md`，它要求加载 `grilling` 和 `domain-modeling`；当前会话没有 Skill 调用工具，且本机技能目录未找到这两个子技能。采用核查假设、验证资源状态、记录决策和术语的方式完成审查，未声称完整执行缺失子技能。

## 用户补充与优先级变化

本轮用户确认：高占用发生在**预览大文件**时，其中**图片或动画**最容易触发；**关闭全部预览后没有明显回落，反复预览会继续累积**。具体格式、像素尺寸、缩放比例、窗口数和指标列尚需记录。这个反馈与已发现的关闭后像素持有路径相符，但仍需用户工作集的编译版测量才能确认 1 GiB 的具体贡献。

后续优先验证独立图片查看器和 Universal Viewer 图片面板；先修复明确的资源持有/无效对象问题，再测是否需要改变缩放渲染。文本/PDF/表格的独立问题继续保留，启动微优化不再作为解释此场景的主线。`pynput`/macOS keyboard 启动导入、VFS driver 时机仍属保护项。

## 小样本证据

环境：conda `ATBCmder`、PySide6 6.11.1、offscreen、独立临时目录及配置写保护。全部图像为本次生成的 64×48 PNG / 32×24 双帧 GIF，数据库和 JSON 也在临时目录创建，没有载入用户大文件或操纵运行中的应用。

| 质询 | 观察 | 结论边界 |
|---|---|---|
| 清空独立查看器 `_pixmap` 后，显示像素是否也释放？ | 关闭后 `_pixmap.isNull() == True`，`image_label.pixmap().isNull() == False`；有父窗口的查看器连续关闭 3 个后，仍有 3 个子窗口和 3 个持有像素的 label。GIF 窗口的 `_movie` 已置空，但 label 的 movie 绑定仍存在，movie 的 `isValid() == True` | 已确认另一个强持有方；尚未测实际大图的 MiB 增量 |
| `scene.clear()` 后 Python 字段是否还表示有效图像？ | scene item 数为 0，旧 item 的 `isValid() == False`，但 `view.has_image() == True`；同一 panel 的 cleanup→再次 load GIF，经真实帧信号触发 `QGraphicsPixmapItem already deleted` | 已确认失效包装对象与状态判断不一致；不是首批五项修改引入 |
| 加载损坏图片会不会清掉上一张？ | `_is_loaded == False`，scene 仍有 1 个旧图 item | 错误态仍显示并持有旧图；需要与正常的异步“加载中保留旧图”区分 |
| 动画是否启用了缓存所有帧？ | 当前 GIF 实例 `cacheMode() == CacheNone`，代码未设置 CacheAll | 不能提议“关闭已有 CacheAll”并声称解决；解码器工作缓冲仍需原生测量 |
| 表格数据变化是否发生在 Qt begin/end 通知之间？ | 初始为 500 行 / 1 列；`rowsAboutToBeInserted(500,999)` 时 rowCount 已是 1000，完成后列数为 2、列插入信号为 0 | 已确认行/列结构通知契约被破坏；未证明具体崩溃或数据丢失 |
| SQLite cleanup 是否释放当前行数据？ | 读取 1000 行后 cleanup，连接已关闭，但 view 仍绑定同一个有效模型，rowCount 仍为 1000 | 清理模型持有不完整；窗口最终销毁可能释放，不能称为关闭后永久泄漏 |
| SQLite 有效文件→空文件是否关闭旧连接？ | panel 仍持有旧连接，旧连接仍可查询旧数据库 | 新文件错误态与旧资源未隔离；不是重复切表旧 model 不删除，后者代码已有 deleteLater |
| 结构化建树失败能否恢复绘制？ | 在真实解析完成后注入建树异常，错误 banner 已显示，`tree.updatesEnabled() == False` | 已确认异常恢复缺口；不据此推断普通 JSON 都会冻结 |

7 个隔离诊断场景运行完成，最后一次输出为 `7 passed in 0.65s`。这是观察脚本成功收集上述异常状态，不是 7 个修复已通过回归。输出保存在本地 ignored 执行目录的 `grill-probes.log`；上表保留复现输入与关键结果，便于将来转成失败优先的正式回归测试。诊断期间未修改已完成批次的产品差异，`git diff --check` 通过。

## Task MEM-FIX-IMAGE-01：独立图片窗口关闭时释放所有显示持有方

**优先级：P1（用户图片工作流）｜风险：A 低，B 中｜状态：A 已实现并回归；B 经晚间现场采样后已按管理入口实现，非管理默认策略保留，原生收益仍待验收。**

晚间现场 footprint 约 1.68 GiB，约 880 MiB 映射明确标为 Qt Raster Backingstore；仅主窗口可见时仍有 26 个 QMainWindowWrapper。独立探针证实关闭后 parent 所有权使窗口存活。后续修复、暂缓项和验证见[窗口最终销毁实施记录](2026-10-18-viewer-window-retirement.md)，以下 A/B 描述保留设计时边界。

- 证据：`src/atbcmder/ui/image_viewer.py:492-502` 只清 `_pixmap` / 停 movie；显示 pixmap 在 `:319-326` 交给 QLabel。普通本地入口以 MainWindow 为 parent（`main_window.py:3583,4071`），没有像部分远程入口那样设置 `WA_DeleteOnClose`。`_show_viewer()`（`:3013-3040`）从列表移除窗口并安排 compaction，不等于移除 Qt parent 所有权。
- A：仅在接受关闭后释放 label 的显示内容/电影绑定、停止并释放独占 movie 及源/缩放缓冲；处理重复关闭、静态↔动画切换、失败文件和多窗口。确认 close 被拒绝时仍能继续显示。先保留现有窗口隐藏/重用语义，不全局添加 `WA_DeleteOnClose`。
- B：A 验收后若空窗口/连接闭包仍随反复开关积累，再逐入口审核是否允许销毁窗口，或显式解除已不需要的 parent/信号持有。不能仅凭“有 parent”就断定可删除，更不能破坏其他打开中的查看器及远程临时文件清理。
- 正式回归：真实 QLabel / QMovie、与 MainWindow 一致的 parent 路径，重复打开/关闭 20 次；接受关闭后 label 无像素/无电影绑定，movie 不运行，活跃窗口仍正常；再用大图测窗口关闭后 1/5 分钟的 footprint。先证明 Python/Qt 持有方释放，再解释 RSS 是否回落。

## Task MEM-FIX-IMAGE-02：图片面板清理、失败与动画复用保持一致状态

**优先级：P1 正确性｜风险：低到中｜状态：清图、失败状态和动画重载已实现并回归。**

- 证据：`image_panel.py:450-457` 清 scene 却未清 `view._pixmap_item`；`has_image()`（`:139-140`）只测非 None；动画帧更新（`:351-361`）会操作已删除 item。Qt [QGraphicsScene.clear](https://doc.qt.io/qt-6/qgraphicsscene.html#clear) 会删除 items，而非只从画面隐藏。
- A：由拥有 scene 的 view 提供一致的清图操作，清 item 引用、scene geometry 和必要显示状态；cleanup 幂等，静态/动画重新载入能创建新的有效 item。避免在未来每个调用方散落 `isValid()` 来掩盖状态失配。
- B：分别设计“切文件加载中”和“最终加载失败”的显示状态；失败时不继续把旧图当成新路径内容。保留缩放、EXIF、透明度、旋转/翻转、幻灯片和快捷键；只有新资源建立时才更新与其尺寸相关的 sceneRect。若引入异步加载，还需额外 request/generation，不把线程改造混入本项。
- 正式回归：PNG→cleanup→GIF、GIF→PNG、大小不同的 GIF 往返、重复 cleanup、坏图→好图；`has_image()` 与实际有效 item 一致，动画连续前进，不触发 deleted-object 异常；错误态不持有上一张的像素。

## Task MEM-INV-IMAGE-01：区分原图、缩放位图和动画解码峰值

**优先级：P1 测量｜风险：测量低，渲染替换中到高｜状态：待测量。**

- `ImageViewerDialog._set_zoom()` 每次创建完整的缩放 pixmap，再交给 label（`image_viewer.py:319-326`），同时保留原图。按独立 RGBA 缓冲估算，8000×6000 原图约 183 MiB，2 倍线性放大的像素面约 732 MiB；这是像素成本推算，不是测得 footprint，也不应在 1:1 隐式共享时重复计数。
- 用固定图像分辨率/格式和缩放脚本分别测 fit、1:1、2×、反复 resize/切图，以及单窗口/多窗口、关闭后稳定态。动画另记录帧尺寸、格式、帧数、循环数及 cacheMode，区分 movie/label/scene/解码器持有。不能用压缩文件大小估计内存，也不能把 CacheNone 当作整个解码器只有一份帧缓冲的证明。
- 若大部分增量来自整张缩放位图，再独立设计视口绘制/变换，保留原图质量、所有放大倍数、滚动和定位；不得通过降分辨率、缩小缩放范围或停用动画获得表面收益。未得到对照结果前不改渲染架构。

## Task MEM-FIX-02：渐进表格模型遵守结构通知事务

**优先级：P1 正确性前置｜风险：中（共用于表格与 SQLite）｜状态：行/列通知事务及 fetch 重入防护已实现并回归。**

- `VirtualSpreadsheetModel.fetchMore()`（`spreadsheet_panel.py:165-174`）先经 `_fetch_next_batch()` 修改 `_loaded_rows` / `_col_count`，随后才 begin/end。Qt 要求在实际插入前开始通知，详见 [模型结构通知](https://doc.qt.io/qt-6/qabstractitemmodel.html#beginInsertRows)。原有测试只验证完成后的数量，首批旧模型回收没有修改这段逻辑。
- A：把迭代读取/格式转换得到的有限批次与提交到公开模型分开；数据未提交前 rowCount 保持旧值，begin→发布批次→end。EOF、读取异常和取消不得虚报插入范围；保留 peek 和 500 行渐进读取。
- B：当后续批次出现更宽行时，使用正确的列插入通知，不能直接改 `_col_count`；固定 headers、空行和不同宽度 CSV/XLSX/SQLite 结果分别回归，不用全量 modelReset 破坏选择/持久索引。
- 正式回归：记录 aboutTo/inserted 阶段的行列数；1/499/500/501/1200 行、晚出现新列、空/异常迭代器、QPersistentModelIndex、选区和 header。可用 QAbstractItemModelTester，先关闭或控制其自动 fetch，避免测试工具把所有数据提前读完。修改共享模型后必须联合验证 SpreadsheetPanel 与 SqlitePanel。

## Task MEM-FIX-03：SQLite 数据源切换与清理释放完整资源

**优先级：P1（数据库预览条件性）｜风险：低到中｜状态：数据源退役、错误路径及重载已实现并回归。**

- `SqlitePanel.cleanup()`（`sqlite_panel.py:520-546`）未解除 view→model 绑定或删除当前 model；`load()`（`:339-357`）在空/缺失输入提前返回，或新连接覆盖字段之前，也没有统一关闭旧数据源。
- A：cleanup 先解除 view 绑定，关闭独占行 generator/活动 cursor，再关闭所属 connection，最后释放旧 model/selection；保留错误展示、只读 URI、BLOB/NULL 格式、表/视图筛选和选择/复制。重复 cleanup 不操作已关闭对象。
- B：新 load 开始时显式退役旧数据源，使有效→空/缺失/损坏/无表数据库都不再持有旧连接。把“释放数据源”与“重置 UI 筛选/搜索”分开；不能直接在 load 顶部调用完整 cleanup 而悄悄改变原有筛选/导航语义。
- 正式回归：真实 SQLite、1200 行、20 次表切换与数据库 A→B→空→坏→好，验证旧连接无法再查询、模型弱引用释放、当前数据库仍可渐进读取和复制；完整 viewer 复用同一 panel 的集成入口也要覆盖。不要误报成旧切表 model 没有 deleteLater，当前切表代码已有删除。

## Task MEM-QW-08：结构化数据建树异常后恢复绘制状态

**优先级：P2｜风险：低｜收益：错误恢复正确性，不宣称高内存收益｜状态：绘制状态 finally 恢复已实现并回归。**

- `DataPanel.load()`（`data_panel.py:233-244`）的 setUpdatesEnabled(False)/True 未成对覆盖异常路径。使用局部 try/finally 恢复进入前的绘制状态，保留现有解析异常文案与字段释放规则。
- 正式回归：建树中途注入异常，错误信息可见，绘制状态恢复；随后加载有效/空文件、重复 cleanup 均正常。另覆盖进入时已由调用方禁用更新的情形；不新增解析线程或改变树预览规则。

## Task PERF-VERIFY-01：可重复的两份构建与独立资源契约

**优先级：P1 发布验收｜风险：低｜状态：待测量/补回归。**

1. 对照使用**基线 A 与候选 B 两份产物**，固定构建工具链/参数和文件工作集，而非声称“同一个二进制修改前后比较”。记录实际可执行文件摘要、基础 commit、工作区补丁摘要（本批未提交，只有 HEAD 无法标识候选源码）、Python/Qt/Nuitka、架构、macOS、插件、entitlements、配置和会话。
2. 同一批合成/授权样本交错运行 A/B，记录首帧、首次可操作、预览打开/缩放峰值、20 次关闭后的模型/窗口/movie/像素持有与 1/5 分钟 footprint；冷/暖缓存样本分开。收益须大于重复样本波动；异常长测试的 elapsed time 不当作 CPU 或 APP 性能。
3. ARM 当前 Qt 6.11.1 的结果不能替代 x86_64 对应 Qt 6.8/6.9 及两条分发构建。用原生 GUI 与实际沙盒验收，避免 offscreen 全绿代替发布判断。
4. 新回归断言资源转移与 Qt 通知阶段，而不只断言最终 rowCount、字段为 None 或 cleanup 被调用。异常/重新加载、同一对象幂等、DeferredDelete 前后与仍存活的其他窗口分别覆盖。Qt parent 是销毁所有权，不是“没有其他使用方”的证明。
5. 性能/回归使用仓库合成 fixture；本机真实文档的条件用例单列 opt-in 集成验证，并保留 skip 原因与原始报告。上一轮超长个人文档用例只能作为需进一步核实的观察，不能推断泄漏或直接改产品来缩短测试。

## 下一批建议

五类源码修复已在独立批次完成，见[实现与验证结果](2026-10-18-preview-resource-fixes.md)。下一步保留图片工作流原生测量；只有确认渲染峰值或空窗口累积仍贡献明显时，再评审视口绘制与窗口壳最终销毁，不与本批已完成修复混为一谈。首批已经验证的优化保持。

领域与决策见 [ADR-002：预览资源退役契约](adr/ADR-002_preview_resource_retirement.md)和[内存术语表](memory_architecture_glossary.md)。
