# Issue #204 — Thumbnail cache pruning, lazy SQLite row counts, Markdown size cap

## Design
1. **Thumbnail disk cache** (`core/thumbnail_manager.py`)
   - New `prune_disk_cache(cache_dir, max_bytes, max_age_seconds)` deletes `*.png` older than the age cap, then the
     least-recently-used files (oldest mtime first) until the total size is within the byte cap. Per-file `OSError`
     is ignored (best effort); a module lock prevents overlapping prunes.
   - Disk cache hits refresh the file mtime (`os.utime`) so mtime tracks last use (LRU).
   - `ThumbnailManager` schedules a prune on its own thread pool at start-up and again after every
     `PRUNE_EVERY_WRITES` newly generated thumbnails — never on the GUI thread.
   - Defaults: 256 MB, 60 days. Pascal `CompactCache` drops thumbnails of missing files; our hashed keys do not
     store the source path, so age/size LRU is the equivalent bound.
2. **SQLite row counts** (`ui/universal_viewer/sqlite_panel.py`)
   - `load()` only reads `sqlite_master`; counts start as pending (`ROW_COUNT_PENDING`) and are computed by a
     `QRunnable` on its own read-only connection, emitting `(generation, name, count)` per object.
   - Results for a stale generation (another file loaded / panel cleaned up) are dropped. Cancellation sets a flag and
     calls `Connection.interrupt()` so a long `count(*)` stops promptly.
   - Pending counts render exactly like unknown counts (no suffix, empty label) — no new UI text.
3. **Markdown size cap** (`ui/universal_viewer/dialog.py`, `markdown_panel.py`)
   - `MarkdownPanel.MAX_RENDER_SIZE = 5 MB`. The dialog resolves panels per file: a panel class declaring
     `MAX_RENDER_SIZE` is replaced by `TextPanel` (which has chunked loading and the 50 MB guard) when the file is larger.

## Task list
- [ ] Task 1: Thumbnail disk cache pruning (age + size LRU, off GUI thread) with tests
- [ ] Task 2: Lazy background SQLite row counts with cancellation and tests
- [ ] Task 3: Markdown files above the cap open in TextPanel, with tests
- [ ] Task 4: Full test suite passes with no new failures
