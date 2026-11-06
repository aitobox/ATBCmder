# Plan: Issue #109

Spec: `docs/superpowers/specs/issue-109-archive-vfs-move-deletes-skipped-spec.md`

## Chunk 1 — Tests first (RED)
- Create `tests/codereview/20261105_120000/test_stream_move_safety.py` using `memory://` VFS.
- Cases: skip, skip_all, `ConflictMode.SKIP`, same-target dir move, move into own subfolder,
  copy error mid-move (only failed file kept), clean move still removes whole tree.
- Run: `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/codereview/20261105_120000 -v` → expect failures.

## Chunk 2 — Implementation (GREEN)
- `src/atbcmder/core/stream_copy_worker.py`: add `_is_self_or_descendant()`, pre-flight guard in `run()`,
  `_remove_moved_sources()` for per-file removal + pruning.
- Re-run Chunk 1 tests → pass; run `tests/test_stream_copy.py`.

## Chunk 3 — i18n
- `scripts/update_issue109_i18n.py`: append 2 msgids to `.pot` and 31 `.po`, recompile `.mo`.
- Verify with `gettext` load in zh_CN.

## Chunk 4 — Verification
- `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`
