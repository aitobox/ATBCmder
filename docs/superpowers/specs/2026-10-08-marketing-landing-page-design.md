# Design Spec: ATBCmder Marketing One-Page Showcase (Landing Page)

- **Date**: 2026-10-08
- **Status**: Approved by User
- **Target File**: `docs/landing/index.html` (with a root symlink or index entry point)
- **Primary Platform**: macOS 12.0+ (Apple Silicon M1-M4 & Intel x86_64)
- **Primary Store URL**: `https://apps.apple.com/app/atbcmder/id6792398333`

---

## 1. Executive Summary & Goals

### 1.1 Objective
Design and implement a world-class, responsive, standalone single-page marketing landing page (`index.html`) in Chinese for **ATBCmder** — the modern, keyboard-native dual-panel file manager for macOS. The page leverages the 33 newly optimized 1080p screenshots located in `resource/images/screenshots/`, categorizes them into 5 core functional workflows, selects the most visually compelling screenshot as the flagship hero/theme showcase, enhances them with macOS window chrome, contextual hotspot badges, and Chinese marketing copy, and drives user conversions directly to the official Mac App Store.

### 1.2 Target Audience & Value Proposition
- **Audience**: macOS developers, DevOps engineers, power users, designers, and orthodox file manager enthusiasts (Total Commander / Double Commander veterans) seeking maximum keyboard productivity and system control.
- **Value Proposition**: "Two panels. Zero clicks." Stop dragging files across messy Finder windows. Embrace 100% keyboard blindness-level efficiency, instant multi-format preview without heavy apps, universal remote VFS mounting, and deep disk/system cleanup tools.

---

## 2. Visual Style & Design System

### 2.1 Aesthetic Language
- **Style**: **macOS 现代轻盈亮色风** (Modern Light macOS Native Aesthetic).
- **Backgrounds**: Soft cold-white to light-gray gradients (`#F8FAFC` to `#F1F5F9`) with subtle high-tech dot/grid mesh accents (`radial-gradient(circle at 50% 0%, rgba(0, 113, 227, 0.08) 0%, transparent 60%)`).
- **Accent Colors**:
  - Primary Brand / CTA: macOS Classic Tech Blue (`#0071E3` / Hover `#0077ED`)
  - Status Indicators: Emerald Green (`#34C759`), Creative Violet (`#AF52DE`), Warm Amber (`#FF9500`)
- **Typography**: Native macOS system font stack:
  ```css
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  ```
- **Window Framing (macOS Window Chrome)**:
  - Each showcased screenshot is encased in a simulated macOS AppKit window frame:
    - Title bar with authentic Traffic Lights (Close `#FF5F56`, Minimize `#FFBD2E`, Maximize `#27C93F`).
    - Subtle inner border highlights (`border: 1px solid rgba(0, 0, 0, 0.08)`).
    - Apple-grade multi-layer soft diffuse ambient drop shadow (`box-shadow: 0 10px 30px -10px rgba(0,0,0,0.1), 0 30px 60px -15px rgba(0,0,0,0.15)`).

### 2.2 Technical Constraints & Deliverables
- **Zero External Dependencies**: Pure vanilla HTML5, CSS3, and JavaScript. No npm packages, no heavy CSS frameworks, no CDN dependencies that could fail offline.
- **Asset Paths**: Directly references `../../resource/images/screenshots/<filename>` (or relative `resource/images/screenshots/<filename>`), ensuring local file opening (`file://`) works cleanly.
- **Fully Responsive**: Fluid scaling across Mobile, iPad, and 4K Ultra-wide displays, with sticky mobile navigation and swipe/tap friendly galleries.

---

## 3. Page Structure & Component Specifications

```
┌────────────────────────────────────────────────────────────────────────┐
│ Header: Logo + macOS Native Badge + 5 Anchor Nav Items + App Store CTA │
├────────────────────────────────────────────────────────────────────────┤
│ Hero Section:                                                          │
│   Tagline: 支持 Apple Silicon & Intel 双架构 · 极客双面板效率利器      │
│   Main Title: Two panels. Zero clicks. 重新掌控你的 Mac 文件系统       │
│   CTA Group: [ 在 Mac App Store 下载] + [探索 5 大核心工作流 ⬇]       │
│   Flagship Showcase: dual_panel_list_and_thumbnails.png with Badges   │
├────────────────────────────────────────────────────────────────────────┤
│ 5 Functional Workflow Sections (Alternating Left/Right Grid):          │
│   1. 双面板极致操控 (Dual-Panel Command Center)                        │
│   2. 万能即时预览与内置编辑 (Universal Lister & Built-in Editors)      │
│   3. 无界远程与网络虚拟文件系统 (Remote & Cloud VFS)                   │
│   4. 系统级深层效率与空间透视 (Deep System Intelligence)               │
│   5. 闪电全局检索与瞬时书签 (Instant Search & Navigation)              │
│   (Each section has: Title + Copy + Hotspot Badges + Interactive Tabs) │
├────────────────────────────────────────────────────────────────────────┤
│ Geek Specs & Architecture Matrix (4 Cards)                             │
├────────────────────────────────────────────────────────────────────────┤
│ Bottom Conversion Banner (Mac App Store Badge & Official Trust Signs)  │
├────────────────────────────────────────────────────────────────────────┤
│ Footer: Copyright © 2026 ATBCmder + Store Link + GitHub + Docs Link    │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 4. Content Architecture & 5 Functional Themes

### Theme 1: 双面板极致操控 (The Dual-Panel Command Center)
- **定位**: 核心骨干能力。左右独立并驱，彻底告别单窗口拖拽与混乱切换。
- **主标语**: `双列并驱，零次点击。纯键盘盲操重构文件流转速度`
- **详细文案**:
  > 左右双面板保持对等独立，源目录与目标目录一目了然，彻底告别拖拽和反复切换窗口的疲惫。深度继承经典 Commander 灵魂（F3-F10 快捷键）并完美融合 macOS 现代修饰键，支持水平/垂直分屏与穿透平铺。从你按下键盘的那一刻起，手便无需离开主键区。
- 👑 **高光主图**: `dual_panel_list_and_thumbnails.png`
- 🏷️ **悬浮高光标贴 (Badges)**:
  - `[Tab] 焦点双向瞬切`
  - `[Cmd+B] 一秒穿透嵌套子目录`
  - `[Alt+F1/F2] 快速磁盘与卷选择`
- 📸 **画廊子项 Tab 映射**:
  1. `列表与缩略图` (`dual_panel_list_and_thumbnails.png`) - **默认**
  2. `目录树 + 缩略图` (`vertical_split_tree_thumbnails.png`)
  3. `平铺穿透模式` (`branch_view_flat_mode.png`)
  4. `上下水平分屏` (`horizontal_split_thumbnails.png`)
  5. `双独立目录树` (`dual_panel_tree_views.png`)

---

### Theme 2: 万能即时预览与内置编辑 (Universal Lister & Built-in Editors)
- **定位**: 告别笨重启动。无需打开重量级应用程序，按键即刻透视数十种文件格式。
- **主标语**: `告别繁重独立应用。轻敲按键，视网膜大图、文档与音视频跃然屏上`
- **详细文案**:
  > 仅为了看一行配置或确认一张图片，为什么要等待笨重的 IDE 或办公软件启动？轻按空格或 `Cmd+Q`，内置的 100ms 防抖预览引擎瞬间在对侧渲染内容；按 `F3` 呼出独立查看器，更涵盖 PDF、Excel、Markdown、SQLite 到 4K 视频与黑胶音乐播放。内置轻量编辑器甚至支持代码直接修改与图片裁切标注。
- 👑 **高光主图**: `quick_view_image_preview.png`
- 🏷️ **悬浮高光标贴 (Badges)**:
  - `[Cmd+Q / 空格] 100ms 防抖即时预览`
  - `[F3] 30+ 格式原样直读`
  - `[F4] 原生语法高亮编辑`
- 📸 **画廊子项 Tab 映射**:
  1. `快速预览` (`quick_view_image_preview.png`) - **默认**
  2. `PDF 文档` (`pdf_document_viewer.png`)
  3. `Excel 表格` (`excel_spreadsheet_viewer.png`)
  4. `视频播放` (`video_player_viewer.png`)
  5. `音乐播放` (`audio_player.png`)
  6. `Markdown 大纲` (`markdown_viewer_toc.png`)
  7. `EPUB 电子书` (`epub_ebook_reader.png`)
  8. `SQLite 数据库` (`sqlite_database_viewer.png`)
  9. `图片标注编辑` (`image_editor.png`)
  10. `代码文本编辑` (`text_file_editor.png`)

---

### Theme 3: 无界远程与网络虚拟文件系统 (Remote & Cloud VFS)
- **定位**: 协议整合。SFTP、SMB、FTP、WebDAV、云盘全协议同构，本地与云端无缝对接。
- **主标语**: `本地、NAS 与云服务器融于一处。如同访问本地磁盘般丝滑`
- **详细文案**:
  > 不再需要在终端敲冗长的 scp/rsync 命令，也不必为挂载网络共享安装第三方客户端。内置完整的网络协议引擎，原生支持 SFTP、SMB/CIFS、FTP/FTPS、WebDAV 及 Google Drive。保存连接配置后一键挂载到标签页，直接在双面板间跨网络拖拉复制与安全同步。
- 👑 **高光主图**: `manage_network_connections.png`
- 🏷️ **悬浮高光标贴 (Badges)**:
  - `SSH 密钥 / 密码安全接入`
  - `局域网 SMB 自动发现`
  - `多线程断点续传队列`
- 📸 **画廊子项 Tab 映射**:
  1. `连接管理器` (`manage_network_connections.png`) - **默认**
  2. `Samba 远程共享实机` (`chinese_ui_samba_remote_share.png`)

---

### Theme 4: 系统级深层效率与空间透视 (Deep System Intelligence)
- **定位**: Mac 维护武器库。磁盘空间分析、应用彻底卸载、目录双向同步。
- **主标语**: `洞悉每一吉字节。全盘空间全景透视、应用深度清理与精准同步`
- **详细文案**:
  > ATBCmder 不仅是文件管理器，更是一套集成的 Mac 维护武器库。华丽的磁盘空间分析器以扇区和彩色柱状图直观暴露隐藏的大文件；自带的应用卸载器可智能连带清除缓存与配置文件；强大的目录同步工具支持双向与镜像同步，备份迁移安全可控。
- 👑 **高光主图**: `disk_usage_analyzer.png`
- 🏷️ **悬浮高光标贴 (Badges)**:
  - `毫秒级全盘大文件透视`
  - `残留配置与缓存连根拔起`
  - `CRC32 / MD5 字节级一致性校验`
- 📸 **画廊子项 Tab 映射**:
  1. `磁盘空间分析` (`disk_usage_analyzer.png`) - **默认**
  2. `应用深度卸载` (`app_uninstaller.png`)
  3. `系统垃圾清理` (`system_cleaner.png`)
  4. `目录双向同步` (`synchronize_directories.png`)
  5. `系统硬件监视` (`system_resource_monitor.png`)

---

### Theme 5: 闪电全局检索与瞬时书签 (Instant Search & Navigation)
- **定位**: 毫秒定位。底层驱动 Spotlight 与 mdfind 引擎，支持“Feed to Listbox”批量处理。
- **主标语**: `千万级文件毫秒直达。指尖未离键盘，直奔思维目的地`
- **详细文案**:
  > 告别漫无目的的逐层翻找。底层紧密连接 macOS 原生 Spotlight / mdfind 核心，提供多维度复合搜索（正则表达式、时间、大小、类型）。最强大的“输出至面板列表（Feed to Listbox）”功能可将分散在系统各处的搜索结果汇总为虚拟面板集中处理；配合常用书签快捷键与历史记录，文件流转无缝切换。
- 👑 **高光主图**: `find_files_advanced_search.png`
- 🏷️ **悬浮高光标贴 (Badges)**:
  - `[Cmd+F] 多条件秒级匹配`
  - `[Ctrl+D] 常用目录弹出书签`
  - `搜索结果直接投送至列表箱操作`
- 📸 **画廊子项 Tab 映射**:
  1. `多条件复合搜索` (`find_files_advanced_search.png`) - **默认**
  2. `常用目录书签` (`directory_hotlist_bookmarks.png`)
  3. `历史足迹回溯` (`directory_history_dropdown.png`)
  4. `目录容量计算` (`calculate_directory_sizes.png`)

---

## 5. 交互系统与动效设计

1. **子功能 Tab 切换机制 (Tab Gallery Switcher)**:
   - 每个功能板块的胶囊 Tab 点击时，主图容器触发平滑的 `opacity` 过渡动画（200ms）。
   - 动态更新当前大图的 `src`，并切换对应图片专属的悬浮高光标贴组。
   - 所有图片在 DOM 加载时采用预加载（Preload）策略，杜绝点击切换时的白屏与等待。

2. **全屏 Lightbox 视网膜检视器**:
   - 网页内任意一张截图支持点击查看原图，弹出居中弹窗，背景为高斯模糊遮罩（`backdrop-filter: blur(24px)`）。
   - 提供清晰的右上角关闭按钮，并支持快捷键 `Esc` 退出。

3. **导航栏视口滚动监听 (Scrollspy Navigation)**:
   - 使用原生 `IntersectionObserver` 实时监听页面滚动位置，顶栏对应的 5 大锚点高亮状态无缝跟随。

---

## 6. 转化与信任背书 (Mac App Store Conversion)

- **官方下载链接**: `https://apps.apple.com/app/atbcmder/id6792398333`
- **Apple Store 官方按钮样式**:
  - 黑色圆角胶囊设计（`#111827` 渐变至 `#1F2937`，悬浮微光边框），内置经典的 Apple 官方矢量图标与文字：
    ```
     Download on the
      Mac App Store
    ```
- **官方信任勋章 (Security Badges)**:
  - ` Apple 官方公证 & App Sandbox 安全沙盒隔离`
  - `⚡ 专为 Apple Silicon (M1-M4) 及 Intel (x86_64) 双架构深度优化`
  - `🛡️ 零隐私窃取 · 纯本地极速计算`

---

## 7. 验证与验收准则 (Verification Criteria)

1. **页面表现**:
   - 在 macOS Safari、Chrome、Edge、Firefox 均能完美自适应渲染。
   - 任何宽度在 375px 至 3840px 之间均无横向滚动条或布局错乱。
2. **素材加载**:
   - 全部 33 张图片资源相对路径正确无损，点击所有 Tab 均能精准切换对应截图，无 404 错误。
3. **交互顺畅**:
   - Tab 切换无闪烁，Lightbox 模态弹窗点击遮罩或按 `Esc` 均能顺畅关闭。
4. **跳转准确**:
   - 所有「Mac App Store」点击均准确导向 `https://apps.apple.com/app/atbcmder/id6792398333`。
