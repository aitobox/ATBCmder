# Spec: Issue #109 — Archive/VFS directory move deletes skipped files and same-target sources

## Problem
`StreamCopyWorker.run()` deletes the whole source tree (`src_fs.rm(clean_src, recursive=True)`)
after a directory move whenever `_copy_errors == 0`. Skipped files (Skip / Skip-all /
`ConflictMode.SKIP` / same-target guard) never increment `_copy_errors`, so their only copy is
destroyed. Moving a folder onto itself (`vfs://a.zip/dir` → `vfs://a.zip/`) makes every file a
same-target skip and then removes the source, which *is* the target.

## Design (decided autonomously, confidence >= 90%)
1. **Up-front self-move guard** — before any transfer, for every directory source of a *move*,
   reject when the target folder equals the source or lies inside it (same backend: POSIX-normalised
   compare; local↔local: `realpath`/`commonpath`). Emits translated
   `Cannot move folder "%s" into itself.` and finishes with `success=False`; nothing is copied or
   deleted. Mirrors Pascal `rsMsgCanNotCopyMoveItSelf` (`ufilesystemutil.pas`).
2. **Per-file source removal** — during a directory move, record every source file that was
   actually copied. If *all* files were copied (no skip, no error) keep the fast
   `rm(recursive=True)`. Otherwise delete only the recorded files, then prune now-empty source
   directories deepest-first. Skipped / failed files and their folders stay in place
   (matches Double Commander, which deletes each moved file individually).
3. If copy errors occurred, emit translated
   `%d file(s) could not be moved and remain in the source folder.` (replaces the now-inaccurate
   "Source preserved due to %d copy errors."). Skips are a user choice and are not reported as errors.

## Out of scope
Copying (not moving) a folder into its own subfolder; other audit items of epic #108.

## Task list
- [ ] Task 1: Regression tests (skip, skip-all, ConflictMode.SKIP, same-target move, move into own subfolder, copy-error partial move)
- [ ] Task 2: Self-move guard in `StreamCopyWorker.run()`
- [ ] Task 3: Per-file source removal + empty-dir pruning for directory moves
- [ ] Task 4: i18n — 2 new strings translated in all 31 locales, `.pot` updated, `.mo` recompiled
- [ ] Task 5: Full test suite (baseline: pre-existing failures only)
- [ ] Task 6: grill-me audit
