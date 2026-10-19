# ADR-002：预览资源退役、显示持有方与模型更新契约

日期：2026-10-18。状态：**契约已用于五类源码修复及管理入口的窗口最终销毁；原生性能与渲染架构仍待独立验收**。

依据：[实施后质询与证据](../2026-10-18-post-implementation-grill-review.md)、[主计划](../2026-10-17-runtime-memory-optimization-plan.md)。本记录不修改功能边界，不要求统一重写所有 panel，也不授权改变 keyboard / VFS 受保护路径。

## 背景

首批回收旧表格模型等小改动已通过源码回归。进一步诊断发现：图片源字段置空后 QLabel 仍持有显示像素；scene 清空后 Python 字段仍可指向失效 item；SQLite 数据库已关闭但行模型仍绑定 view；Qt 的 aboutTo 信号也可能在数据已经改变后才发出。单看字段、close 调用次数或最终行数，无法证明资源与 UI 状态正确。

用户补充的主场景是图片/动画预览，关闭后内存不明显回落且反复操作累积。需要分别验证“已退役像素仍被显示对象持有”与“正在查看的大图/缩放有正常像素成本”，不能混为同一个问题。

## 决策 1：区分资源与所有持有方

| 资源 | 可能持有者 | 退役的必要条件 |
|---|---|---|
| 图片像素 | 源 pixmap 字段、QLabel 的显示 pixmap、scene item、movie/解码器、缓存 | 当前已不需要的各显示/缓存绑定释放；不只检查一个 Python 字段 |
| 图形 item | QGraphicsScene（销毁所有权）与 Python 包装字段 | scene 删除 item 后，字段和 has_image 等状态同步清空，后续回调不使用失效对象 |
| 表格行 | 模型 Python 行数组、view/selection、Qt parent、临时批次 | view 脱离已退役模型，生产者关闭，独占模型安排删除，外部引用不再持有旧行 |
| 数据源 | workbook、SQLite connection/cursor、行 generator | 在替换/失败/关闭路径按依赖顺序关闭，错误态不继续持有旧源 |
| 待消费结果 | worker、Qt 事件队列、接收者闭包 | 旧请求结果不能修改当前状态；最后 owner 收尾，不能用停止 timer 或断信号代替结果隔离 |

QObject parent 决定默认销毁所有权，不证明对象未被其他 view 使用。当前 SpreadsheetPanel 的私有 model 不共享；未来若增加共享消费者，应先修改该契约，而不是继续凭 parent 检查删除。Python 包装对象非 None，也不证明底层 C++ 对象仍有效。

## 决策 2：把退役拆成可验收的状态

`Active → Detached → ProducerClosed → DeleteScheduled → Destroyed`

这是单个资源的状态，不要求每个无资源对象都经历全部阶段。Detached 后不能再被当前 view 使用；关闭 generator/cursor 在关闭其依赖的 workbook/connection 之前。DeleteScheduled 只说明请求已发出，仍要等待所属线程的 DeferredDelete；若另有 Python 引用，原生对象销毁也不保证其 Python 数据立即释放。

窗口的 `Hidden`、`CloseAccepted` 和 `Destroyed` 分别记录。接受关闭后重型显示资源应释放；需要重开的窗口必须通过显式 reload 恢复。是否销毁窗口由入口/所有者决定，不能为了内存全局设置 `WA_DeleteOnClose`，也不能认为从 `_open_viewers` 列表移除就释放了 Qt parent。

晚间现场进一步观察到约 880 MiB 明确标记的 Qt Raster Backingstore。`MainWindow._show_viewer()` 管理的入口均新建查看器，现由该入口声明一次性所有权、启用接受关闭后销毁；查看器类默认策略不全局改变。拒绝关闭不得先 cleanup/unsubscribe。完整文本 worker 提前销毁实验不稳定，已撤回，不能借此 ADR 将其标为完成；见[本批实施与边界](../2026-10-18-viewer-window-retirement.md)。

## 决策 3：资源释放与 UI 状态重置分开

reload、失败和 cleanup 都要退役旧数据源，但不一定都应清空用户筛选/缩放/导航状态。提取局部资源释放步骤时保留这些差别，尤其不要在 SQLite load 顶部直接调用会重置筛选的完整 cleanup。

进入批量绘制时保存 updatesEnabled 状态，在 finally 恢复。新加载失败后“旧资源已退役/当前无有效内容”应与 is_loaded、显示内容、路径及错误信息一致；设计若保留旧图作为加载中占位，须明确其仍属于上一代资源。

## 决策 4：模型变更是通知事务

`Read limited batch → Begin notification → Publish batch/dimensions → End notification`

准备批次时不得让公开 rowCount/columnCount 变化。aboutTo 阶段仍能查询旧结构，结束后查询新结构；行列扩张各自使用正确通知。保留选择和持久索引，不用不必要的 modelReset 掩盖错误。表格和 SQLite 共用的模型修改必须联合回归。

依据：[Qt 模型插入契约](https://doc.qt.io/qt-6/qabstractitemmodel.html#beginInsertRows)、[Qt model/selection 所有权](https://doc.qt.io/qt-6/qabstractitemview.html#setModel)、[scene.clear 会删除 items](https://doc.qt.io/qt-6/qgraphicsscene.html#clear)。

## 验证与代价

- 对真实 Qt 对象验证绑定、C++ 有效性、通知时序、关闭依赖顺序及 DeferredDelete；不能只 mock close 或检查 None。
- 像素计数考虑隐式共享；动画默认 CacheNone 不等于没有解码工作缓冲。参见 [QMovie 缓存模式](https://doc.qt.io/qt-6/qmovie.html#cacheMode-prop)。
- 内存/启动 A/B 使用固定工具链的两份可追踪产物、相同配置和数据集；源码测试不代替目标 Qt / Nuitka / 原生 GUI 验收。
- 多几个可验证的状态与用例会增加实现成本；回报是避免把活对象误删、把 stale 内容当作新文件、或用 GC/指标口径掩盖真实持有。

图片显示持有方、图片面板状态、SQLite 资源退役、模型通知事务和异常绘制恢复已按本 ADR 实施，见[修复记录](../2026-10-18-preview-resource-fixes.md)；管理入口的窗口销毁随后补齐。本 ADR 仍约束后续改造，不代表所有 panel 都已统一重构或编译版性能验收已完成。
