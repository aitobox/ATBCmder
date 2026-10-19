# ATBCmder 内存暴涨排查与优化调研报告

**调研时间**: 2026-10-19  
**诊断目标进程**: macOS App Store 安装版 `ATBCmder.app` (PID: 97065, `run_atbcmder`)  
**当前状态**: 调研完成，待方案确认与决策（尚未修改产品业务代码）

---

## 1. 现场数据采集与内存画像 (Live Diagnostics Profile)

通过 macOS 系统的 `top`、`vmmap`、`heap`、`leaks` 等原生性能分析工具，对正在运行、内存占用接近 2GB 的 App Store 进程（PID 97065）进行了全方位的现场取证。

### 1.1 总体内存消耗指标
* **`top` 报告指标**:
  * 进程名: `run_atbcmder`
  * **MEM 物理内存占用 (Footprint / RSS)**: **`2009 MB (~2.0 GB)`**
* **`vmmap -summary 97065` 报告指标**:
  * **Physical footprint**: `2.0 GB` (Peak: `2.1 GB`)
  * **Virtual Size**: `391.6 GB`
  * **Writable Regions**: `Total=2.1 GB, written=619.5 MB, resident=1.2 GB, swapped_out=1.8 GB`
  * **DefaultMallocZone**: `Virtual=804.3 MB, Allocated=689.6 MB, Node count=901,942`

---

## 2. 内存构成精确定量分析 (Where Did the 2GB Go?)

通过对虚拟内存映射表与堆对象的深入解析，2GB 内存的绝对构成由以下两大核心板块组成：

```
+---------------------------------------------------------------------------------+
|                       ATBCmder 进程总内存 (~2009 MB / 2.0 GB)                   |
+----------------------------------------------------+----------------------------+
|        IOSurface 共享显存/窗口后台缓冲              |  Malloc Heap 堆内存        |
|             ~1.1 GB (占比 55%)                     |    ~719 MB (占比 36%)      |
|  - 191 个 'Qt Raster Backingstore' 缓冲             |  - 667 MB Python/C++ 非对象 |
|  - 81 个 1600x1200 (800x600@2x) Viewer/Editor 显存   |  - 58,184 个 PySide 信号对象|
|  - 12 个 1900x1120、12 个 1024x2064 等对话框缓冲     |  - 10,008 个 TableItem 包装 |
|  - 3 个 2040x1360 (DiskAnalyzePanel 等) 缓冲         |  - 1,563 个未回收布局项     |
+----------------------------------------------------+----------------------------+
|                          只读库与动态链接/元数据 (~180 MB, 占比 9%)               |
+---------------------------------------------------------------------------------+
```

### 2.1 核心失血点 1：`IOSurface` 硬件显存缓冲区高达 **1.1 GB** (占总内存 55%)
`vmmap 97065 | grep "Qt Raster Backingstore"` 发现：
* 进程中总共驻留了 **191 个** `Qt Raster Backingstore` 类型的 `IOSurface` 缓冲区！
* 分辨率分布极具特征（Retina 2x 屏幕）：
  * **81 个 `1600x1200 BGRA` (单块 7.5 MB)**：合计约 **607.5 MB**！对应分辨率 `800x600`。
  * **12 个 `1900x1120 BGRA` (单块 8.4 MB)**：合计约 **100.8 MB**！对应分辨率 `950x560`。
  * **12 个 `1024x2064 BGRA` (单块 8.2 MB)**：合计约 **98.4 MB**！对应分辨率 `512x1032`。
  * **3 个 `2040x1360 BGRA` (单块 10.6 MB)**：合计约 **31.8 MB**！对应分辨率 `1020x680` (`DiskAnalyzePanel`)。
  * **3 个 `3060x1206 BGRA` (单块 14.1 MB)**：合计约 **42.3 MB**！
  * **2 个 `2860x1540 BGRA` (单块 16.9 MB)**：合计约 **33.8 MB**！对应最大化窗口或大型编辑器。
  * 其余数十个各种尺寸的对话框、弹出浮层、工具提示等 backingstore。

> **原理剖析**：  
> 在 macOS Cocoa / Qt 架构下，每个顶层 QWidget/QWindow/QDialog 都会向 WindowServer 申请独立的 `QCocoaBackingStore`，并通过 `IOSurface` 分配双缓冲/三缓冲的 GPU 显存页面。  
> **当窗口关闭时，如果没有配置 `Qt.WidgetAttribute.WA_DeleteOnClose` 且未显式调用 `deleteLater()`，Qt 默认行为仅仅是 `hide()`（隐藏）窗口！**  
> 此时底层 C++ QWidget 依然存在于 `MainWindow` 的 `children()` 列表中，macOS 无法释放这 191 个 `IOSurface`，导致高达 1.1GB 的物理显存泄漏！

---

### 2.2 核心失血点 2：堆内存非对象与 PySide 对象激增 **~719 MB** (占总内存 36%)
通过 `heap -s -H 97065` 统计堆对象分布：
* **`non-object`**: 686,284 节点，占 **667.3 MB**！
  * 这是 CPython 的原始内存（PyObject 结构体、字典、列表、Pygments 语法高亮 AST、文件内容缓存、Pandas/OpenPyXL 表格数据等）。这 81 个未被释放的 UniversalViewer 窗口把曾经打开过的文件全部完整扣留在 Python 堆内存中！
* **`std::__shared_ptr_emplace<PySideSignalInstanceShared>`**: **58,184 个**！
  * 每一个泄漏的 QWidget 会携带 ~35 个内置 Qt 信号，约 1600+ 个泄漏 Widget 对应了这 58,000 多个信号实例！
* **`QTableWidgetItemWrapper`**: **10,008 个**！
  * 状态监控浮窗与面板每秒都在不断刷新创建表格项。
* **`leaks` 工具报告的明确 Root Leaks**:
  * 1,406 个 `<QWidgetItemV2>`
  * 157 个 `<QSpacerItem>`

---

## 3. 代码根因深度排查 (Root Cause Analysis)

### 根因 1：`UniversalViewerDialog` 与 `EditorWindow` 缺少 `WA_DeleteOnClose` 与强制析构
* **定位文件**:
  * [src/atbcmder/ui/universal_viewer/dialog.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/universal_viewer/dialog.py#L165-L170)
  * [src/atbcmder/ui/main_window.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/main_window.py#L3013-L3035)
* **代码缺陷**:
  1. `UniversalViewerDialog` 初始尺寸硬编码为 `self.resize(800, 600)`（在 Retina 2x 下正是 1600x1200，对应 81 个 7.5MB IOSurface！）。
  2. `UniversalViewerDialog.__init__` **完全没有设置 `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`**。
  3. `main_window.py:3013` `_show_viewer(viewer)` 中：
     ```python
     def _on_viewer_closed(v=viewer) -> None:
         if v in self._open_viewers:
             self._open_viewers.remove(v)
         from ..platform.macos_memory import compact_memory
         QTimer.singleShot(200, compact_memory)
     ```
     `viewer` 的父对象是 `self` (MainWindow)。`remove(v)` 仅仅将其移出 Python 数组，但因为其 C++ 层次结构的父对象是 MainWindow，C++ 端的 `UniversalViewerDialog` 及其 14 个 Panel 子组件、Cocoa NSWindow、QCocoaBackingStore、IOSurface **永远不会被释放**！
  4. 用户在日常使用中只要按 `F3` 预览过 40~50 次文件，这几十个窗口就会全部留在后台并霸占 600MB+ 显存和数百 MB 堆内存。
  5. 本地编辑器 `EditorWindow`（`main_window.py:3049` `_show_editor`）存在完全相同的问题。

---

### 根因 2：模态对话框以 `parent=self` 执行 `exec()` 后未销毁
* **定位代码**:
  * [src/atbcmder/ui/main_window.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/main_window.py#L4324-L4326) (`CopyDialog`)
  * [src/atbcmder/ui/main_window.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/main_window.py#L7053-L7055) (`SyncDirsDialog`)
  * `DiffViewerDialog`, `MultiRenameDialog`, `PropertiesDialog`, `DiskAnalyzePanel`, `CleanPanel`, `UninstallPanel`, `SystemStatusPanel` 等。
* **代码缺陷**:
  大量类似代码：
  ```python
  dlg = SyncDirsDialog(left_dir, right_dir, ..., parent=self)
  if dlg.exec() == QDialog.DialogCode.Accepted:
      ...
  ```
  在 Qt 中，当 dialog 拥有 `parent=self` 时，执行完 `exec()` 仅仅是退出事件循环并隐藏，C++ 实例仍挂在 MainWindow 下。如果没有在对话框类中指定 `WA_DeleteOnClose` 或在调用后显式 `dlg.deleteLater()`，每次弹出并关闭这些对话框，其内部树形结构、文件对比列表、缩略图、BackingStore 都会常驻内存。

---

### 根因 3：系统监控 HUD (`atbsys`) 高频刷新导致布局与表格项持续泄漏
* **定位文件**:
  * [src/atbcmder/ui/system_tools/status_popup.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/system_tools/status_popup.py#L326-L380)
  * [src/atbcmder/ui/system_tools/status_bar_widget.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/system_tools/status_bar_widget.py#L210-L225)
  * [src/atbcmder/ui/system_tools/system_status_panel.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/system_tools/system_status_panel.py#L672-L745)
* **代码缺陷**:
  1. **布局清除遗漏 Spacer**:
     `status_popup._update_disks` 清理布局时使用：
     ```python
     sub_item = sub_layout.takeAt(0)
     if sub_item.widget():
         sub_item.widget().deleteLater()
     ```
     磁盘行包含 `row.addStretch()`，它生成的是 `QSpacerItem`，不是 Widget！`sub_item.widget()` 为 `None`，导致 `QSpacerItem` 和 `sub_layout` 从未被析构。这就是 `leaks` 工具报告 **1,406 个 `QWidgetItemV2` 和 157 个 `QSpacerItem`** 的直接罪魁祸首！
  2. **高频创建 QTableWidgetItem**:
     `_update_processes` 每秒刷新时，不是复用已有 cell 的 `item.setText()`，而是对 5 行数据全部重新 `QTableWidgetItem(...)` 并 `setItem()`。堆分析中的 **10,008 个 `QTableWidgetItemWrapper`** 即来源于此。
  3. **每秒调用 `setStyleSheet` 导致 CSS 引擎反复分配**:
     `status_bar_widget._style_bar` 每 1.0 秒对 CPU 和 RAM 进度条执行 `bar.setStyleSheet(...)`。高频动态注入 CSS 字符串会导致 Qt 样式引擎不断重算、解析并累积内部规则缓存。

---

### 根因 4：语言国际化 `on_language_changed` 全局强引用闭包
* **定位文件**:
  * [src/atbcmder/core/i18n.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/i18n.py#L304-L314)
* **代码缺陷**:
  ```python
  _subscribers: list[Callable[[str], None]] = []

  def on_language_changed(callback: Callable[[str], None]) -> Callable[[], None]:
      if callback not in _subscribers:
          _subscribers.append(callback)
  ```
  大量组件（包括 `UniversalViewerDialog`、`EditorWindow`、`QuickViewPropertiesWidget` 等）在构造时调用 `self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)`。  
  `self.retranslate_ui` 是一个绑定方法（Bound Method），它强引用了 `self`（Widget 本身）。如果任何一个组件在关闭时由于异常未调用 `_unsubscribe_i18n()`，全局的 `_subscribers` 列表就会一直死死抓着整个 Widget 不放，导致 Python GC 彻底失效。

---

### 根因 5：`compact_memory()` 无法解决本质问题
* **定位文件**:
  * [src/atbcmder/platform/macos_memory.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/platform/macos_memory.py#L32-L45)
* **原理分析**:
  `compact_memory()` 调用了 `gc.collect()` 和 `malloc_zone_pressure_relief(None, 0)`。
  但它的局限性在于：
  1. `malloc_zone_pressure_relief` 只能归还系统 allocator 中空闲（Free）但未解除映射的页。
  2. **它对 `IOSurface` 显存缓冲区完全无效**（IOSurface 是 WindowServer/GPU 映射）。
  3. 由于前面提到的父子关系（`parent=self`）和全局闭包强引用，Python GC 和 C++ 析构器根本不敢释放这些对象，堆中没有任何可被回收的“死对象”，因此 `compact_memory()` 实际上无法降低内存。

---

### 根因 6：列表滚动与缩略图图标对象重复包装
* **定位文件**:
  * [src/atbcmder/core/fs_model.py](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/core/fs_model.py#L2841-L2854)
* **代码缺陷**:
  ```python
  def _thumbnail_for_entry(entry: FileEntry) -> QIcon | None:
      ...
      pixmap = _thumb_mgr_singleton.get_thumbnail(entry.path, _THUMBNAIL_ICON_SIZE)
      if pixmap is None or pixmap.isNull():
          return None
      return QIcon(pixmap)
  ```
  在主文件列表视图滚动或重绘时，`data(index, Qt.ItemDataRole.DecorationRole)` 会频繁被触发。每次触发都会执行一次 `return QIcon(pixmap)`，不断分配临时 `QIcon` 包装器。

---

## 4. 优化方案规划 (Proposed Optimization Roadmap)

针对上述诊断事实，规划分层级、分批次的深度优化方案：

### 阶段一：立竿见影——彻底切断 1.3GB+ 的窗口/显存泄漏 (Highest Impact)

1. **为所有独立窗口配置 `WA_DeleteOnClose`**:
   * `UniversalViewerDialog`: 在 `__init__` 中显式设置 `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`。
   * `EditorWindow`: 在 `__init__` 中同样显式设置 `self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`。
   * 在关闭事件中，确保完全解除父子绑定或在 `_show_viewer` / `_show_editor` 中利用 `deleteLater()` 彻底销毁窗口。
2. **清理所有模态对话框的生命周期**:
   * 审查 `main_window.py` 及全工程所有的 `dlg.exec()` 调用点：
   * 将 `dlg = SomeDialog(..., parent=self)` 统一规范化：要么通过 `QDialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)`，要么在 `dlg.exec()` 结束后显式调用 `dlg.deleteLater()`。
3. **预期收益**:
   * **立即回收 191 个 IOSurface 中的 180+ 个，直接削减 1.0GB ~ 1.2GB 内存！**
   * 彻底解决按 F3/F4 浏览大量文件后内存单调递增的问题。

---

### 阶段二：消除高频微泄漏与 CPU/CSS 损耗 (High Impact)

1. **修复 `status_popup` 与 `system_status_panel` 布局清理**:
   * 编写通用的递归清理辅助函数 `clear_layout(layout)`，确保所有 `QLayoutItem`、`QSpacerItem` 和子 `QLayout` 均被妥善递归删除（`deleteLater()`）。
2. **重构状态监视器的数据更新模式（从“重建”改为“就地更新”）**:
   * `StatusPopup` 和 `SystemStatusPanel` 的进程列表不再每次 `QTableWidgetItem(...)`，而是初始化固定行数后，每秒直接调用 `item.setText(...)`。
   * 磁盘容量条复用已有控件，不再每秒清空重建。
3. **消除进度条每秒 `setStyleSheet`**:
   * 进度条颜色改为通过动态属性（`setProperty("level", "danger")` + 单次全局 QSS）或直接在 `paintEvent` 中通过调色板/QPainter 绘制，避免 Qt CSS 引擎高频解析。
4. **预期收益**:
   * 消除 1400+ 个 QWidgetItemV2 / 157 个 QSpacerItem 的持续泄漏；
   * 消除 10,000+ 个临时 QTableWidgetItem 的内存累积；
   * 降低后台 CPU 抖动。

---

### 阶段三：引用安全与信号卫生 (Reliability & Robustness)

1. **升级 `on_language_changed` 为弱引用机制 (`weakref.WeakMethod`)**:
   * 改写 `i18n.py` 的订阅机制：当订阅者是类的实例方法时，使用 `weakref.WeakMethod` 保存回调；若 Widget 已被销毁，自动剔除死引用，坚决防止内存闭包泄漏。
2. **消除信号连接中的默认参数强闭包**:
   * 移除形如 `def _on_closed(v=widget): ...` 的自引用闭包模式，改用安全的单次连接或弱引用监听。
3. **缩略图 QIcon 复用与 Entry 绑定**:
   * 在 `FileEntry` 或微型 LRU 缓存中复用由 `QPixmap` 构建出的 `QIcon`，避免频繁滚动时海量创建/销毁临时 `QIcon` 包装器。

---

## 5. 预期成果与对比指标 (Expected Outcome)

| 监控指标 | 当前排查现状 (App Store 运行态) | 优化实施后预期指标 | 改善幅度 |
| :--- | :--- | :--- | :--- |
| **物理内存 Footprint** | **2009 MB (~2.0 GB)** | **120 MB ~ 180 MB** | **降低 ~92%** |
| **`IOSurface` 数量** | **191 个** (1.1 GB) | **1 ~ 3 个** (< 30 MB) | **降低 ~98%** |
| **堆非对象内存** | **667.3 MB** | **< 80 MB** | **降低 ~88%** |
| **PySide 信号实例数** | **58,184 个** | **< 3,000 个** | **降低 ~95%** |
| **长时间运行稳定性** | 内存单调递增，几小时后逼近 2GB | 内存恒定在 150MB 附近波动，平稳运行 | 根治内存泄漏 |

---

## 6. 后续推进建议

根据 Brainstorming 流程规范：
1. **当前阶段**：调研诊断与技术方案已完成，未修改任何业务代码。
2. **下一步选择**：
   * **选项 A (推荐)**：针对 **阶段一 (UniversalViewer/Editor/模态对话框 WA_DeleteOnClose 与生命周期彻底收口)** 编写详尽的 Implementation Plan，并立即进行修复与压测验证。
   * **选项 B**：阶段一 + 阶段二 (包含系统工具高频刷新重构) 合并为一个完整架构改造计划推进。
