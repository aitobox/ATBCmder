# Task: Compare Directories by Content

## Overview

Add binary content comparison mode to the directory synchronization tool. Beyond comparing by filename/size/date, this mode performs byte-level comparison of files to determine if they're truly identical or different.

## Status

🟡 MEDIUM Priority | Not Started

## Requirements

### Functional
1. **Binary Comparison Mode** — compare files byte-by-byte to detect differences
2. **Integration with Sync Dialog** — add "Compare by Content" option alongside existing compare by time/size
3. **Partial Comparison** — compare first N bytes and last N bytes (fast heuristic for most differences)
4. **Full Comparison** — entire file byte comparison (accurate, slow for large files)
5. **Progress Display** — show progress: "Comparing file 42/150: large_video.mp4 (45%)"
6. **Skip Files** — skip files above a configurable size threshold for binary compare (e.g. >500MB)
7. **Result Output** — mark files as "same" (identical), "different" (content differs), or "skipped" (too large)

## Architecture

### Integration Point

The binary comparison is a comparison strategy plugged into the existing directory sync flow:

```
SyncDialog
  → CompareByContentStrategy (new)
    → chunks file pairs into comparison queue
    → processes in thread pool
    → outputs diff results same format as time/size comparison
```

### New Module

```
src/atbcmder/core/
├── comparer.py               # New: File content comparison engine
```

## Implementation Plan

### Phase 1: Core Comparer (1 session)
1. Create `filecmp_content(path1, path2, mode: str)`:
   - `mode="fast"` — compare size, first 4KB, last 4KB
   - `mode="full"` — full binary comparison via `filecmp.cmp()`
   - `mode="hash"` — compare SHA256 of both files (useful for dedup)
2. Add `BulkComparer` — accepts list of file pairs, processes with thread pool, reports progress
3. Write tests with known identical and different files

### Phase 2: Integration (1 session)
4. Add "Content" radio option to sync dialog comparison mode
5. Wire into sync decision: when content comparison finds a difference, mark file for sync
6. Add file size threshold config

## Dependencies

- `filecmp` (stdlib) or `hashlib` for full comparison
- `concurrent.futures` for thread pool

## Files Affected

- `src/atbcmder/core/comparer.py` — new file
- `src/atbcmder/ui/sync_dialog.py` — add content comparison mode
- `src/atbcmder/core/config.py` — add size threshold option
