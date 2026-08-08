# MacOS UI Beautification (Option B: Spacious & Translucent)

## Context
The user requested UI improvements to make the ATBCmder app fit more natively into the modern macOS aesthetic, without rewriting the core application. Option B was selected, which focuses on spacing, translucency (vibrancy), unified toolbars, and cleaner icons.

## Proposed Changes

### 1. Window & Titlebar Unification
- **Change**: Enable `setUnifiedTitleAndToolBarOnMac(True)` in `MainWindow.__init__`.
- **Reason**: Merges the `QToolBar` directly into the macOS title bar area, providing the classic sleek Mac feel.

### 2. Layout Padding & Typography
- **Change**: Increase row heights and paddings via application-wide QSS (Qt Style Sheets).
  - `QTreeView::item` will receive generous padding.
  - `QToolBar` will have no borders.
- **Reason**: Classic file managers are dense; modern macOS is spacious and breathable.

### 3. Icon Refinement
- **Change**: Replace the legacy 3D/colored icons with monochromatic, SF-Symbol-like SVG icons for main actions (e.g., Refresh, Parent Dir, Copy, Move, etc.).
- **Implementation**: The new icons will be swapped into the UI. Since we don't have direct access to Apple SF Symbols (due to licensing/platform constraints in Qt), we will generate or use simple monochromatic SVGs for the core actions.

### 4. Translucency / Vibrancy (macOS)
- **Change**: Add a blurred, translucent effect to the sidebars and main toolbars.
- **Implementation**: Set `Qt.WidgetAttribute.WA_TranslucentBackground` on the window and configure transparent/semi-transparent backgrounds for the `QTreeView` and `QToolBar` via QSS so the desktop or system background shows through.

### 5. Status Bar Cleanup
- **Change**: Remove the default 3D borders from the `QStatusBar` and its contained labels.
- **Implementation**: Apply `border: none;` via QSS to the status bar and adjust the font size to match native styling (slightly smaller than standard text).

## Dependencies & Edge Cases
- **macOS Exclusive Flags**: `UnifiedTitleAndToolBarOnMac` only affects macOS; on Windows/Linux it falls back gracefully.
- **Theme Switching**: The QSS colors (for translucency and padding) must respect dark/light mode by relying on Qt's palette or semi-transparent neutrals (`rgba(128,128,128,0.1)`) rather than hardcoded grays.
