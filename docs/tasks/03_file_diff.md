# Task: File Diff (Internal Diff Viewer)

## Overview

Implement a built-in file comparison tool that displays side-by-side or unified diffs of two files (text) and binary comparison. This is used both standalone (tools menu) and as part of directory synchronization.

## Status

🔴 HIGH Priority | Not Started

## Requirements

### Functional
1. **Side-by-Side Diff** — two panels showing files with synchronized scrolling, added/removed/changed lines highlighted in green/red/yellow
2. **Unified Diff View** — single-pane view with +/- markers (like `diff -u` output)
3. **Inline Diff** — within a changed line, highlight the exact changed characters/words
4. **File Chooser** — left/right file selectors with browse button, drag-drop support
5. **Encoding Support** — UTF-8/16, ASCII, system locale detection
6. **Large File Handling** — memory-mapped reading, lazy line loading for files >100MB
7. **Copy Changes** — copy left→right or right→left individual lines/blocks
8. **Next/Previous Difference** — navigation buttons to jump between changes
9. **Context Lines** — configurable number of context lines around changes
10. **Ignore Options** — ignore whitespace, case, blank lines
11. **Syntax Highlighting** — reuse existing WLX code viewer highlighter for diff display
12. **Directory Diff** — compare two directories, show which files differ, filter by extension/size/date

### Non-Functional
- Fast — diff 100K-line files in <2 seconds
- Scroll perf — smooth scrolling even with syntax highlighting on diff views
- Memory — don't load entire file into memory for files >100MB

## Architecture

### New/Modified Modules

```
src/atbcmder/ui/
├── diff_viewer.py          # Main diff viewer window/dialog
├── diff_side_by_side.py    # Side-by-side diff widget
├── diff_unified.py         # Unified diff widget
└── directory_diff.py       # Directory comparison widget

src/atbcmder/core/
└── differ.py               # Core diff engine (text + binary)
```

### Diff Engine Options

| Option | Pros | Cons |
|--------|------|------|
| `difflib` (stdlib) | No dependency, good for text | Slow for large files |
| `diff-match-patch` | Fast, word-level | Google lib, extra dep |
| Shell `diff` command | Fastest for text, handles huge files | Platform-dependent output parsing |
| Custom LCS | Full control | Implementation effort |

**Recommendation**: Use `difflib` as default, with shell `diff` fallback for files >50MB. Directory diff uses `filecmp`.

## Implementation Plan

### Phase 1: Core Engine (1 session)
1. Implement `TextDiffer` — wraps `difflib.SequenceMatcher`/`Differ`, produces structured diff hunks (line ranges, change type, old/new lines)
2. Implement `BinaryDiffer` — chunked read + byte-level comparison
3. Implement `DirectoryDiffer` — recursive comparison with filtering, outputs list of changed/new/deleted/same files
4. Write comprehensive unit tests for edge cases (empty files, identical files, binary vs text detection)

### Phase 2: Side-by-Side Viewer (1-2 sessions)
5. Create `DiffSideBySide` — two `QPlainTextEdit` subclasses with:
   - Synchronized scrolling via scrollbar signals
   - Line number gutter
   - Change color blocks (green/red/yellow) on the gutter
   - Inline word-diff highlight within changed lines
6. Create `DiffNavigationBar` — vertical overview bar showing change positions, clickable
7. Add next/previous diff navigation

### Phase 3: Full Viewer Window (1 session)
8. Create `DiffViewer` — QDialog with:
   - Left/right file path + browse buttons
   - View toggle (side-by-side / unified)
   - Ignore options toolbar
   - Navigation buttons
   - Copy left→right / right→left actions
9. Integrate with existing syntax highlighter from WLX code viewer
10. Add keyboard shortcuts (Ctrl+N/P for next/prev diff)

### Phase 4: Directory Diff (1 session)
11. Create `DirectoryDiff` widget with file list showing status icons
12. Add click-to-open diff for individual files
13. Add copy/sync actions within directory diff

### Phase 5: Integration (1 session)
14. Add "Compare by Content" button to directory sync dialog
15. Add menu item: Commands → Compare Files (Ctrl+D)
16. Add context menu action: "Compare Selected Files" when 2 files selected

## Dependencies

- `difflib` (stdlib) — primary engine
- `filecmp` (stdlib) — directory comparison
- `sentence-transformers` or nothing — no external dep required

## Files Affected

- `src/atbcmder/core/differ.py` — new file
- `src/atbcmder/ui/diff_viewer.py` — new file
- `src/atbcmder/ui/diff_side_by_side.py` — new file
- `src/atbcmder/ui/diff_unified.py` — new file
- `src/atbcmder/ui/directory_diff.py` — new file
- `src/atbcmder/ui/sync_dialog.py` — integrate directory diff
- `src/atbcmder/ui/main_window.py` — add menu items

## Testing

- Unit test `TextDiffer` with known diffs (added, removed, changed, mixed lines)
- Unit test `BinaryDiffer` with small binary files
- Unit test `DirectoryDiffer` with temp directories
- Integration test: open diff viewer, verify synchronized scrolling
- Performance test: diff two 100K-line files, measure under 2s
