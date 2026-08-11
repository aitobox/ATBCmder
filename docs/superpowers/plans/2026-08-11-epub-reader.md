# EPUB Reader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a first-class EPUB viewer panel (EpubPanel) in the Universal Viewer with TOC sidebar, Chromium-based rendering, and basic controls.

**Architecture:** A new `EpubPanel` that parses the EPUB using `ebooklib` and renders it using `QWebEngineView`. A custom `QWebEngineUrlSchemeHandler` (`epub://`) serves internal resources like images and CSS from memory. Navigation, zooming, and dark mode are implemented via UI controls and JavaScript injection.

**Tech Stack:** PySide6, PySide6-WebEngine, ebooklib

## Global Constraints

- Must gracefully fall back to `TextPanel` if `ebooklib` or `PySide6-WebEngine` are missing.
- No direct reading of EPUB ZIP internals unless via `ebooklib`.
- Config read/write must use `atbcmder.core.config.Config`.
- Translations must use `atbcmder.core.i18n.tr`.
- All methods must be type-annotated.

---

### Task 1: Update Build Dependencies

**Files:**
- Modify: `pyproject.toml`

**Interfaces:**
- Consumes: N/A
- Produces: Build-time support for the `epub` optional dependency group.

- [ ] **Step 1: Write minimal implementation**

Update `pyproject.toml` to add the `epub` optional dependency.

```toml
[project.optional-dependencies]
epub = ["ebooklib>=0.20", "PySide6-WebEngine"]
```

- [ ] **Step 2: Commit**

```bash
git add pyproject.toml
git commit -m "build: add epub optional dependency group"
```

---

### Task 2: Create Data Model and Resource Handler

**Files:**
- Create: `src/atbcmder/ui/universal_viewer/epub_panel.py`
- Create: `tests/test_epub_panel.py`

**Interfaces:**
- Consumes: `ebooklib`
- Produces: `EpubMeta`, `Chapter`, `TocEntry` dataclasses, `_EpubModel` class for loading EPUBs, and `EpubUrlSchemeHandler` for serving resources.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_epub_panel.py
import pytest
from unittest.mock import MagicMock, patch
import sys

# Mock ebooklib and QtWebEngineWidgets if not installed
sys.modules['ebooklib'] = MagicMock()
sys.modules['ebooklib.epub'] = MagicMock()
sys.modules['PySide6.QtWebEngineWidgets'] = MagicMock()
sys.modules['PySide6.QtWebEngineCore'] = MagicMock()

from atbcmder.ui.universal_viewer.epub_panel import _EpubModel, EpubMeta, Chapter, TocEntry

def test_epub_model_structure():
    assert hasattr(EpubMeta, "title")
    assert hasattr(Chapter, "href")
    assert hasattr(TocEntry, "children")
    
    model = _EpubModel()
    assert hasattr(model, "load")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=src pytest tests/test_epub_panel.py -v`
Expected: FAIL with "ModuleNotFoundError" or "ImportError"

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/ui/universal_viewer/epub_panel.py
from __future__ import annotations
import os
import hashlib
from dataclasses import dataclass, field
from PySide6.QtCore import Qt, QUrl, QBuffer, QIODevice, QByteArray
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeView, 
    QPushButton, QLineEdit, QLabel, QMessageBox
)
from PySide6.QtGui import QStandardItemModel, QStandardItem
from .base_panel import BaseViewerPanel
from atbcmder.core.i18n import tr
from atbcmder.core.config import Config

try:
    import ebooklib
    from ebooklib import epub
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEngineUrlSchemeHandler, QWebEngineUrlRequestJob, QWebEngineProfile
    EBOOK_AVAILABLE = True
except ImportError:
    EBOOK_AVAILABLE = False


@dataclass
class EpubMeta:
    title: str = ""
    author: str = ""
    language: str = ""
    publish_date: str = ""

@dataclass
class Chapter:
    title: str
    href: str
    content_html: bytes
    media_type: str

@dataclass
class TocEntry:
    title: str
    href: str
    children: list[TocEntry] = field(default_factory=list)
    chapter_index: int = -1

class _EpubModel:
    def __init__(self):
        self.metadata = EpubMeta()
        self.spine: list[Chapter] = []
        self.toc: list[TocEntry] = []
        self.book = None
        self._href_to_index: dict[str, int] = {}

    def load(self, filepath: str) -> None:
        if not EBOOK_AVAILABLE:
            raise RuntimeError("ebooklib not available")
        
        self.book = epub.read_epub(filepath)
        
        # Parse metadata
        titles = self.book.get_metadata('DC', 'title')
        self.metadata.title = titles[0][0] if titles else os.path.basename(filepath)
        
        creators = self.book.get_metadata('DC', 'creator')
        self.metadata.author = creators[0][0] if creators else tr("Unknown Author")
        
        langs = self.book.get_metadata('DC', 'language')
        self.metadata.language = langs[0][0] if langs else ""
        
        dates = self.book.get_metadata('DC', 'date')
        self.metadata.publish_date = dates[0][0] if dates else ""

        # Parse spine
        self.spine = []
        self._href_to_index = {}
        for item_id, linear in self.book.spine:
            if not linear: # linear can be 'yes'/'no' or boolean depending on epub version, usually we want linear ones
                continue
            item = self.book.get_item_with_id(item_id)
            if item:
                chapter = Chapter(
                    title=item.title or "",
                    href=item.file_name,
                    content_html=item.get_content(),
                    media_type=item.media_type
                )
                self.spine.append(chapter)
                self._href_to_index[item.file_name] = len(self.spine) - 1

        # Parse TOC
        self.toc = self._build_toc(self.book.toc)

    def _build_toc(self, toc_items) -> list[TocEntry]:
        result = []
        for item in toc_items:
            if isinstance(item, tuple) and len(item) == 2:
                # (Section, nested_items)
                section, nested = item
                href = section.href if hasattr(section, 'href') else ""
                title = section.title if hasattr(section, 'title') else ""
                entry = TocEntry(title=title, href=href, chapter_index=self._get_index(href))
                entry.children = self._build_toc(nested)
                result.append(entry)
            elif hasattr(item, 'href'):
                # Link
                entry = TocEntry(title=item.title, href=item.href, chapter_index=self._get_index(item.href))
                result.append(entry)
        return result

    def _get_index(self, href: str) -> int:
        # href might have anchors, e.g., "part1.xhtml#chap1"
        base_href = href.split('#')[0] if href else ""
        return self._href_to_index.get(base_href, -1)


if EBOOK_AVAILABLE:
    class EpubUrlSchemeHandler(QWebEngineUrlSchemeHandler):
        def __init__(self, book, parent=None):
            super().__init__(parent)
            self.book = book

        def requestStarted(self, job: QWebEngineUrlRequestJob):
            url = job.requestUrl()
            path = url.path()
            if path.startswith("/"):
                path = path[1:] # Remove leading slash
                
            item = self.book.get_item_with_href(path)
            if item:
                buf = QBuffer(job)
                buf.setData(QByteArray(item.get_content()))
                buf.open(QIODevice.OpenModeFlag.ReadOnly)
                job.reply(item.media_type.encode('utf-8'), buf)
            else:
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src pytest tests/test_epub_panel.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/epub_panel.py tests/test_epub_panel.py
git commit -m "feat(viewer): add epub data model and resource scheme handler"
```

---

### Task 3: Implement EpubPanel UI and Basic Navigation

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/epub_panel.py:150-155` (approx end of file)
- Modify: `tests/test_epub_panel.py`

**Interfaces:**
- Consumes: `_EpubModel`, `EpubUrlSchemeHandler`
- Produces: `EpubPanel` inheriting from `BaseViewerPanel`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_epub_panel.py (append)
from atbcmder.ui.universal_viewer.epub_panel import EpubPanel

def test_epub_panel_instantiation():
    assert EpubPanel.SUPPORTED_EXTENSIONS == frozenset({".epub"})
    # Only test instantiation if mock is successful/returns a QWidget stub, but we can just check class attrs
    assert ".epub" in EpubPanel.SUPPORTED_EXTENSIONS
```

- [ ] **Step 2: Run test to verify it fails/passes (testing class attributes)**

Run: `PYTHONPATH=src pytest tests/test_epub_panel.py -v`
Expected: FAIL (EpubPanel not defined yet)

- [ ] **Step 3: Write minimal implementation**

```python
# src/atbcmder/ui/universal_viewer/epub_panel.py (append)
class EpubPanel(BaseViewerPanel):
    SUPPORTED_EXTENSIONS = frozenset({".epub"})
    REQUIRED_PACKAGES = ["ebooklib", "PySide6-WebEngine"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        
        self.model = _EpubModel()
        self._current_chapter_index = 0
        self._dark_mode = False
        self._font_size_px = 16
        
        if not EBOOK_AVAILABLE:
            self.layout.addWidget(QLabel(tr("ebooklib or PySide6-WebEngine not available. Please install them for EPUB support.")))
            return

        # Toolbar
        self.toolbar_widget = QWidget(self)
        self.toolbar_layout = QHBoxLayout(self.toolbar_widget)
        self.toolbar_layout.setContentsMargins(5, 5, 5, 5)
        
        self.prev_btn = QPushButton("◀")
        self.prev_btn.clicked.connect(self._nav_prev)
        self.next_btn = QPushButton("▶")
        self.next_btn.clicked.connect(self._nav_next)
        
        self.zoom_out_btn = QPushButton("A-")
        self.zoom_out_btn.clicked.connect(lambda: self._adjust_font(-2))
        self.zoom_in_btn = QPushButton("A+")
        self.zoom_in_btn.clicked.connect(lambda: self._adjust_font(2))
        
        self.theme_btn = QPushButton("🌙")
        self.theme_btn.setCheckable(True)
        self.theme_btn.clicked.connect(self._toggle_theme)
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("Search..."))
        self.search_input.returnPressed.connect(self._find_next)
        
        self.toolbar_layout.addWidget(self.prev_btn)
        self.toolbar_layout.addWidget(self.next_btn)
        self.toolbar_layout.addSpacing(10)
        self.toolbar_layout.addWidget(self.zoom_out_btn)
        self.toolbar_layout.addWidget(self.zoom_in_btn)
        self.toolbar_layout.addWidget(self.theme_btn)
        self.toolbar_layout.addStretch()
        self.toolbar_layout.addWidget(self.search_input)
        
        self.layout.addWidget(self.toolbar_widget)

        # Splitter for TOC and Content
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        
        self.toc_view = QTreeView(self.splitter)
        self.toc_view.setHeaderHidden(True)
        self.toc_view.setEditTriggers(QTreeView.EditTrigger.NoEditTriggers)
        self.toc_model = QStandardItemModel()
        self.toc_view.setModel(self.toc_model)
        self.toc_view.activated.connect(self._toc_activated)
        
        self.web_view = QWebEngineView(self.splitter)
        
        self.splitter.addWidget(self.toc_view)
        self.splitter.addWidget(self.web_view)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        
        self.layout.addWidget(self.splitter, stretch=1)
        
        # Status Bar
        self.status_lbl = QLabel()
        self.status_lbl.setContentsMargins(5, 2, 5, 2)
        self.layout.addWidget(self.status_lbl)

    def load(self, filepath: str) -> None:
        self._is_loaded = True
        self.filepath = filepath
        if not EBOOK_AVAILABLE:
            return
            
        try:
            self.model.load(filepath)
        except Exception as e:
            QMessageBox.critical(self, tr("Error"), tr("Failed to load EPUB:\n%s") % str(e))
            return

        # Setup custom scheme
        self.profile = QWebEngineProfile(self)
        self.scheme_handler = EpubUrlSchemeHandler(self.model.book, self)
        self.profile.installUrlSchemeHandler(b"epub", self.scheme_handler)
        self.web_view.page().setProfile(self.profile)
        self.web_view.loadFinished.connect(self._apply_styles)

        self._populate_toc(self.model.toc, self.toc_model.invisibleRootItem())
        
        self._current_chapter_index = 0
        self._restore_progress()
        self._load_chapter(self._current_chapter_index)
        self._update_status()

    def _populate_toc(self, entries: list[TocEntry], parent_item: QStandardItem):
        for entry in entries:
            item = QStandardItem(entry.title)
            item.setData(entry.chapter_index, Qt.ItemDataRole.UserRole)
            parent_item.appendRow(item)
            if entry.children:
                self._populate_toc(entry.children, item)

    def _toc_activated(self, index):
        item = self.toc_model.itemFromIndex(index)
        chap_idx = item.data(Qt.ItemDataRole.UserRole)
        if chap_idx >= 0:
            self._load_chapter(chap_idx)

    def _nav_prev(self):
        if self._current_chapter_index > 0:
            self._load_chapter(self._current_chapter_index - 1)

    def _nav_next(self):
        if self._current_chapter_index < len(self.model.spine) - 1:
            self._load_chapter(self._current_chapter_index + 1)

    def _load_chapter(self, index: int, scroll_y: int = 0):
        if not (0 <= index < len(self.model.spine)):
            return
        self._current_chapter_index = index
        chapter = self.model.spine[index]
        self._pending_scroll_y = scroll_y
        
        # Load via custom scheme
        self.web_view.setUrl(QUrl(f"epub://book/{chapter.href}"))
        self._update_status()

    def _apply_styles(self, ok: bool):
        if not ok:
            return
        
        # Apply font size
        js = f"document.body.style.fontSize = '{self._font_size_px}px';"
        
        # Apply dark mode if needed
        if self._dark_mode:
            js += """
            var style = document.createElement('style');
            style.innerHTML = 'body { background-color: #1e1e1e !important; color: #d4d4d4 !important; } a { color: #9cdcfe !important; }';
            document.head.appendChild(style);
            """
            
        if hasattr(self, '_pending_scroll_y') and self._pending_scroll_y > 0:
            js += f"window.scrollTo(0, {self._pending_scroll_y});"
            self._pending_scroll_y = 0
            
        self.web_view.page().runJavaScript(js)

    def _adjust_font(self, delta: int):
        self._font_size_px = max(10, min(28, self._font_size_px + delta))
        self._apply_styles(True)

    def _toggle_theme(self):
        self._dark_mode = self.theme_btn.isChecked()
        self.theme_btn.setText("☀️" if self._dark_mode else "🌙")
        self._load_chapter(self._current_chapter_index) # Reload to inject CSS cleanly

    def _find_next(self):
        text = self.search_input.text()
        if text:
            # QWebEnginePage.FindFlag.FindWrapsAroundDocument might need to be imported or evaluated safely
            self.web_view.findText(text)

    def _update_status(self):
        m = self.model.metadata
        total = len(self.model.spine)
        curr = self._current_chapter_index + 1
        text = f"{m.author} · {m.publish_date} · {tr('Chapter')} {curr}/{total}"
        self.status_lbl.setText(text)
        self.status_lbl.setToolTip(f"{m.title} ({m.language})")

    def _get_progress_key(self) -> str:
        h = hashlib.sha256(self.filepath.encode('utf-8')).hexdigest()
        return f"epub_progress_{h}"

    def _restore_progress(self):
        key = self._get_progress_key()
        saved = Config().get("viewer", key, default={})
        if saved:
            self._current_chapter_index = saved.get("chapter", 0)
            self._pending_scroll_y = saved.get("scroll_y", 0)

    def cleanup(self):
        if not EBOOK_AVAILABLE:
            return
        
        # Save progress before closing
        def _save_callback(scroll_y):
            key = self._get_progress_key()
            Config().set("viewer", key, {
                "chapter": self._current_chapter_index,
                "scroll_y": int(scroll_y) if scroll_y else 0
            })
            
        if self.web_view.page():
            self.web_view.page().runJavaScript("window.scrollY", 0, _save_callback)
        super().cleanup()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=src pytest tests/test_epub_panel.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/epub_panel.py
git commit -m "feat(viewer): implement EpubPanel UI, navigation, styling and state memory"
```

---

### Task 4: Integrate EpubPanel into Universal Viewer Dialog

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/__init__.py:1-9`
- Modify: `src/atbcmder/ui/universal_viewer/dialog.py:70-90`

**Interfaces:**
- Consumes: `EpubPanel`
- Produces: Universal Viewer routes `.epub` to `EpubPanel`

- [ ] **Step 1: Write minimal implementation for `__init__.py`**

Modify `src/atbcmder/ui/universal_viewer/__init__.py`:

```python
from .dialog import UniversalViewerDialog
from .base_panel import BaseViewerPanel
from .text_panel import TextPanel
from .media_panel import MediaPanel
from .document_panel import DocumentPanel
from .data_panel import DataPanel
from .pdf_panel import PdfPanel
from .epub_panel import EpubPanel

__all__ = ["UniversalViewerDialog", "BaseViewerPanel", "TextPanel", "MediaPanel", "DocumentPanel", "DataPanel", "PdfPanel", "EpubPanel"]
```

- [ ] **Step 2: Write minimal implementation for `dialog.py`**

Modify `src/atbcmder/ui/universal_viewer/dialog.py` inside `_detect_panel`:

```python
    def _detect_panel(self, ext: str) -> BaseViewerPanel:
        if ext in ImagePanel.SUPPORTED_EXTENSIONS:
            return ImagePanel(self)
        if ext in PdfPanel.SUPPORTED_EXTENSIONS:
            try:
                from PySide6.QtPdfWidgets import QPdfView  # noqa: F401
                return PdfPanel(self)
            except ImportError:
                pass
        from .epub_panel import EpubPanel
        if ext in EpubPanel.SUPPORTED_EXTENSIONS:
            try:
                import ebooklib  # noqa: F401
                from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
                return EpubPanel(self)
            except ImportError:
                pass
        if ext in MediaPanel.SUPPORTED_EXTENSIONS:
            return MediaPanel(self)
        if ext in DocumentPanel.SUPPORTED_EXTENSIONS:
            try:
                import docx  # noqa: F401
                return DocumentPanel(self)
            except ImportError:
                pass
        if ext in DataPanel.SUPPORTED_EXTENSIONS:
            return DataPanel(self)
        return TextPanel(self)
```

- [ ] **Step 3: Commit**

```bash
git add src/atbcmder/ui/universal_viewer/__init__.py src/atbcmder/ui/universal_viewer/dialog.py
git commit -m "feat(viewer): route .epub files to EpubPanel"
```

---
