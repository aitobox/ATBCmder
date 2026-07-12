# Task: Tree View Mode

## Overview

Implement a directory tree view in the file panel. Instead of showing files in a list, the panel shows a collapsible directory tree rooted at the current path — useful for navigating deeply nested directory structures.

## Status

🟢 LOW Priority | Not Started

## Requirements

### Functional
1. **Tree Display** — show directory hierarchy as expandable/collapsible tree
2. **File Display** — optionally show files in each directory node inline
3. **Toggle Mode** — switch between list/flat view and tree view (command: `cm_TreeView`)
4. **Expand/Collapse** — single-click to expand, double-click to open directory in opposite panel
5. **Lazy Loading** — only load children when a node is expanded (fast initial display for large trees)
6. **Icon + Name** — folder icon + directory name
7. **Column Information** — show size, date, attributes for tree items (aggregated or per-item)
8. **Focus Sync** — tree view shows current directory and its parents expanded

## Architecture

```
src/atbcmder/ui/tree_view_widget.py
```

### Implementation

Use `QTreeWidget` with lazy population. Folder nodes have a dummy child initially to show the expand arrow; on expand, the dummy is replaced with real children.

## Implementation Plan

1. Create `TreeViewWidget(QTreeWidget)` subclass
2. Implement lazy loading: `QTreeWidgetItem.expanded` signal → load children
3. Add file display: show files as leaf nodes (configurable, off by default)
4. Add icon provider: use system folder icons
5. Integrate as a view mode in `FilePanel` alongside list and thumbnail modes
6. Add to view mode toggle cycle
7. Wire focus sync: when panel navigates to a directory, expand tree to show that path
8. Add keyboard navigation (expand / collapse with ← → arrows)

## Dependencies

No new dependencies.

## Files Affected

- `src/atbcmder/ui/tree_view_widget.py` — new file
- `src/atbcmder/ui/file_panel.py` — integrate tree view mode
- `src/atbcmder/ui/main_window.py` — add view mode toggle
