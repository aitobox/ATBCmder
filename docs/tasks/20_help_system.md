# Task: Help System

## Overview

Implement a built-in help system. Provides user documentation, keyboard shortcut reference, and command reference within the application. In Pascal, this is a CHM help file; in Python we can use HTML or an embedded viewer.

## Status

🟢 LOW Priority | Not Started

## Requirements

### Functional
1. **Help Browser** — embedded HTML viewer (QTextBrowser or QWebEngineView) displaying help content
2. **Content Sections**:
   - Getting Started
   - File Management (panels, tabs, operations)
   - Viewer and Editor
   - Search
   - Plugins
   - Configuration
   - Keyboard Shortcuts (complete reference)
   - Command Reference (all cm_* commands)
   - Scripting (Lua API reference)
3. **Table of Contents** — sidebar tree navigation
4. **Search** — full-text search within help content
5. **Context-Sensitive Help** — press F1 to open help at the relevant section (e.g. F1 on search dialog opens search help)
6. **Offline** — help content is bundled with the app (HTML files), no internet required
7. **Translation** — help content can be translated per language

## Architecture

```
src/atbcmder/
├── docs/
│   └── help/                    # HTML help files
│       ├── index.html
│       ├── getting-started.html
│       ├── file-management.html
│       ├── viewer-editor.html
│       ├── search.html
│       ├── plugins.html
│       ├── configuration.html
│       ├── shortcuts.html
│       ├── command-reference.html
│       └── scripting.html
└── ui/
    └── help_browser.py         # Qt help browser window
```

## Implementation Plan

1. Create help browser window: `QSplitter` with `QTreeWidget` (TOC) + `QTextBrowser` (content)
2. Write help content as HTML files (can be generated from Markdown)
3. Add F1 context-sensitive hook: widgets register their help topic ID
4. Add menu item: Help → Help Contents (F1) and Help → Keyboard Shortcuts
5. Add Help → About dialog (existing, may need enhancement)
6. Register `cm_HelpIndex` and `cm_Keyboard` commands

## Dependencies

No new dependencies. Uses `QTextBrowser` which supports rich HTML.

## Files Affected

- `src/atbcmder/ui/help_browser.py` — new file
- `src/atbcmder/docs/help/` — new directory with HTML files
- `src/atbcmder/ui/main_window.py` — add help menu items
- Various dialogs — add F1 context help
