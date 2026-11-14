# Issue #204 — Implementation plan

Tests: `tests/codereview/20261113_issue204/`.

1. Thumbnail: write `test_thumbnail_cache_prune.py` (age prune, size LRU prune, utime refresh on hit, prune runs on
   the pool not the caller) → implement `prune_disk_cache`, `_PruneRunnable`, scheduling.
2. SQLite: write `test_sqlite_lazy_counts.py` (load does not call count on GUI thread, counts arrive asynchronously,
   stale generation ignored, cleanup cancels) → implement `_RowCountRunnable` and panel wiring.
3. Markdown: write `test_markdown_size_cap.py` (large .md → TextPanel, small .md → MarkdownPanel) → implement
   `_panel_class_for_file` in dialog.
4. Run `QT_QPA_PLATFORM=offscreen PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
