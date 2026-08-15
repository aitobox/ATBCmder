# EPUB Fallback Reader (SimpleEpubPanel) Design

## 1. Goal
Provide a functional, lightweight EPUB reading experience when `PySide6-WebEngine` is not installed (e.g., in `BUILD_EPUB=0` environments), ensuring the application degrades gracefully instead of failing or displaying a blank screen.

## 2. Architecture & Engine Selection
- **Data Layer:** Re-use the existing `_EpubModel` (relies on `ebooklib`). The parsing of TOC, spine, and global page estimation remains exactly the same.
- **Rendering Engine:** Replace `QWebEngineView` with `QTextBrowser`, a native Qt widget capable of rendering basic HTML/CSS without the Chromium overhead.
- **Trigger Condition:** In `epub_panel.py`, if `PySide6.QtWebEngineWidgets` fails to import, the factory method/detection logic will instantiate `SimpleEpubPanel` instead of `EpubPanel`.

## 3. UI Components (Replicated)
`SimpleEpubPanel` will mimic the `EpubPanel` layout:
- **Toolbar:** Previous/Next chapter, Zoom In/Out, Night Mode, Search.
- **Splitter:** Left side for TOC (`QTreeView`), Right side for `QTextBrowser`.
- **Bottom Status Bar:** Status label (Author/Date), Page spinbox, Page slider, Total pages label.

## 4. Technical Implementation Details

### Resource Loading (Images & CSS)
Unlike `QWebEngineView`, which uses `QWebEngineUrlSchemeHandler` to intercept `epub://` requests, `QTextBrowser` loads resources via `loadResource()`.
- We will subclass `QTextBrowser` (e.g., `EpubTextBrowser`).
- Override `loadResource(type, name: QUrl)`.
- When a resource is requested, use `_EpubModel.book.get_item_with_href(name.path())` to fetch the bytes, returning a `QByteArray`.

### Styling & Night Mode
- **Font Size:** Implement zoom via `QTextBrowser.zoomIn()` and `QTextBrowser.zoomOut()`.
- **Night Mode:** Toggle by modifying the `QTextBrowser`'s `QPalette` (setting background to dark, text to light) or by injecting a base `<style>` tag into the HTML string before passing it to `setHtml()`.

### Navigation & Progress Memory
- **Page Jumping & TOC:** Call `setHtml(chapter.content_html.decode('utf-8'))`.
- **Scroll Memory:** Save and restore progress using `QTextBrowser.verticalScrollBar().value()` and `maximum()`. (Instead of using JavaScript `window.scrollTo`).

## 5. Trade-offs
- `QTextBrowser` only supports HTML4 and a subset of CSS2.1. Complex layouts, grid systems, and advanced CSS3 styling in EPUBs will degrade to basic text/image flow.
- JavaScript embedded in EPUBs will not execute.

## 6. Testing Strategy
- Ensure `SimpleEpubPanel` is correctly instantiated when `EBOOK_AVAILABLE` is manipulated (e.g., via mocking).
- Verify `loadResource` properly resolves and displays images from the EPUB package.
