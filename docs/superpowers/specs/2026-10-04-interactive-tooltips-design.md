# Interactive Rich Tooltip System & Localization Design

- **Date**: 2026-10-04
- **Status**: Approved
- **Target Release**: ATBCmder Python / PySide6 Port

---

## 1. Overview & Goals

ATBCmder is a feature-rich dual-panel file manager ported from Pascal to Python 3.12+ and PySide6. To reduce cognitive load and eliminate the need for users to consult external documentation for common tasks, this specification introduces:

1. **Interactive Rich Tooltips**: A modern macOS/cross-platform floating card displaying a feature title, a vivid 1–2 sentence explanation, a primary shortcut badge, and a clickable online documentation link (`Learn more ↗`).
2. **Comprehensive Core Coverage**: Rich tooltips across key UI elements, starting with the bottom function keys (F3–F10), top main toolbar, middle dual-panel toolbar, and breadcrumb/drive selectors.
3. **English-First Content Quality**: Engaging, precise, and vivid explanations written in idiomatic English first.
4. **Complete i18n Pipeline**: Strict adherence to the `atb-python-i18n` standard, enabling automated extraction, glossary-aligned translations across Tier-1 languages (Simplified Chinese `zh_CN`, Traditional Chinese `zh_TW`, Japanese `ja`, German `de`, etc.), and live runtime language switching.

---

## 2. Architecture & Components

```
┌─────────────────────────────────────────────────────────────┐
│                       InteractiveToolTip                    │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ Title (Bold 13px)                     [Shortcut Badge]  │ │
│ ├─────────────────────────────────────────────────────────┤ │
│ │ Vivid Description (1-2 sentences word-wrapped)          │ │
│ ├─────────────────────────────────────────────────────────┤ │
│ │ 📖 Learn more ↗ (opens default browser via openUrl)     │ │
│ └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
                               ▲
                               │ manages hover, delay, grace zone
┌─────────────────────────────────────────────────────────────┐
│                      RichToolTipManager                     │
│  - 400ms show delay (prevents flicker during cursor sweeps)  │
│  - 250ms hide grace window (allows moving mouse onto link)  │
│  - Screen boundary clamping (flips above bottom/right edges)│
│  - QPointer lifecycle safety (prevents Shiboken crashes)    │
└─────────────────────────────────────────────────────────────┘
                               ▲
                               │ lookup by command/feature key
┌─────────────────────────────────────────────────────────────┐
│                     tooltip_registry.py                     │
│  - Direct tr("...") string markup for AST extraction        │
│  - Documentation deep link mapping (cmder.aitobox.com/docs) │
└─────────────────────────────────────────────────────────────┘
```

### 2.1 Component Modules

1. **[`src/atbcmder/ui/rich_tooltip.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/rich_tooltip.py)**:
   - `InteractiveToolTip(QFrame)`: Frameless, translucent window with soft shadow, rounded corners (8px), adaptive light/dark styling, and clickable HTML anchor handling via `QDesktopServices.openUrl()`.
   - `RichToolTipManager(QObject)`: Event filter managing mouse enter, leave, move, and button press events across registered widgets.
   - `attach_rich_tooltip(target, key_or_data)`: Helper function to bind any `QWidget` or `QAction` to the rich tooltip system.
   - `update_rich_tooltip(target, key_or_data)`: Update function for runtime retranslation.

2. **[`src/atbcmder/ui/tooltip_registry.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/tooltip_registry.py)**:
   - Central dictionary of metadata dictionaries containing `title`, `description`, `shortcut`, and `doc_url`.
   - All string literals wrapped in `tr(...)` for AST-safe extraction.

3. **Target UI Integrations**:
   - [`src/atbcmder/ui/main_window.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/main_window.py):
     - `_init_fkeys()`: Bind F3–F10 buttons.
     - `_create_toolbar_action()`: Bind top main toolbar items.
     - `retranslate_ui()`: Refresh rich tooltip contents on language switch.
   - [`src/atbcmder/ui/middle_toolbar.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/middle_toolbar.py):
     - Bind equal paths (`=`), swap panels, and synchronization buttons.
   - [`src/atbcmder/ui/breadcrumb_bar.py`](file:///Users/brainzhang/work/aitobox/ATBCmder/src/atbcmder/ui/breadcrumb_bar.py):
     - Bind drive buttons and path segment interactions.

---

## 3. Data Registry & Core Content Definitions

Documentation links route to canonical anchors on `https://cmder.aitobox.com`.

### 3.1 Bottom Function Keys (Fx Bar)

| Key | Title | Description | Shortcut | Doc URL |
| :--- | :--- | :--- | :--- | :--- |
| `fkey_F3` | View File | Open selected file in read-only viewer. Supports syntax highlighting, hex, images, markdown, and audio preview. | `F3` / `Fn+F3` | `https://cmder.aitobox.com/docs/features#viewer` |
| `fkey_F4` | Edit File | Open selected file in built-in code and text editor with search/replace, line numbers, and multi-tab editing. | `F4` / `Fn+F4` | `https://cmder.aitobox.com/docs/features#editor` |
| `fkey_F5` | Copy Files | Copy selected files and folders to the opposite panel or a custom target with background queue and collision resolution. | `F5` / `Fn+F5` | `https://cmder.aitobox.com/docs/features#file-ops` |
| `fkey_F6` | Move / Rename | Move selected items to the opposite panel, or rename in-place without copying data across disks. | `F6` / `Fn+F6` | `https://cmder.aitobox.com/docs/features#file-ops` |
| `fkey_F7` | Create Directory | Create one or multiple nested directories at the current path (e.g. `src/utils`). | `F7` / `Fn+F7` | `https://cmder.aitobox.com/docs/features#file-ops` |
| `fkey_F8` | Delete Files | Move selected files to the system Trash. Hold `Shift` to permanently delete immediately. | `F8` / `⌫` | `https://cmder.aitobox.com/docs/features#file-ops` |
| `fkey_F9` | Refresh List | Reload directory contents, file attributes, and disk storage stats to reflect filesystem updates. | `F9` / `⌘R` | `https://cmder.aitobox.com/docs/features#panels` |
| `fkey_F10` | Exit ATBCmder | Save active tabs, open directories, and window layout, then cleanly quit the application. | `F10` / `⌘Q` | `https://cmder.aitobox.com/docs` |

### 3.2 Top Toolbar Actions

| Command | Title | Description | Shortcut | Doc URL |
| :--- | :--- | :--- | :--- | :--- |
| `cm_ChangeDirToParent` | Parent Directory | Navigate up one level in the folder hierarchy. | `Backspace` | `https://cmder.aitobox.com/docs/features#navigation` |
| `cm_ChangeDirToHome` | Home Directory | Jump directly to the current user's home folder (`~`). | `⌘~` | `https://cmder.aitobox.com/docs/features#navigation` |
| `cm_ChangeDirToRoot` | Root Directory | Jump directly to the system root volume (`/`). | `⌘\` | `https://cmder.aitobox.com/docs/features#navigation` |
| `cm_BriefView` | Brief View | Display items in a compact multi-column list layout. | `Ctrl+1` | `https://cmder.aitobox.com/docs/features#views` |
| `cm_ColumnsView` | Detailed Columns | Display full file metadata including size, modification date, and permissions. | `Ctrl+2` | `https://cmder.aitobox.com/docs/features#views` |
| `cm_ThumbnailsView` | Thumbnails View | Display photo and media thumbnails in an adaptive grid. | `Ctrl+3` | `https://cmder.aitobox.com/docs/features#views` |
| `cm_Search` | Search Files | Find files by filename pattern, regex, text content, file size, or modified dates. | `⌘F` | `https://cmder.aitobox.com/docs/features#search` |
| `cm_MultiRename` | Multi-Rename Tool | Batch rename multiple files using numbered sequences, string replacements, and regex patterns. | `⌘M` | `https://cmder.aitobox.com/docs/features#tools` |
| `cm_PackFiles` | Pack Files | Compress selected items into ZIP, 7z, TAR, or GZ archives. | `⌥F5` | `https://cmder.aitobox.com/docs/features#archives` |
| `cm_ExtractFiles` | Extract Files | Unpack archive contents into the active or opposite panel. | `⌥F9` | `https://cmder.aitobox.com/docs/features#archives` |
| `cm_CompareDirs` | Compare Directories | Highlight missing, extra, and modified files between the left and right panels. | `Ctrl+Shift+C` | `https://cmder.aitobox.com/docs/features#tools` |
| `cm_Options` | Preferences | Configure appearance, keyboard shortcuts, file associations, and plugin extensions. | `⌘,` | `https://cmder.aitobox.com/docs/features#config` |

### 3.3 Middle Toolbar & Breadcrumbs

| Key | Title | Description | Shortcut | Doc URL |
| :--- | :--- | :--- | :--- | :--- |
| `mid_equal` | Sync Paths | Synchronize the opposite panel's directory into the current active panel. | `=` | `https://cmder.aitobox.com/docs/features#panels` |
| `mid_swap` | Swap Panels | Exchange directories, tabs, and selection state between left and right panels. | `Ctrl+U` | `https://cmder.aitobox.com/docs/features#panels` |
| `breadcrumb_seg` | Directory Segment | Jump directly to this folder level. Right-click to copy path or open terminal. | Click | `https://cmder.aitobox.com/docs/features#navigation` |
| `drive_button` | Mounted Volume | Switch the panel to this mounted disk or volume. Displays free space indicator. | Click | `https://cmder.aitobox.com/docs/features#navigation` |

---

## 4. Interaction & Lifecycle Details

1. **Hover Timing**:
   - `show_timer`: 400ms duration. Started on `QEvent.Type.Enter`. Cancelled immediately on `QEvent.Type.Leave` before display.
   - `hide_grace_timer`: 250ms duration. Started when cursor leaves either the source widget or the tooltip window. Cancelled if cursor enters the tooltip window.
2. **Screen Boundary Clamping**:
   - Query target screen via `QGuiApplication.screenAt(cursor_or_widget_center)`.
   - Check available geometry (`screen.availableGeometry()`).
   - If tooltip bottom overflows available geometry, flip position to appear above the target widget.
   - If tooltip right edge overflows, align right edges or clamp to `margin = 12px`.
3. **Dismissal Triggers**:
   - Any mouse press on source widget, parent window, or outside the tooltip immediately hides the tooltip card.
   - Any key press or `Esc` key immediately hides the tooltip card.
   - Window deactivation (`QEvent.Type.WindowDeactivate` or `ApplicationDeactivate`) immediately hides the tooltip.
4. **Memory & C++ Object Safety**:
   - Targets stored as `QPointer[QWidget]`.
   - No direct subscription to `on_language_changed` by child widgets. All retranslations are routed hierarchically via `MainWindow.retranslate_ui()`.

---

## 5. i18n & Localization Workflow

1. **AST Extraction**:
   - All titles and descriptions declared using direct string literals wrapped in `tr(...)`:
     ```python
     tr("View File")
     tr("Open selected file in read-only viewer. Supports syntax highlighting, hex, images, markdown, and audio preview.")
     tr("Learn more ↗")
     ```
   - Run `PYTHONPATH=src conda run -n ATBCmder python -m scripts.extract_strings --source src/atbcmder --output src/atbcmder/locale/atbcmder.pot`.
2. **Catalog Synchronization**:
   - Synchronize new strings across all 31 supported languages (`zh_CN`, `zh_TW`, `ja`, `de`, `fr`, `es`, `ru`, `ko`, etc.).
   - Ensure translations match the established project glossary.
3. **Compilation**:
   - Compile `.po` to `.mo` via `scripts/compile_mo.py`.
4. **Live Retranslation**:
   - When language changes in Preferences, `MainWindow.retranslate_ui()` calls `update_rich_tooltip()` across registered targets.

---

## 6. Testing Strategy

1. **Unit Tests (`tests/test_rich_tooltip.py`)**:
   - `test_registry_entries()`: Verify every key has non-empty title, description, and valid doc_url.
   - `test_card_layout_and_link()`: Verify `InteractiveToolTip` renders title, description, and shortcut badge.
   - `test_link_activation()`: Mock `QDesktopServices.openUrl` and test clicking the link invokes the expected URL.
   - `test_screen_clamping()`: Verify flip logic when positioned near screen bottom edge.
   - `test_fkey_tooltips_binding()`: Verify F3–F10 buttons in `MainWindow` have rich tooltips bound.
   - `test_live_retranslation()`: Verify language switch changes the card's displayed title and description.
2. **Regression Testing**:
   - Run full pytest test suite (`PYTHONPATH=src pytest tests/`) to ensure no regressions across existing UI features.
