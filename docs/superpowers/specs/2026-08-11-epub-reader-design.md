# EPUB Reader Support for ATBCmder F3 Viewer

**Date:** 2026-08-11  
**Branch:** `implement_epub_reader_support`  
**Status:** Approved, pending implementation

---

## Overview

Add first-class EPUB e-book reading support to the ATBCmder Universal Viewer (F3 key).
When the user presses F3 on any `.epub` file, the Universal Viewer opens a dedicated `EpubPanel`
with a two-pane layout: a collapsible Table-of-Contents (TOC) sidebar on the left and a
Chromium-powered content view on the right.

EPUB parsing is handled by **`ebooklib`** (the de-facto Python standard, v0.20+, ~1.8k GitHub
stars, actively maintained).  HTML/CSS/image rendering is handled by **`QWebEngineView`**
(PySide6.QtWebEngineWidgets, Chromium-based).  Both dependencies are **optional** — if either is
absent the viewer gracefully falls back to `TextPanel` with an install hint.

---

## Dependencies

| Dependency | Role | Optional? | Install |
|---|---|---|---|
| `ebooklib` | Parse EPUB structure, TOC, chapters, metadata | Yes | `pip install ebooklib` |
| `PySide6-WebEngine` | Render HTML chapters with full CSS/image/font support | Yes | `pip install PySide6-WebEngine` |

### Build-time opt-in

`pyproject.toml` gains an `epub` optional-dependency group:

```toml
[project.optional-dependencies]
epub = ["ebooklib>=0.20", "PySide6-WebEngine"]
```

The packager (or user) decides whether to include the extra.  The running application detects
availability at import time and behaves accordingly.

---

## Architecture

### New file: `src/atbcmder/ui/universal_viewer/epub_panel.py`

The single new source file.  All EPUB-specific logic lives here to keep the rest of the viewer
untouched.

```
EpubPanel (BaseViewerPanel)
│
├── _EpubModel           — pure-Python EPUB loader (no Qt)
│   ├── load(path)       — opens ZIP, parses OPF/NCX/NAV via ebooklib
│   ├── spine: list[Chapter]  — ordered chapter list
│   ├── toc: list[TocEntry]   — tree for sidebar
│   └── metadata: EpubMeta   — title, author, language, publish_date
│
├── _TocModel (QAbstractItemModel)
│   └── feeds QTreeView in the sidebar
│
└── UI layout
    ├── toolbar_widget   — prev/next, search box, A-/A+, night-mode toggle
    ├── QSplitter
    │   ├── toc_tree (QTreeView, collapsible)
    │   └── web_view (QWebEngineView)
    └── status_bar       — "Author · Publish date · Chapter N/M"
```

### Modified file: `dialog.py` (`_detect_panel`)

Add `EpubPanel` routing:

```python
if ext in EpubPanel.SUPPORTED_EXTENSIONS:
    try:
        import ebooklib  # noqa: F401
        from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
        return EpubPanel(self)
    except ImportError:
        pass
```

### Modified file: `__init__.py`

Export `EpubPanel`.

---

## UI Layout

```
┌─────────────────────────────────────────────────────────────┐
│  工具栏: [◀ 上一章] [▶ 下一章]  [搜索框 🔍]  [A-][A+]  [🌙]  │
├────────────┬────────────────────────────────────────────────┤
│            │                                                │
│ TOC 边栏   │          QWebEngineView                        │
│ (可折叠)   │      (渲染当前章节 HTML)                        │
│            │                                                │
│ ▼ 第一章   │                                                │
│   ▼ 1.1   │                                                │
│     1.1.1 │                                                │
│ ▶ 第二章   │                                                │
│            │                                                │
├────────────┴────────────────────────────────────────────────┤
│ 状态栏: 作者名 · 出版日期 · 第 3/21 章                        │
└─────────────────────────────────────────────────────────────┘
```

- **Splitter default**: TOC 220px, content fills remainder.
- **TOC toggle**: clicking the chapter header area collapses/expands the sidebar.
- **Keyboard**: `Left`/`Right` arrow keys = prev/next chapter when content is not focused.

---

## Data Model

### `EpubMeta` (dataclass)
```python
@dataclass
class EpubMeta:
    title: str
    author: str
    language: str
    publish_date: str    # may be empty
```

### `Chapter` (dataclass)
```python
@dataclass
class Chapter:
    title: str
    href: str            # internal EPUB href (e.g. "OEBPS/chapter1.xhtml")
    content_html: bytes  # raw HTML bytes
    media_type: str      # "application/xhtml+xml" etc.
```

### `TocEntry` (dataclass)
```python
@dataclass
class TocEntry:
    title: str
    href: str            # maps to Chapter.href
    children: list[TocEntry]
    chapter_index: int   # index into spine list for navigation
```

---

## Feature Details

### Chapter Navigation
- Toolbar **◀ / ▶** buttons advance through `spine` list.
- `QTreeView` row activation navigates to the selected chapter.
- `_current_chapter_index: int` tracks position.
- Status bar shows `N / M` chapter count.

### HTML Rendering with Resource Resolution
EPUB files embed images/CSS inside the ZIP.  Resolution strategy:

**`QWebEngineUrlSchemeHandler`** registers a custom `epub://` URL scheme:
- On `requestStarted`, look up the requested path in the ebooklib book's `items`, return bytes.
- `setHtml(html, base_url="epub://book/")` — relative URIs resolve correctly.

This avoids writing the EPUB to a temp directory and works entirely in-memory.

### In-content Search (Ctrl+F)
- `QWebEngineView.findText(query, QWebEnginePage.FindFlags)` — browser-native find-in-page.
- Search bar in toolbar triggers `web_view.findText(text)`.
- Wrap-around via `QWebEnginePage.FindFlag.FindWrapsAroundDocument`.

### Font Size Adjustment (A- / A+)
- Maintain `_font_size_px: int` (default 16, range 10–28, step 2).
- On change, inject JS: `document.body.style.fontSize = '{size}px'`.
- Also adjust via `QWebEngineView.setZoomFactor` as an alternative approach.

### Night Mode / Theme Toggle
- Maintain `_dark_mode: bool`.
- Inject a `<style>` block with dark overrides:
  ```css
  body { background: #1e1e1e !important; color: #d4d4d4 !important; }
  a { color: #9cdcfe !important; }
  ```
- Re-injected on every chapter navigation.

### Reading Progress Memory
- Key: `epub_progress_{sha256(filepath)[:16]}` in Config XML.
- Stores `chapter_index` (int) and `scroll_y` (int, pixels from top via JS).
- On `load()`: restore chapter, then `QWebEngineView.runJavaScript(f"window.scrollTo(0, {y})")`.
- On `closeEvent`: save current chapter index + `window.scrollY` via JS callback.

### Metadata Display
- Bottom status bar: `{author} · {publish_date} · Chapter {n}/{m}`.
- Tooltip on status bar shows full metadata (title, language, ISBN if present).

### Graceful Degradation
- If `ebooklib` or `PySide6-WebEngine` not installed: `_detect_panel` falls through to `TextPanel`.
- `TextPanel` extracts plain text from EPUB chapters (basic ZIP reading, no ebooklib).
- User sees a banner: "Install `ebooklib` and `PySide6-WebEngine` for full EPUB rendering."

---

## Error Handling & Edge Cases

| Scenario | Handling |
|---|---|
| Corrupt / password-protected EPUB | Catch `ebooklib.EpubException`, show error label |
| EPUB with no TOC / nav | Spine-only navigation (no sidebar), no crash |
| Chapter with no readable HTML | Skip chapter, show "Chapter has no text content" |
| Images not in EPUB items | `epub://` handler returns 404 silently; broken-image icon |
| Very large EPUB (>50MB) | Load chapters lazily — only parse content HTML when chapter is activated |
| Progress key collision (different files, same 16-char hash prefix) | Full SHA-256 key used (64 hex chars), not truncated |
| QWebEngine not available at runtime | Catch `ImportError`, fall back to TextPanel |
| `runJavaScript` callback when view destroyed | Guard with `if not self._closed` flag |

---

## Testing Plan

### New test file: `tests/test_epub_panel.py`

Test targets (no GUI needed for model layer):
1. `_EpubModel.load()` — parses fixture `.epub`, correct chapter count and metadata
2. `TocEntry` tree depth matches fixture TOC
3. Progress key generation — deterministic SHA-256
4. Dark-mode CSS injection string is valid CSS (regex check)
5. Font size clamping (< 10 → 10, > 28 → 28)

### Manual Verification
- Open a real EPUB (e.g., a Gutenberg book) with F3, verify:
  - TOC sidebar shows correct chapters
  - Chapter navigation works
  - Images render
  - Search highlights text
  - Progress is remembered across open/close

---

## Files Affected

| File | Change |
|---|---|
| `src/atbcmder/ui/universal_viewer/epub_panel.py` | **[NEW]** Full EpubPanel implementation |
| `src/atbcmder/ui/universal_viewer/dialog.py` | **[MODIFY]** Add EpubPanel routing in `_detect_panel` |
| `src/atbcmder/ui/universal_viewer/__init__.py` | **[MODIFY]** Export `EpubPanel` |
| `pyproject.toml` | **[MODIFY]** Add `[project.optional-dependencies] epub = [...]` |
| `tests/test_epub_panel.py` | **[NEW]** Unit tests for model layer |

---

## Open Questions (Resolved)

| Question | Decision |
|---|---|
| Rendering engine | `QWebEngineView` (full Chromium) |
| Build-time opt-in | Yes — `epub` optional dependency group |
| Implementation scope | Full features in one pass (pdf_panel.py as template) |
| Resource resolution | `QWebEngineUrlSchemeHandler` with custom `epub://` scheme |
