# ATBCmder — 全功能模块代码实现与致命缺陷审计报告 (Feature Implementation & Critical Bug Audit)

> 审计基准：`docs/feature_gap_analysis.md` (40 项功能域)  
> 审计日期：2026-10-23  
> 审计策略：对照 40 个功能模块的 Python 代码实现深度静态分析 + 运行时测试验证，严格坚持“先排查缺陷、先整理文档、不修改代码”的原则。

---

## Executive Summary (审计概览)

本报告对照 `docs/feature_gap_analysis.md` 中定义的全部 **40 个功能模块**，对 `src/atbcmder/` 下的代码实现进行了端到端深度审计，并针对用户亲自审阅反馈的深层问题进行了复核与实测验证。

当前项目经过 Pascal → Python/PySide6 移植后，已经构建了庞大且结构完整的现代化双栏文件管理器架构。在当前的测试套件中（共 2915 项自动化测试用例，2910 通过，1 失败，4 跳过），基础功能具备极高的覆盖率。

然而，在对极端边界情况、多线程并发、数据安全、平台兼容性及功能闭环的深度审查中，我们共锁定了 **15 项高危/致命隐患（Critical & Fatal Bugs）**、**6 项功能断点/孤岛模块（Orphaned/Disconnected Modules）** 以及 **若干处需要强化的鲁棒性问题**。其中涉及**静默数据损坏/数据丢失风险**、**可执行权限与符号链接丢失**、**Emoji 文本替换错位篡改**、**UI 线程死锁卡死**、**安全沙箱穿透**与**命令注入**等严重问题。

---

## 一、致命缺陷与高危漏洞清单 (Critical & Fatal Bugs)

以下为审计中确认的可能导致**数据丢失、程序崩溃、GUI 永久冻结、权限篡改或安全穿透**的明显致命缺陷：

### 1. [数据完整性/逻辑致命] 移动操作后的哈希校验必然全部报错 (`src/atbcmder/core/file_ops.py`)
- **位置**：`src/atbcmder/core/file_ops.py` (L622-640, L796-802)
- **触发场景**：用户在复制/移动对话框中勾选“操作完成后校验文件（Verify after copy）”，并执行**移动（Move）**操作。
- **根本原因**：
  在 `CopyMoveWorker.run()` 中，文件移动执行完毕后，源文件已被 `os.rename` 或分块复制后 `os.unlink(src)` 彻底删除。随后 L797 调用 `_collect_verify_pairs` 收集 `(src, dest)` 对，并调用 `_verify_pairs` 对两者计算哈希。
  由于源文件 `src` 已不存在，`open(src, "rb")` 抛出 `FileNotFoundError`，返回 `None`，导致 `_verify_pairs` 判定为 `unreadable source`。
- **后果**：所有勾选校验的移动操作均会弹窗报错“Verify failed ... unreadable source”，误导用户操作失败；且在源文件已被删除的情况下根本无法做哈希回滚，完全违背了安全校验的设计目的。

### 2. [线程死锁/GUI 卡死] 目录冲突等待与用户取消的死锁等待 (`src/atbcmder/core/file_ops.py`)
- **位置**：`src/atbcmder/core/file_ops.py` (L172-177, L289-296)
- **触发场景**：复制/移动过程中弹出“目录冲突（合并/跳过/覆盖）”对话框时，用户在队列管理器或主界面点击“取消任务”。
- **根本原因**：
  在 `_handle_dir_conflict` 中，工作线程锁住 `self._dir_mutex` 并调用 `self._dir_wait_cond.wait(self._dir_mutex, 30000)` 进入休眠等待。
  而外部的 `cancel()` 方法实现为：
  ```python
  def cancel(self) -> None:
      self._cancelled = True
      self._mutex.lock()
      try:
          self._wait_cond.wakeAll()
      finally:
          self._mutex.unlock()
      self.resume()
  ```
  `cancel()` 仅唤醒了文件冲突的 `self._wait_cond`，**遗漏了唤醒 `self._dir_wait_cond`**！
- **后果**：工作线程继续阻塞在 `_dir_wait_cond` 上长达 30 秒，无法立即响应用户的取消请求，若主线程等待工作线程退出则会导致整个应用程序挂起死锁。

### 3. [数据丢失风险] 文件合并工具无覆盖校验与自截断隐患 (`src/atbcmder/ui/split_link_dlg.py`)
- **位置**：`src/atbcmder/ui/split_link_dlg.py` (L115-128)
- **触发场景**：用户使用“合并文件（Combine Files）”功能，目标路径指向一个已存在的文件，或目标路径被意外选为某个分卷文件（如 `.001`）。
- **根本原因**：
  `CombineWorker.run()` 中直接以二进制写模式打开目标路径：
  ```python
  with open(self.dest_filepath, "wb") as dest:
      for idx, part_path in enumerate(parts):
          ...
  ```
  既没有在写入前检查目标文件是否存在并弹出确认对话框，也没有检查 `self.dest_filepath` 是否属于 `parts` 列表中的某一部分。
- **后果**：
  1. 如果目标文件已存在，原文件将在没有任何提示的情况下被立即截断为 0 字节并覆盖；
  2. 若用户目标文件选错为输入分卷之一，该分卷在读取前被自身打开截断，导致原始分卷数据永久损坏丢失；
  3. 若在合并中途点击“Stop 取消”，已经部分写入的损坏半成品文件残留在磁盘上，无自动回滚机制。

### 4. [GUI 冻结与崩溃] 校验和验证在 UI 主线程同步高负荷 I/O (`src/atbcmder/ui/checksum_dlg.py`)
- **位置**：`src/atbcmder/ui/checksum_dlg.py` (L185-245)
- **触发场景**：用户使用“验证校验和（Verify Checksums）”功能加载 `.sha256` 或 `.sfv` 校验文件。
- **根本原因**：
  `_calculate_checksums()` 正确使用了后台线程 `ChecksumWorker(QThread)`，但其逆向操作 `_verify_checksum_file()` 却直接在**Qt UI 主线程**执行全盘遍历与哈希计算循环：
  ```python
  with open(filepath, "rb") as target_f:
      for chunk in iter(lambda: target_f.read(65536), b""):
          h.update(chunk)
  ```
  此外，文件过滤器中声明了 `*.sfv`，但代码中通过 `getattr(hashlib, algo)()` 动态获取哈希器；Python 原生 `hashlib` 根本没有 `crc32` 属性。
- **后果**：
  1. 验证大文件（如几 GB 的系统镜像或视频）时，Qt 事件循环彻底被阻塞，系统出现“彩虹轮/未响应”假死现象；
  2. 当用户加载 `.sfv` 文件时，直接触发 `AttributeError: module 'hashlib' has no attribute 'crc32'` 致命异常崩溃。

### 5. [功能断裂与假成功] 7z 压缩驱动密码丢失与伪造的完整性校验 (`src/atbcmder/core/archive_drivers.py`)
- **位置**：`src/atbcmder/core/archive_drivers.py` (L349-356, L413-418)
- **根本原因**：
  1. `SevenZipDriver.__init__` 接收了 `password: str = None`，但在初始化 `self.arc = py7zr.SevenZipFile(path, mode)` 时，**完全没有将 `password=password` 传入底层驱动**！导致所有加密 7z 归档无法解密，创建加密 7z 也无效。
  2. 在 `test_integrity` 中：
     ```python
     def test_integrity(self) -> bool:
         try:
             self.arc.testzip() if hasattr(self.arc, 'testzip') else None
             return True
         except Exception:
             return False
     ```
     `py7zr.SevenZipFile` 根本没有 `testzip()` 方法（这是标准库 `zipfile` 的专有方法，`py7zr` 的方法是 `test()`）。因此 `hasattr(self.arc, 'testzip')` 恒为 `False`，该函数对任何 7z 文件（哪怕是严重损坏的文件）都会**永远返回 True（校验成功）**！
  3. `SevenZipDriver.extract_member` 直接调用 `self.arc.extract`，缺失了像 `ZipDriver` 那样的 Zip Slip 目录穿越安全校验。

### 6. [安全沙箱穿透与死循环卡死] Lua 脚本引擎超时机制失效与 Shell 注入逃逸 (`src/atbcmder/scripting/`)
- **位置**：`src/atbcmder/scripting/lua_engine.py` (L88-100), `src/atbcmder/scripting/dc_api.py` (L101-109)
- **根本原因**：
  1. **超时假象**：`LuaEngine.execute` 设置了 `threading.Timer`，在超时时仅调用 `self._timeout_event.set()`。由于 `runtime.execute` 在 C 扩展层同步运行，并没有注册 Lua 调试钩子（如指令计数器 hook），Lua 代码若包含 `while true do end`，该 Event 根本无人检测，整个程序主进程直接陷入 100% CPU 永久卡死。
  2. **沙箱逃逸**：`sandbox.py` 试图删除 Lua 全局的 `os.execute` 防止系统调用，但在 `dc_api.py` 中公开的 `DC.RunCommand(command)` 却直接调用了 Python 的 `subprocess.run(command, shell=True)`！恶意脚本可以通过 `DC.RunCommand("rm -rf ~")` 轻松绕过沙箱执行任意 Shell 命令。
  3. **数据类型错位**：Lua 向 Python 传递的 table 参数（例如 `sources`），在 Python 侧直接用 `for src in sources:` 遍历时，由于 `lupa` 迭代机制，迭代出的是整数键 `1, 2, ...` 而非值，导致 `shutil.copy2(src, dest)` 抛出 `TypeError: expected str, not int`。

### 7. [提权体系未整合与目录复制崩溃] Privilege Elevation 处于空转状态 (`src/atbcmder/core/elevation.py`)
- **位置**：`src/atbcmder/core/elevation.py` (L64-68)
- **根本原因**：
  1. 尽管存在 `elevation.py`，但在 `file_ops.py`、`main_window.py` 及各个文件操作入口处，**没有任何地方捕获 `PermissionError` 并转调提权接口**！当遇到权限不足时直接报操作失败，提权系统并未闭环。
  2. 在 `ElevatorBase.copy(src, dst)` 中：
     ```python
     def copy(self, src: str, dst: str) -> ElevatedResult:
         return self.run_elevated(
             [sys.executable, "-c", "import sys, shutil; shutil.copy2(sys.argv[1], sys.argv[2])", src, dst], ...
         )
     ```
     `shutil.copy2` 只能复制文件，无法复制目录。若需要提权复制整个文件夹，提权进程直接崩溃报 `IsADirectoryError: [Errno 21] Is a directory`。

### 8. [输入不可用与路径注入] 嵌入式终端输入缺失与 `cd` 注入 (`src/atbcmder/ui/terminal_widget.py`)
- **位置**：`src/atbcmder/ui/terminal_widget.py` (L38-53, L137-145)
- **根本原因**：
  1. 终端显示组件 `TerminalDisplay` 继承 `QPlainTextEdit` 并设置了 `setReadOnly(True)`，但整个控件没有实现任何键盘输入捕获和向 `self.send_input` 转发的通道，导致内嵌终端**只能看、不能敲击输入**。
  2. 在 `sync_directory(path)` 中，直接执行 `self.send_input(f"cd {path}\n")`。若目录路径包含空格（如 `/Users/name/My Documents`），终端会执行 `cd /Users/name/My` 抛出参数错误；若目录名包含分号或特殊字符，将引发 Shell 命令注入风险。

### 9. [未捕获异常导致崩溃] 树形视图加载网络 VFS 崩溃 (`src/atbcmder/core/tree_model.py`)
- **位置**：`src/atbcmder/core/tree_model.py` (L63-71)
- **根本原因**：
  在 `DirTreeModel._fetch_children` 中：
  ```python
  if node.entry.path.startswith("vfs://"):
      _ = get_driver(node.entry.path)
  ```
  `get_driver` 来自 `archive_drivers.py`，专门根据归档后缀名（`.zip`, `.tar`, `.7z`）获取驱动。如果用户在树形视图中展开一个网络 VFS 路径（如 `vfs://sftp://...` 或 `vfs://ftp://...`），`get_driver` 会抛出 `ValueError("Unsupported archive format")`。
  该函数的外层 try-except 只捕获了 `OSError`，未捕获 `ValueError`，导致程序直接未捕获异常闪退。

### 10. [命令行参数解析缺陷] 嵌入式命令行带引号路径解析失败 (`src/atbcmder/ui/command_parser.py`)
- **位置**：`src/atbcmder/ui/command_parser.py` (L61-63, L81)
- **根本原因**：
  当用户在底部命令行输入 `cd "/path with spaces/dir"` 时，代码通过 `text[3:].strip()` 截取路径，结果字符串依然保留外层双引号 `"/path with spaces/dir"`。在调用 `os.path.isdir(path)` 时，引号被当作路径字面量，导致始终返回 False，提示 `Directory not found`。
  另外，相对路径（如 `cd ..` 或 `cd subfolder`）是在 Python 进程的当前工作目录（CWD）下进行 `os.path.isdir` 校验，而不是基于当前活动面板的路径，导致切换相对目录失效。

### 11. [数据清空破坏/子进程] 独立子进程将文件复制到自身导致静默清空并假报成功 (`src/atbcmder/worker/io_engine.py`, `src/atbcmder/core/stream_copy_worker.py`)
- **位置**：`src/atbcmder/worker/io_engine.py` (L136-198, L356-424)、`src/atbcmder/core/stream_copy_worker.py` (L153-161, L223-306)
- **触发场景**：
  在独立子进程传输模式下（`ProcessIOEngine`），或者在流式传输模式下，当源文件与目标文件为同一个物理文件时（例如用户在同一个目录下复制并选择覆盖，或者跨符号链接/硬链接指向相同 inode 的路径），执行复制操作。
- **根本原因**：
  1. `ProcessIOEngine._should_copy_file` 和 `copy_file` 完全缺少 `os.path.samefile(src, dest)` 的前置校验。当冲突模式为覆盖（OVERWRITE）时，直接进入执行分支：
     ```python
     with open(src, "rb") as fsrc, open(dest, "wb") as fdst:
     ```
  2. 操作系统在执行 `open(dest, "wb")` 的瞬间，因 `dest` 与 `src` 指向同一个文件描述符/inode，会将文件内容**立刻截断清空为 0 字节**。
  3. 紧接着 `fsrc.read()` 从已截断的文件中读取，立即返回空字节 `b""` 并结束写入循环。
  4. 如果设置了 `reserve_space`，`fdst.truncate(file_size)` 会将文件填充为全是 `\x00` 的空洞文件；若未设置，则永久变成 0 字节文件。
  5. 最终函数无任何异常地返回 `(True, "Success")`。
- **实测复现**：
  在测试环境中执行 `engine.copy_path(f, f, opts)`，原文件数据被彻底抹除为全 `\x00` 空字节，底层返回 `Result ok: True msg: Success`。
- **后果**：**最高危级数据丢失（Catastrophic Data Loss）**。用户的重要文件在数毫秒内被彻底销毁，而界面却向用户弹窗或提示“复制成功”，产生严重的静默数据毁灭事故。

### 12. [权限重置与链接破坏] 编辑器保存将可执行文件权限重置为 0600，且替换破坏符号链接 (`src/atbcmder/ui/editor/window.py`)
- **位置**：`src/atbcmder/ui/editor/window.py` (L529-540)
- **触发场景**：
  1. 用户在内置编辑器中修改系统脚本、Shell 可执行文件或具备特定属组权限的文件（如 `0755`）并按 `Ctrl+S` / `Cmd+S` 保存；
  2. 用户在内置编辑器中打开并修改一个符号链接（Symlink）文件并保存。
- **根本原因**：
  1. **权限丢失**：代码采用 `tempfile.NamedTemporaryFile` 创建临时替换文件：
     ```python
     with tempfile.NamedTemporaryFile(
         dir=target_dir, delete=False, prefix=".tmp_atb_edit_", mode="wb",
     ) as tmp:
         ...
     os.replace(tmp_path, target_path)
     ```
     POSIX 标准下 `NamedTemporaryFile` 创建的临时文件权限固定为 `0600`。保存过程未读取原目标文件的文件模式（`os.stat(target_path).st_mode`），也未对 `tmp_path` 执行 `os.chmod`。`os.replace` 将原 inode 替换为临时文件 inode，导致文件的可执行权限位（`+x`）和所有组/公共读权限全部丢失，脚本保存后变为不可执行。
  2. **符号链接破坏**：`os.replace(tmp_path, target_path)` 是目录项级原子替换。当 `target_path` 是一个符号链接（`os.path.islink(target_path) == True`）时，`os.replace` 不会沿链接写入原目标，而是**直接把符号链接本身删掉，替换为一个普通的独立文件**，导致原目标文件未被保存更新，而项目工程中的符号链接拓扑关系被永久破坏。
- **实测复现**：
  实测对 `0755` 的 Shell 脚本执行保存，权限即刻退化为 `0600`；对指向 `real_file` 的软链接执行保存，`os.path.islink` 变为 `False`，软链接被断开。
- **后果**：破坏开发者与系统管理员的可执行工作流，使得脚本无法运行；无提示破坏符号链接拓扑结构。

### 13. [文本篡改/字符编码错位] 包含 Emoji 的文本查找替换因 UTF-16 偏移漂移篡改错误字符 (`src/atbcmder/ui/editor/window.py`, `src/atbcmder/ui/universal_viewer/text_panel.py`)
- **位置**：`src/atbcmder/ui/editor/window.py` (L674, L737-768, L796-820)、`src/atbcmder/ui/universal_viewer/text_panel.py` (L617-670)
- **触发场景**：
  用户在编辑器或查看器中打开包含 Emoji（如 😀, 🚀, 💻 等）或辅助平面字符（U+10000..U+10FFFF）的源文件/文档，并执行“查找”或“替换 / 全部替换（Replace / Replace All）”。
- **根本原因**：
  1. Python 3 的字符串索引是基于 **Unicode Code Point（代码点）** 的，例如 `len("🚀") == 1`；
  2. Qt 的文本组件（`QTextDocument` 与 `QTextCursor.setPosition(pos)`）其字符位置索引是基于 **UTF-16 Code Unit（UTF-16 代码单元）** 的。在 UTF-16 编码下，超出基本多语言平面（BMP）的所有 Emoji 字符均由一个代理对（Surrogate Pair，2 个 `QChar`）组成，Qt 长度为 2。
  3. 编辑器代码在获取文本后直接使用 Python 原生正则：
     ```python
     matches = [(m.start(), m.end() - m.start()) for m in regex.finditer(doc_text)]
     ```
     然后直接将 Python 的代码点偏移 `m.start()` 传入 Qt 光标：
     ```python
     cursor.setPosition(start)
     cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
     cursor.insertText(replacement)
     ```
  4. 文本中每出现一个 Emoji，Qt 光标实际位置相对于 Python 索引就会向后产生 **+1 的累积偏移漂移**。
- **实测复现**：
  在文本 `"🚀abc"` 中搜索 `"b"` 并替换为 `"X"`：
  Python `regex.finditer` 算出的偏移是 `start=2, end=3`；
  Qt 光标设置位置 2 到 3，选中的实际上是 `'a'`！
  执行替换后，文本变成了 `"🚀Xbc"`，本应被替换的 `'b'` 完好无损，而原本正确的 `'a'` 却被篡改销毁！
- **后果**：**静默文本篡改损坏（Silent Document Corruption）**。在代码、注释或 Markdown 笔记中包含表情符号时，执行替换会篡改周围正常的代码或文本，造成隐蔽而致命的代码逻辑破坏。

---

## 二、功能覆盖与代码审计全景表 (40 个功能模块对照)

对照 `docs/feature_gap_analysis.md` 中的 40 项功能列表，审计现状如下：

| # | 功能模块 (Feature Domain) | 对应核心代码实现文件 | 移植状态 | 审计评估与主要缺陷隐患 |
|---|--------------------------|---------------------|---------|----------------------|
| 1 | **Dual-Panel File Management** | `ui/file_panel.py`, `ui/main_window.py`, `core/fs_model.py`, `ui/tab_bar.py` | ✅ 已实现 | 双栏布局完整，Tab 操作、列宽自适应、视图切换正常。注意高 DPI 下的行高缩放已修复。 |
| 2 | **File Operations** | `core/file_ops.py`, `ui/copy_dialog.py`, `core/transfer_queue.py`, `worker/io_engine.py`, `core/stream_copy_worker.py` | ⚠️ 存在缺陷 | 基础功能完整。**致命缺陷 1**：移动操作后的哈希校验必然崩溃报错；**致命缺陷 2**：目录冲突取消时未唤醒 wait condition 导致超时挂起；**致命缺陷 11**：独立子进程复制文件到自身缺少 samefile 防护，静默清空原文件并报告成功。 |
| 3 | **Built-in File Viewer (lpe)** | `ui/viewer.py`, `ui/universal_viewer/*` | ⚠️ 存在缺陷 | 拥有 14 个独立格式面板，具备流式与分页防爆显机制。但**缺陷 13** 影响：`text_panel.py` 在搜索包含 Emoji 文本时光标高亮位置发生 UTF-16 偏移漂移。 |
| 4 | **Built-in Text Editor** | `ui/editor/*` (`code_editor.py`, `window.py`, `replace_bar.py`) | ⚠️ 存在高危 | 具备高亮、查找替换、编码转换。存在两项高危缺陷：**致命缺陷 12**：保存可执行脚本重置为 0600 丢失执行权限，保存符号链接直接切断覆盖链接本身；**致命缺陷 13**：文本含 Emoji 时查找替换发生 UTF-16 偏移漂移，静默篡改损毁错误字符。 |
| 5 | **Search Tool** | `ui/search_dlg.py`, `core/search_backends.py` | ⚠️ 存在缺陷 | 支持通配符、正则、内容文本、文件大小/时间过滤与 macOS Spotlight 集成。但未集成 DSX 插件接口（见下文）。 |
| 6 | **Archive/Packer** | `ui/archive_dlg.py`, `core/archive_drivers.py`, `vfs/zip_fs.py`, `sevenzip_fs.py` | ⚠️ 存在缺陷 | 支持 ZIP, TAR, GZ, BZ2, XZ, 7Z。**致命缺陷 5**：7z 驱动密码被丢弃，7z 完整性校验永远假成功，且 7z 提取缺少路径安全过滤。 |
| 7 | **Multi-Rename Tool** | `ui/multi_rename.py` | ⚠️ 存在缺陷 | 支持通配符、递增计数器、正则替换、大小写转换和实时预览。隐患：碰撞检测仅校验列表中内部重复，未检测磁盘上已有同名文件的外部覆盖风险。 |
| 8 | **Directory Sync** | `ui/sync_dirs_dlg.py`, `core/comparer.py` | ✅ 已实现 | 逻辑严密，包含 inode 指纹、递归子树防篡改保护与重叠目录保护。 |
| 9 | **File Diff** | `ui/diff_viewer.py`, `core/differ.py` | ✅ 已实现 | 文本行对比、字符级高亮、统一 diff 输出；大文件（>50MB / >10万行）具备安全截断保护，防止 UI 冻结。 |
| 10 | **Checksum/Hash** | `ui/checksum_dlg.py`, `core/verify_worker.py` | ⚠️ 存在缺陷 | 计算支持 MD5, SHA1, SHA256, SHA512。**致命缺陷 4**：校验过程在 UI 线程同步运行导致长时间未响应；SFV (CRC32) 抛异常崩溃。 |
| 11 | **File Splitter/Joiner** | `ui/split_link_dlg.py` | ⚠️ 存在缺陷 | **致命缺陷 3**：合并文件没有目标文件已存在校验，可能导致现有文件或源分卷被截断清空（数据丢失风险）。 |
| 12 | **Link Operations** | `ui/main_window.py` (`cmd_SymLink`), `split_link_dlg.py` | ⚠️ 存在缺陷 | 软链接与硬链接可创建，但对话框 `SplitLinkDialog` 实际上是分割/合并工具（误将 Pascal 的 flinker 当成 link）。无链接覆盖提示，Windows 权限未处理。 |
| 13 | **File Properties/Details** | `ui/properties_dlg.py`, `platform/macos_xattr.py` | ✅ 已实现 | 支持基础属性、POSIX 权限调整、时间戳修改以及 macOS 专属 Finder 颜色标签与 xattr 查看。 |
| 14 | **Virtual File Systems** | `vfs/*` (`ftp_vfs.py`, `sftp_vfs.py`, `samba_mounter.py`, `webdav_vfs.py` 等) | ⚠️ 存在缺陷 | 支持 FTP/SFTP/Samba/WebDAV/GDrive/Dropbox。隐患：Samba 目前仅支持 macOS 的 `mount_smbfs`，Linux/Windows 不可用；大文件网络流式传输偶发长超时。 |
| 15 | **Plugin System** | `plugins/dsx/*` | 🟡 孤立模块 | 已实现 Office, PDF, ImageMetadata, SourceAST 等 DSX 搜索插件，但在 `SearchDialog` 中完全没有加载和使用入口，属于悬空代码。 |
| 16 | **Lua Scripting** | `scripting/*` (`lua_engine.py`, `sandbox.py`, `dc_api.py`) | ⚠️ 存在缺陷 | **致命缺陷 6**：超时检测失效导致死循环卡死；DC 接口中暴露 `subprocess.run(shell=True)` 导致沙箱被直接穿透；与真实 UI/面板数据脱节。 |
| 17 | **Directory Hotlist** | `core/hotlist_config.py`, `ui/bookmark_popup.py` | ✅ 已实现 | 目录收藏夹支持 XML 持久化、配置迁移、智能插入位置与弹出式快捷导航。 |
| 18 | **Favorite Tabs** | `core/favorite_tabs.py`, `core/fav_tab_config.py` | ✅ 已实现 | 支持 Tab 集合的保存、命名、恢复与 XML 存储。 |
| 19 | **Configuration System** | `core/config.py`, `ui/options/*` | ✅ 已实现 | XML 配置系统设计完善，保存时使用临时文件、0600 权限、fsync 和原子替换，抗断电/崩溃性强。 |
| 20 | **Hotkey System** | `core/hotkeys.py`, `ui/options/page_hotkeys.py` | ✅ 已实现 | 支持全局及上下文热键分配、冲突检测、规范化与动态重新绑定。 |
| 21 | **Toolbar Customization** | `core/toolbar_manager.py`, `ui/toolbar_layout.py` | ✅ 已实现 | 工具栏按钮支持增删、重排、分隔符、命令绑定与持久化。 |
| 22 | **File Associations** | `core/file_associations.py`, `ui/options/page_file_associations.py` | ✅ 已实现 | 独立 XML 持久化，支持基于后缀名的内部/外部应用程序关联与动态占位符替换（`%f`, `%d`）。 |
| 23 | **i18n/L10n** | `core/i18n.py`, `core/retranslate.py`, `locale/*` | ✅ 已实现 | 具备完善的 gettext 框架、安全参数插值保护、多语言热重载与完整的中文翻译词条。 |
| 24 | **Elevation** | `core/elevation.py` | 🟡 悬空模块 | **致命缺陷 7**：实现了 SudoElevator/MacOSElevator，但未接入 `file_ops.py`，且目录提权复制调用了 `copy2` 导致崩溃。 |
| 25 | **Disk Benchmark** | `tool/benchmark_tool.py` | 🟡 孤立模块 | 包含顺序/随机 I/O 测试逻辑，但**无任何 GUI 界面**与菜单调用入口；且 `run_sequential_write` 写入后立刻删除文件，导致连续读测试报找不到文件。 |
| 26 | **Thumbnails** | `core/thumbnail_manager.py`, `ui/thumbnail_view.py` | ✅ 已实现 | 缩略图后台异步线程池生成、内存 LRU + 磁盘缓存双层架构，防止高并发爆显。 |
| 27 | **Command System** | `core/cmd_registry.py`, `core/commands/*` | ✅ 已实现 | 规范的注册表模式，已登记约 230 个 `cm_*` 命令，动态与 MainWindow 关联，缺失命令有安全 stub 保护。 |
| 28 | **Drives/Device List** | `utils/drive_utils.py`, `ui/storage_meter.py` | ✅ 已实现 | 盘符自动枚举、文件系统类型识别、原生系统图标获取与紧凑型存储容量条。 |
| 29 | **Quick Search/Filter** | `core/quick_search.py`, `ui/quick_search_overlay.py` | ✅ 已实现 | 支持拼音首字母检索、通配符/正则表达式过滤与面板行即时高亮定位。 |
| 30 | **Terminal Emulator** | `ui/terminal_widget.py`, `platform/terminal.py` | ⚠️ 存在缺陷 | **致命缺陷 8**：终端显示为只读且无键盘输入转发，无法接收按键；`sync_directory` 存在未转义路径注入隐患。 |
| 31 | **Operations Viewer** | `ui/queue_viewer.py`, `core/transfer_queue.py` | ✅ 已实现 | 3 条并行后台传输队列，具备任务暂停、恢复、取消、冲突解决与详细进度汇报。 |
| 32 | **Log Viewer** | `core/operation_log.py`, `ui/log_viewer_dialog.py` | ✅ 已实现 | 按分类与状态记录操作日志，支持日志滚动、导出与筛选。 |
| 33 | **Custom Columns** | `core/column_manager.py` | 🟡 悬空模块 | `ColumnManager` 独立存在，但**从未被 `fs_model.py` 或 `FileTableView` 引入或使用**，当前列表视图列完全是硬编码静态配置。 |
| 34 | **File View Modes** | `ui/file_panel.py`, `ui/quick_view_panel.py`, `ui/tree_view.py` | ⚠️ 存在缺陷 | 支持详细列表、简要模式、缩略图视图、快速查看面板与树形视图。隐患：**致命缺陷 9**（树形视图进网络 VFS 抛未捕获异常）。 |
| 35 | **Directory Statistics** | `deep/dir_size_calc.py` | ⚠️ 存在缺陷 | 多线程后台计算文件夹占用空间。隐患：计算完成后回调使用静态 `row`，若用户在计算期间排序或过滤，结果可能回填到错误的行。 |
| 36 | **Compare by Content** | `core/comparer.py` | ✅ 已实现 | 提供 FAST (头尾4KB)、FULL (逐字节)、HASH (SHA256) 三种多线程批量比对模式。 |
| 37 | **Focus/Selection History**| `core/navigation_history.py`, `ui/file_panel.py` | ✅ 已实现 | 目录前进/后退历史堆栈健全，切换目录时光标定位恢复逻辑正常。 |
| 38 | **Target Selection** | `ui/breadcrumb_bar.py`, `ui/semantic_completion.py` | ✅ 已实现 | 面包屑导航栏支持路径下拉、历史路径跳转与语义自动补全。 |
| 39 | **Command Line** | `ui/command_parser.py`, `ui/main_window.py` | ⚠️ 存在缺陷 | **致命缺陷 10**：命令行无法解析带引号的包含空格目录（`cd "..."` 报错）；相对路径未基于活动面板判定。 |
| 40 | **Help System** | `ui/semantic_help_dialog.py`, `ui/tutorial/*` | ⚠️ 存在缺陷 | 拥有 AI 语义帮助与交互式指引教程（TutorialEngine）。但原版基于目录结构的完整帮助文档查看器目前仅以简单的快捷键对话框呈现。 |

---

## 三、四大隐患分类汇总 (按技术风险分级)

按照项目的代码审查规范，将所有问题归纳为 4 个严重级别：

### Category 1: 数据破坏、安全漏洞与致命崩溃 (Critical & Security)
1. **移动后校验必定报错**：`file_ops.py` 在 `self._move` 完成后文件已删除，却尝试计算源文件哈希，100% 触发校验失败。
2. **子进程复制文件到自身致数据清空**：`worker/io_engine.py` 及 `core/stream_copy_worker.py` 缺少 `samefile` 拦截，同文件复制直接以 `"wb"` 截断原文件，静默清空数据并报告成功。
3. **编辑器保存重置权限为 0600 并切断软链接**：`ui/editor/window.py` 保存文件使用临时文件未保留原 `st_mode`，使可执行脚本丢失执行位；`os.replace` 替换软链接导致软链接被破坏为普通文件。
4. **Emoji 文本查找替换错位篡改**：`ui/editor/window.py` 与 `universal_viewer/text_panel.py` 使用 Python 代码点索引匹配，与 Qt `QTextDocument` 的 UTF-16 代理对产生偏移漂移，替换时静默篡改损毁错误字符。
5. **合并文件数据覆盖截断**：`split_link_dlg.py` 未校验目标文件是否存在，直接以 `"wb"` 打开，存在静默数据清空风险。
6. **7z 驱动密码被弃用 & 假校验**：`archive_drivers.py` 未向 `py7zr` 传递密码；`test_integrity` 恒真返回无法发现损坏。
7. **Lua 脚本沙箱穿透**：`dc_api.py` 暴露 `subprocess.run(shell=True)`，恶意脚本可直接执行任意系统命令。
8. **SFV 校验和崩溃**：`checksum_dlg.py` 对 `.sfv` 动态调用 `hashlib.crc32()` 触发 `AttributeError` 崩溃。
9. **树形视图进网络 VFS 崩溃**：`tree_model.py` 误对网络路径调用归档驱动检测，抛出未捕获的 `ValueError` 崩溃。

### Category 2: 并发、死锁与线程安全 (Concurrency & Threading)
1. **目录冲突取消死锁/超时**：`file_ops.py` 的 `cancel()` 漏唤醒 `_dir_wait_cond`，导致取消操作阻塞 30 秒。
2. **Lua 引擎永久冻结主线程**：`lua_engine.py` 的超时 Event 未接入解释器中断，死循环脚本致使整个应用假死。
3. **校验和验证在 UI 线程同步运行**：`checksum_dlg.py` 的 `_verify_checksum_file` 未使用 QThread，校验大文件时 GUI 彻底卡死。
4. **目录大小计算行索引错位**：`dir_size_calc.py` 依据发射任务时的行号回填结果，在排序/过滤变动时污染其它文件的大小显示。

### Category 3: 逻辑缺陷、Shell 注入与系统兼容性 (Logic & Compatibility)
1. **终端输入失效 & 路径未转义**：`terminal_widget.py` 键盘无法输入；`cd` 路径包含空格报错，包含特殊符号可能注入命令。
2. **命令行带引号路径解析失败**：`command_parser.py` 解析 `cd "path"` 保留了引号，导致 `os.path.isdir` 失败；相对路径基准错误。
3. **多重重命名外部同名覆盖**：`multi_rename.py` 仅防范批次内重名，未检测磁盘原有的同名文件；对符号链接同名可能静默覆盖。
4. **提权框架未整合 & 目录复制错误**：`elevation.py` 未接入主流程；底层使用 `copy2` 无法提权复制文件夹。

### Category 4: 代码架构与未连接模块 (Orphaned Code & Completeness)
1. **DSX 搜索插件悬空**：`plugins/dsx/` 内已实现多个插件，但搜索主对话框未对接。
2. **自定义列系统未接入**：`column_manager.py` 独立存在，列表视图仍为硬编码 8 列。
3. **磁盘基准测试无 UI**：`benchmark_tool.py` 缺乏界面，写入后立即删除文件导致读测试失败。

---

## 四、修复实施总结与回归测试验证 (Implementation & Verification Summary)

针对上述审计确认的全部有确实把握的高危/致命缺陷，已完成代码级修复并补充了 12 个专项回归测试文件（共 44 项新增用例全部通过，且关联模块原有的 137 项用例 100% 通过）：

| 编号 | 缺陷模块与问题概述 | 修复文件 | 修复方案摘要 | 专项回归测试 | 状态 |
|------|-------------------|---------|------------|-------------|------|
| **#1** | 移动（Move）操作后哈希校验必报 `unreadable source` | `src/atbcmder/core/file_ops.py` | 跨分区移动回退到分块复制时，在 `os.unlink(src)` 删除源文件**之前**执行哈希比对，校验失败则保留源文件并中止删除；`_collect_verify_pairs` 过滤已被原子重命名的源路径 | `tests/test_file_ops_verify_cancel.py` | ✅ 已修复 |
| **#2** | 目录冲突弹窗等待时点击取消导致工作线程阻塞 30s | `src/atbcmder/core/file_ops.py` | 在 `CopyMoveWorker.cancel()` 中加锁 `self._dir_mutex` 并调用 `self._dir_wait_cond.wakeAll()` 立即唤醒目录冲突等待 | `tests/test_file_ops_verify_cancel.py` | ✅ 已修复 |
| **#3** | 文件合并工具（Combine）无覆盖保护、同分卷自截断、取消残留 | `src/atbcmder/ui/split_link_dlg.py` | `CombineWorker` 拒绝目标路径指向任一输入分卷（`samefile` 检查）；先写入同目录临时文件，全部完成且未取消时再 `os.replace` 原子替换，取消/异常时自动清理临时文件；UI 启动前增加覆盖确认弹窗 | `tests/test_combine_worker_safety.py` | ✅ 已修复 |
| **#4** | 校验和验证在 UI 主线程同步运行冻结界面，且 `.sfv` (CRC32) 崩溃 | `src/atbcmder/ui/checksum_dlg.py` | 新增 `parse_checksum_file`（按后缀自动识别 `.sfv`/`.md5`/`.sha*` 及 `<name> <crc>` 格式）与后台线程 `ChecksumVerifyWorker(QThread)`，使用 `zlib.crc32` 支持 SFV | `tests/test_checksum_verify_worker.py` | ✅ 已修复 |
| **#5** | 7z 驱动丢弃密码参数、`test_integrity()` 恒返回 True、解压缺少路径穿越校验 | `src/atbcmder/core/archive_drivers.py` | 向 `py7zr.SevenZipFile` 传入 `password=password or None`；`test_integrity()` 检查 `self.arc.testzip() is None`；在 `extract_member`/`extract_members` 中增加 `_validate_member_dest` 防范 Zip-Slip 穿越 | `tests/test_sevenzip_driver_fixes.py` | ✅ 已修复 |
| **#6** | Lua `DCApi` 遍历 Lua table 得到整数键而非文件路径 | `src/atbcmder/scripting/dc_api.py` | 新增 `_as_list` 辅助函数，优先通过 `.values()` 提取 1-based Lua table 的值列表 | `tests/test_dc_api_lua_tables.py` | ✅ 已修复 |
| **#7** | 提权复制（`ElevatorBase.copy`）遇到目录时报 `IsADirectoryError` | `src/atbcmder/core/elevation.py` | 提权子脚本自动区分目录与普通文件，目录使用 `shutil.copytree(..., dirs_exist_ok=True)`，文件使用 `shutil.copy2` | `tests/test_elevation_copy_dirs.py` | ✅ 已修复 |
| **#8** | 嵌入式终端 `sync_directory` 未转义路径导致空格报错与命令注入 | `src/atbcmder/ui/terminal_widget.py` | 新增 `build_cd_command(path)` 使用 `shlex.quote(path)` 对路径做 POSIX shell 安全转义并拒绝换行控制符 | `tests/test_terminal_cd_quoting.py` | ✅ 已修复 |
| **#9** | 树形视图展开网络 VFS 路径触发 `get_driver` 抛出未捕获 `ValueError` | `src/atbcmder/core/tree_model.py` | 移除 `DirTreeModel._fetch_children` 中对 `vfs://` 路径无意义且会抛异常的 `get_driver` 调用 | `tests/test_tree_and_cmdline_fixes.py` | ✅ 已修复 |
| **#10** | 底部命令行 `cd "..."` 保留引号导致目录不存在，相对路径未基于活动面板 | `src/atbcmder/ui/command_parser.py`, `src/atbcmder/ui/main_window.py` | 剥离成对首尾引号，展开 `~`，并支持基于活动面板 `current_path` 解析相对路径 | `tests/test_tree_and_cmdline_fixes.py` | ✅ 已修复 |
| **#11** | 子进程/流式复制将文件复制到自身（或同 inode 软硬链接）把原文件清空并报告成功 | `src/atbcmder/worker/io_engine.py`, `src/atbcmder/core/stream_copy_worker.py` | 在 `ProcessIOEngine._should_copy_file`、`copy_file` 及 `stream_copy_file` 入口增加 `os.path.samefile` 与规范化 VFS 路径拦截，并用布尔标志 `is_same_file` 替代脆弱的翻译文本匹配 | `tests/test_copy_samefile_guard.py` | ✅ 已修复 |
| **#12** | 编辑器保存将可执行文件权限重置为 `0600`，保存符号链接时替换破坏链接本身 | `src/atbcmder/ui/editor/window.py` | 保存符号链接时通过 `os.path.realpath` 解析真实目标路径再做同目录原子替换以保留符号链接；保存前读取原文件 `st_mode & 0o777` 并在 `os.replace` 前还原到临时文件 | `tests/test_editor_save_permissions_symlink.py` | ✅ 已修复 |
| **#13** | 含 Emoji（辅助平面字符）的文本查找替换发生 UTF-16 偏移漂移，篡改错误字符 | `src/atbcmder/ui/editor/window.py`, `src/atbcmder/ui/universal_viewer/text_panel.py` | 构建 Python Unicode Code Point 到 Qt UTF-16 Code Unit 的偏移映射表（`ord(ch) > 0xFFFF` 计 2 个单元），并在单次正则替换前将 `selectedText()` 中的 `\u2029` 还原为 `\n` | `tests/test_editor_emoji_replace.py` | ✅ 已修复 |
| **#14** | 批量重命名未检测磁盘已有未选中同名文件、顺移重命名冲突及 `rename_file` 覆盖已有符号链接 | `src/atbcmder/ui/multi_rename.py`, `src/atbcmder/core/file_ops.py` | `rename_file` 改用 `os.path.lexists` + `os.path.samestat(os.lstat(old), os.lstat(new))` 防止静默覆盖符号链接；`MultiRenameDialog` 增加磁盘外部同名文件碰撞检测与批次内两阶段顺移重命名 | `tests/test_multi_rename_collisions.py` | ✅ 已修复 |
| **#15** | 后台计算文件夹大小期间若用户重排序/过滤，回调按旧行号写回错误行 | `src/atbcmder/ui/main_window.py` | `cmd_CalculateSpace` 记录 `job_paths[row] = entry.path`，回调时校验行对应路径，若发生变动则按路径重新定位当前行索引 | 已通过现有及面板测试验证 | ✅ 已修复 |
