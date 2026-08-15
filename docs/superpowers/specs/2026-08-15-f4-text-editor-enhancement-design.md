# F4 文本编辑器增强设计规范（F4 Text Editor Enhancement Design Spec）

## 1. 概述与目标 (Overview & Objectives)

在 ATBCmder 中，F4 是核心的内置文本编辑功能。
本项目旨在将现有的简单 `EditorDialog` 全面重构升级为现代化、高性能、高扩展性的内置文本编辑器（`EditorWindow` / `EditorDialog`）。通过复用 F3 体系中验证的行号边栏、Pygments 语法高亮、状态栏与编码支持，并新增完整的查找替换栏、智能缩进、撤销重做、原子安全保存与格式转换功能，为用户提供流畅高效的轻量代码与文本编辑体验。

---

## 2. 架构设计与模块划分 (Architecture & Modular Breakdown)

所有模块均位于 `src/atbcmder/ui/` 与 `src/atbcmder/ui/editor/`，遵循清晰的组件化架构：

```
src/atbcmder/ui/
├── editor.py                   # 模块主入口，导出 EditorWindow 与兼容性别名 EditorDialog
└── editor/
    ├── __init__.py             # 导出核心组件
    ├── window.py               # EditorWindow (QMainWindow 顶层窗口、菜单栏、工具栏、调度)
    ├── code_editor.py          # CodeEditorWidget (智能缩进、Tab/Shift+Tab块缩进、行号、高亮)
    ├── replace_bar.py          # EditorReplaceBar (查找行、替换行、单处/批量替换、正则捕获组)
    └── status_bar.py           # EditorStatusBar (光标行列、选区统计、已修改标记、编码转换、EOL转换)
```

### 2.1 组件职责规范

#### `CodeEditorWidget`
- 继承自 `CodeViewerWidget` 并开启编辑模式（`setReadOnly(False)`）。
- **智能缩进与按键处理**：
  - `Enter` 回车：自动提取上一行的前导空白字符并应用到新行。
  - `Tab`：单行光标插入 4 空格；选中多行时整体向右增加 4 空格缩进并保持选中区域。
  - `Shift+Tab`：选中多行时整体向左减少最多 4 空格缩进并保持选中区域。
- 继承并复用行号边栏（`LineNumberArea`）、当前行微光高亮、字体无级缩放（`Ctrl +/-/0` / `Ctrl+Wheel`）、自动软换行切换（`Alt+W`）。
- 挂载 `PygmentsHighlighter`，根据文件后缀名自动识别并着色。

#### `EditorReplaceBar`
- 嵌入在编辑器底部，支持 `Ctrl+F`（仅查找）与 `Ctrl+H`（查找与替换）两种展示模式，按 `Esc` 关闭。
- **查找行**：输入框、匹配计数（如 `4/18`）、查找上一个（`Shift+F3`）、查找下一个（`F3`）、区分大小写、全字匹配、正则表达式。
- **替换行**：替换内容输入框、单处替换按钮（`Replace`）、全部替换按钮（`Replace All`，支持正则捕获组如 `\1`, `$1`）。
- 全文档所有匹配项在背景中自动黄色高亮标记，当前聚焦匹配项使用高对比强调色。

#### `EditorStatusBar`
- 左侧：
  - 光标行列位置：`Ln 12/250, Col 18`。
  - 选区信息：`Sel 45 chars` / `Sel 90 B`。
  - 修改标记：文档发生改动时展示 `● 已修改`（绿色/红色徽章），保存后恢复。
- 右侧：
  - **编码转换与保存菜单**：展示当前编码（如 `UTF-8 ▾`），点击弹出菜单支持「以该编码重载」或「以此编码保存」（UTF-8, GB18030, Big5, Shift-JIS, Windows-1252 等）。
  - **换行符转换菜单**：展示当前格式（如 `LF ▾`），点击可转换为 `LF (Unix)` 或 `CRLF (Windows)` 并标记文档待保存。
  - 文件大小与字数统计。

#### `EditorWindow`
- 继承自 `QMainWindow`（独立非模态窗口，支持多实例多文件并发编辑），保留 `EditorDialog = EditorWindow` 别名。
- 顶部提供完整菜单栏（文件/编辑/查找/视图）与常用工具栏（新建、保存、另存为、撤销/重做、查找/替换、缩放）。
- 窗口关闭与退出防护：当文件有未保存改动时拦截 `closeEvent` 并弹出确认对话框（`保存 / 放弃修改 / 取消`）。

---

## 3. 交互与快捷键规范 (Interactions & Shortcuts)

| 快捷键 | 功能 | 详细动作 |
| :--- | :--- | :--- |
| **`Ctrl+S`** | 快速保存 | 直接保存当前文件，成功后清除已修改标记 |
| **`Ctrl+Shift+S`** | 另存为 (Save As) | 弹出文件保存对话框并切换到新文件路径 |
| **`Ctrl+F`** | 查找 | 打开/聚焦搜索栏，高亮全文档匹配 |
| **`Ctrl+H`** | 替换 | 展开替换行并聚焦替换输入框 |
| **`F3` / `Enter`** | 查找下一个 | 顺向跳转并选中下一个匹配项 |
| **`Shift+F3` / `Shift+Enter`**| 查找上一个 | 逆向跳转并选中上一个匹配项 |
| **`Ctrl+G`** | 跳转到行 | 弹出对话框快速跳转至指定行号 |
| **`Ctrl+Z`** | 撤销 (Undo) | 恢复上一步编辑状态 |
| **`Ctrl+Y` / `Ctrl+Shift+Z`**| 重做 (Redo) | 重做上一步撤销的操作 |
| **`Tab`** | 智能缩进 | 光标处插入 4 空格；选中多行时整体向右缩进 |
| **`Shift+Tab`** | 智能反缩进 | 选中多行时整体向左反缩进 4 空格 |
| **`Alt+W`** | 切换自动换行 | `WidgetWidth` <-> `NoWrap` |
| **`Alt+L`** | 切换行号栏 | 显示 / 隐藏左侧行号边栏 |
| **`Ctrl + +` / `Ctrl + -` / `Ctrl + 0`** | 缩放字体 | 放大、缩小、还原字号 |
| **`Esc`** | 退出 / 取消 | 若查找替换栏开启则先关闭搜索栏；否则尝试关闭窗口（触发未保存防丢警告） |

---

## 4. 数据流与保存机制 (Data Flow & Save Mechanics)

1. **载入流程**：
   - 读取原始字节流，通过 BOM / Chardet 自动嗅探字符编码与行结束符（CRLF/LF）。
   - 将解码文本载入 `CodeEditorWidget`，初始化未修改状态与标题。
2. **编辑与脏状态**：
   - 监听文本改动，触发 dirty 标记并更新标题栏为 `Edit - filename*` 及状态栏徽章。
3. **安全原子保存**：
   - 规范化换行符（CRLF 或 LF）。
   - 转换为选定目标编码的二进制字节流，如遇无法编码字符弹出友好提示。
   - 采用临时文件重命名覆盖方式完成原子写入，防止保存中断导致原文件损坏。
   - 保存成功后重置 dirty 标记。

---

## 5. 异常处理与防御策略 (Error Handling & Robustness)

1. **只读文件 / 权限受限**：捕获 IO 异常，弹出错误提示并引导用户另存为。
2. **未保存防丢**：关闭窗口时弹出确认保存对话框，防止误触关闭丢失心血。
3. **空文件与新文件创建**：直接以空白缓冲区启动编辑，首次保存时创建物理文件。
4. **多行缩进异常边界**：对空行及少于 4 空格的反缩进行进行安全计算，防止字符串切片越界。
5. **正则替换防御**：对捕获组和复杂正则使用异常守卫，避免崩溃。
6. **国际化 (i18n)**：所有 UI 界面元素全面接入 `tr()`，支持动态切换语言。

---

## 6. 测试与验证计划 (Verification Plan)

在 `tests/` 中编写完备的自动化测试：
1. **`test_code_editor_widget.py`**：验证智能缩进、Tab 块缩进与 Shift+Tab 反缩进、行号边栏及缩放。
2. **`test_editor_replace_bar.py`**：验证查找、匹配计数、单处替换、全部替换及正则捕获组替换。
3. **`test_editor_status_bar.py`**：验证光标行列、选区统计、已修改状态切换、编码与换行符格式更新。
4. **`test_editor_window.py`**：验证文件载入、编辑改动标记、Ctrl+S 保存、另存为、编码转换保存、未保存关闭防护拦截与快捷键分发。
