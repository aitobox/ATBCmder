# EPUB Fallback Reader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a lightweight EPUB reader (`SimpleEpubPanel`) using `QTextBrowser` that serves as a graceful fallback when `PySide6-WebEngine` is not installed.

**Architecture:** We will decouple the `ebooklib` dependency check from the `PySide6-WebEngine` check in `epub_panel.py`. If `ebooklib` is present but `WebEngine` is missing, the application will use `SimpleEpubPanel`, a new subclass of `BaseViewerPanel` that replicates `EpubPanel`'s layout and functionality but renders content via `QTextBrowser`. Resource loading (images/CSS) will be handled by subclassing `QTextBrowser` and overriding `loadResource()`. The model layer (`_EpubModel`) remains untouched.

**Tech Stack:** Python, PySide6, ebooklib.

## Global Constraints

- Must gracefully fall back to a QLabel warning if `ebooklib` is missing.
- Config read/write must use `atbcmder.core.config.Config`.
- Translations must use `atbcmder.core.i18n.tr`.
- All methods must be type-annotated.

---

### Task 1: Update Dependency Flags & Create Factory

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/epub_panel.py`
- Modify: `src/atbcmder/ui/universal_viewer/dialog.py`
- Modify: `tests/test_epub_panel.py`

**Interfaces:**
- Produces: `WEBENGINE_AVAILABLE` and `get_epub_panel_class() -> type[BaseViewerPanel]`

- [ ] **Step 1: Separate EBOOK_AVAILABLE and WEBENGINE_AVAILABLE flags**
In `src/atbcmder/ui/universal_viewer/epub_panel.py`, modify the import block to test `ebooklib` and `PySide6.QtWebEngineWidgets` independently.

```python
try:
    from ebooklib import epub
    EBOOK_AVAILABLE = True
except ImportError:
    EBOOK_AVAILABLE = False

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
    from PySide6.QtWebEngineCore import (  # noqa: F401
        QWebEngineUrlSchemeHandler,
        QWebEngineUrlRequestJob,
        QWebEngineProfile,
        QWebEnginePage,
    )
    WEBENGINE_AVAILABLE = True
except ImportError:
    WEBENGINE_AVAILABLE = False
```

- [ ] **Step 2: Add get_epub_panel_class factory**
At the bottom of `src/atbcmder/ui/universal_viewer/epub_panel.py`, define the factory function and a stub `SimpleEpubPanel`.

```python
class SimpleEpubPanel(BaseViewerPanel):
    SUPPORTED_EXTENSIONS = frozenset({".epub"})
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lbl = QLabel(tr("SimpleEpubPanel Placeholder"))
        self._main_layout.addWidget(lbl)
    def load(self, filepath: str) -> None:
        pass

def get_epub_panel_class() -> type[BaseViewerPanel]:
    if WEBENGINE_AVAILABLE:
        return EpubPanel
    return SimpleEpubPanel
```

- [ ] **Step 3: Update universal_viewer/dialog.py**
In `src/atbcmder/ui/universal_viewer/dialog.py`, update `_detect_panel` to use the factory.

```python
        ext = os.path.splitext(filepath)[1].lower()
        # ...
        from .epub_panel import get_epub_panel_class, EpubPanel
        if ext in EpubPanel.SUPPORTED_EXTENSIONS:
            return get_epub_panel_class()
```

- [ ] **Step 4: Update test_epub_panel.py**
Update `test_epub_panel_instantiation` in `tests/test_epub_panel.py` to test the new flags.

```python
def test_get_epub_panel_class_with_webengine(monkeypatch):
    from atbcmder.ui.universal_viewer import epub_panel
    monkeypatch.setattr(epub_panel, "WEBENGINE_AVAILABLE", True)
    assert epub_panel.get_epub_panel_class() is epub_panel.EpubPanel

def test_get_epub_panel_class_without_webengine(monkeypatch):
    from atbcmder.ui.universal_viewer import epub_panel
    monkeypatch.setattr(epub_panel, "WEBENGINE_AVAILABLE", False)
    assert epub_panel.get_epub_panel_class() is epub_panel.SimpleEpubPanel
```

- [ ] **Step 5: Run tests to verify**
Run: `PYTHONPATH=src pytest tests/test_epub_panel.py -v`
Expected: PASS

- [ ] **Step 6: Commit**
```bash
git add src/atbcmder/ui/universal_viewer/epub_panel.py src/atbcmder/ui/universal_viewer/dialog.py tests/test_epub_panel.py
git commit -m "refactor(viewer): decouple epub parsing from WebEngine dependency"
```

---

### Task 2: Implement EpubTextBrowser

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/epub_panel.py`

**Interfaces:**
- Consumes: `_EpubModel`
- Produces: `EpubTextBrowser`

- [ ] **Step 1: Import QTextBrowser**
In `src/atbcmder/ui/universal_viewer/epub_panel.py`, ensure `QTextBrowser` is imported from `PySide6.QtWidgets`.

- [ ] **Step 2: Implement EpubTextBrowser**
Add the `EpubTextBrowser` class right before `SimpleEpubPanel`. It needs to override `loadResource` to load images from the `ebooklib` book.

```python
from PySide6.QtWidgets import QTextBrowser
from PySide6.QtGui import QTextDocument

class EpubTextBrowser(QTextBrowser):
    """A QTextBrowser subclass that serves local EPUB resources (images, css) directly from the _EpubModel."""
    def __init__(self, model: _EpubModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model

    def loadResource(self, type_: int, name: QUrl) -> Any:
        if type_ == QTextDocument.ResourceType.ImageResource or type_ == QTextDocument.ResourceType.StyleSheetResource:
            path = name.path()
            if path.startswith("/"):
                path = path[1:]
            
            if self.model.book:
                item = self.model.book.get_item_with_href(path)
                if item:
                    content = item.get_content()
                    if content:
                        return QByteArray(content)
                        
        return super().loadResource(type_, name)
```

- [ ] **Step 3: Commit**
```bash
git add src/atbcmder/ui/universal_viewer/epub_panel.py
git commit -m "feat(viewer): add EpubTextBrowser to serve local EPUB resources"
```

---

### Task 3: Implement SimpleEpubPanel UI & Navigation

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/epub_panel.py`

**Interfaces:**
- Consumes: `EpubTextBrowser`, `_EpubModel`

- [ ] **Step 1: Build the UI**
In `SimpleEpubPanel.__init__`, copy the UI setup from `EpubPanel.__init__`. Handle the missing `ebooklib` case. Replace `QWebEngineView` with `EpubTextBrowser`.

```python
class SimpleEpubPanel(BaseViewerPanel):
    SUPPORTED_EXTENSIONS = frozenset({".epub"})

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._is_loaded = False
        self._current_chapter_index: int = -1
        self._pending_scroll_value: int = 0
        self._current_page: int = 1
        
        if not EBOOK_AVAILABLE:
            lbl = QLabel(tr("Ebook support is not installed.\nInstall with: pip install ebooklib"))
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._main_layout.addWidget(lbl)
            return
            
        self.model = _EpubModel()
        
        # Build Toolbar
        self._toolbar = QWidget()
        tb = QHBoxLayout(self._toolbar)
        tb.setContentsMargins(0, 0, 0, 0)
        self.prev_btn = QPushButton("◄")
        self.prev_btn.setToolTip(tr("Previous chapter"))
        self.prev_btn.clicked.connect(self._prev_chapter)
        self.next_btn = QPushButton("►")
        self.next_btn.setToolTip(tr("Next chapter"))
        self.next_btn.clicked.connect(self._next_chapter)
        self.zoom_out_btn = QPushButton("A-")
        self.zoom_out_btn.setToolTip(tr("Decrease font size"))
        self.zoom_out_btn.clicked.connect(lambda: self._adjust_font(-1))
        self.zoom_in_btn = QPushButton("A+")
        self.zoom_in_btn.setToolTip(tr("Increase font size"))
        self.zoom_in_btn.clicked.connect(lambda: self._adjust_font(1))
        self.theme_btn = QPushButton("🌙")
        self.theme_btn.setToolTip(tr("Toggle night mode"))
        self.theme_btn.setCheckable(True)
        self.theme_btn.clicked.connect(self._toggle_theme)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("Search…"))
        self.search_input.setMaximumWidth(200)
        self.search_input.returnPressed.connect(self._find_next)
        
        tb.addWidget(self.prev_btn)
        tb.addWidget(self.next_btn)
        tb.addSpacing(8)
        tb.addWidget(self.zoom_out_btn)
        tb.addWidget(self.zoom_in_btn)
        tb.addWidget(self.theme_btn)
        tb.addStretch()
        tb.addWidget(self.search_input)
        self._main_layout.addWidget(self._toolbar)
        
        # Splitter: TOC | TextBrowser
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.toc_view = QTreeView(self.splitter)
        self.toc_view.setHeaderHidden(True)
        self.toc_view.setEditTriggers(QTreeView.EditTrigger.NoEditTriggers)
        self.toc_view.setMinimumWidth(120)
        self.toc_model = QStandardItemModel()
        self.toc_view.setModel(self.toc_model)
        self.toc_view.activated.connect(self._toc_activated)
        
        self.text_browser = EpubTextBrowser(self.model, self.splitter)
        self.text_browser.setOpenLinks(False)
        self.text_browser.anchorClicked.connect(self._anchor_clicked)
        
        self.splitter.addWidget(self.toc_view)
        self.splitter.addWidget(self.text_browser)
        self.splitter.setSizes([220, 780])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self._main_layout.addWidget(self.splitter, stretch=1)
        
        # Bottom Bar
        self.bottom_widget = QWidget()
        self.bottom_layout = QGridLayout(self.bottom_widget)
        self.bottom_layout.setContentsMargins(6, 2, 6, 2)
        self.status_lbl = QLabel()
        self.bottom_layout.addWidget(self.status_lbl, 0, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        
        center_widget = QWidget()
        center_layout = QHBoxLayout(center_widget)
        center_layout.setContentsMargins(0, 0, 0, 0)
        self.page_slider = QSlider(Qt.Orientation.Horizontal)
        self.page_slider.setMinimum(1)
        self.page_slider.setMinimumWidth(150)
        self.page_slider.setTracking(False)
        self.page_slider.valueChanged.connect(self._on_page_jumped)
        self.page_spinbox = QSpinBox()
        self.page_spinbox.setMinimum(1)
        self.page_spinbox.setKeyboardTracking(False)
        self.page_spinbox.valueChanged.connect(self._on_page_jumped)
        self.page_total_lbl = QLabel("/ 0")
        
        center_layout.addWidget(self.page_spinbox)
        center_layout.addWidget(self.page_total_lbl)
        self.bottom_layout.addWidget(center_widget, 0, 1, Qt.AlignmentFlag.AlignCenter)
        
        right_widget = QWidget()
        right_layout = QHBoxLayout(right_widget)
        right_layout.setContentsMargins(30, 0, 0, 0)
        right_layout.addWidget(self.page_slider, stretch=9)
        right_layout.addStretch(1)
        self.bottom_layout.addWidget(right_widget, 0, 2)
        
        self.bottom_layout.setColumnStretch(0, 1)
        self.bottom_layout.setColumnStretch(1, 0)
        self.bottom_layout.setColumnStretch(2, 1)
        self._main_layout.addWidget(self.bottom_widget)
```

- [ ] **Step 2: Add load() and basic Navigation methods**
Add `load()`, `_load_chapter()`, `_update_status()`, `_toc_activated()`, `_on_page_jumped()`, `_prev_chapter()`, `_next_chapter()`, `_populate_toc()`, `_anchor_clicked()`. 

```python
    def load(self, filepath: str) -> None:
        self._is_loaded = True
        self.filepath = filepath
        if not EBOOK_AVAILABLE:
            return
            
        try:
            self.model.load(filepath)
        except Exception as exc:
            QMessageBox.critical(self, tr("Error"), tr("Failed to load EPUB:\n%s") % str(exc))
            return
            
        self._populate_toc(self.model.toc, self.toc_model.invisibleRootItem())
        
        total_pages = self.model.total_pages
        if total_pages > 0:
            self.page_slider.setMaximum(total_pages)
            self.page_spinbox.setMaximum(total_pages)
            self.page_total_lbl.setText(f"/ {total_pages}")
            
        self._current_chapter_index = 0
        self._restore_progress()
        self._load_chapter(self._current_chapter_index, scroll_value=self._pending_scroll_value)
        self._apply_styles()

    def _populate_toc(self, entries: list[TocEntry], parent_item: QStandardItem) -> None:
        for entry in entries:
            item = QStandardItem(entry.title)
            item.setEditable(False)
            item.setData(entry, Qt.ItemDataRole.UserRole)
            parent_item.appendRow(item)
            if entry.children:
                self._populate_toc(entry.children, item)

    def _toc_activated(self, index: Any) -> None:
        item = self.toc_model.itemFromIndex(index)
        if item:
            entry: TocEntry = item.data(Qt.ItemDataRole.UserRole)
            if entry and entry.chapter_index >= 0:
                self._load_chapter(entry.chapter_index, full_href=entry.href)

    def _prev_chapter(self) -> None:
        if self._current_chapter_index > 0:
            self._load_chapter(self._current_chapter_index - 1)

    def _next_chapter(self) -> None:
        if self._current_chapter_index < len(self.model.spine) - 1:
            self._load_chapter(self._current_chapter_index + 1)

    def _on_page_jumped(self, value: int) -> None:
        idx, pct = self.model.page_to_chapter(value)
        self._load_chapter(idx, scroll_percent=pct)

    def _anchor_clicked(self, url: QUrl) -> None:
        path = url.path()
        if path.startswith("/"):
            path = path[1:]
        if path in self.model._href_to_index:
            self._load_chapter(self.model._href_to_index[path], full_href=url.url())

    def _update_status(self) -> None:
        m = self.model.metadata
        text = f"{m.author} · {m.publish_date}"
        self.status_lbl.setText(text)
        self.status_lbl.setToolTip(f"{m.title} ({m.language})")

        curr = self._current_page
        self.page_slider.blockSignals(True)
        self.page_spinbox.blockSignals(True)
        self.page_slider.setValue(curr)
        self.page_spinbox.setValue(curr)
        self.page_slider.blockSignals(False)
        self.page_spinbox.blockSignals(False)
```

- [ ] **Step 3: Add `_load_chapter()` and Scrolling logic**
Add `_load_chapter()` which renders HTML. Note `scroll_value` differs from `QWebEngineView` (which uses scroll_percent or scroll_y). `QTextBrowser` supports native scrollbar manipulation.

```python
    def _load_chapter(self, index: int, scroll_value: int = 0, full_href: str | None = None, scroll_percent: float = 0.0) -> None:
        if not (0 <= index < len(self.model.spine)):
            return
            
        self._current_chapter_index = index
        self._pending_scroll_value = scroll_value
        self._current_page = self.model.chapter_to_page(index, scroll_percent)
        
        chapter = self.model.spine[index]
        self.text_browser.setHtml(chapter.content_html.decode('utf-8', errors='replace'))
        self._apply_styles()
        
        # Handle scrolling
        sb = self.text_browser.verticalScrollBar()
        if self._pending_scroll_value > 0:
            sb.setValue(self._pending_scroll_value)
            self._pending_scroll_value = 0
        elif scroll_percent > 0:
            sb.setValue(int(sb.maximum() * scroll_percent))
            
        if full_href and "#" in full_href:
            fragment = full_href.split("#", 1)[1]
            self.text_browser.scrollToAnchor(fragment)

        self._update_status()
```

- [ ] **Step 4: Commit**
```bash
git add src/atbcmder/ui/universal_viewer/epub_panel.py
git commit -m "feat(viewer): implement SimpleEpubPanel UI layout and basic navigation"
```

---

### Task 4: Implement SimpleEpubPanel Styling, Search & Config Memory

**Files:**
- Modify: `src/atbcmder/ui/universal_viewer/epub_panel.py`

**Interfaces:**
- Consumes: `Config()`, `EpubTextBrowser`

- [ ] **Step 1: Implement Font Zoom & Night Mode**
Implement `_apply_styles()`, `_adjust_font()`, `_toggle_theme()`. Since we are using `QTextBrowser`, we can use `zoomIn()` / `zoomOut()` and adjust the stylesheet.

```python
    def _apply_styles(self) -> None:
        is_dark = self.theme_btn.isChecked()
        if is_dark:
            self.text_browser.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4;")
        else:
            self.text_browser.setStyleSheet("background-color: #ffffff; color: #000000;")

    def _toggle_theme(self) -> None:
        self._apply_styles()

    def _adjust_font(self, delta: int) -> None:
        if delta > 0:
            self.text_browser.zoomIn(delta)
        else:
            self.text_browser.zoomOut(-delta)
```

- [ ] **Step 2: Implement Search**
```python
    def _find_next(self) -> None:
        text = self.search_input.text()
        if text:
            from PySide6.QtGui import QTextDocument
            self.text_browser.find(text)
```

- [ ] **Step 3: Implement Progress Memory**
Use the same `_get_progress_key` strategy as `EpubPanel`.

```python
    def _get_progress_key(self) -> str:
        h = hashlib.sha256(self.filepath.encode()).hexdigest()
        return f"epub_progress_{h}"

    def _restore_progress(self) -> None:
        if not self.filepath:
            return
        conf = Config().get("viewer", self._get_progress_key(), default={})
        if isinstance(conf, dict):
            self._current_chapter_index = conf.get("chapter_index", 0)
            self._pending_scroll_value = conf.get("scroll_y", 0)

    def cleanup(self) -> None:
        if not self._is_loaded or not EBOOK_AVAILABLE:
            return
        sb = self.text_browser.verticalScrollBar()
        progress = {
            "chapter_index": self._current_chapter_index,
            "scroll_y": sb.value(),
        }
        Config().set("viewer", self._get_progress_key(), progress)
```

- [ ] **Step 4: Run tests to verify**
Run: `PYTHONPATH=src pytest tests/test_epub_panel.py -v`
Expected: PASS

- [ ] **Step 5: Commit**
```bash
git add src/atbcmder/ui/universal_viewer/epub_panel.py
git commit -m "feat(viewer): implement SimpleEpubPanel search, styles, and progress memory"
```
