# ATBCmder Marketing Landing Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a modern, responsive, high-converting one-page marketing landing page in Chinese (`docs/landing/index.html`) for ATBCmder, categorizing 33 screenshots into 5 core workflow themes with macOS window framing, interactive tab galleries, hotspot badges, and direct conversion to the Mac App Store.

**Architecture:** A self-contained, dependency-free HTML5/CSS3/JavaScript single page structured with a sticky glassmorphic navigation header, a high-impact Hero showcase, 5 alternating functional workflow sections with tabbed screenshot switchers, a 4-pillar technical specification matrix, and official Mac App Store conversion CTAs. An automated pytest test suite (`tests/test_landing_page.py`) validates HTML integrity, screenshot file paths, store URLs, and copywriting assertions.

**Tech Stack:** HTML5, CSS3 (Custom Properties, Flexbox, CSS Grid, Glassmorphism), Vanilla JavaScript (IntersectionObserver, DOM event delegation), Python/pytest with BeautifulSoup4 for regression validation.

**Spec:** [`docs/superpowers/specs/2026-10-08-marketing-landing-page-design.md`](file:///Users/brainzhang/work/aitobox/ATBCmder/docs/superpowers/specs/2026-10-08-marketing-landing-page-design.md)

## Global Constraints

- **Primary Target File**: `docs/landing/index.html` (with a root-level convenience redirect/entry `landing_page.html`).
- **Store URL**: Must link exclusively to `https://apps.apple.com/app/atbcmder/id6792398333`.
- **Architecture Copy**: Must explicitly state native support for both Apple Silicon (M1-M4) and Intel (x86_64).
- **Screenshot Coverage**: Must organize and showcase all 33 screenshots from `resource/images/screenshots/` without broken image paths.
- **Language**: Chinese (Simplified) marketing copy focused on productivity and orthodox commander workflows.
- **Dependencies**: 100% standalone and offline-capable without external CDNs or remote font/library dependencies.

## Review Focus

- Broken image paths when opened via local file protocol (`file://`): Relative paths must resolve correctly from `docs/landing/index.html` to `../../resource/images/screenshots/`.
- Mobile layout overflow: All 1920x1080 screenshot frames must fluidly downscale with `max-width: 100%; height: auto` without causing horizontal page scrolling on narrow viewports (375px+).
- Tab state desynchronization: Switching tabs within a theme section must update the visible image, alt text, active tab pill styling, and associated hotspot badges simultaneously.
- Lightbox accessibility and trap: Opening the full-screen lightbox must disable background body scrolling and close reliably on backdrop click, close button click, or `Escape` keypress.
- Store button clarity: All download buttons must clearly indicate the Mac App Store platform rather than direct DMG download links.

---

### Task 1: Test Suite Scaffolding & Assertion Suite

**Files:**
- Create: `tests/test_landing_page.py`

**Interfaces:**
- Produces: `test_landing_page_html_exists`, `test_landing_page_all_screenshots_referenced`, `test_landing_page_app_store_url`, `test_landing_page_architecture_copy`, `test_landing_page_five_themes_exist`

- [ ] **Step 1: Write the failing tests in `tests/test_landing_page.py`**

```python
import os
import re
from bs4 import BeautifulSoup
import pytest

LANDING_HTML_PATH = "docs/landing/index.html"
SCREENSHOTS_DIR = "resource/images/screenshots"

def test_landing_page_html_exists():
    assert os.path.isfile(LANDING_HTML_PATH), f"{LANDING_HTML_PATH} does not exist"

def test_landing_page_app_store_url():
    with open(LANDING_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    assert "https://apps.apple.com/app/atbcmder/id6792398333" in html

def test_landing_page_architecture_copy():
    with open(LANDING_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    assert "Apple Silicon" in html
    assert "Intel" in html

def test_landing_page_five_themes_exist():
    with open(LANDING_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    soup = BeautifulSoup(html, "html.parser")
    for theme_id in ["dual-panel", "universal-preview", "remote-vfs", "system-tools", "instant-search"]:
        assert soup.find(id=theme_id) is not None, f"Theme section #{theme_id} missing"

def test_landing_page_all_screenshots_referenced():
    with open(LANDING_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    screenshot_files = [f for f in os.listdir(SCREENSHOTS_DIR) if f.endswith(".png")]
    assert len(screenshot_files) == 33
    for img_file in screenshot_files:
        assert img_file in html, f"Screenshot {img_file} is not referenced in landing page"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_page.py -v`
Expected: FAIL with "docs/landing/index.html does not exist"

- [ ] **Step 3: Create initial directory structure**

Create `docs/landing/` directory.

- [ ] **Step 4: Commit**

```bash
git add tests/test_landing_page.py
git commit -m "test: add landing page assertion test suite"
```

---

### Task 2: Core HTML Skeleton, Design System CSS & macOS Window Chrome

**Files:**
- Create: `docs/landing/index.html`

**Interfaces:**
- Consumes: Design system specifications from `docs/superpowers/specs/2026-10-08-marketing-landing-page-design.md`
- Produces: CSS design system variables, reset, typography, macOS window chrome wrapper, badge styles, button styles

- [ ] **Step 1: Write foundational HTML & CSS in `docs/landing/index.html`**
  - Set `<meta name="viewport" content="width=device-width, initial-scale=1.0">`, `<title>ATBCmder — Two panels. Zero clicks. 专为 macOS 打造的高能双面板文件指挥中心</title>`.
  - Add CSS Custom Properties:
    - `--bg-base: #f8fafc;`, `--bg-surface: rgba(255, 255, 255, 0.85);`, `--text-primary: #0f172a;`, `--text-secondary: #475569;`, `--accent-blue: #0071e3;`, `--accent-blue-hover: #0077ed;`
  - Style `.mac-window`: Traffic lights (`.traffic-light.red`, `.traffic-light.yellow`, `.traffic-light.green`), title bar with centered title, window drop shadows.
  - Style `.badge-hotspot`: Floating translucent blur pills with glowing micro-dots.
  - Style `.btn-app-store`: High-polish dark pill button with official  Apple logo SVG and "Download on the Mac App Store" typography.

- [ ] **Step 2: Verify HTML base structure passes syntax check**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_page.py::test_landing_page_html_exists -v`
Expected: PASS

- [ ] **Step 3: Commit**

```bash
git add docs/landing/index.html
git commit -m "feat(landing): scaffold html document and macos design system css"
```

---

### Task 3: Sticky Navigation Header, Hero Showcase & Conversion CTAs

**Files:**
- Modify: `docs/landing/index.html`

**Interfaces:**
- Consumes: Header and Hero specifications from spec Section 3 & 4
- Produces: Sticky glass navbar, Hero headline, Apple Silicon & Intel dual-architecture badges, Mac App Store CTA, Hero showcase window with `dual_panel_list_and_thumbnails.png`

- [ ] **Step 1: Implement Header component**
  - Brand Logo + `ATBCmder` title + `v1.0 macOS Native` pill.
  - Navigation anchors: `#dual-panel`, `#universal-preview`, `#remote-vfs`, `#system-tools`, `#instant-search`.
  - Right action button: Mac App Store link (`https://apps.apple.com/app/atbcmder/id6792398333`).

- [ ] **Step 2: Implement Hero Section**
  - Pill banner: `🚀 专为 macOS 深度打造 · 原生支持 Apple Silicon (M1-M4) & Intel (x86_64) 双架构 · 极客双面板效率利器`.
  - H1: `Two panels. Zero clicks.`
  - Subtitle: `重新掌控你的 Mac 文件系统`.
  - Copy: "告别传统访达的窗口散乱与无休止的鼠标拖拽。融合经典 Commander 全键盘盲操精髓与现代 macOS 视网膜设计，将数万文件调度、格式直读与跨云端数据协同，凝聚于指尖方寸。"
  - CTA Group:
    - Primary: `在 Mac App Store 下载` (links to `https://apps.apple.com/app/atbcmder/id6792398333`).
    - Secondary: `探索 5 大核心工作流 ↓` (smooth scrolls to `#dual-panel`).
  - Hero Window Showcase:
    - macOS window frame containing `../../resource/images/screenshots/dual_panel_list_and_thumbnails.png`.
    - 3 floating hotspot badges:
      - `⚡ 100% 全键盘驱动 · 手不离键盘`
      - `📁 30+ 格式毫秒免开预览`
      - `🌐 NAS / 远程服务器零延迟直连`

- [ ] **Step 3: Run targeted tests**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_page.py::test_landing_page_app_store_url tests/test_landing_page.py::test_landing_page_architecture_copy -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add docs/landing/index.html
git commit -m "feat(landing): implement sticky header, hero showcase, and app store cta"
```

---

### Task 4: Five Functional Theme Sections with Copywriting & Tab Galleries

**Files:**
- Modify: `docs/landing/index.html`

**Interfaces:**
- Consumes: Thematic mappings and Chinese copy for all 33 screenshots from spec Section 4
- Produces: 5 alternating sections (`#dual-panel`, `#universal-preview`, `#remote-vfs`, `#system-tools`, `#instant-search`), each with heading, marketing narrative, hotspots, and tab buttons mapping to all 33 screenshots

- [ ] **Step 1: Implement Theme 1 (`#dual-panel`)**
  - Heading: `双列并驱，零次点击。纯键盘盲操重构文件流转速度`
  - Hotspots: `[Tab] 焦点双向瞬切`, `[Cmd+B] 一秒穿透嵌套子目录`, `[Alt+F1/F2] 快速磁盘与卷选择`
  - Tabs:
    - `列表与缩略图` (`dual_panel_list_and_thumbnails.png`) [default]
    - `目录树 + 缩略图` (`vertical_split_tree_thumbnails.png`)
    - `平铺穿透模式` (`branch_view_flat_mode.png`)
    - `上下水平分屏` (`horizontal_split_thumbnails.png`)
    - `双独立目录树` (`dual_panel_tree_views.png`)

- [ ] **Step 2: Implement Theme 2 (`#universal-preview`)**
  - Heading: `告别繁重独立应用。轻敲按键，视网膜大图、文档与音视频跃然屏上`
  - Hotspots: `[Cmd+Q / 空格] 100ms 防抖即时预览`, `[F3] 30+ 格式原样直读`, `[F4] 原生语法高亮编辑`
  - Tabs (10 items):
    - `快速预览` (`quick_view_image_preview.png`) [default]
    - `PDF 文档` (`pdf_document_viewer.png`)
    - `Excel 表格` (`excel_spreadsheet_viewer.png`)
    - `视频播放` (`video_player_viewer.png`)
    - `音乐播放` (`audio_player.png`)
    - `Markdown 大纲` (`markdown_viewer_toc.png`)
    - `EPUB 电子书` (`epub_ebook_reader.png`)
    - `SQLite 数据库` (`sqlite_database_viewer.png`)
    - `图片标注编辑` (`image_editor.png`)
    - `代码文本编辑` (`text_file_editor.png`)

- [ ] **Step 3: Implement Theme 3 (`#remote-vfs`)**
  - Heading: `本地、NAS 与云服务器融于一处。如同访问本地磁盘般丝滑`
  - Hotspots: `SSH 密钥 / 密码安全接入`, `局域网 SMB 自动发现`, `多线程断点续传队列`
  - Tabs:
    - `连接管理器` (`manage_network_connections.png`) [default]
    - `Samba 远程共享实机` (`chinese_ui_samba_remote_share.png`)

- [ ] **Step 4: Implement Theme 4 (`#system-tools`)**
  - Heading: `洞悉每一吉字节。全盘空间全景透视、应用深度清理与精准同步`
  - Hotspots: `毫秒级全盘大文件透视`, `残留配置与缓存连根拔起`, `CRC32 / MD5 字节级一致性校验`
  - Tabs:
    - `磁盘空间分析` (`disk_usage_analyzer.png`) [default]
    - `应用深度卸载` (`app_uninstaller.png`)
    - `系统垃圾清理` (`system_cleaner.png`)
    - `目录双向同步` (`synchronize_directories.png`)
    - `系统硬件监视` (`system_resource_monitor.png`)

- [ ] **Step 5: Implement Theme 5 (`#instant-search`)**
  - Heading: `千万级文件毫秒直达。指尖未离键盘，直奔思维目的地`
  - Hotspots: `[Cmd+F] 多条件秒级匹配`, `[Ctrl+D] 常用目录弹出书签`, `搜索结果直接投送至列表箱操作`
  - Tabs:
    - `多条件复合搜索` (`find_files_advanced_search.png`) [default]
    - `常用目录书签` (`directory_hotlist_bookmarks.png`)
    - `历史足迹回溯` (`directory_history_dropdown.png`)
    - `目录容量计算` (`calculate_directory_sizes.png`)

- [ ] **Step 6: Run tests to verify all 5 themes and all 33 screenshots are referenced**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_page.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add docs/landing/index.html
git commit -m "feat(landing): implement five functional theme sections and 33 screenshot galleries"
```

---

### Task 5: Vanilla JavaScript Interactions: Tab Switching, Lightbox Modal & Scrollspy

**Files:**
- Modify: `docs/landing/index.html`

**Interfaces:**
- Consumes: Tab markup and image DOM elements
- Produces: `initTabSwitchers()`, `initLightbox()`, `initScrollSpy()`

- [ ] **Step 1: Implement Tab Gallery Switcher script**
  - Add event listeners for `.pill-tab`: On click, update active tab class, cross-fade container image `src` and `alt`, update associated hotspot tags smoothly.
  - Preload images on initial page load to eliminate image-switching flash.

- [ ] **Step 2: Implement Lightbox Modal script**
  - Add modal overlay `.lightbox-modal` with backdrop blur, full-res image display, caption, close button.
  - Click on any showcased screenshot opens Lightbox.
  - Pressing `Escape` or clicking backdrop closes Lightbox. Prevent background page scrolling while modal is open.

- [ ] **Step 3: Implement Scrollspy Navigation script**
  - Use `IntersectionObserver` observing all 5 theme sections.
  - Dynamically highlight the corresponding header nav link as user scrolls.

- [ ] **Step 4: Commit**

```bash
git add docs/landing/index.html
git commit -m "feat(landing): add tab switcher, full-res lightbox, and scrollspy navigation scripts"
```

---

### Task 6: Technical Specifications Matrix, Conversion Footer & Root Entry Point

**Files:**
- Modify: `docs/landing/index.html`
- Create: `landing_page.html` (convenience root entry point)

**Interfaces:**
- Consumes: Spec Section 3 & 6 specifications
- Produces: 4-pillar specs matrix, bottom Mac App Store conversion banner, Footer, root redirect/entry file

- [ ] **Step 1: Implement Specifications Matrix**
  - 4 cards:
    1. `双架构原生支持`: Apple Silicon (M1-M4) 与 Intel x86_64 全面原生优化。
    2. `系统兼容要求`: macOS 12.0 (Monterey) 至 macOS 15+ (Sequoia)。
    3. `官方安全保障`: 专享 Mac App Store 沙盒隔离、恶意代码公证与自动静默升级。
    4. `双矩阵键盘流`: 经典 Total Commander (F3-F10) 与原生 macOS (Cmd/Opt) 键位无缝切换。

- [ ] **Step 2: Implement Bottom Conversion Banner & Footer**
  - Large call-to-action banner: `准备好升级你的 Mac 文件管理体验了吗？`
  - Mac App Store download button with direct link `https://apps.apple.com/app/atbcmder/id6792398333`.
  - Footer with copyright, GitHub repo link, and local User Guide link (`../guide/en/index.md`).

- [ ] **Step 3: Create root entry point `landing_page.html`**
  - Provide root-level convenience redirect/iframe or direct link to `docs/landing/index.html`.

- [ ] **Step 4: Run full test suite and verify all tests pass**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_page.py -v`
Expected: 5 passed

- [ ] **Step 5: Run full project test regression**

Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_landing_page.py tests/test_fs_model.py -v`
Expected: All pass

- [ ] **Step 6: Commit**

```bash
git add docs/landing/index.html landing_page.html
git commit -m "feat(landing): complete specs matrix, conversion footer, and root entry point"
```
