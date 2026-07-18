<!-- Source: docs/superpowers/specs/2026-07-14-pdf-viewer-refactor-design.md -->

# PDF Viewer UI Refactor Design

## Objective
Refactor the PDF Viewer (`pdf_panel.py`) in ATBCmder to improve UI layout and fix interaction bugs related to scrolling, page mode toggling, and zoom functionality. 

## Architectural & Interaction Changes

### 1. UI Layout (Unified Top Toolbar - "Option B")
The viewer will use a single, unified top toolbar to maximize the vertical reading space for the PDF. The layout will be organized with logical groupings (using `QFrame` or `QSpacerItem` for visual separation):

**Toolbar Layout from left to right:**
- **View Controls:** 
  - `Toggle Bookmarks` button (shows/hides the left `bookmark_view` panel)
  - `Toggle Page Mode` button (switches between `SinglePage` and `MultiPage` continuous scrolling)
- **Navigation Controls:** 
  - `◀` (Previous Page)
  - `[Page Input]` / `[Total Pages]` (Current page spinbox and total label)
  - `▶` (Next Page)
- **Zoom Controls:** 
  - `Zoom -` 
  - `Fit Width`
  - `Zoom +`
- **Search Controls (New):**
  - `Search Box` (QLineEdit for searching text in the PDF)
  - `Find Previous` (Button or icon)
  - `Find Next` (Button or icon)

### 2. Interaction Fixes

**A. Bookmark Panel Scroll Forwarding:**
To allow seamless scrolling when the mouse is over the left bookmark panel:
- Implement an `eventFilter` on the `bookmark_view`'s viewport.
- Intercept `QWheelEvent` and `QKeyEvent` (PageUp/PageDown/Up/Down).
- If the event occurs, forward a corresponding navigation action or wheel event to `self.view` (the `QPdfView`), allowing "both panels to feel like they scroll together".

**B. Single Page Mode Scrolling:**
In `SinglePage` mode, `QPdfView` natively prevents the mouse wheel from jumping to the next page when reaching the bottom.
- Implement an `eventFilter` on `self.view`'s viewport.
- During a `QWheelEvent` pointing downwards, check if the vertical scrollbar is at its maximum (`scrollBar.value() == scrollBar.maximum()`). 
- If so, manually trigger `self.nav.jump()` to the next page. Apply the inverse logic for scrolling upwards at the minimum position.

**C. Fit to Width Bug:**
Ensure `FitToWidth` recalculates correctly. If `QPdfView` doesn't automatically adapt on resize when `FitToWidth` is enabled, override the `resizeEvent` of the panel to re-apply the zoom mode or factor.

**D. Search Functionality:**
- Utilize `QPdfSearchModel` provided by `PySide6.QtPdf` to implement search.
- Connect the search box text to the search model, and use the Find Next/Prev buttons to navigate through search results on the document.

## Files Affected
- `src/atbcmder/ui/universal_viewer/pdf_panel.py`: Major refactor to update toolbar layout, add search components, and implement event filters for custom scrolling behaviors.

## User Review Required
Please review this specification. Let me know if any details need adjustment before we transition to writing the implementation plan.


---

