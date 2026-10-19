# 首批低风险内存与启动优化实施记录

日期：2026-10-18。依据：[主优化计划](2026-10-17-runtime-memory-optimization-plan.md)。

用户批准实际编码，但要求搁置可能破坏功能的改造；并选择在当前目录的新分支工作。分支：`codex/low-risk-memory-startup`，起点：`b4509c8f95e128723995a83cb3b9dd49f374380c`。

## 批次边界

- 本批只处理确定的无消费者引用、已有缓存限界遗漏、只读查看器撤销记录、独占旧表格模型及一次冗余配置读取。
- 不改 `pynput`/macOS keyboard 启动导入，不改网络 VFS driver 的按需加载/连接时机。
- 暂缓属性快照语义改造（MEM-QW-01）、缩略图/PDF 异步化、文本 worker 调度/搜索重构、后台标签惰性加载/暂停轮询、共享驱动列表、工具栏装配、license/ATBSys 时序、拖拽清理和窗口生命周期。
- 不新增用户界面文字，不改解析器、文件格式支持、文本内容/搜索范围或网络协议。已存在的设计文档变更不回滚。
- 先写会失败的回归，再做最小实现；审计新增测试放在 `tests/codereview/20261018_135550/`。每项独立验证，最终做组合回归及全套测试尝试，报告失败/跳过而不掩盖。

## Task 1: MEM-QW-02 导航辅助缓存遵守既有上限

文件：`core/navigation_history.py`。

测试先覆盖 push 超过 200 个不同目录、同路径更新、空选择、空光标、back/forward 及近期路径恢复。预期：新增边界用例在现代码失败。

实现仅让 push 复用现有 save 方法；不改已有缓存顺序/上限、历史栈、信号或选择集合引用语义。验收：两个辅助缓存有界，最近选择/光标仍可恢复。

## Task 2: MEM-QW-05 结构化数据建树后释放解析对象

文件：`ui/universal_viewer/data_panel.py`。

测试用可追踪生命周期的真实 dict 子类验证解析对象不被 panel 持有，且树节点、过滤、错误加载、cleanup 行为保持。预期：现代码因 `_raw_data` 强引用失败。

删除没有消费者的 `_raw_data` 字段/赋值；不调整树构建、截断规则或解析器。原始 Python 对象仅在同步建树调用期间存在。

## Task 3: MEM-QW-06 禁用只读文本查看器的撤销记录

文件：`ui/universal_viewer/text_panel.py`。

测试实际 QTextCursor 流式/tail 追加、重新加载/编码切换后的文档内容、搜索与 undo 步数；另确认通用 CodeViewerWidget 仍保留 undo 能力。预期：只读 TextPanel 现有程序式追加仍产生撤销记录。

仅在 TextPanel 对自身 code_viewer 禁用 undo/redo。不得修改 CodeViewerWidget 基类或编辑器。

## Task 4: MEM-QW-07 释放表格独占的旧模型

文件：`ui/universal_viewer/spreadsheet_panel.py`。

测试替换模型、真实 XLSX sheet 往返、CSV/损坏/空文件、重复 cleanup、生成器关闭、选择/复制/搜索及相同 model 重设。先证明旧模型/行/选择对象不释放。

仅回收 panel 独占且已脱离 view 的模型/选择模型；保留当前 sheet 懒加载行为。关闭迭代器与工作簿的次序明确；不将运行中/共享对象贸然删除。若实际所有权无法证明，则搁置该项而非扩大重构。

## Task 5: START-QW-02A 去掉重复的连接配置读取

文件：`ui/file_panel.py`。

测试驱动列表仍显示保存连接、刷新读取新配置，且每次列表采样只经过一次 ConnectionManager.load；旧凭据迁移维持构造函数的既有行为。

只删除紧跟 `ConnectionManager()` 的显式 `cm.load()`。不共享双面板快照、不缓存配置、不改 ConnectionManager、凭据迁移或 driver 注册/连接。

## 验证与结果

### 已实施的范围与直接证据

| 任务 | 实际修改 | 已验证的结果 |
|---|---|---|
| MEM-QW-02 | `push()` 的四处写入复用现有 save 方法 | 250 个目录的选择/光标缓存各由 250 限制为 200；历史栈、同路径信号与选择集合引用语义保持 |
| MEM-QW-05 | 删除没有读取方的 `_raw_data` 成员及赋值 | 解析 dict 的弱引用在 load 返回后失效；树节点、路径、过滤及空/损坏/新文件加载不依赖原始对象 |
| MEM-QW-06 | 只在 `TextPanel` 设置 `setUndoRedoEnabled(False)` | 程序式 stream/tail 追加撤销步数由 3/2 降至 0；编码切换与重载后仍禁用；共享代码控件仍能撤销 |
| MEM-QW-07 | view 脱离旧模型后关闭 iterator 并延迟删除独占模型/selection；空模型统一 parent；同模型幂等 | 连续替换后旧模型弱引用失效、生成器 finally 执行；两张 1,200 行 XLSX sheet 各读取 1,000 行并切换 20 次，model 子对象数稳定为 1，cleanup 后为 0；选择/复制/搜索及错误文件回归通过 |
| START-QW-02A | 删除 `ConnectionManager()` 后重复的显式 load | 每次驱动列表刷新读取连接配置从 2 次变 1 次；下一次刷新仍看到新保存的连接；不缓存连接、不创建 driver、不改凭据迁移 |

`SpreadsheetPanel` 只管理明确归其所有的资源，未修改 SQLite 也使用的 `VirtualSpreadsheetModel` 类。Qt 官方说明替换 model 不会自动删除旧 model/selection，应由使用方处理不再使用的对象：[QAbstractItemView::setModel](https://doc.qt.io/qt-6/qabstractitemview.html#setModel)。本机 Qt 6.11.1 实测 selection 子对象数为 `3 → 5 → 5 → 5 → 5`，cleanup 后仍有 5 个内部对象，但已无数据模型；回归测试验证数量达到平台基线后不再增长，而不是硬写“必须只有一个”。没有遍历删除 header 内部对象，其他 Qt 版本应在发布前复验。

### 测试记录

- 环境：conda `ATBCmder`、PySide6 6.11.1、`QT_QPA_PLATFORM=offscreen`；测试配置和 `TMPDIR` 指向独立临时目录，系统沙盒禁止写入真实应用 Preferences/cache/container。未操作正在运行的编译版应用。
- 修改前相关模块基线：**44 passed**。
- 新增 5 个测试文件、18 个用例；逐任务先观察预期失败再实现（共 16 个失败用例，另 2 个行为保持用例修改前已通过）。路径：`tests/codereview/20261018_135550/`。
- 各项回归分别通过：**8 / 10 / 76 / 43 / 26** 项；这些集合存在交叠，不应相加当作全项目通过数。
- 合并相关模块回归：**163 passed in 17.20s**。新增测试最终强化了 20 次 XLSX 切换与 selection 数量平台验证，最终独立重跑：**18 passed in 2.26s**；`git diff --check` 通过。
- 全套 `pytest tests/ -q --durations=20`：**2593 passed, 3 skipped，0 failed**，进程退出码 0；pytest 报告总历时 10713.33 秒。耗时主要记在既有 `test_huahuadie_docx_pagination_if_exists`（10308.99 秒），本批未修改该文档预览路径。此处仅记录测试历时，未分离系统休眠、阻塞和 CPU 时间，不能当作性能基准或归因到本批改动。
- 独立审查：fresh-context reviewer 检查全部生产差异及新增测试，另独立运行表格 7 项回归；未发现 Critical / Important / Minor 修复项。审查不替代编译版性能测试。
- 未提交、未合并、未推送；现有文档修改保留。逐项测试与审查过程日志暂存在 git-ignored `.superpowers/sdd/2026-10-18-low-risk-optimization-batch/`。

本批源码修改共 5 个文件、22 行增加 / 16 行删除；全部新增回归及相关模块组合测试、全套测试、Python 编译检查和差异空白检查均已完成。全套测试在最后一次测试强化前已收集用例，强化后的 18 项回归另行重跑通过；两次运行使用相同的最终产品代码。

### 保守取舍与后续验收

1. 按用户选择使用当前目录新分支，而非迁移 worktree；代价是未提交修改仍与此 checkout 共享，应先保存/提交再自行切分支。
2. 主计划采用非数字任务 ID，因此增加本编号批次记录用于执行与回归，不取代主设计；仅实现上述五项，放弃本批追求更大但不确定的收益。
3. START-QW-02 只完成重复配置读取的小部分；卷/云盘双面板共享采样、toolbar、license/ATBSys、会话/窗口生命周期均保持原状，启动端到端收益尚未计时。
4. 保留当前 sheet 的加载算法与搜索范围、文本的已有 worker/过期回调/tail 增长行为；这些仍是主计划中的独立待办，不把它们混入资源回收小补丁。
5. 属性轮询、缩略图/PDF、后台标签等行为和线程改造暂缓；Qt header 内部对象跨版本回收未作保证，只验证本机平台基线稳定。
6. 没有把既有文档改动或无关测试问题算作本批实现。未获提交/集成请求，代码与测试留在分支供检查；发布前需要同一 Nuitka 沙盒构建、同一文件集、同一窗口/会话配置的内存与冷启动 A/B 测试。

源码 Qt 测试证明的是覆盖到的功能与资源持有契约，不保证绝对没有新 bug，也不等同于已解决用户 1 GiB 场景。发布验收仍需覆盖原生 macOS（非 offscreen）、现有目标 Qt 版本、沙盒权限、加载/关闭大型文件、20 次 sheet 切换及首次 VFS 操作；不改受保护的 keyboard 启动导入和网络 driver 时机。

### 后续审查补充（2026-10-18）

用户进一步确认图片/动画预览后内存累积且关闭不明显回落。[实施后质询](2026-10-18-post-implementation-grill-review.md)发现独立图片查看器的 label 像素持有、图片面板的失效 item、共享表格模型通知、SQLite 清理及 DataPanel 建树异常恢复问题。它们均不在首批修改的代码行中；现有全绿覆盖不到这些契约，不能据此排除缺陷。随后用户批准修复，见[第二批实施记录](2026-10-18-preview-resource-fixes.md)；本文件仍保留首批范围与当时测试结果。
