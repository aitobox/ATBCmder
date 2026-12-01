# F3 / F4 查看器与编辑器全景审计与分阶段升级蓝图

> **日期**：2026-12-01  
> **范围**：F3 / Shift+F3 查看器（`UniversalViewerDialog`、15 类预览面板、`QuickViewContainer`、`AudioPlayerDialog`、原 `ImageViewerDialog`）、F4 / Shift+F4 编辑器（`EditorWindow`、`ImageEditorDialog`）、分发路由、文件类型检测、VFS 临时文件生命周期与相关选项页。  
> **目标平台**：macOS（Python 3.12+ / PySide6 / Qt6）

---

## 1. 决策汇总（Design Tree 共识）

| 维度 | 最终决策 | 关键约束 / 理由 |
|---|---|---|
| **Q1 推进策略** | 全景规划 + 分阶段推进（**P0 → P1 → P2**） | 先修架构地基与致命/隐私/数据丢失缺陷，再统一外壳、安全与交互契约，最后按组推进面板与编辑器深度增强 |
| **Q2 查看器收敛** | 废弃 `ImageViewerDialog` 统一进 `ImagePanel`；`QuickViewContainer` 共享统一面板路由与降级机制；保留并打磨 `AudioPlayerDialog` 后台迷你播控定位；干净删除 `viewer.py` / `highlighter.py` / `editor_dialog.py` | 消除 4.8 GB OOM 风险与双套图片查看器维护；保留音频后台停靠播控特色体验，与 `MediaPanel` 共享元数据/播放基础设施 |
| **Q3 路由、外部工具与 VFS** | 4 套类型表合并为 `core` 层单一声明式注册表 + Magic Bytes；恢复设置页全局外部查看器/编辑器，`Shift+F3` 强制内置查看器；压缩包 VFS F3 解压预览、F4 只读提示；网络 VFS 内置编辑严格校验上传防丢稿，外部编辑监听变更弹窗确认回传 | 根治 `.ts` 误开视频、Enter/VFS 拒开 Office/SQLite/字体、压缩包 `vfs:///` 全链路失效、core→ui 反向依赖 |
| **Q4 外壳与 UI 契约** | 所有面板保留紧凑统一 macOS 顶栏（上/下文件、`[预览\|文本\|Hex]` 模式切换、面板专属扩展区、编辑/系统打开/全屏；全屏观影时一并自动隐藏）；全盘统一 Lucide SVG 与 `ThemeManager` 令牌；窗口几何持久化 + `⌘W` + 规范快捷键；`N`/`P` 可选同步主面板光标 + 异步预加载 | 解决 PDF/EPUB/Media 隐藏顶栏丢能力、切 Hex 后回不去富预览、`⌘G` 冲突、暗黑模式割裂、信号泄漏 |
| **Q5 F4 编辑器定位** | **精致实用定位**（保持轻快启动，不盲目重型 IDE 化） | 文本编辑器：外部修改监听、未保存 Diff（复用 `DiffViewer`）、括号匹配/空白符/行操作、状态栏语言与缩进切换、只读模式、macOS 代理图标；图像编辑器：统一 `QUndoStack` + 后台 CV 线程、矢量标注可拖动缩放、基础调色+前后对比、交互裁剪框、清 EXIF 安全导出对话框 |
| **Q6 后端与依赖边界** | **macOS 原生优先 + 零重型新依赖** | 图片：CoreGraphics (`CGImageSource`) + `QGraphicsSvgItem`；PDF：原生 `QtPdf`；Office：修内置解析 + 零依赖 iWork 内嵌预览 + 可选 `qlmanage` 高保真；字体：`.woff` 零依赖 `zlib`、`.woff2` 轻量可选依赖 |
| **Q7 安全与 P2 顺序** | **P1 统一落 HTML/链接/SQLite 安全沙盒**；P2 按 **① 开发与数据核心组 → ② 媒体与阅读核心组 → ③ 邮件/Notebook/字体长尾组** 分批推进 | 堵死 Markdown/Email/Notebook 未消毒 HTML 与任意本地文件直开漏洞；按开发者与高频办公场景分批交付 |
| **Q8 行为细节与清理** | F3 查看器默认关闭"选中即自动复制"（设置页保留开关），F4 编辑器彻底禁用；废弃模块直接干净删除并同步迁移单测 | 贴合 macOS 标准 `⌘C` 习惯，避免选区覆盖剪贴板；不留历史包袱 |

---

## 2. 全量代码与 UI 扫描缺陷清单（按严重度归档）

### 2.1 架构、路由与 VFS 缺陷

1. **四套互相矛盾的文件类型检测表与 core→ui 反向依赖**
   - `src/atbcmder/core/file_type_detector.py:9-166`：`is_viewer_supported()` 仅检查 6 个面板，且把 `.xlsx`/`.pptx`/`.ttf`/`.otf`/`.woff`/`.zip`/`.7z`/`.rar` 写进 `KNOWN_BINARY_EXTS`，导致 Enter 与网络 VFS 拒绝预览本地 F3 已支持的格式；UTF-16 文本因含 `\x00` 被误判为二进制；每调用一次都从 `core/` 导入 `ui/` 面板。
   - `src/atbcmder/core/external_app_finder.py:38-174`：`is_builtin_viewable()` / `is_builtin_editable()` 无条件放行所有无扩展名文件（包含 Mach-O 二进制）；每次 F3 动态导入全部 15 个 UI 面板；`.R` 大写永不命中；`.ts` 同时在文本表和 `MediaPanel` 表中。
   - `src/atbcmder/ui/universal_viewer/dialog.py:34-145`：`_EXT_TO_PANEL_MAP` 将 `.ts` 路由到 `MediaPanel`（TypeScript 源码用视频播放器打开！）；路由了 `ArchiveInspectorPanel` 不支持的 6 种格式（`.iso`/`.cpio`/`.cab`/`.lzma`/`.zst`/`.lz4`）与 `ImagePanel` 未声明/无法原生解码的 RAW/HEIC/PSD。
   - `src/atbcmder/ui/quick_view_panel.py:495-530`：手写 `if` 链缺失 7 个面板（`MarkdownPanel` / `EpubPanel` / `SqlitePanel` / `ArchiveInspectorPanel` / `FontPanel` / `EmailPanel` / `NotebookPanel`），无 `MAX_RENDER_SIZE` 与异常降级，不支持 VFS，光标每动一次销毁重建面板，且对任意大小不可预览文件无上限计算 MD5/SHA256；`HashWorker._on_hash_finished` (`quick_view_panel.py:328-337`) 无 `filepath` 校验存在竞态覆写。
2. **压缩包 VFS 在 F3 / F4 / Enter 全部失效**
   - `archive_vfs_uri()` (`src/atbcmder/core/fs_loaders.py:583`) 生成 `vfs:///abs/path/a.zip/file.txt`（仅一处 `://`）。
   - `cmd_View` (`main_window.py:2478`) 与 `_open_editor` (`main_window.py:2040`) 误判 `"://" in entry.path[6:]`，导致本地压缩包路径被原样传给本地查看器/编辑器并被 `os.path.abspath` 拼接成非法路径。
   - `_open_file` (`main_window.py:2367`)、`_launch_associated_action` (`main_window_open.py:237`)、`_try_external_app_fallback` (`main_window_open.py:310`) 均假设 `vfs://` 必为网络 VFS。
3. **网络 VFS 临时文件泄漏与保存丢稿**
   - `_wire_vfs_editor_temp_lifecycle._on_save` (`main_window.py:1979-1993`) 忽略 `_upload_vfs_temp()` 的布尔返回值；上传失败或取消后编辑器仍视为已保存并在关闭时删除临时文件，**永久丢失用户编辑**。
   - `_launch_associated_action` 与 `_try_external_app_fallback` (`main_window_open.py:237-391`) 下载的临时文件未纳入 `_external_vfs_temps`，退出不清理且外部编辑无回写机制。
4. **全局外部查看器/编辑器与快捷键语义缺失**
   - `F3` 与 `Shift+F3` 均绑定 `cm_View` (`file_commands.py:22`)；`cm_InternalViewer` / `cm_EditPlainText` 为空别名。
   - `AssociationManager.get_action_for_mode()` (`file_associations.py:532-533`) 跳过 `pattern == "*"`，使迁移自 `tools.viewer` / `tools.editor` 的全局外部工具永远不生效；`page_viewer.py` / `page_editor.py` 无对应配置 UI，且修改选项后 `_apply_options_changes()` (`main_window_file_commands.py:202-253`) 不通知已打开的查看器/编辑器/Quick View；`editor.wait_time_ms`、`viewer.max_code_size`、`viewer.line_spacing`、`viewer.preview_visible`、`viewer.jpeg_quality` 均为未接线死配置。
5. **创建新文件重复代码与错误文案、主窗口关闭漏清理**
   - `cmd_Edit` (`main_window_file_ops.py:86-141`)、`cmd_EditNew` (`main_window_file_commands.py:804-853`)、`FilePanel.cmd_EditNew` (`file_panel.py:1267-1295`) 三处逻辑不一致，且 `search://` 错误提示复制了 `"Cannot copy into search results..."`。
   - `MainWindow.closeEvent` (`main_window.py:3420-3547`) 未遍历关闭 `_open_viewers` / `_open_editors`，直接退出应用可能跳过未保存编辑确认与面板 `cleanup()`。

### 2.2 F4 文本编辑器与语法高亮缺陷

- **P0 选区覆盖剪贴板**：`CodeEditorWidget` 继承 `CodeViewerWidget._auto_copy = True` (`code_viewer.py:52, 381-397`)，选中文本准备粘贴覆盖时直接冲掉剪贴板。
- **P0 macOS `⌘G` 冲突**：`window.py:280, 292` 将 `FindNext` (`⌘G`) 与 `Go to Line` (`Ctrl+G` → macOS `⌘G`) 绑定到同一热键，导致两者同时失效。
- **P0 `Tab` 快捷键劫持行内缩进**：`window.py:252-264` 在 `code_editor` 上挂 `Key_Tab` `QAction`，抢占 `CodeEditorWidget.keyPressEvent` (`code_editor.py:436-460`)，行中按 `Tab` 变为整行行首缩进。
- **P0 静默覆盖只读文件 & 线程不安全 `os.umask(0)`**：`window.py:670-710` 未复用 `atomic_write_bytes`，不检查 `os.W_OK`、丢失特殊权限位与 xattrs，且调用 `os.umask(0)` 制造进程级竞态窗口。
- **P0 UTF-16/UTF-32 BOM 与 EOL 损坏**：`window.py:560-592` 用 `utf-16-le/be` 解码导致 `\ufeff` 渗入正文；用原始字节找 `b"\r\n"` 导致所有 UTF-16 CRLF 文件误判为 LF 并在保存时静默改写换行符。
- **P0 多行语法高亮断裂 & Emoji 偏移错位**：`highlighter_pygments.py:139-160` 逐行无状态词法分析，所有三引号/块注释/HTML 注释第 2 行起失效；使用 Python codepoint 偏移而非 UTF-16 code-unit 偏移，含 Emoji/扩展汉字行全部错位；无单行长度上限，压缩 JSON/JS 单行卡死 UI。
- **P1 外部修改静默覆盖 & 大文件/搜索卡顿**：无 `QFileSystemWatcher` / `mtime` 冲突检测；搜索无防抖且 `ExtraSelection` 无数量上限；`_is_dirty` 单向置真（撤销回原状不清除）；Undo/Redo/Cut/Copy 按钮状态未绑定可用性信号；重复创建菜单与工具栏 `QAction`；正则报错静默无提示。

### 2.3 F4 图像编辑器缺陷

- **P0 文字标注无法退格/删除**：`image_editor.py:691-697` `ImageCanvas.keyPressEvent` 无条件拦截 `Key_Delete` / `Key_Backspace`，编辑 `QGraphicsTextItem` 时无法删字。
- **P0 异步加载后 Resize 卡死 `100×100`**：`image_editor.py:454-478, 2266-2270` `_sync_resize_inputs()` 在 `current_image` 赋值前调用，回调后未再同步。
- **P0 JPEG EXIF 缩略图隐私泄漏**：`image_editor.py:2087-2098` + `jpeg_metadata.py:80-104` 原样移植 `APP1 Exif`，裁剪或马赛克打码后仍保留**原始未脱敏缩略图**及旧宽高标签。
- **P0 Undo/Redo 架构损坏与内存失控**：`_undo_stack` 无深度上限（12MP 图每步 ~48 MB）；先弹 `_annotations` 再弹 `_undo_stack` 导致跨操作撤销顺序颠倒；删除标注不可撤、标注不可重做；旋转/裁剪/缩放不同步变换现有矢量标注；Straighten Reset 残留脏标记。
- **P0 格式地雷**：F4 对 `.svg` 打开 `ImageEditorDialog` 后覆盖保存必败；动画 `.gif` 覆盖会丢失动画；RGBA 存 `.jpg` 透明底直接变黑无提示。
- **P1 阻塞与交互**：CV 滤镜/去水印/2x 放大在主线程同步执行；加载缺少 `WA_DeleteOnClose` 与取消保护；矩形/箭头/画笔标注未设 `ItemIsSelectable | ItemIsMovable` 无法改色改线宽；`zoom_fit_window()` 忽略竖图纵横比；垂直翻转按钮用了水平翻转图标；右侧 340px 栏无 `QScrollArea` 小窗裁切。

### 2.4 通用外壳与 15 类查看面板关键缺陷

- **通用外壳（`dialog.py`, `base_panel.py`, `search_bar.py`, `status_bar.py`, `footer_bar.py`, `file_navigator.py`）**
  - 无窗口尺寸/状态记忆；缺 `⌘W`；`Media`/`PDF`/`EPUB` 隐藏顶栏；`2`(Hex)/`1`(Text) 切出后无路回到富预览；`PaginationSpinBox` 聚焦时被单键快捷键抢占；`Escape` 直接 `search_bar.hide()` 绕过 `close_search()` 留残留高亮；`BaseViewerPanel.get_search_widget()` 未被使用；6 个面板的 `ViewerSearchBar` 选项框为死控件且 `F3` 查找下一个无效；`N`/`P` 劫持 `MediaPanel` 切视频；7 个面板泄漏 `ThemeManager.theme_changed` 信号（`Image`/`AudioWidget`/`PlaylistPopup`/`PDF`/`Presentation`/`Notebook`/`Email`）；`ViewerFileNavigator` 破坏 `vfs://` URI；`ViewerStatusBar`/`CenteredFooterBar` 缺 `WA_StyledBackground`。
- **文本/代码/Hex（`text_panel.py`, `code_viewer.py`, `tail_watcher.py`）**
  - `"Searching deeper..."` 加载完下块后不续搜；主线程无防抖全量正则搜索；自动切 Hex 后 `nav_widget` 显隐不同步；Tail 模式允许叠加 Hex 且未连 `file_deleted`、未检测 inode/mtime 轮转且每 500ms 主线程读 2MB；Hex 缺 8+8 分隔与 >4GB 地址位宽且留着行号槽；`setPlainText` 强制插 `\n` 破坏行号与复制；浅色模式 `QColor(0,0,0).lighter(160)` 仍为纯黑；`.ini/.cfg/.conf/.properties` 被禁高亮。
- **图片（`image_panel.py` + 废弃 `image_viewer.py`）**
  - `ImageViewerDialog` 10x 放大全图缩放可 OOM；`ImagePanel` 对 HEIC/RAW/PSD 无解码回退、SVG 光栅化放大发糊、`supportsAnimation()` 对单帧静态图也起 `QMovie`、`resizeEvent()` 重置缩放旋转、缩放无上下限且锚点漂移、Retina 1:1 变 200%、暗黑模式下棋盘格刺眼、Pillow `getexif()` 漏读 Exif/GPS 子 IFD、`leaveEvent` 在点溢出菜单时隐藏工具栏。
- **音视频 & 独立音频播放器（`media_panel.py`, `video_osd_overlay.py`, `subtitle_overlay.py`, `playlist_popup.py`, `audio_player_dialog.py`, `main_window_audio.py`）**
  - `MediaPanel` 未连接 `errorOccurred`（坏文件黑屏静默）；倍速菜单显示 `"1.00xx"`；`JumpSlider` 调 `super()` 覆盖点击位置；`cleanup()` 未清 `setSource(QUrl())` 且复用不重绑输出、未卸载 `eventFilter`；非悬浮 OSD 全屏跳动且无溢出保护；音频模式无播放列表与 HUD；恢复播放写死 150ms 竞态；`video_widget.grab()` 硬件解码易黑屏；字幕自动加载同目录无关电影字幕；逐帧步进写死 100ms。
  - `AudioPlayerDialog`：`itemActivated` + `itemDoubleClicked` 触发两次播放；进度条抢用户拖拽；封面字节缓存无上限；`AudioMixin` 在主线程同步解 `mutagen`；缺音量/倍速/循环/随机/错误提示；`Esc` 直接结束播放；`append_tracks` 实际前置并打断当前播放。
- **PDF & EPUB（`pdf_panel.py`, `pdf_thumbnail_list.py`, `epub_panel.py`）**
  - PDF：无文本选择复制、无链接点击、无打印、旋转不可用、`InvertColorEffect` 每帧 CPU 1x 反色致 Retina 发糊卡顿、双页滚动同步假设等高且末页右栏残留、缩略图主线程 1x 同步渲染、目录树滚轮同时滚动正文、`pdf_state_*` 在配置中无限膨胀。
  - EPUB：默认 `SimpleEpubPanel` 先 `setHtml` 后 `setBaseUrl` 致相对图片/CSS 失效、路径未 `normpath`/`unquote` 破相对路径与中文名、未注册 `epub://` scheme、全书内容一次性同步读入内存、仅单章搜索、出错弹阻塞 `QMessageBox`、两类实现重复 ~400 行。
- **Office 文档（`document_panel.py`, `spreadsheet_panel.py`, `presentation_panel.py`）**
  - DOCX：丢失列表、`<w:hyperlink>` 消失、每张行内图强制独占一页、重复 `r_id` 图标被丢弃、高分图撑爆 `QTextBrowser` 宽度、主线程同步解析、无 `.pages`；`textutil` 剥掉 `<head>` CSS 与标题列表。
  - Excel：`xlrd` 日期渲染为纯浮点、无公式栏/值公式切换、搜索无防抖同步拉取 20 万行卡死、`MAX_RENDER_SIZE` 缺失、无选中汇总统计、缺 `.xlsm`/`.ods`/`.numbers`。
  - PPTX：硬编码模板过滤误删所有含 `http://`/`https://` 的正常段落、误将短英文变灰副标题、丢图表与 SmartArt、`.ppt` 破坏 UTF-16LE、主题切换破坏页锚点、缺 `.key`/`.odp`。
- **Markdown / Data / SQLite / Archive / Notebook / Email / Font**
  - 安全：Markdown/Notebook/Email 未消毒 HTML，Markdown 直开任意本地路径，Notebook base64 属性未转义，Email/Notebook 开 `setOpenExternalLinks(True)`。
  - 功能与性能：Markdown 无代码块高亮/分屏/GFM；Data 同步解析、不支持 UTF-8 BOM/多文档 YAML、XML 打乱顺序；SQLite 只读目录 WAL 失败、主线程查锁库卡死、搜索仅扫前 500 行、缺只读 SQL 控制台；Archive 路由 6 种不支持格式、同步解压 `.tar.gz` 卡死、无目录树/包内预览/加密提示；Notebook 仅 7 个 Pygments CSS 类、SVG 优先于 PNG 且在 `QTextBrowser` 发空白、丢 `attachments` 与 ANSI 色彩；Email 无体积上限且全量加载附件入内存、暗黑下黑字看不清、附件栏 32px 裁切；Font 声明支持 WOFF/WOFF2 但 CoreText 直载报错、缩放不更新标签 `pt` 值、无 `NoFontMerging` 校验与真实字形/可变轴。

---

## 3. 目标架构设计

### 3.1 单一文件类型注册表（`src/atbcmder/core/file_type_registry.py`）

彻底取代现有 4 套分散表，消除 `core/` 对 `ui/` 的反向导入：

```text
core/file_type_registry.py (纯声明式 + 轻量 Magic Bytes 嗅探，零 Qt UI 导入)
  ├── ViewerCategory / PanelId 枚举：
  │     TEXT, IMAGE, MEDIA_VIDEO, MEDIA_AUDIO, PDF, EPUB,
  │     DOCUMENT, SPREADSHEET, PRESENTATION, MARKDOWN, DATA,
  │     SQLITE, ARCHIVE, EMAIL, FONT, NOTEBOOK
  ├── Extension & Filename 元数据表：
  │     - 扩展名 → 主 PanelId、优先级、是否支持 F4 内置文本编辑、是否支持 F4 图像编辑、默认 MAX_RENDER_SIZE
  │     - 特殊文件名（Makefile / Dockerfile / CMakeLists.txt / .gitignore / ...）
  ├── Magic-Byte / Content Sniffer（仅读前 4–8 KB，支持传入 VFS 已下载本地路径）：
  │     - UTF-8/UTF-16/UTF-32 BOM 精准识别为文本（不因 \x00 误判二进制）
  │     - `.ts` 歧义消解：检查 MPEG-TS 188-byte `0x47` sync cadence vs 有效 UTF-8 源码
  │     - 常见魔数识别（PDF `%PDF-`、PNG/JPEG/GIF/WebP/HEIC/TIFF/SVG、SQLite `SQLite format 3\0`、ZIP/7z/RAR/GZIP/BZIP2/XZ/ZSTD、Mach-O/ELF、Shebang `#!`）
  └── 统一查询 API：
        - resolve_viewer_panel(filepath, *, sniff=True) -> ViewerResolution
        - resolve_editor_kind(filepath, *, sniff=True) -> EditorKind  # TEXT / IMAGE / EXTERNAL_ONLY
        - is_audio_player_eligible(filepath) -> bool
```

- `core/file_type_detector.py` 与 `core/external_app_finder.py` 委托给 `file_type_registry.py`，对外保持向后兼容函数签名。
- `ui/universal_viewer/panel_factory.py` 维护 `PanelId -> lazy loader` 映射，**同时服务于 `UniversalViewerDialog` 与 `QuickViewContainer`**，保证两者 100% 一致的格式支持、体积上限与降级行为。

### 3.2 F3 / Shift+F3 / F4 / Shift+F4 与 VFS 统一分发管线

```text
F3 (cm_View)
  ├─ AudioPlayer 拦截（选中含音频文件且非 Shift+F3）→ AudioPlayerDialog（统一支持全音频扩展名）
  ├─ 统一 VFS 解析器（覆盖网络 VFS `vfs://scheme://...` 与本地压缩包 VFS `vfs:///a.zip/...`）
  │    └─ 本地/挂载路径直达；远程/压缩包异步解压/下载到受管临时目录并注册清理句柄
  ├─ 若非 Shift+F3：查询 AssociationManager（恢复全局 "*" 外部查看器支持）
  ├─ 解析 PanelId（内置可预览）→ UniversalViewerDialog（图片统一走 ImagePanel）
  └─ 内置不支持 → ExternalAppDialog（支持外部打开 / 文本 / Hex 降级，正确回收临时文件）

Shift+F3 (cm_InternalViewer — 独立命令，不再与 cm_View 同义)
  └─ 跳过文件关联与全局外部查看器，直接走统一 VFS 解析 + UniversalViewerDialog

F4 (cm_Edit) / Shift+F4 (cm_EditNew — 合并重复实现为单一入口)
  ├─ 压缩包 VFS：提取只读临时副本 → 只读打开并显示横幅"压缩包内文件仅支持只读查看，如需编辑请先解压"
  ├─ 网络 VFS：
  │    ├─ 走内置编辑器：保存时校验 `_upload_vfs_temp()` 返回值；失败保持 dirty、保留临时文件并给重试/另存提示
  │    └─ 走外部关联编辑器：`QFileSystemWatcher` 监听临时文件修改 → 弹窗确认回传，退出/超时安全清理
  ├─ 本地文件：
  │    ├─ 查询 AssociationManager（支持全局 "*" 外部编辑器）
  │    ├─ 图像（排除 `.svg` 矢量文本、动画 `.gif` 给出提示）→ ImageEditorDialog
  │    ├─ 文本/可编辑文件 → EditorWindow
  │    └─ 不可内置编辑 → ExternalAppDialog
```

### 3.3 `BaseViewerPanel` 统一契约与 `UniversalViewerDialog` macOS 外壳

在 `src/atbcmder/ui/universal_viewer/base_panel.py` 中明确标准协议（消除 `dialog.py` 中脆弱的 `hasattr` 鸭子类型）：

```python
class ViewerCapabilities(Flag):
    NONE = 0
    SEARCH = auto()          # 支持 ViewerSearchBar（含 case/whole_word/regex 声明）
    SEARCH_OPTIONS = auto()  # 支持大小写/全词/正则三项过滤
    ZOOM = auto()            # 支持 zoom_in / zoom_out / reset_zoom
    EDIT_HANDOFF = auto()    # 支持从 F3 一键转入 F4（文本或图像编辑器）
    NATIVE_TOOLBAR = auto()  # 面板提供需挂载到统一顶栏扩展区的 QAction 列表
    FULLSCREEN_AUTO_HIDE = auto()  # 全屏播放时顶栏随鼠标静止自动隐藏
```

- **统一紧凑顶栏**：
  - 左侧：`上一文件 (P)` / `下一文件 (N)` + 文件计数/标题（支持 `N`/`P` 可选同步主面板光标、循环翻页配置、后台预加载邻近文件）
  - 中部：视图模式分段控件 `[富预览 | 文本 | Hex]`（快捷键 `1`/`2`/`3` 随时互切并可切回原富预览）
  - 中右：当前面板注入的专属扩展动作区（带 `OverflowController`）
  - 右侧：`编辑 (F4/E)`（当具备 `EDIT_HANDOFF`）、`系统打开 (⌘O)`、`全屏`
- **统一生命周期与契约**：
  - `BaseViewerPanel` 统一封装 `ThemeManager.theme_changed` 订阅与 `cleanup()` 自动解绑，杜绝 7 处信号泄漏；`cleanup()` 强制重置 `_is_loaded = False` 并关闭/隐藏搜索栏。
  - `get_search_widget()`、`show_search_bar()`、`close_search_bar()`、`find_next()`、`find_prev()`、`zoom_in()`、`zoom_out()`、`reset_zoom()`、`retranslate_ui()` 成为标准接口。
  - `UniversalViewerDialog` 与 `EditorWindow` / `ImageEditorDialog` 统一持久化窗口几何尺寸（`Config` 键 `viewer.window_geometry`、`editor.window_geometry`、`image_editor.window_geometry`），支持 `⌘W` 关闭、macOS 原生菜单栏、应用退出时 `MainWindow.closeEvent` 安全收尾。
  - 统一 `ViewerSearchBar`：支持隐藏不支持 `SEARCH_OPTIONS` 的复选框、0 匹配红色视觉反馈、正则语法错误高亮、`⌘G` / `⇧⌘G` + `F3` / `Shift+F3` 查找导航、`Escape` 必定走 `close_search()` 清理高亮。

### 3.4 统一 HTML / 链接安全沙盒（`src/atbcmder/ui/universal_viewer/html_sanitizer.py`）

为 `MarkdownPanel`、`EmailPanel`、`NotebookPanel` 提供统一安全渲染基础：
- 白名单元素/属性清洗：剥离 `<script>`、`<iframe>`、`<object>`、`<embed>`、`<form>`、`on*` 事件属性、`javascript:`/`vbscript:` URI 及覆盖宿主样式的全局 `<style>`。
- 严格校验 `data:image/(png|jpeg|gif|webp);base64,...` 字符集并转义 HTML 属性，优先用 `QTextDocument.addResource()` 注入图片资源。
- 全部禁用 `setOpenExternalLinks(True)`，统一通过 `anchorClicked` 拦截：
  - `#anchor` 页内锚点直接滚动
  - Markdown 相对 `.md` 路径在 `UniversalViewerDialog` 内切换打开（防目录穿越）
  - `http://` / `https://` / `mailto:` 显示 URL 悬停提示，可配置直接打开或确认
  - 任意其他本地文件/可执行程序链接默认阻止或弹出显式安全确认。

---

## 4. 分阶段实施路线图

### Phase 0（P0）：架构地基、模块收敛与致命缺陷止血

> **目标**：修完所有数据丢失、隐私泄漏、OOM、崩溃与核心路由错乱；完成模块收敛与单一注册表落地。

#### Batch 0.1 — 统一文件类型注册表 + VFS/外部工具路由修复
- **新建**：`src/atbcmder/core/file_type_registry.py`、`src/atbcmder/ui/universal_viewer/panel_factory.py`
- **重构**：
  - `src/atbcmder/core/file_type_detector.py`、`src/atbcmder/core/external_app_finder.py` 接入统一注册表，移除 core→ui 反向导入。
  - `src/atbcmder/ui/main_window.py`、`main_window_open.py`、`main_window_file_ops.py`、`main_window_file_commands.py`、`file_panel.py`：
    - 统一网络 VFS 与本地压缩包 VFS（`vfs:///...`）提取与临时文件清理；
    - 压缩包 VFS F4 只读打开并显示提示横幅；
    - 网络 VFS 内置编辑严格校验 `_upload_vfs_temp()` 返回值，失败不丢稿；外部编辑接入 `QFileSystemWatcher` 弹窗回传；
    - 拆分 `Shift+F3` 为独立 `cm_InternalViewer`（强制内置查看器）；
    - 恢复 `AssociationManager` 全局 `"*"` 外部查看器/编辑器生效，并在 `page_viewer.py` / `page_editor.py` 补齐配置 UI 与热更新，清理死配置项；
    - 合并三处重复 `cmd_EditNew` 实现并修正 `search://` 与 `cmd_EditComment` 错误文案；
    - `MainWindow.closeEvent` 安全关闭脏编辑器与查看器窗口。

#### Batch 0.2 — F4 文本编辑器 & 语法高亮 P0 修复
- **涉及**：`src/atbcmder/ui/editor/window.py`、`code_editor.py`、`replace_bar.py`、`status_bar.py`、`src/atbcmder/ui/universal_viewer/code_viewer.py`、`highlighter_pygments.py`
- **修复**：
  - `CodeEditorWidget` 彻底禁用 `_auto_copy`；`CodeViewerWidget` 默认 `_auto_copy = False`（由 `viewer.auto_copy` 选项控制）。
  - 解决 macOS `⌘G` 冲突（Find Next 用 `⌘G`/`⇧⌘G`，Go to Line 用 `⌃G`/`⌘L`）。
  - 移除 `code_editor` 上劫持 `Key_Tab` 的 `QAction`，恢复行内缩进与多行缩进正确协作。
  - `EditorWindow.save_file()` 改用 `atomic_write_bytes`（检查只读 `0444`、保留权限、消除 `os.umask(0)` 进程竞态）。
  - 修复 UTF-16/UTF-32 BOM 渗入正文（`utf-16`/`utf-32` 编解码与 BOM 追踪）及在解码后文本上检测 EOL。
  - 重写 `PygmentsHighlighter.highlightBlock()`：通过 `QTextBlockUserData` 保持多行词法状态、非 ASCII 行做 codepoint→UTF-16 偏移映射、增加 8192 字符单行长度保护、支持 `#!` shebang 检测、修复 fallback 注释/字符串顺序并停止对未知纯文本高亮英文单词。
  - 撤销回原状自动清除 `_is_dirty`（绑定 `modificationChanged`），绑定 Undo/Redo/Cut/Copy 可用状态。

#### Batch 0.3 — F4 图像编辑器 P0 修复（含隐私与 Undo）
- **涉及**：`src/atbcmder/ui/image_editor.py`、`src/atbcmder/core/jpeg_metadata.py`、`src/atbcmder/utils/cv_tools.py`
- **修复**：
  - `ImageCanvas.keyPressEvent` 在 `QGraphicsTextItem` 拥有焦点时透传 `Backspace`/`Delete`。
  - 修复异步加载完成后同步更新 Resize W/H spinbox。
  - **修复 JPEG EXIF 缩略图隐私泄漏**：`jpeg_metadata.transplant_metadata()` 重建/剥离 `IFD1` 嵌入缩略图并同步更新 `PixelXDimension`/`PixelYDimension`（并提供完全剥离 EXIF 选项）。
  - 替换为统一 `QUndoStack`（带步数/内存上限，按严格时间顺序覆盖像素、变换、标注增删改与水印），变换操作时正确烘焙或同步矢量标注，修复 Straighten Reset 假脏状态。
  - F4 对 `.svg` 改走文本编辑器；动画 `.gif` 保存前明确提示；RGBA 转 `.jpg` 正确合成背景色；CV 滤镜/去水印/2x 放大迁移到可取消后台线程；补齐 `WA_DeleteOnClose`、异步加载取消保护、`zoom_fit_window` 竖图计算、垂直翻转图标与右侧栏 `QScrollArea`。

#### Batch 0.4 — 查看器模块收敛 & 死代码清理
- **收敛**：
  - 废弃并删除 `src/atbcmder/ui/image_viewer.py`：F3/Enter/搜索结果/VFS 图片统一进入 `UniversalViewerDialog` (`ImagePanel`)，支持一键转 F4 图像编辑。
  - `QuickViewContainer` (`quick_view_panel.py`) 切换至 `panel_factory.py`，支持全部 15 类面板 + `MAX_RENDER_SIZE` + 异常降级 + 同类面板复用（避免光标移动闪烁）+ VFS 预览 + `HashWorker` 体积上限（默认如 256 MB 可按需点击计算）与 `filepath` 竞态校验 + 实时 `retranslate_ui`。
  - 干净删除 `src/atbcmder/ui/viewer.py`、`src/atbcmder/ui/highlighter.py`、`src/atbcmder/ui/editor/editor_dialog.py`，同步迁移相关测试。

---

### Phase 1（P1）：外壳统一、交互规范、安全加固与高优面板修复

> **目标**：统一 macOS 视觉与交互标准，修复全部信号泄漏、搜索失效与安全漏洞，修复各面板显著 bug。

#### Batch 1.1 — UniversalViewer 统一外壳、契约与导航
- 实现 `ViewerCapabilities`、`BaseViewerPanel` 统一主题解绑与生命周期重置。
- 重构 `UniversalViewerDialog` 紧凑顶栏（含 `[富预览 | 文本 | Hex]` 切换与面板扩展动作区，全屏观影自动隐藏）、窗口几何记忆、`⌘W`、macOS 菜单栏、移除 `PaginationSpinBox` 单键误触、统一 Lucide SVG 图标、修复 `ViewerStatusBar`/`CenteredFooterBar` `WA_StyledBackground`。
- 修复 `ViewerSearchBar`（0 匹配红态、正则报错反馈、按 `SEARCH_OPTIONS` 显示选项、`Escape` 走 `close_search()`、全支持面板接入 `find_next`/`find_prev`）。
- 修复 `ViewerFileNavigator` 支持 `vfs://`、可选同步主面板光标、循环翻页与邻近文件异步预加载；解决 `N`/`P` 与 `MediaPanel` 冲突。

#### Batch 1.2 — 安全基线与高危渲染 Bug 集中修复
- 新建 `src/atbcmder/ui/universal_viewer/html_sanitizer.py`，接入 `MarkdownPanel`、`EmailPanel`、`NotebookPanel`（统一消毒 + 链接拦截白名单）。
- 修复各面板阻断性/明显 Bug：
  - `MediaPanel`：连接 `errorOccurred` 错误横幅、修 `"1.00xx"`、修 `JumpSlider`、修 `cleanup()` 释放与复用重绑、改为真悬浮 OSD、修 150ms 恢复播放竞态（改听 `mediaStatusChanged`）、修字幕仅自动匹配同文件名、修 `QVideoSink` 截图与 `AudioWidget` 列表/HUD。
  - `AudioPlayerDialog` & `main_window_audio.py`：修双击播两次、进度条抢拖拽、封面 LRU 缓存上限、主线程同步 `mutagen` 解析、`errorOccurred` 提示、`Esc` 防误杀、`append_tracks` 语义、补齐音量/静音/倍速/循环/随机与 SVG 图标。
  - `EpubPanel` / `SimpleEpubPanel`：先 `setBaseUrl` 再 `setHtml`、路径 `normpath`/`unquote`、返回 `QImage`、`QWebEngineUrlScheme` 启动注册、去掉阻塞 `QMessageBox`、去重共享基类、修 TOC 相对路径与暗黑模式。
  - `DocumentPanel` / `SpreadsheetPanel` / `PresentationPanel`：DOCX 修列表/超链接/行内图不强制分页/图宽适配；Excel 修 `xlrd` 日期/布尔类型、加搜索防抖与 `MAX_RENDER_SIZE`；PPTX 移除误删 `http://` 过滤与短英文误判、修 `.ppt` UTF-16LE 与锚点索引。
  - `ArchiveInspectorPanel`：修正与 `dialog.py` 路由失配的 6 种格式、将列表解析移入后台线程防 `.tar.gz` 卡死。
  - `SqlitePanel`：增加 `?mode=ro&immutable=1` 回退、加 `PRAGMA query_only = ON` + `set_authorizer`、切换表清旧错误横幅。
  - `FontPanel`：`.woff` `zlib` 解包、修缩放 `pt` 标签同步、补全初始化占位符。

---

### Phase 2（P2）：面板与编辑器体验深度增强（三组按序交付）

#### Batch 2.1 — F4 编辑器精致实用增强
- **文本编辑器**：`QFileSystemWatcher` 外部修改横幅（重载 / Diff / 忽略）、未保存改动 Diff（复用 `ui/diff_viewer.py`）、括号匹配高亮、缩进参考线、空白符/EOL 显示、行编辑动作（复制行/上下移/注释/排序/去行尾空格）、状态栏语法语言与缩进切换器、只读模式、macOS 代理图标（`setWindowFilePath`/`setWindowModified`）与几何记忆、搜索防抖与选区内查找。
- **图像编辑器**：矢量标注全员支持选中/拖动/缩放句柄与图层双向同步、基础调色面板（亮度/对比度/饱和度/色温/锐化 + 前后对比）、带网格与像素读数的交互式裁剪框、格式/质量/预估体积/清 EXIF 安全导出对话框、内嵌 EXIF 检视器。

#### Batch 2.2 — P2 Group ①：开发与数据核心面板
- **Text / Code / Hex**：Hex 8+8 分组、>4GB 动态地址位宽、隐藏行号槽、底部 **Data Inspector**（int8/16/32/64、float、UTF-8）、Go to Offset；后台大文件搜索与流式续搜；Tail 自动暂停/恢复胶囊 + inode 轮转检测 + 日志级别着色；`CodeViewerWidget` 去除破坏性 `\n` 断行、状态栏语法语言切换、`.ini/.cfg/.conf/.properties` 恢复高亮。
- **Markdown**：Preview | Source 分屏联动、`CodeViewerWidget` 源码高亮、Pygments 代码块着色、GFM 任务列表/删除线/YAML Frontmatter 卡片、精确行号大纲同步、导出 HTML/PDF。
- **Data (JSON/YAML/XML/TOML/Plist)**：异步解析 + 懒加载节点、树视图/格式化源码切换、UTF-8 BOM 与多文档 YAML (`safe_load_all`)、`.jsonl`/`.ndjson`、JSONPath/XPath 复制、子树复制、类型着色与匹配计数。
- **SQLite**：只读 SQL 查询控制台（带高亮/计时/取消/历史）、全表后台 `LIKE` 搜索与列头 `ORDER BY` 排序、CSV/JSON/SQL 导出、Cell/BLOB 检视器（大文本/JSON/图片预览/保存 BLOB）、完整 Schema 浏览（字段/索引/触发器/外键）。
- **Archive**：目录树/平铺切换（含文件夹大小聚合）、包内单文件安全预览（带 Zip-Slip 防护）、提取选中/全部、跳转到面板 `vfs://`、加密成员 `🔒` 标记与加密包头密码弹窗。

#### Batch 2.3 — P2 Group ②：媒体、阅读与办公面板
- **ImagePanel**：macOS CoreGraphics (`CGImageSource`) 异步解码 HEIC/RAW/PSD/TIFF、`.svg` 切 `QGraphicsSvgItem` 矢量渲染、多页 TIFF/ICO 翻页、Retina 1:1 与触控板双指缩放、`[5%..3200%]` 边界与缩放保持、动图播放/逐帧步进、停靠式检查器（完整 EXIF sub-IFD + GPS + 直方图 + 取色器）、一键转 F4 图像编辑。
- **MediaPanel & AudioPlayerDialog**：A-B 循环标记、内嵌音轨与字幕轨切换、字幕延迟微调 (`G`/`H`) 与 `.ass`/`.ssa` 样式、真实 FPS 逐帧步进、媒体信息面板；`AudioPlayerDialog` 音频波形/频谱视图、`.lrc`/ID3 歌词、拖放歌单与 `.m3u` 导入导出。
- **PdfPanel**：`QPdfDocument.getSelection()` 鼠标选词复制、`QPdfLinkModel` 链接跳转、原生 `QPrinter` 打印、页面旋转与导出 PNG/文本、Retina 异步 `QThreadPool` 缩略图、高效 DPR 感知暗黑模式、双页封面偏移与末页空白、`pdf_state_*` LRU 上限（100 条）。
- **EpubPanel**：异步懒加载章节、全书跨章搜索与结果定位、Light/Sepia/Dark/跟随系统主题、字体/行距/版心宽度调节、封面与元数据对话框。
- **Office & iWork**：`.pages`/`.numbers`/`.key` 零依赖提取 `QuickLook/Preview.pdf`；`.docx`/`.pptx` 可选 macOS QuickLook 高保真切换；DOCX 异步解析 + 标题大纲 + 合并单元格/脚注/文本框；Spreadsheet 异步加载 + 公式栏/值公式切换 + 冻结首行/首列 + 选区 Sum/Avg/Count/Min/Max + 列排序筛选 + 导出 CSV/JSON/MD + `.xlsm`/`.ods`；Presentation 16:9 单页放映模式 + 幻灯片缩略大纲 + 图表/SmartArt 提取 + `.odp`。

#### Batch 2.4 — P2 Group ③：邮件、Notebook 与字体面板
- **EmailPanel**：异步加载 + 附件懒解码、`email.policy.default`、`Cc`/`Reply-To` 可选复制、HTML / 纯文本 / 原始头三视图、暗黑下"白纸背景"开关、附件芯片化 + 单附件预览 + 批量保存。
- **NotebookPanel**：异步解析、完整 Pygments `HtmlFormatter` 样式、ANSI 彩色 Traceback、区分 `stderr`、解决 `attachments` 与栅格化 SVG、单元大纲、切换代码/输出显隐、导出 `.py`/`.html`。
- **FontPanel**：`.woff2` 可选 `fontTools`/`brotli` 解码、多家族 `.ttc` 与字重切换、可变字体轴滑块（`QFont.setVariableAxis`）与 OpenType 特性开关、真实 Unicode 字形网格（含基准线度量与点选复制）、`NoFontMerging` 缺字校验开关与元数据信息表。

---

## 5. 质量门禁与验证标准（每批强制执行）

1. **多语言（i18n）**：所有新增/修改 UI 文本 100% 包裹 `tr()` / `safe_tr()`，实现完整 `retranslate_ui()`，每批结束执行 `PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs` 并核验地道中文翻译。
2. **自动化测试**：
   - 单元测试与 UI 集成测试：`QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. conda run -n ATBCmder python -m pytest tests/viewer tests/core/test_file_type_detector.py tests/vfs/test_main_window_vfs_view.py -q`
   - 每批补齐真实边界样例测试夹具（`.ts` 源码 vs MPEG-TS、UTF-16 CRLF/BOM、带 EXIF 缩略图的 JPEG、含列表/超链接 DOCX、多文档 YAML、只读目录 WAL SQLite、加密 ZIP、Emoji 多行源码、恶意 HTML Markdown/Email/Notebook）。
3. **静态检查与类型门禁**：
   - `conda run -n ATBCmder ruff check src`
   - `conda run -n ATBCmder python -m scripts.ci.pyright_gate`（确保 `core/file_type_registry.py` 零新增 Pyright 报错）。
4. **交付节奏**：每个 Batch 独立可编译、测试全绿，不跨 Batch 混杂改动。
