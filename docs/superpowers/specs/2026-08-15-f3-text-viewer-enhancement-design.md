# F3 文本查看器增强设计规范（F3 Text Viewer Enhancement Design Spec）

## 1. 概述与目标 (Overview & Objectives)

在 ATBCmder (Python / PySide6 双栏文件管理器) 中，F3 是高频使用的查看器核心功能。
本项目旨在全面增强并完善文本查看器（Text Viewer / Lister），将其打造成具备现代 IDE 级体验、高响应性、支持多语言高亮、灵活编码切换、交互式搜索、日志追踪 (`tail -f`) 以及大文件流畅预览的专业查看组件。

---

## 2. 架构设计与模块划分 (Architecture & Modular Breakdown)

所有模块均位于 `src/atbcmder/ui/universal_viewer/`，遵循模块化、高内聚、低耦合的组件架构：

```
src/atbcmder/ui/universal_viewer/
├── base_panel.py            # 基础面板接口（现有）
├── dialog.py                # UniversalViewerDialog 顶层窗口调度、菜单/工具栏与快捷键分发
├── file_navigator.py        # [新增] ViewerFileNavigator（目录与主面板文件列表切换器）
├── text_panel.py            # [重构/增强] TextPanel 容器与组件协调器
├── code_viewer.py           # [新增] CodeViewerWidget（行号边栏 LineNumberArea、光标高亮、缩放、换行）
├── search_bar.py            # [新增] ViewerSearchBar（底部搜索条、高亮匹配、正则/全字/大小写）
├── status_bar.py            # [新增] ViewerStatusBar（行列、选中统计、编码切换菜单、换行符、大小进度）
├── highlighter_pygments.py   # [新增] PygmentsHighlighter 语法高亮引擎与优雅回退
└── tail_watcher.py          # [新增] FileTailWatcher（日志实时监听追加模式与轮转感知）
```

### 2.1 组件职责规范

#### `CodeViewerWidget`
- 继承自 `QPlainTextEdit`。
- 内置左侧 `LineNumberArea`，通过 `updateLineNumberAreaWidth()` 与 `lineNumberAreaPaintEvent()` 绘制行号，宽度自适应总行数。
- 提供 `toggle_line_numbers(visible: bool)` 切换行号显示。
- 提供 `toggle_word_wrap(wrap: bool)` 切换窗口自适应折行 (`WidgetWidth`) 与单行不折行 (`NoWrap`)。
- 当前光标行高亮显示（`ExtraSelection` 背景色微调）。
- 字体缩放接口：`zoom_in()` (Ctrl + `+`/`=`), `zoom_out()` (Ctrl + `-`), `zoom_reset()` (Ctrl + `0`)，以及支持 `wheelEvent` 结合 Ctrl 键缩放。

#### `ViewerSearchBar`
- 嵌入在查看器底部的悬浮/停靠工具栏，支持 `Ctrl+F` 呼出并自动选中当前搜索词，`Esc` 键退出搜索并聚焦编辑器。
- 搜索选项：
  - `case_sensitive`（区分大小写）
  - `whole_word`（全字匹配）
  - `use_regex`（正则表达式）
- 匹配与导航：
  - 即时高亮所有匹配项（通过 `QPlainTextEdit.ExtraSelection` 设置黄色半透明高亮背景）。
  - 动态显示匹配计数（如 `Match 3 of 28` 或 `No matches`）。
  - 快捷键 `F3` / `Enter` 查找下一个，`Shift+F3` / `Shift+Enter` 查找上一个，支持循环查找。

#### `ViewerStatusBar`
- 左侧区域：
  - 光标行列位置：`Ln 120, Col 45`。
  - 选区信息：`Sel 15 chars` / `Sel 32 B`。
  - 编码选择下拉按钮：`UTF-8 ▾`，点击弹出编码列表（UTF-8, GB18030/GBK, Big5, Shift-JIS, EUC-KR, Windows-1252, ISO-8859-1, UTF-16 LE, UTF-16 BE），支持直接切换并重新解码当前文件。
- 右侧区域：
  - 换行符类型：`CRLF` / `LF` / `CR`。
  - 文件大小与当前阅读百分比：`24.5 KB (45%)`。
  - Tail 追踪模式指示灯：`● TAIL`。

#### `PygmentsHighlighter`
- 封装 `QSyntaxHighlighter`，优先基于 `pygments` 库的 Lexers（如 Python, C/C++, Rust, Go, JS/TS, JSON, YAML, Markdown, HTML, XML, SQL, Shell, INI 等）进行语法着色。
- 根据系统明暗主题自适应配色。
- 在无 `pygments` 依赖的环境中自动回退到现有轻量级正则 `CodeHighlighter`。

#### `FileTailWatcher`
- 封装 `QFileSystemWatcher` 与 500ms 增量轮询定时器。
- 支持 `start_tail()` 与 `stop_tail()`。
- 当文件被外部追加写入时，增量 `seek` 并触发 `chunk_appended(str)` 信号，自动滚屏到底部。
- 当文件被截断（Log Rotation）时，触发 `file_truncated()` 信号并重新完整载入。

#### `ViewerFileNavigator`
- 接收初始打开的文件路径及所在面板的文件列表上下文（或同目录物理文件列表）。
- 提供 `next_file() -> str | None` 与 `prev_file() -> str | None`。
- 支持快捷键 `N`（下一个文件）和 `P`（上一个文件）。

---

## 3. 交互与快捷键规范 (Interactions & Shortcuts)

| 快捷键 | 功能 | 详细动作 |
| :--- | :--- | :--- |
| **`Ctrl+F`** | 查找 | 呼出/聚焦搜索栏，高亮所有匹配 |
| **`F3` / `Enter`** | 下一个匹配 | 滚动并选中下一个匹配项 |
| **`Shift+F3` / `Shift+Enter`** | 上一个匹配 | 滚动并选中上一个匹配项 |
| **`Ctrl+G`** | 跳转到行 | 弹出对话框输入行号，光标居中定位 |
| **`Alt+W`** | 切换自动换行 | `WidgetWidth` <-> `NoWrap` |
| **`Alt+L`** | 切换行号显示 | 显示 / 隐藏左侧行号边栏 |
| **`1` / `Ctrl+1`** | 文本模式 | 标准纯文本/代码渲染模式 |
| **`2` / `Ctrl+2`** | 十六进制模式 | 地址偏移、十六进制字节与 ASCII 码对照 |
| **`N`** | 下一个文件 | 切换到当前目录/面板中的下一个文件 |
| **`P`** | 上一个文件 | 切换到当前目录/面板中的上一个文件 |
| **`F5`** | 切换 Tail 模式 | 开启/停止实时监控追加写入并滚至底部 |
| **`Ctrl + +` / `Ctrl + -` / `Ctrl + 0`** | 缩放字体 | 放大、缩小、还原字号 (12pt 基准) |
| **`F11` / `Alt+Enter`** | 全屏切换 | 切换全屏沉浸阅读 |
| **`Esc`** | 退出 / 取消 | 若搜索栏处于显示状态则关闭搜索栏，否则关闭查看器窗口 |

---

## 4. 数据流与大文件处理 (Data Flow & Large Files)

1. **小文件 (<= 1MB)**：直接异步读取完整字节，执行编码检测与语法高亮，性能达到微秒级。
2. **大文件 (> 1MB)**：
   - 自动激活底部分页滑块与翻页按钮（`Prev 1MB` / `Next 1MB`）。
   - 通过 `FileLoaderWorker` 异步分块，避免大文件阻塞 Qt 事件循环。
   - 十六进制模式按 16 字节对齐，地址准确展示。
3. **编码重载机制**：
   - 用户在状态栏切换编码时，直接以新选定的编码解码原始文件二进制缓存，无缝刷新视图内容并尽量保持现有垂直滚动进度。

---

## 5. 异常处理与防御策略 (Error Handling & Robustness)

1. **权限不足 / IO 错误**：通过内嵌横幅警告或通知提示，不引发未捕获崩溃。
2. **快速切文件防重入**：切换文件时，先取消旧 worker 线程的运行（`cancel()` + `wait()`），清空旧信号连接。
3. **外部文件删除/移动**：`FileTailWatcher` 监测到文件失效后发出通知并在状态栏提示，安全停止监听。
4. **空文件与全二进制文件**：空文件优雅呈现空视图；若检测到大量 `\x00` 字节自动推荐或切入十六进制模式。
5. **多语言与国际化 (i18n)**：所有 UI 提示文本全面接入 `tr()`，支持即时动态语言切换。

---

## 6. 测试与验证计划 (Verification Plan)

在 `tests/test_universal_viewer_text.py` 中编写完备的自动化测试：
1. **行号与换行测试**：验证 `CodeViewerWidget` 的行号绘制区域宽度计算、换行模式切换与字体缩放状态。
2. **搜索栏与高亮测试**：验证 `ViewerSearchBar` 的正向/反向搜索、区分大小写、全词匹配、正则匹配、计数统计以及 ESC 退出行为。
3. **编码切换测试**：验证 UTF-8、GBK、Shift-JIS、UTF-16 文件的动态切换解码正确性。
4. **文件导航器测试**：验证 `ViewerFileNavigator` 对目录文件列表的遍历与边界越界保护。
5. **Tail 监控测试**：模拟真实文件追加写入 (`append`) 与轮转截断 (`truncate`)，验证增量读取与信号分发。
